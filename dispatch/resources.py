"""Resource accounting with explicit measured/unavailable distinctions.

On this Apple Silicon machine we record wall time, audio/video duration, cache
behaviour, API cost and (where exposed) MLX peak memory. Energy is not measured:
CodeCarbon's Apple Silicon backend prefers a TDP model whenever psutil is
present, and `powermetrics` requires root and is not comparable across devices.
Rather than invent a number, `energy_wh` stays null with a method explaining why.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from pathlib import Path

from .config import EPISODES_DIR, VAR_DIR
from .util import append_jsonl, iso, read_json, read_jsonl, write_json

LOG_PATH = VAR_DIR / "resource-log.jsonl"
ENERGY_METHOD = (
    "not measured: CodeCarbon's Apple Silicon backend is a TDP model, and powermetrics "
    "requires root. Record wall time and cost instead; do not present modeled energy as measured."
)


def record(
    *,
    stage: str,
    wall_s: float,
    episode_id: str | None = None,
    audio_s: float | None = None,
    video_s: float | None = None,
    provider: str | None = None,
    model: str | None = None,
    cost_usd: float | None = None,
    peak_memory_mb: float | None = None,
    energy_wh: float | None = None,
    energy_method: str | None = None,
    measured: bool = True,
    notes: str = "",
    extra: dict | None = None,
) -> dict:
    entry = {
        "schema_version": 1,
        "created_at": iso(),
        "episode_id": episode_id,
        "stage": stage,
        "wall_s": round(float(wall_s), 3),
        "audio_s": round(float(audio_s), 3) if audio_s is not None else None,
        "video_s": round(float(video_s), 3) if video_s is not None else None,
        "provider": provider,
        "model": model,
        "cost_usd": round(float(cost_usd), 5) if cost_usd is not None else None,
        "peak_memory_mb": peak_memory_mb,
        "energy_wh": energy_wh,
        "energy_method": energy_method or ENERGY_METHOD,
        "measured": measured,
        "notes": notes,
        "extra": extra or {},
    }
    append_jsonl(LOG_PATH, entry)
    return entry


def resource_report() -> dict:
    entries = read_jsonl(LOG_PATH)
    by_stage: dict[str, dict] = {}
    stage_rows = defaultdict(list)
    for entry in entries:
        stage_rows[entry["stage"]].append(entry)
    for stage, rows in stage_rows.items():
        by_stage[stage] = {
            "count": len(rows),
            "wall_s": round(sum(r["wall_s"] for r in rows), 2),
            "audio_s": round(sum(r.get("audio_s") or 0 for r in rows), 2),
            "video_s": round(sum(r.get("video_s") or 0 for r in rows), 2),
            "cost_usd": round(sum(r.get("cost_usd") or 0 for r in rows), 4),
            "peak_memory_mb": max((r.get("peak_memory_mb") or 0 for r in rows), default=0) or None,
            "energy_measured": any(r.get("energy_wh") is not None for r in rows),
        }

    total_audio = sum(r.get("audio_s") or 0 for r in entries)
    total_video = sum(r.get("video_s") or 0 for r in entries)
    total_wall = sum(r.get("wall_s") or 0 for r in entries)
    total_cost = sum(r.get("cost_usd") or 0 for r in entries)
    speech = [r for r in entries if r["stage"] == "speech_synthesis"]
    speech_audio = sum(r.get("audio_s") or 0 for r in speech)
    speech_wall = sum(r.get("wall_s") or 0 for r in speech)

    totals = {
        "episodes_touched": len({r["episode_id"] for r in entries if r.get("episode_id")}),
        "wall_clock_s": round(total_wall, 1),
        "audio_generated_min": round(total_audio / 60, 2),
        "video_rendered_min": round(total_video / 60, 2),
        "api_cost_usd": round(total_cost, 4),
        "speech_wall_per_audio_min": round(speech_wall / (speech_audio / 60), 2) if speech_audio else None,
        "cost_per_audio_min_usd": round(total_cost / (total_audio / 60), 4) if total_audio else None,
        "energy_measured": False,
        "energy_note": ENERGY_METHOD,
    }
    return {
        "entries": len(entries),
        "totals": totals,
        "by_stage": by_stage,
        "log_path": str(LOG_PATH),
        "notes": [
            "Wall time is measured with a monotonic clock.",
            "API cost is the provider's estimated price, not an invoice.",
            "Energy and carbon are not reported as measured on this platform.",
        ],
    }


def summarize_episode(episode_dir: Path) -> dict:
    resources = read_json(episode_dir / "resources.json", {}) or {}
    entries = read_jsonl(LOG_PATH)
    rows = [e for e in entries if e.get("episode_id") == (episode_dir.name)]
    return {
        "artifact": resources,
        "logged_entries": len(rows),
        "wall_s": round(sum(r["wall_s"] for r in rows), 2),
        "cost_usd": round(sum(r.get("cost_usd") or 0 for r in rows), 4),
    }


def write_episode_resources(episode_dir: Path, extra: dict | None = None) -> dict:
    entries = [e for e in read_jsonl(LOG_PATH) if e.get("episode_id") == episode_dir.name]
    by_stage = defaultdict(lambda: {"count": 0, "wall_s": 0.0, "audio_s": 0.0, "cost_usd": 0.0})
    for entry in entries:
        row = by_stage[entry["stage"]]
        row["count"] += 1
        row["wall_s"] += entry["wall_s"]
        row["audio_s"] += entry.get("audio_s") or 0
        row["cost_usd"] += entry.get("cost_usd") or 0
    payload = {
        "schema_version": 1,
        "generated_at": iso(),
        "episode_id": episode_dir.name,
        "measured": {
            "wall_s": round(sum(e["wall_s"] for e in entries), 2),
            "audio_s": round(sum(e.get("audio_s") or 0 for e in entries), 2),
            "cost_usd": round(sum(e.get("cost_usd") or 0 for e in entries), 4),
        },
        "by_stage": {
            stage: {
                "count": row["count"],
                "wall_s": round(row["wall_s"], 2),
                "audio_s": round(row["audio_s"], 2),
                "cost_usd": round(row["cost_usd"], 4),
            }
            for stage, row in by_stage.items()
        },
        "energy": {"wh": None, "method": ENERGY_METHOD},
        "entries": entries,
    }
    if extra:
        payload.update(extra)
    write_json(episode_dir / "resources.json", payload)
    return payload
