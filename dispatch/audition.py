"""Speech audition laboratory: generate, compare, rate and approve two-voice reads.

Artifacts live under ``auditions/<audition-id>/`` and are intentionally
git-ignored (audio can be large; some providers' output is not publishable).
Machine-readable manifests stay small and are listed in ``auditions/index.json``.
"""

from __future__ import annotations

import csv
import io
import json
import random
import re
import shutil
from pathlib import Path

from .audio import captions as caption_mod
from .audio.dialogue import (
    DialogueAudio,
    TurnSpec,
    render_dialogue,
    write_generation_metadata,
    write_speaker_tracks,
    write_timings,
)
from .audio.master import master
from .config import AUDITIONS_DIR, CONTENT_DIR, SETTINGS, Runtime
from .providers import load_provider
from .util import (
    DispatchError,
    append_jsonl,
    iso,
    now_utc,
    read_json,
    read_jsonl,
    sha256_text,
    slugify,
    write_json,
)

RATINGS_PATH = AUDITIONS_DIR / "ratings.jsonl"
APPROVALS_PATH = AUDITIONS_DIR / "approvals.json"
INDEX_PATH = AUDITIONS_DIR / "index.json"

RATING_DIMENSIONS = [
    ("naturalness", "Naturalness", "1 = obviously synthetic, 5 = convincingly human"),
    ("intelligibility", "Intelligibility", "1 = hard to follow, 5 = effortless to understand"),
    ("conversational_flow", "Conversational flow", "1 = disconnected lines, 5 = sounds like one conversation"),
    ("emotional_appropriateness", "Emotional appropriateness", "1 = wrong affect, 5 = fits the exchange"),
    ("pronunciation", "Pronunciation", "1 = frequent errors, 5 = natural and consistent"),
    ("speaker_distinction", "Distinction between speakers", "1 = hard to tell apart, 5 = clearly different people"),
    ("listening_fatigue", "Listening fatigue (higher is better)", "1 = exhausting after a minute, 5 = comfortable for 90 seconds"),
    ("overall_suitability", "Overall suitability for publication", "1 = never, 5 = approve"),
]
RATING_KEYS = [key for key, _, _ in RATING_DIMENSIONS]


# --------------------------------------------------------------------------
# Content
# --------------------------------------------------------------------------
def load_script(script_id: str) -> dict:
    path = CONTENT_DIR / "audition-scripts" / f"{script_id}.json"
    if not path.exists():
        raw = Path(script_id).expanduser()
        if raw.exists():
            path = raw
        else:
            available = sorted(p.stem for p in (CONTENT_DIR / "audition-scripts").glob("*.json"))
            raise DispatchError(f"Unknown script '{script_id}'. Available: {', '.join(available)}")
    data = read_json(path)
    if not data.get("turns"):
        raise DispatchError(f"Script {path} has no turns.")
    return data


def list_scripts() -> list[dict]:
    scripts = []
    for path in sorted((CONTENT_DIR / "audition-scripts").glob("*.json")):
        data = read_json(path, {})
        if not data:
            continue
        scripts.append(
            {
                "id": data.get("id", path.stem),
                "title": data.get("title", path.stem),
                "description": data.get("description", ""),
                "demo": bool(data.get("demo")),
                "target_duration_s": data.get("target_duration_s"),
                "turn_count": len(data.get("turns", [])),
                "tags": data.get("tags", []),
                "path": str(path.relative_to(CONTENT_DIR.parent)),
            }
        )
    return scripts


def load_hosts() -> dict[str, dict]:
    hosts = {}
    for path in sorted((CONTENT_DIR / "hosts").glob("*.json")):
        data = read_json(path, {})
        if data.get("id"):
            hosts[data["id"]] = data
    return hosts


def default_voices(provider_id: str, hosts: dict[str, dict]) -> dict[str, str]:
    mapping = {}
    for speaker, host in hosts.items():
        entry = (host.get("voice_mappings") or {}).get(provider_id) or {}
        voice = entry.get("voice")
        if voice:
            mapping[speaker] = voice
    return mapping


def load_pronunciations(path: str | None = None) -> dict[str, str]:
    entries: dict[str, str] = {}
    default = CONTENT_DIR / "pronunciations.json"
    if default.exists():
        entries.update((read_json(default, {}) or {}).get("entries", {}))
    if path:
        extra = read_json(Path(path), {})
        entries.update(extra.get("entries", extra))
    return entries


# --------------------------------------------------------------------------
# Generation
# --------------------------------------------------------------------------
def _index() -> dict:
    return read_json(INDEX_PATH, {"schema_version": 1, "auditions": []}) or {"schema_version": 1, "auditions": []}


def _save_index(index: dict) -> None:
    write_json(INDEX_PATH, index)


def find_audition(audition_id: str) -> dict:
    path = AUDITIONS_DIR / audition_id / "audition.json"
    data = read_json(path)
    if not data:
        raise DispatchError(f"No audition '{audition_id}'.")
    return data


def generate_audition(
    *,
    script_id: str,
    provider_id: str,
    voices: dict[str, str],
    speed: float = 1.0,
    blind: bool = False,
    pronunciations: dict[str, str] | None = None,
    runtime: Runtime | None = None,
    label: str | None = None,
    use_cache: bool = True,
    do_master: bool = True,
) -> dict:
    runtime = runtime or Runtime()
    script = load_script(script_id)
    provider = load_provider(provider_id, runtime=runtime)
    status = provider.status()
    if not status.available:
        raise DispatchError(f"{provider.info.name} is unavailable: {status.reason}")

    speakers = sorted({t["speaker"] for t in script["turns"]})
    missing = [s for s in speakers if s not in voices or not voices[s]]
    if missing:
        raise DispatchError(f"No voice selected for: {', '.join(missing)}")

    pron = dict(pronunciations or {})
    turns = [
        TurnSpec(
            id=turn["id"],
            speaker=turn["speaker"],
            text=turn["text"],
            speed=float(turn.get("speed", speed)),
            style=turn.get("style"),
        )
        for turn in script["turns"]
    ]
    if blind and not label:
        existing = [
            row for row in _index().get("auditions", [])
            if row.get("blind") and not (read_json(AUDITIONS_DIR / row["id"] / "audition.json", {}) or {}).get("revealed")
        ]
        label = chr(ord("A") + min(len(existing), 25))
    stamp = now_utc().strftime("%Y%m%d-%H%M%S")
    audition_id = f"{stamp}-{slugify(script.get('id', 'script'))}-{provider.info.id}"
    suffix = 1
    while (AUDITIONS_DIR / audition_id).exists():
        suffix += 1
        audition_id = f"{stamp}-{slugify(script.get('id', 'script'))}-{provider.info.id}-{suffix}"
    out_dir = AUDITIONS_DIR / audition_id

    dialogue = render_dialogue(
        turns,
        provider=provider,
        voice_for_speaker=voices,
        pronunciations=pron,
        episode_seed=audition_id,
        use_cache=use_cache,
        pause_scale=1.0,
    )
    raw_path = out_dir / "audio" / "dialogue-raw.wav"
    from .audio import codec

    codec.write_wav(raw_path, dialogue.samples, dialogue.sample_rate)
    tracks = write_speaker_tracks(dialogue, out_dir / "audio" / "speakers")
    turn_audio = {}
    (out_dir / "audio" / "turns").mkdir(parents=True, exist_ok=True)
    for rendered_turn in dialogue.turns:
        turn_path = out_dir / "audio" / "turns" / f"{rendered_turn.spec.id}.wav"
        codec.write_wav(turn_path, rendered_turn.result.audio, rendered_turn.result.sample_rate)
        turn_audio[rendered_turn.spec.id] = {
            "path": str(turn_path),
            "url": f"/media/{audition_id}/audio/turns/{rendered_turn.spec.id}.wav",
            "start_s": round(rendered_turn.start_s, 3),
            "end_s": round(rendered_turn.end_s, 3),
            "speaker": rendered_turn.spec.speaker,
            "text": rendered_turn.spec.text,
        }
    timings_path = out_dir / "audio" / "timings.json"
    write_timings(
        dialogue,
        timings_path,
        {"script": script.get("id"), "audition_id": audition_id},
    )
    write_generation_metadata(
        dialogue,
        out_dir / "audio" / "generation-metadata.json",
        {"script": script.get("id"), "audition_id": audition_id},
    )

    master_result = None
    if do_master:
        master_result = master(raw_path, out_dir / "audio", settings=SETTINGS)

    cues = caption_mod.build_cues(json.loads(timings_path.read_text())["turns"])
    caption_mod.write_captions(
        cues,
        out_dir / "captions",
        title=f"{script.get('title', 'Audition')} — audition read",
        timing_source=json.loads(timings_path.read_text())["timing_source"],
        warnings=dialogue.warnings,
    )

    publishable = all(t.result.publishable for t in dialogue.turns)
    manifest = {
        "schema_version": 1,
        "kind": "audition",
        "id": audition_id,
        "created_at": iso(),
        "script": {
            "id": script.get("id"),
            "title": script.get("title"),
            "demo": bool(script.get("demo")),
            "sha256": sha256_text(json.dumps(script, sort_keys=True)),
            "turn_count": len(turns),
        },
        "provider": provider.info.id,
        "provider_name": provider.info.name,
        "model": provider.info.model,
        "voices": voices,
        "speed": speed,
        "pronunciations": pron,
        "blind": blind,
        "label": label,
        "duration_s": round(dialogue.duration_s, 3),
        "target_duration_s": script.get("target_duration_s"),
        "word_count": sum(len(t.text.split()) for t in turns),
        "publishable": publishable,
        "warnings": dialogue.warnings,
        "cache": {"hits": dialogue.cache_hits, "misses": dialogue.cache_misses},
        "generation_s": dialogue.generation_s,
        "cost_usd": dialogue.cost_usd,
        "timing_source": json.loads(timings_path.read_text())["timing_source"],
        "resources": {
            "synthesis_wall_s": dialogue.generation_s,
            "audio_duration_s": round(dialogue.duration_s, 3),
            "rtf": round(dialogue.generation_s / dialogue.duration_s, 3)
            if dialogue.duration_s
            else None,
            "peak_memory_mb": max(
                (t.result.resource.get("peak_memory_mb") or 0 for t in dialogue.turns), default=0
            )
            or None,
            "per_turn": [t.result.resource for t in dialogue.turns],
        },
        "audio": {
            "raw_wav": str(raw_path),
            "master_wav": str(master_result.master_wav) if master_result else None,
            "mp3": str(master_result.mp3) if master_result else None,
            "per_speaker": tracks,
            "turns": turn_audio,
            "timings": str(timings_path),
            "duration_s": round(master_result.duration_s if master_result else dialogue.duration_s, 3),
        },
        "loudness": master_result.loudness.as_dict() if master_result else None,
        "clipping": master_result.clipping if master_result else None,
        "hosts": {
            speaker: {
                "name": (load_hosts().get(speaker, {}) or {}).get("display_name", speaker.title()),
                "role": (load_hosts().get(speaker, {}) or {}).get("role"),
            }
            for speaker in speakers
        },
        "ratings": [],
        "approvals": [],
        "revealed": not blind,
    }
    write_json(out_dir / "audition.json", manifest)
    (out_dir / "script.md").write_text(render_script_markdown(script, voices), encoding="utf-8")
    write_json(out_dir / "script.json", script)

    index = _index()
    index["auditions"].append(
        {
            "id": audition_id,
            "created_at": manifest["created_at"],
            "script": script.get("id"),
            "provider": provider.info.id,
            "voices": voices,
            "blind": blind,
            "duration_s": manifest["duration_s"],
            "publishable": publishable,
            "timing_source": manifest["timing_source"],
            "path": str(out_dir.relative_to(AUDITIONS_DIR.parent)),
        }
    )
    _save_index(index)
    return manifest


def render_script_markdown(script: dict, voices: dict[str, str]) -> str:
    lines = [f"# {script.get('title', 'Audition')}", ""]
    if script.get("description"):
        lines += [script["description"], ""]
    if script.get("demo"):
        lines += ["> Demonstration material. Not evidence for a reporting window.", ""]
    lines += ["Voices: " + ", ".join(f"{k} = `{v}`" for k, v in sorted(voices.items())), ""]
    for turn in script.get("turns", []):
        lines.append(f"**{turn['speaker'].title()}:** {turn['text']}")
        lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Ratings and approvals
# --------------------------------------------------------------------------
def rate_audition(
    *,
    audition_id: str,
    scores: dict[str, int],
    reviewer: str = "local",
    notes: str = "",
    blind: bool = False,
    label: str | None = None,
) -> dict:
    manifest = find_audition(audition_id)
    clean: dict[str, int] = {}
    for key in RATING_KEYS:
        if key not in scores:
            raise DispatchError(f"Missing rating: {key}")
        try:
            value = int(scores[key])
        except (TypeError, ValueError) as exc:
            raise DispatchError(f"Rating {key} must be an integer 1–5.") from exc
        if not 1 <= value <= 5:
            raise DispatchError(f"Rating {key} must be between 1 and 5 (got {value}).")
        clean[key] = value
    record = {
        "schema_version": 1,
        "kind": "rating",
        "created_at": iso(),
        "audition_id": audition_id,
        "script": manifest["script"]["id"],
        "reviewer": reviewer,
        "blind": blind,
        "label": label,
        "scores": clean,
        "mean": round(sum(clean.values()) / len(clean), 2),
        "notes": notes.strip(),
        "provider_revealed_at_rating": None if blind else manifest["provider"],
        "model": None if blind else manifest["model"],
        "voices": None if blind else manifest["voices"],
    }
    RATINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    append_jsonl(RATINGS_PATH, record)
    manifest.setdefault("ratings", []).append(
        {"created_at": record["created_at"], "reviewer": reviewer, "mean": record["mean"], "blind": blind}
    )
    write_json(AUDITIONS_DIR / audition_id / "audition.json", manifest)
    return record


def ratings() -> list[dict]:
    return read_jsonl(RATINGS_PATH)


def approve(
    *,
    audition_id: str,
    kind: str,
    reviewer: str = "local",
    notes: str = "",
    checks: dict | None = None,
) -> dict:
    if kind not in {"voice_pairing", "recording"}:
        raise DispatchError("Approval kind must be 'voice_pairing' or 'recording'.")
    manifest = find_audition(audition_id)
    checks = checks or {}
    if kind == "recording":
        missing = [k for k in ("listened", "pronunciation", "captions") if not checks.get(k)]
        if missing:
            raise DispatchError(
                "A recording approval requires explicit confirmation of: " + ", ".join(missing)
            )
    if not manifest.get("publishable") and kind == "recording":
        raise DispatchError(
            "This audition is marked non-publishable (mock/experimental provider or missing consent)."
        )
    record = {
        "schema_version": 1,
        "created_at": iso(),
        "audition_id": audition_id,
        "kind": kind,
        "reviewer": reviewer,
        "notes": notes.strip(),
        "checks": checks,
        "provider": manifest["provider"],
        "model": manifest["model"],
        "voices": manifest["voices"],
        "script": manifest["script"]["id"],
        "duration_s": manifest["duration_s"],
        "timing_source": manifest["timing_source"],
    }
    approvals = read_json(APPROVALS_PATH, {"schema_version": 1, "approvals": []})
    approvals.setdefault("approvals", []).append(record)
    write_json(APPROVALS_PATH, approvals)
    return record


def approvals() -> list[dict]:
    return (read_json(APPROVALS_PATH, {}) or {}).get("approvals", [])


def reveal(audition_id: str) -> dict:
    manifest = find_audition(audition_id)
    manifest["revealed"] = True
    write_json(AUDITIONS_DIR / audition_id / "audition.json", manifest)
    return {
        "id": audition_id,
        "provider": manifest["provider"],
        "model": manifest["model"],
        "voices": manifest["voices"],
        "publishable": manifest["publishable"],
    }


# --------------------------------------------------------------------------
# Presentation and export
# --------------------------------------------------------------------------
def redacted_audition(manifest: dict) -> dict:
    """Return an audition for the UI, hiding identity while blind and unrevealed."""
    data = {
        "id": manifest["id"],
        "created_at": manifest["created_at"],
        "script": manifest["script"],
        "duration_s": manifest["duration_s"],
        "target_duration_s": manifest.get("target_duration_s"),
        "word_count": manifest.get("word_count"),
        "publishable": manifest.get("publishable"),
        "timing_source": manifest.get("timing_source"),
        "generation_s": manifest.get("generation_s"),
        "resources": manifest.get("resources"),
        "loudness": manifest.get("loudness"),
        "cache": manifest.get("cache"),
        "warnings": manifest.get("warnings", []),
        "blind": manifest.get("blind", False),
        "revealed": manifest.get("revealed", True),
        "ratings": manifest.get("ratings", []),
        "audio": {
            "mp3": f"/media/{manifest['id']}/audio/dialogue.mp3",
            "wav": f"/media/{manifest['id']}/audio/master.wav",
            "timings": f"/media/{manifest['id']}/audio/timings.json",
            "captions": f"/media/{manifest['id']}/captions/episode.vtt",
            "turns": {
                key: {
                    "url": value.get("url"),
                    "start_s": value.get("start_s"),
                    "end_s": value.get("end_s"),
                    "speaker": value.get("speaker"),
                    "text": value.get("text"),
                }
                for key, value in (manifest.get("audio", {}).get("turns") or {}).items()
            },
        },
        "approvals": manifest.get("approvals", []),
        "label": manifest.get("label"),
    }
    if manifest.get("blind") and not manifest.get("revealed"):
        data["label"] = manifest.get("label") or f"#{manifest['id'][-4:]}"
        data["provider"] = "hidden"
        data["provider_name"] = "Hidden (blind comparison)"
        data["model"] = None
        data["voices"] = {}
        data["hosts"] = {}
    else:
        data["provider"] = manifest["provider"]
        data["provider_name"] = manifest.get("provider_name")
        data["model"] = manifest.get("model")
        data["voices"] = manifest.get("voices", {})
        data["hosts"] = manifest.get("hosts", {})
    return data


def list_auditions(*, blind_shuffle: bool = False) -> list[dict]:
    index = _index()
    items = []
    for row in index.get("auditions", []):
        manifest = read_json(AUDITIONS_DIR / row["id"] / "audition.json")
        if manifest:
            items.append(redacted_audition(manifest))
    items.sort(key=lambda a: a["created_at"], reverse=True)
    if blind_shuffle:
        # Randomise only the blind, unrevealed reads among their existing slots.
        # Non-blind auditions keep a predictable newest-first order.
        positions = [i for i, a in enumerate(items) if a["blind"] and not a["revealed"]]
        if len(positions) > 1:
            rng = random.Random(iso()[:13])
            shuffled = [items[i] for i in positions]
            rng.shuffle(shuffled)
            for index, item in zip(positions, shuffled):
                items[index] = item
    return items


def _flatten_rating(record: dict) -> dict:
    row = {
        "created_at": record.get("created_at"),
        "audition_id": record.get("audition_id"),
        "script": record.get("script"),
        "reviewer": record.get("reviewer"),
        "blind": record.get("blind"),
        "label": record.get("label"),
        "mean": record.get("mean"),
        "notes": record.get("notes"),
        "provider_revealed_at_rating": record.get("provider_revealed_at_rating"),
        "model": record.get("model"),
    }
    for key in RATING_KEYS:
        row[key] = (record.get("scores") or {}).get(key)
    return row


def export_ratings(fmt: str = "json") -> tuple[str, str, str]:
    rows = [_flatten_rating(r) for r in ratings()]
    if fmt == "csv":
        buffer = io.StringIO()
        fieldnames = list(rows[0].keys()) if rows else ["created_at", "audition_id", *RATING_KEYS]
        writer = csv.DictWriter(buffer, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
        return buffer.getvalue(), "text/csv", "audition-ratings.csv"
    return json.dumps(rows, indent=2) + "\n", "application/json", "audition-ratings.json"


def delete_audition(audition_id: str, *, keep_ratings: bool = True) -> None:
    manifest = find_audition(audition_id)
    if not keep_ratings:
        RATINGS_PATH.write_text(
            "\n".join(
                json.dumps(r) for r in ratings() if r.get("audition_id") != audition_id
            )
            + ("\n" if ratings() else ""),
            encoding="utf-8",
        )
    shutil.rmtree(AUDITIONS_DIR / audition_id, ignore_errors=True)
    index = _index()
    index["auditions"] = [a for a in index.get("auditions", []) if a["id"] != audition_id]
    _save_index(index)


def clean(*, dry_run: bool = False) -> dict:
    """Remove orphan cache entries only; never approved evidence or masters."""
    from .config import CACHE_DIR

    speech = CACHE_DIR / "speech"
    removed = 0
    bytes_freed = 0
    if speech.exists():
        for path in speech.glob("*"):
            if path.is_file():
                bytes_freed += path.stat().st_size
                removed += 1
                if not dry_run:
                    path.unlink()
    return {"removed_files": removed, "bytes_freed": bytes_freed, "dry_run": dry_run}
