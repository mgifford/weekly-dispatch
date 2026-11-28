"""Episode assembly, claim verification, artifact writing and audio production."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

from ..audio import captions as caption_mod
from ..audio import codec
from ..audio.dialogue import (
    TurnSpec,
    render_dialogue,
    write_generation_metadata,
    write_speaker_tracks,
    write_timings,
)
from ..audio.master import master
from ..config import CONTENT_DIR, EPISODES_DIR, SETTINGS, Runtime
from ..data.aggregate import build_weekly_evidence
from ..data.dailydap import DailyDAPAdapter
from ..data.stories import bright_spots, generate_story_candidates, select_episode_story
from ..providers import load_provider
from ..resources import record as record_resource
from ..resources import write_episode_resources
from ..util import (
    DispatchError,
    iso,
    read_json,
    sha256_file,
    sha256_text,
    write_json,
)
from .linter import apply_overrides, lint_script
from .writer import draft_dialogue


def _load_hosts() -> dict[str, dict]:
    hosts = {}
    for path in sorted((CONTENT_DIR / "hosts").glob("*.json")):
        data = read_json(path, {})
        if data.get("id"):
            hosts[data["id"]] = data
    return hosts


def _load_pronunciations() -> dict[str, str]:
    default = CONTENT_DIR / "pronunciations.json"
    if not default.exists():
        return {}
    return dict((read_json(default, {}) or {}).get("entries", {}))


def verify_claims(claims: list[dict], evidence: dict) -> tuple[list[dict], dict]:
    metrics = evidence.get("verifiable_metrics", {})
    index = {row["evidence_id"]: row for row in evidence.get("evidence_index", [])}
    checked = []
    now = iso()
    for claim in claims:
        claim = dict(claim)
        missing = [eid for eid in claim.get("evidence_ids", []) if eid not in index]
        verification = dict(claim.get("verification") or {})
        if missing:
            verification.update(
                status="failed",
                method="evidence_lookup",
                checked_at=now,
                detail=f"Unknown evidence ids: {', '.join(missing)}",
            )
        elif claim.get("type") != "measured":
            verification.update(
                status="review_required",
                method="editorial_review",
                checked_at=now,
                detail="Interpretation or recommendation: a human must review the wording.",
            )
        elif claim.get("metric") and claim["metric"] in metrics and metrics[claim["metric"]] is not None:
            target = metrics[claim["metric"]]
            value = claim.get("value")
            tolerance = float(claim.get("tolerance") or 0.0)
            if value is None:
                ok = False
                detail = "Claim has no numeric value."
            elif isinstance(target, (int, float)):
                ok = abs(float(value) - float(target)) <= max(abs(float(target)) * tolerance, 1e-9)
                detail = f"Claim value {value} vs evidence {target} (tolerance {tolerance:.0%})."
            else:
                ok = value == target
                detail = f"Claim value {value} vs evidence {target}."
            verification.update(
                status="verified" if ok else "failed",
                method="metric_match",
                checked_at=now,
                detail=detail,
                metric_value=target,
            )
        else:
            verification.update(
                status="review_required",
                method="evidence_review",
                checked_at=now,
                detail="No verifiable metric is mapped for this claim; a human must check the cited evidence.",
            )
        claim["verification"] = verification
        claim["metric_value"] = metrics.get(claim.get("metric")) if claim.get("metric") else None
        checked.append(claim)
    summary = {
        "verified": sum(1 for c in checked if c["verification"]["status"] == "verified"),
        "review_required": sum(1 for c in checked if c["verification"]["status"] == "review_required"),
        "failed": sum(1 for c in checked if c["verification"]["status"] == "failed"),
        "approved_interpretations": sum(
            1 for c in checked if (c.get("review") or {}).get("status") == "approved"
        ),
        "rejected_interpretations": sum(
            1 for c in checked if (c.get("review") or {}).get("status") == "rejected"
        ),
        "pending_review": sum(
            1
            for c in checked
            if c.get("type") != "measured"
            and (c.get("review") or {}).get("status") not in {"approved", "rejected"}
        ),
    }
    return checked, summary


def _episode_markdown(episode: dict) -> str:
    lines = [
        f"# {episode['publication']['title']}",
        "",
        f"**Episode:** `{episode['id']}`  ",
        f"**Reporting window:** {episode['reporting_period']['start']} → {episode['reporting_period']['end']} "
        f"({episode['reporting_period']['available_days']} of {episode['reporting_period']['requested_days']} days available)  ",
        f"**Theme:** {episode['editorial']['theme']}  ",
        f"**Evidence confidence:** {episode['editorial']['confidence']}",
        "",
        "> " + episode["publication"]["disclosure"],
        "",
        "## Script",
        "",
    ]
    beat_titles = {
        "opening": "Opening",
        "public_impact": "Public impact",
        "technical": "Technical analysis",
        "bright_spot": "Bright spot and next step",
    }
    current = None
    for turn in episode["dialogue"]["turns"]:
        if turn["beat"] != current:
            current = turn["beat"]
            lines += ["", f"### {beat_titles.get(current, current.title())}", ""]
        name = turn["speaker"].title()
        refs = "".join(f"[^{cid}]" for cid in turn.get("claim_ids", []))
        note = " *(hypothetical scenario)*" if turn.get("hypothetical") else ""
        lines.append(f"**{name}:** {turn['text']}{refs}{note}")
        lines.append("")
    lines += ["## Claims and evidence", ""]
    for claim in episode.get("_claims", []):
        status = claim["verification"]["status"]
        evidence = ", ".join(f"`{eid}`" for eid in claim.get("evidence_ids", []))
        lines.append(
            f"[^{claim['id']}]: **{claim['claim_text']}** — {status}. "
            f"Evidence: {evidence}. {claim['verification'].get('detail', '')}"
        )
    lines += ["", "## Limitations", ""]
    for limitation in episode["editorial"]["limitations"]:
        lines.append(f"- {limitation}")
    lines += [
        "",
        "## Review",
        "",
        f"Status: **{episode['review']['status']}**. "
        "See `review.json`, `claims.json` and `evidence.json`. "
        "Lint flags are editorial prompts, not publication approval.",
        "",
    ]
    return "\n".join(lines)


def _episode_readme(episode: dict) -> str:
    lines = [
        f"# {episode['publication']['title']}",
        "",
        "This directory is a complete, reproducible production unit for The Weekly Dispatch.",
        "",
        f"Current review status: **{episode['review']['status']}**. "
        f"{episode['claims']['verified']} of {episode['claims']['count']} claims are machine-verified; "
        f"{episode['claims'].get('pending_review', 0)} await human review.",
        "",
        "## Files",
        "",
        "| File | Purpose |",
        "| --- | --- |",
        "| `episode.json` | Canonical episode specification (renderer- and provider-independent). |",
        "| `evidence.json` | Compact weekly evidence package with coverage and limitations. |",
        "| `claims.json` | Every factual statement and its evidence links + verification. |",
        "| `script.json` / `script.md` | Derived dialogue artefacts; edit the canonical JSON via tooling. |",
        "| `review.json` | Human approvals, overrides and review notes. |",
        "| `audio/` | Master WAV, MP3, speaker tracks, timings, generation metadata. |",
        "| `captions/` | WebVTT and SRT captions plus cue data. |",
        "| `transcript/` | Plain-text and accessible HTML transcript. |",
        "| `scenes/` | Storyboard and animation cues (generated later). |",
        "| `provenance.json` | Sources, hashes, licences and synthetic-media disclosure. |",
        "| `resources.json` | Wall time, cost, cache behaviour; energy marked unavailable. |",
        "",
        "## Review workflow",
        "",
        "1. `dispatch episode validate <dir>`",
        "2. Read `script.md`; inspect `claims.json` and open the cited evidence.",
        "3. `dispatch audio generate <dir>` then listen to `audio/dialogue.mp3`.",
        "4. Approve or reject the recording in `review.json` (never implied by a clean lint).",
        "5. Generate captions/transcript, then the storyboard and preview render.",
        "",
        "## Disclosure",
        "",
        episode["publication"]["disclosure"],
        "",
        "## Limitations",
        "",
    ]
    for limitation in episode["editorial"]["limitations"]:
        lines.append(f"- {limitation}")
    lines.append("")
    return "\n".join(lines)


def _build_episode_dict(
    *,
    evidence: dict,
    focus: dict,
    bright: dict | None,
    draft: dict,
    claims: list[dict],
    claim_summary: dict,
    lint: dict,
    hosts: dict[str, dict],
    end: str,
) -> dict:
    episode_id = f"weekly-dispatch-{end}"
    title = f"The Weekly Dispatch — {end}"
    coverage = evidence["coverage"]
    limitations = list(dict.fromkeys(focus.get("limitations", []) + evidence.get("limitations", [])))
    return {
        "schema_version": 1,
        "id": episode_id,
        "series_id": "weekly-dispatch",
        "created_at": iso(),
        "reporting_period": {
            "start": evidence["period"]["start"],
            "end": evidence["period"]["end"],
            "requested_days": evidence["period"]["requested_days"],
            "available_days": evidence["period"]["available_days"],
            "missing_dates": evidence["period"]["missing_dates"],
            "latest_date": evidence["period"]["latest_date"],
        },
        "source": {
            "adapter": evidence["adapter"]["id"],
            "read_only": True,
            "base_url": evidence["adapter"]["base_url"],
            "project_url": evidence["adapter"]["project_url"],
            "content_hash": evidence["content_hash"],
        },
        "evidence": {
            "path": "evidence.json",
            "content_hash": evidence["content_hash"],
            "coverage_ratio": coverage["coverage_ratio"],
            "report_status": coverage["report_status"],
        },
        "editorial": {
            "theme": focus["theme"],
            "focus_story_id": focus["id"],
            "focus_title": focus["title"],
            "confidence": focus["confidence"],
            "limitations": limitations,
            "bright_spot": bright,
            "selection_method": "weighted story score; see dispatch/data/stories.py",
            "alternates": [],
            "scenario_policy": "Hypothetical scenarios are marked in dialogue and never presented as observed user experience.",
        },
        "hosts": [
            {
                "id": host["id"],
                "display_name": host["display_name"],
                "role": host["role"],
                "version": host.get("version"),
                "voice_mappings": host.get("voice_mappings", {}),
                "visual": host.get("visual", {}),
                "licensing": host.get("licensing", {}),
            }
            for host in hosts.values()
        ],
        "dialogue": {
            "generator": draft["generator"],
            "generator_note": draft["generator_note"],
            "seed": draft["seed"],
            "target_duration_s": 90,
            "word_count": draft["word_count"],
            "content_hash": draft["content_hash"],
            "turns": draft["turns"],
        },
        "claims": {
            "path": "claims.json",
            "count": len(claims),
            "verified": claim_summary["verified"],
            "review_required": claim_summary["review_required"],
            "failed": claim_summary["failed"],
            "approved_interpretations": claim_summary.get("approved_interpretations", 0),
            "rejected_interpretations": claim_summary.get("rejected_interpretations", 0),
            "pending_review": claim_summary.get("pending_review", 0),
        },
        "pronunciation": {
            "entries": _load_pronunciations(),
            "mode": "respell (provider-dependent; see provider capability registry)",
        },
        "audio": {
            "status": "pending",
            "provider": None,
            "model": None,
            "voices": {},
            "duration_s": None,
            "sample_rate": None,
            "loudness": None,
            "paths": {},
            "hashes": {},
            "timing_source": "none",
        },
        "scenes": [],
        "captions": {},
        "lint": lint,
        "review": {
            "status": "draft",
            "approvals": [],
            "overrides": [],
            "notes": [],
        },
        "resources": {},
        "publication": {
            "title": title,
            "description": focus["deck"],
            "disclosure": (
                "The presenters are animated characters. Their voices are synthetic unless stated "
                "otherwise. This episode is generated from published monitoring data; it does not "
                "establish WCAG or Section 508 conformance."
            ),
            "license": "CC BY-SA 4.0 (editorial content and original characters); AGPL-3.0-or-later (code)",
            "published": False,
        },
        "provenance": {},
        "_claims": claims,
        "_focus": focus,
        "_bright": bright,
    }


def draft_episode(
    *,
    end: str | None = None,
    days: int = 7,
    start: str | None = None,
    theme: str | None = None,
    runtime: Runtime | None = None,
    writer: str = "deterministic",
    out_dir: Path | None = None,
    adapter: DailyDAPAdapter | None = None,
) -> dict:
    runtime = runtime or Runtime()
    started = time.perf_counter()
    adapter = adapter or DailyDAPAdapter(runtime=runtime)
    evidence = build_weekly_evidence(
        runtime=runtime, end=end, days=days, start=start, adapter=adapter
    )
    end = evidence["period"]["end"]
    candidates = generate_story_candidates(evidence)
    spots = bright_spots(evidence)
    selection = select_episode_story(candidates, spots)

    if theme:
        matches = [c for c in candidates if c["theme"] == theme or c["id"] == theme]
        if not matches:
            raise DispatchError(
                f"No story candidate matched '{theme}'. Available: "
                + ", ".join(c["theme"] for c in candidates)
            )
        selection["focus"] = matches[0]
        selection["bright_spot"] = (
            spots[0] if spots else selection.get("bright_spot")
        )
    focus = selection["focus"]
    if focus is None:
        raise DispatchError("No story candidates were generated; the data may be insufficient.")

    if writer == "llm":
        from .llm import draft_with_llm

        draft = draft_with_llm(evidence=evidence, focus=focus, bright=selection["bright_spot"], runtime=runtime)
    else:
        draft = draft_dialogue(
            evidence, focus, selection["bright_spot"], seed=f"{end}:{focus['id']}"
        )

    claims, summary = verify_claims(draft["claims"], evidence)
    lint = lint_script(
        draft["turns"],
        claims,
        target_duration_s=90,
    )

    hosts = _load_hosts()
    episode = _build_episode_dict(
        evidence=evidence,
        focus=focus,
        bright=selection["bright_spot"],
        draft=draft,
        claims=claims,
        claim_summary=summary,
        lint=lint,
        hosts=hosts,
        end=end,
    )
    episode["editorial"]["alternates"] = [
        {"id": c["id"], "title": c["title"], "score": c["score"]} for c in selection["alternates"]
    ]

    directory = out_dir or (EPISODES_DIR / end)
    directory.mkdir(parents=True, exist_ok=True)
    previous_review = read_json(directory / "review.json", {})
    if previous_review.get("overrides"):
        lint = apply_overrides(lint, previous_review["overrides"])
        episode["lint"] = lint
        episode["review"]["overrides"] = previous_review["overrides"]
    if lint["counts"]["error"] > 0:
        episode["review"]["status"] = "blocked"

    # Write evidence and claims first so the episode can reference their hashes.
    write_json(directory / "evidence.json", evidence)
    claims_path = directory / "claims.json"
    write_json(
        claims_path,
        {
            "schema_version": 1,
            "episode_id": episode["id"],
            "generated_at": iso(),
            "claims": claims,
            "summary": summary,
            "note": (
                "Measured claims are machine-verified against evidence.verifiable_metrics. "
                "Interpretations and recommendations require human review."
            ),
        },
    )
    episode["claims"]["sha256"] = sha256_file(claims_path)
    episode["evidence"]["sha256"] = sha256_file(directory / "evidence.json")

    write_json(directory / "script.json", {
        "episode_id": episode["id"],
        "title": episode["publication"]["title"],
        "turns": draft["turns"],
        "word_count": draft["word_count"],
        "content_hash": draft["content_hash"],
    })
    (directory / "script.md").write_text(_episode_markdown(episode), encoding="utf-8")
    write_json(directory / "review.json", episode["review"])

    provenance = {
        "schema_version": 1,
        "generated_at": iso(),
        "episode_id": episode["id"],
        "source": evidence["adapter"],
        "reports": [
            {
                "date": row.get("date"),
                "source_url": row.get("source_url"),
                "sha256": row.get("sha256"),
                "run_id": row.get("run_id"),
                "report_status": row.get("report_status"),
            }
            for row in evidence["evidence_index"]
            if row.get("kind") == "report"
        ],
        "script_sha256": sha256_text(json.dumps(draft["turns"], sort_keys=True)),
        "claims_sha256": episode["claims"]["sha256"],
        "hosts": [
            {"id": host["id"], "version": host.get("version"), "licensing": host.get("licensing", {})}
            for host in hosts.values()
        ],
        "licenses": {
            "code": "AGPL-3.0-or-later",
            "original_docs_and_characters": "CC BY-SA 4.0",
            "data": "Daily DAP is published by its maintainers; see the source repository for terms.",
            "voices": "Provider- and voice-specific; check every engine before publication.",
        },
        "synthetic_media": {
            "characters": "original illustrated characters",
            "voices": "synthetic (Kokoro by default) unless replaced by consented recordings",
            "music": "none by default",
        },
        "reproducibility": {
            "deterministic_parts": ["evidence aggregation", "story ranking", "script template", "mastering chain"],
            "nondeterministic_if_used": ["remote speech providers", "LLM editorial writer"],
        },
    }
    episode["provenance"] = provenance
    write_json(directory / "provenance.json", provenance)

    write_json(directory / "episode.json", {k: v for k, v in episode.items() if not k.startswith("_")})
    (directory / "README.md").write_text(_episode_readme(episode), encoding="utf-8")
    write_episode_resources(directory)

    record_resource(
        stage="editorial_generation",
        wall_s=time.perf_counter() - started,
        episode_id=end,
        measured=True,
        notes=f"evidence + {len(candidates)} candidates + deterministic script + claim verification",
    )
    episode["_path"] = str(directory)
    return episode


# --------------------------------------------------------------------------
# Audio
# --------------------------------------------------------------------------
def load_episode(episode_dir: Path) -> dict:
    data = read_json(episode_dir / "episode.json")
    if not data:
        raise DispatchError(f"No episode.json in {episode_dir}")
    return data


def _host_voice(hosts: dict[str, dict], speaker: str, provider_id: str) -> str | None:
    host = hosts.get(speaker)
    if not host:
        return None
    entry = (host.get("voice_mappings") or {}).get(provider_id) or {}
    return entry.get("voice")


def generate_episode_audio(
    episode_dir: Path,
    *,
    runtime: Runtime | None = None,
    provider_id: str | None = None,
    use_cache: bool = True,
    regenerate: list[str] | None = None,
) -> dict:
    runtime = runtime or Runtime()
    episode = load_episode(episode_dir)
    if episode["review"]["status"] in {"audio_approved", "published"}:
        raise DispatchError(
            "Audio is already approved. Reopening it is an explicit editorial action; "
            "edit review.json or re-draft before regenerating."
        )
    provider_id = provider_id or episode["audio"].get("provider") or "kokoro"
    provider = load_provider(provider_id, runtime=runtime)
    status = provider.status()
    if not status.available:
        raise DispatchError(f"{provider.info.name} unavailable: {status.reason}")

    hosts = _load_hosts()
    voices = dict(episode["audio"].get("voices") or {})
    speakers = sorted({t["speaker"] for t in episode["dialogue"]["turns"]})
    for speaker in speakers:
        if not voices.get(speaker):
            voice = _host_voice(hosts, speaker, provider_id)
            if not voice:
                raise DispatchError(
                    f"No voice configured for {speaker} on {provider_id}. "
                    f"Add it to content/hosts/{speaker}.json or pass a voice map."
                )
            voices[speaker] = voice

    pronunciations = dict((episode.get("pronunciation") or {}).get("entries") or {})
    def _speed_for(speaker: str) -> float:
        mapping = (hosts.get(speaker) or {}).get("voice_mappings", {}).get(provider_id) or {}
        return float(mapping.get("speed") or 1.0)

    turns = [
        TurnSpec(
            id=turn["id"],
            speaker=turn["speaker"],
            text=turn["text"],
            speed=float(turn.get("speed") or _speed_for(turn["speaker"])),
            style=turn.get("style"),
        )
        for turn in episode["dialogue"]["turns"]
    ]

    started = time.perf_counter()
    dialogue = render_dialogue(
        turns,
        provider=provider,
        voice_for_speaker=voices,
        pronunciations=pronunciations,
        episode_seed=episode["id"],
        use_cache=use_cache,
        regenerate_turn_ids=set(regenerate or []),
    )
    speech_wall = time.perf_counter() - started
    if any(not t.result.publishable for t in dialogue.turns):
        raise DispatchError(
            "This provider's output is not publishable (mock, experimental, or missing consent). "
            "Use an approved local/cloud provider or a consented recording."
        )

    audio_dir = episode_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    raw_path = audio_dir / "dialogue-raw.wav"
    codec.write_wav(raw_path, dialogue.samples, dialogue.sample_rate)
    tracks = write_speaker_tracks(dialogue, audio_dir / "speakers")
    timings_path = audio_dir / "timings.json"
    write_timings(dialogue, timings_path, {"episode_id": episode["id"]})
    write_generation_metadata(
        dialogue, audio_dir / "generation-metadata.json", {"episode_id": episode["id"]}
    )

    master_started = time.perf_counter()
    master_result = master(raw_path, audio_dir, settings=SETTINGS)
    master_wall = time.perf_counter() - master_started

    timings = read_json(timings_path, {})
    cues = caption_mod.build_cues(timings.get("turns", []))
    caption_info = caption_mod.write_captions(
        cues,
        episode_dir / "captions",
        title=episode["publication"]["title"],
        timing_source=timings.get("timing_source", "estimated"),
        warnings=dialogue.warnings,
    )

    # Transcript with evidence links; visual descriptions are added after storyboarding.
    sources = _transcript_sources(episode_dir)
    visual_descriptions = _visual_descriptions(episode_dir)
    plain = caption_mod.to_plain_transcript(
        timings.get("turns", []),
        title=episode["publication"]["title"],
        description=episode["publication"]["description"],
        sources=sources,
        synthetic_voices=True,
    )
    html_doc = caption_mod.to_html_transcript(
        timings.get("turns", []),
        title=episode["publication"]["title"],
        description=episode["publication"]["description"],
        episode_id=episode["id"],
        sources=sources,
        visual_descriptions=visual_descriptions,
        audio_url="../audio/dialogue.mp3",
        synthetic_voices=True,
        generated_at=iso(),
    )
    transcript_dir = episode_dir / "transcript"
    transcript_dir.mkdir(parents=True, exist_ok=True)
    (transcript_dir / "transcript.txt").write_text(plain, encoding="utf-8")
    (transcript_dir / "index.html").write_text(html_doc, encoding="utf-8")

    episode["audio"] = {
        "status": "generated",
        "provider": dialogue.provider_id,
        "model": dialogue.model,
        "voices": voices,
        "duration_s": round(master_result.duration_s, 3),
        "sample_rate": master_result.sample_rate,
        "loudness": master_result.loudness.as_dict(),
        "clipping": master_result.clipping,
        "warnings": master_result.warnings + dialogue.warnings,
        "timing_source": timings.get("timing_source", "estimated"),
        "paths": {
            "raw_wav": "audio/dialogue-raw.wav",
            "master_wav": "audio/master.wav",
            "mp3": "audio/dialogue.mp3",
            "timings": "audio/timings.json",
            "generation_metadata": "audio/generation-metadata.json",
            "speaker_tracks": {k: f"audio/speakers/{Path(v).name}" for k, v in tracks.items()},
            "vtt": "captions/episode.vtt",
            "srt": "captions/episode.srt",
            "transcript_txt": "transcript/transcript.txt",
            "transcript_html": "transcript/index.html",
        },
        "hashes": {
            "master_wav": sha256_file(audio_dir / "master.wav"),
            "mp3": sha256_file(audio_dir / "dialogue.mp3"),
            "timings": sha256_file(timings_path),
        },
        "cache": {"hits": dialogue.cache_hits, "misses": dialogue.cache_misses},
        "cost_usd": dialogue.cost_usd,
    }
    episode["captions"] = {
        "vtt": "captions/episode.vtt",
        "srt": "captions/episode.srt",
        "count": caption_info["count"],
        "timing_source": caption_info["timing_source"],
    }
    episode["review"]["status"] = (
        "audio_ready" if episode["review"]["status"] in {"draft", "audio_ready"} else episode["review"]["status"]
    )
    write_json(episode_dir / "episode.json", episode)
    write_json(episode_dir / "review.json", episode["review"])

    record_resource(
        stage="speech_synthesis",
        wall_s=speech_wall,
        episode_id=episode_dir.name,
        audio_s=dialogue.duration_s,
        provider=dialogue.provider_id,
        model=dialogue.model,
        cost_usd=dialogue.cost_usd,
        peak_memory_mb=max(
            (t.result.resource.get("peak_memory_mb") or 0 for t in dialogue.turns), default=0
        )
        or None,
        notes=f"{dialogue.cache_hits} cache hits, {dialogue.cache_misses} misses",
        extra={"voices": voices, "timing_source": timings.get("timing_source")},
    )
    record_resource(
        stage="audio_mastering",
        wall_s=master_wall,
        episode_id=episode_dir.name,
        audio_s=master_result.duration_s,
        notes=f"loudnorm {master_result.loudness.integrated_lufs} LUFS",
    )
    write_episode_resources(episode_dir)

    return {
        "episode_id": episode["id"],
        "provider": dialogue.provider_id,
        "model": dialogue.model,
        "voices": voices,
        "duration_s": round(dialogue.duration_s, 3),
        "loudness": master_result.loudness.as_dict(),
        "clipping": master_result.clipping,
        "cache": {"hits": dialogue.cache_hits, "misses": dialogue.cache_misses},
        "cost_usd": dialogue.cost_usd,
        "paths": episode["audio"]["paths"],
        "warnings": episode["audio"]["warnings"],
    }


def _transcript_sources(episode_dir: Path) -> list[dict]:
    evidence = read_json(episode_dir / "evidence.json", {}) or {}
    sources: list[dict] = []
    seen = set()
    for row in evidence.get("evidence_index", []):
        url = row.get("source_url")
        label = None
        if row.get("kind") == "report":
            label = f"Daily DAP report {row.get('date')}"
        elif row.get("kind") == "url" and row.get("url"):
            url = row.get("url")
            label = f"Failed scan record: {row.get('url')}"
        if url and (url, label) not in seen:
            seen.add((url, label))
            sources.append({"label": label or url, "url": url})
    return sources[:20]


def _visual_descriptions(episode_dir: Path) -> list[dict]:
    storyboard = read_json(episode_dir / "scenes" / "storyboard.json", {})
    return [
        {
            "start_s": scene.get("start_s", 0),
            "description": scene.get("visual_description") or scene.get("title", ""),
        }
        for scene in (storyboard.get("scenes") or [])
        if scene.get("visual_description") or scene.get("title")
    ]


# --------------------------------------------------------------------------
# Validation and review
# --------------------------------------------------------------------------
def validate_episode(episode: dict, episode_dir: Path | None = None) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    schema_errors: list[str] = []
    try:
        import jsonschema

        schema = read_json(
            Path(__file__).resolve().parent.parent / "schemas" / "episode.schema.json"
        )
        validator = jsonschema.Draft202012Validator(schema)
        schema_errors = [f"{'/'.join(map(str, e.path))}: {e.message}" for e in validator.iter_errors(episode)]
    except ImportError:
        warnings.append("jsonschema is not installed; structural validation skipped.")
    except Exception as exc:
        warnings.append(f"Schema validation could not run: {exc}")
    errors.extend(schema_errors)

    claims_file = None
    if episode_dir:
        claims_file = read_json(episode_dir / "claims.json", {})
    if episode["claims"].get("failed", 0):
        errors.append(f"{episode['claims']['failed']} claim(s) failed verification.")
    if episode["claims"].get("rejected_interpretations", 0):
        errors.append(f"{episode['claims']['rejected_interpretations']} claim(s) were rejected by review.")
    if episode["claims"].get("pending_review", 0):
        warnings.append(
            f"{episode['claims']['pending_review']} interpretation/recommendation claim(s) need human review."
        )
    if episode["claims"].get("count", 0) == 0:
        errors.append("Episode has no claims; factual statements are untraceable.")
    if claims_file:
        failed = [c for c in claims_file.get("claims", []) if c["verification"]["status"] == "failed"]
        if failed:
            errors.append(f"Claim registry lists failed claims: {', '.join(c['id'] for c in failed)}")
        for claim in claims_file.get("claims", []):
            if claim["type"] == "measured" and not claim.get("metric"):
                warnings.append(
                    f"Claim {claim['id']} is measured but has no verifiable metric; review manually."
                )

    numeric_turns_without_claims = []
    for turn in episode["dialogue"]["turns"]:
        if re.search(r"\d", turn["text"]) and not turn.get("claim_ids"):
            numeric_turns_without_claims.append(turn["id"])
    if numeric_turns_without_claims:
        errors.append(
            "Numeric turn(s) without claims: " + ", ".join(numeric_turns_without_claims)
        )

    lint = episode.get("lint", {})
    if lint.get("counts", {}).get("error", 0) and not all(
        issue.get("overridden") for issue in lint.get("issues", []) if issue["severity"] == "error"
    ):
        errors.append("Editorial lint has unresolved errors.")

    if episode["audio"]["status"] == "pending":
        warnings.append("Audio has not been generated yet.")
    if episode["review"]["status"] == "draft":
        warnings.append("Human review has not started.")
    if episode["review"]["status"] == "preview_ready":
        warnings.append("Preview rendered; audio and visuals still need explicit human approval.")

    return {
        "ok": not errors,
        "episode_id": episode.get("id"),
        "schema_valid": not schema_errors,
        "errors": errors,
        "warnings": warnings,
        "claim_summary": episode.get("claims", {}),
        "lint": episode.get("lint", {}).get("counts", {}),
        "review_status": episode.get("review", {}).get("status"),
    }


def validate_episode_path(path: Path) -> dict:
    directory = path if path.is_dir() else path.parent
    episode = load_episode(directory)
    return validate_episode(episode, directory)


def update_review(
    episode_dir: Path,
    *,
    status: str,
    reviewer: str = "local",
    note: str = "",
    overrides: list[dict] | None = None,
) -> dict:
    allowed = {"draft", "audio_ready", "audio_approved", "preview_ready", "visual_ready", "published", "blocked"}
    if status not in allowed:
        raise DispatchError(f"Review status must be one of: {', '.join(sorted(allowed))}")
    episode = load_episode(episode_dir)
    review = read_json(episode_dir / "review.json", {"schema_version": 1, "approvals": [], "notes": [], "overrides": []})
    review["status"] = status
    review.setdefault("approvals", []).append(
        {"status": status, "reviewer": reviewer, "note": note, "at": iso()}
    )
    if overrides:
        review.setdefault("overrides", []).extend(overrides)
        episode["lint"] = apply_overrides(episode["lint"], review["overrides"])
    write_json(episode_dir / "review.json", review)
    episode["review"] = review
    write_json(episode_dir / "episode.json", episode)
    return review


def review_episode(
    episode_dir: Path,
    *,
    status: str,
    reviewer: str = "local",
    note: str = "",
    overrides: list[dict] | None = None,
    confirm_audio: bool = False,
    confirm_visuals: bool = False,
    confirm_publication: bool = False,
) -> dict:
    """Human review gate. Nothing here is implied by a clean lint or a render."""
    episode = load_episode(episode_dir)
    validation = validate_episode(episode, episode_dir)
    if status == "audio_approved":
        if not confirm_audio:
            raise DispatchError("Audio approval requires explicit confirmation (--confirm-audio).")
        if episode["audio"]["status"] not in {"generated", "approved"}:
            raise DispatchError("No generated audio to approve.")
        if episode["claims"].get("failed"):
            raise DispatchError("Claims failed verification; fix or override before approving audio.")
        if episode["claims"].get("rejected_interpretations"):
            raise DispatchError("A claim was rejected; revise the script before approving audio.")
        if episode["lint"]["counts"].get("error") and not all(
            issue.get("overridden") for issue in episode["lint"]["issues"] if issue["severity"] == "error"
        ):
            raise DispatchError("Editorial lint errors remain unresolved.")
        episode["audio"]["status"] = "approved"
    elif status == "visual_ready":
        if not confirm_visuals:
            raise DispatchError("Visual approval requires explicit confirmation (--confirm-visuals).")
        if episode["review"]["status"] != "audio_approved":
            raise DispatchError("Approve audio before approving visuals.")
        if episode["claims"].get("pending_review"):
            raise DispatchError("Review the interpretation claims before approving visuals.")
        if episode["claims"].get("rejected_interpretations"):
            raise DispatchError("A claim was rejected; the episode cannot be approved.")
        video_dir = episode_dir / "video"
        if not any(video_dir.glob("*.mp4")):
            raise DispatchError("No rendered video exists to approve.")
    elif status == "published":
        if not confirm_publication:
            raise DispatchError("Marking publication-ready requires --confirm-publication.")
        if episode["review"]["status"] != "visual_ready":
            raise DispatchError("Approve audio and visuals before marking publication-ready.")
    review = update_review(
        episode_dir, status=status, reviewer=reviewer, note=note, overrides=overrides
    )
    updated = load_episode(episode_dir)
    updated["review"] = review
    write_json(episode_dir / "episode.json", updated)
    return {"ok": True, "validation": validation, "review": review}


def review_claim(
    episode_dir: Path,
    *,
    claim_id: str,
    decision: str,
    reviewer: str = "local",
    note: str = "",
) -> dict:
    """Approve or reject an interpretation/recommendation claim."""
    if decision not in {"approved", "rejected", "pending"}:
        raise DispatchError("Claim decision must be approved, rejected or pending.")
    claims_path = episode_dir / "claims.json"
    payload = read_json(claims_path, {})
    if not payload:
        raise DispatchError("No claims registry.")
    claim = next((c for c in payload.get("claims", []) if c.get("id") == claim_id), None)
    if claim is None:
        raise DispatchError(f"Unknown claim {claim_id}.")
    if claim.get("type") == "measured":
        raise DispatchError("Measured claims are machine-verified, not editorially approved.")
    if decision == "rejected" and not note.strip():
        raise DispatchError("Rejecting a claim requires a note explaining why.")
    claim["review"] = {"status": decision, "reviewer": reviewer, "note": note, "at": iso()}
    summary = payload.get("summary", {})
    checked = payload.get("claims", [])
    summary["approved_interpretations"] = sum(
        1 for c in checked if (c.get("review") or {}).get("status") == "approved"
    )
    summary["rejected_interpretations"] = sum(
        1 for c in checked if (c.get("review") or {}).get("status") == "rejected"
    )
    summary["pending_review"] = sum(
        1 for c in checked
        if c.get("type") != "measured" and (c.get("review") or {}).get("status") not in {"approved", "rejected"}
    )
    payload["summary"] = summary
    write_json(claims_path, payload)

    episode = load_episode(episode_dir)
    episode["claims"].update(
        {
            "approved_interpretations": summary["approved_interpretations"],
            "rejected_interpretations": summary["rejected_interpretations"],
            "pending_review": summary["pending_review"],
            "sha256": sha256_file(claims_path),
        }
    )
    write_json(episode_dir / "episode.json", episode)
    return {"ok": True, "claim": claim, "summary": summary}
