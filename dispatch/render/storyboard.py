"""Storyboard and animation cue generation from approved audio timings.

Scene changes follow editorial beats and data moments, not a fixed timer.
Visemes are stylised and derived from estimated/provider word timings; they are
not phoneme-accurate, and the animation is designed to read as illustration
rather than simulated human mouths.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
from pathlib import Path

from ..config import CONTENT_DIR
from ..util import iso, read_json, write_json

MOUTH_SHAPES = ("REST", "AA", "EE", "OH", "MM", "FV")


def _load(episode_dir: Path) -> tuple[dict, dict]:
    episode = read_json(episode_dir / "episode.json")
    timings = read_json(episode_dir / "audio" / "timings.json")
    if not episode or not timings:
        raise ValueError("Storyboard needs episode.json and audio/timings.json (run audio generate first).")
    return episode, timings


def _turn_with(turns: list[dict], needle: str) -> dict | None:
    needle = needle.lower()
    for turn in turns:
        if needle in turn.get("text", "").lower():
            return turn
    return None


def _scene(scene_id, scene_type, start, end, title, speaker, graphic, description, extra=None):
    scene = {
        "id": scene_id,
        "type": scene_type,
        "start_s": round(start, 3),
        "end_s": round(max(end, start + 1.0), 3),
        "title": title,
        "speaker_focus": speaker,
        "graphic": graphic,
        "visual_description": description,
    }
    if extra:
        scene.update(extra)
    return scene


def generate_storyboard(episode_dir: Path) -> dict:
    episode, timings = _load(episode_dir)
    turns = timings.get("turns", [])
    if not turns:
        raise ValueError("No timed turns to storyboard.")
    duration = float(timings.get("duration_s") or turns[-1]["end_s"] + 0.5)
    evidence = read_json(episode_dir / "evidence.json", {}) or {}
    cov = evidence.get("coverage", {})
    links = evidence.get("required_links", {})
    coverage_count = cov.get("urls_processed")
    failed = cov.get("urls_failed")
    share = cov.get("unmeasured_share_of_listed_loads_percent")
    compliant = links.get("fully_compliant_domains")
    checked = links.get("domains_checked")
    rate = links.get("fully_compliant_rate_percent")

    title_end = min(4.2, max(2.5, duration * 0.06))
    beat_by_id = {
        t["id"]: t.get("beat", "opening") for t in episode.get("dialogue", {}).get("turns", [])
    }
    shot_rows: list[dict] = []
    for index, turn in enumerate(turns):
        beat = beat_by_id.get(turn.get("id"), "opening")
        words = len(turn.get("text", "").split())
        shot = f"{turn.get('speaker', 'maya')}_close" if words >= 6 else "split"
        graphic = {"kind": "none"}
        if share is not None and f"{share} percent" in turn.get("text", ""):
            shot = "coverage"
            graphic = {
                "kind": "coverage_grid",
                "total": coverage_count,
                "failed": failed,
                "share_percent": share,
                "label": f"{failed} of {coverage_count} pages failed to scan",
            }
        elif index < 2:
            shot = "wide"
        elif beat == "public_impact" and turn.get("speaker") == "maya" and words >= 10:
            shot = "maya_close"
        elif beat == "technical":
            if turn.get("speaker") == "devon" and words >= 9:
                shot = "devon_close"
            else:
                shot = "split"
        elif beat == "bright_spot":
            if compliant and f"{compliant} of {checked}" in turn.get("text", ""):
                shot = "links"
                graphic = {
                    "kind": "ratio",
                    "value": compliant,
                    "total": checked,
                    "percent": rate,
                    "label": "domains with every required link checked",
                }
            else:
                shot = "split"
        if index >= len(turns) - 2:
            shot = "closing"
            graphic = {
                "kind": "citation",
                "source": "Daily DAP",
                "url": "mgifford.github.io/daily-dap",
                "note": "Automated scans do not establish WCAG or Section 508 conformance.",
            }
        shot_rows.append({"turn": turn, "shot": shot, "graphic": graphic, "beat": beat})

    scenes: list[dict] = [
        _scene(
            "s01-title",
            "title",
            0.0,
            title_end,
            "Opening title",
            None,
            {"kind": "title", "series": "THE WEEKLY DISPATCH", "date": episode["reporting_period"]["end"]},
            "Opening title: The Weekly Dispatch, with the reporting week and the Daily DAP source named.",
        )
    ]

    descriptions = {
        "wide": "Wide shot of the two-host desk, establishing Maya and Devon together.",
        "maya_close": "Close-up of Maya, asking the question from the resident's point of view.",
        "devon_close": "Close-up of Devon, working through the measurement and its limits.",
        "split": "Split-screen exchange between Maya and Devon; the speaker is highlighted.",
    }
    scene_number = 2
    for row in shot_rows:
        turn = row["turn"]
        start = max(title_end, float(turn["start_s"])) if not scenes else float(turn["start_s"])
        start = max(start, scenes[-1]["end_s"] if scenes else 0.0)
        end = float(turn["end_s"])
        shot = row["shot"]
        graphic = row["graphic"]
        if shot == "wide":
            graphic = {
                "kind": "stat",
                "value": f"{failed} of {coverage_count}",
                "caption": "pages produced no usable scan results this week. A failed scan is missing data, not proof of failure.",
            }
        if shot == "coverage":
            description = (
                f"Data graphic: a grid of {coverage_count} page markers, {failed} outlined as failed scans. "
                f"{share}% of listed page loads were on pages that failed to scan."
            )
            title = "Scan coverage"
        elif shot == "links":
            description = (
                f"Data graphic: {compliant} of {checked} domains ({rate}%) had every required link checked. "
                "The bar shows the proportion; the remainder is labelled."
            )
            title = "Required links"
        elif shot == "closing":
            description = (
                "Closing card with the Daily DAP source URL and a plain-language limit: automated scans "
                "do not establish WCAG or Section 508 conformance."
            )
            title = "Evidence and next step"
        else:
            description = descriptions.get(shot, "Two-host conversation.")
            title = {
                "opening": "Opening",
                "public_impact": "Public impact",
                "technical": "Technical analysis",
                "bright_spot": "Bright spot",
            }.get(row.get("beat"), "Conversation")
        scenes.append(
            _scene(
                f"s{scene_number:02d}-{shot}",
                shot,
                start,
                end,
                title,
                turn.get("speaker") if shot in {"maya_close", "devon_close"} else None,
                graphic,
                description,
                extra={"turn_id": turn.get("id")},
            )
        )
        scene_number += 1

    # Merge adjacent scenes of the same type (but never merge data/citation scenes away).
    merged: list[dict] = []
    for scene in scenes:
        if (
            merged
            and merged[-1]["type"] == scene["type"]
            and scene["type"] in {"wide", "split", "maya_close", "devon_close", "closing"}
            and abs(merged[-1]["end_s"] - scene["start_s"]) < 0.9
            and (scene["end_s"] - merged[-1]["start_s"]) < 10.0
        ):
            merged[-1]["end_s"] = scene["end_s"]
            merged[-1]["duration_s"] = round(merged[-1]["end_s"] - merged[-1]["start_s"], 3)
        else:
            merged.append(scene)
    scenes = merged

    # Normalise and clamp.
    scenes.sort(key=lambda s: s["start_s"])
    for index, scene in enumerate(scenes):
        scene["start_s"] = max(0.0, min(scene["start_s"], duration))
        scene["end_s"] = max(scene["start_s"] + 1.0, min(scene["end_s"], duration))
        if index + 1 < len(scenes) and scene["end_s"] > scenes[index + 1]["start_s"]:
            scene["end_s"] = max(scene["start_s"] + 0.6, scenes[index + 1]["start_s"])
        scene["duration_s"] = round(scene["end_s"] - scene["start_s"], 3)
    scenes = [s for s in scenes if s["end_s"] > s["start_s"] + 0.2]
    for index, scene in enumerate(scenes):
        scene["id"] = f"s{index + 1:02d}-{scene['type']}"

    storyboard = {
        "schema_version": 1,
        "episode_id": episode["id"],
        "generated_at": iso(),
        "duration_s": duration,
        "aspect_ratio": "16:9",
        "scenes": scenes,
        "note": "Scene boundaries follow conversational turns and data moments, not a fixed timer.",
    }
    (episode_dir / "scenes").mkdir(parents=True, exist_ok=True)
    write_json(episode_dir / "scenes" / "storyboard.json", storyboard)

    animation = build_animation(episode, timings, storyboard)
    write_json(episode_dir / "scenes" / "animation.json", animation)

    episode["scenes"] = [
        {
            "id": scene["id"],
            "type": scene["type"],
            "start_s": scene["start_s"],
            "end_s": scene["end_s"],
            "visual_description": scene["visual_description"],
        }
        for scene in scenes
    ]
    write_json(episode_dir / "episode.json", episode)
    refresh_transcript(episode_dir)
    return {"storyboard": storyboard, "animation": animation, "path": str(episode_dir / "scenes" / "storyboard.json")}


def _mouth_shapes_for(word: str) -> list[str]:
    letters = re.sub(r"[^a-z]", "", word.lower())
    shapes = []
    for chunk in re.findall(r"[aeiouy]+|[bcdfghjklmnpqrstvwxz]+", letters):
        if chunk[0] in "aeiouy":
            if any(c in chunk for c in "ao"):
                shapes.append("AA")
            elif any(c in chunk for c in "eiy"):
                shapes.append("EE")
            elif any(c in chunk for c in "ou"):
                shapes.append("OH")
            else:
                shapes.append("AA")
        elif chunk[0] in "mbp":
            shapes.append("MM")
        elif chunk[0] in "fv":
            shapes.append("FV")
    if not shapes:
        shapes = ["AA"]
    return shapes[:4]


def build_animation(episode: dict, timings: dict, storyboard: dict) -> dict:
    turns = timings.get("turns", [])
    seed = int(hashlib.sha256(episode["id"].encode()).hexdigest()[:8], 16)
    rng = random.Random(seed)

    hosts = {}
    for host_id in ("maya", "devon"):
        blinks = []
        t = rng.uniform(1.2, 2.6)
        while t < timings.get("duration_s", 0):
            blinks.append(round(t, 3))
            t += rng.uniform(3.2, 6.0)
        hosts[host_id] = {"blinks": blinks}

    visemes: dict[str, list[dict]] = {"maya": [], "devon": []}
    cues = []
    for turn in turns:
        speaker = turn["speaker"]
        words = turn.get("words") or []
        if words:
            for word in words:
                start = float(word["start_s"])
                end = float(word["end_s"])
                shapes = _mouth_shapes_for(word.get("text", ""))
                span = max(0.03, (end - start) / max(1, len(shapes)))
                for index, shape in enumerate(shapes):
                    visemes[speaker].append(
                        {
                            "start_s": round(start + index * span, 3),
                            "end_s": round(min(end, start + (index + 1) * span), 3),
                            "shape": shape,
                        }
                    )
            visemes[speaker].append(
                {"start_s": round(float(turn["end_s"]) - 0.01, 3), "end_s": round(float(turn["end_s"]), 3), "shape": "REST"}
            )
        question = turn.get("text", "").rstrip().endswith("?")
        gesture_pool = ["open_palm", "small_nod", "count", "point_panel", "shrug", "still"]
        gesture = rng.choice(gesture_pool)
        if question:
            gesture = "open_palm"
        cues.append(
            {
                "turn_id": turn["id"],
                "speaker": speaker,
                "start_s": turn["start_s"],
                "end_s": turn["end_s"],
                "gesture": gesture,
                "gaze": "panel" if turn.get("beat") == "technical" else "other",
                "brow": "raised" if question else "neutral",
                "head_motion": "nod" if len(turn.get("text", "").split()) > 14 else "still",
            }
        )

    return {
        "schema_version": 1,
        "episode_id": episode["id"],
        "generated_at": iso(),
        "seed": seed,
        "mouth_shapes": list(MOUTH_SHAPES),
        "hosts": hosts,
        "visemes": visemes,
        "cues": cues,
        "note": (
            "Visemes are stylised, derived from word timings and spelling. They are not phoneme-accurate; "
            "the characters are illustrations, not simulated humans."
        ),
    }


def refresh_transcript(episode_dir: Path) -> None:
    """Add visual descriptions to the transcript without touching the audio."""
    from ..audio import captions as caption_mod

    episode = read_json(episode_dir / "episode.json", {})
    timings = read_json(episode_dir / "audio" / "timings.json", {})
    storyboard = read_json(episode_dir / "scenes" / "storyboard.json", {})
    if not episode or not timings or not storyboard:
        return
    evidence = read_json(episode_dir / "evidence.json", {}) or {}
    sources = []
    for row in evidence.get("evidence_index", []):
        url = row.get("source_url") if row.get("kind") == "report" else row.get("url")
        if url:
            label = f"Daily DAP report {row['date']}" if row.get("kind") == "report" else url
            sources.append({"label": label, "url": url})
    sources = sources[:20]
    descriptions = [
        {"start_s": s["start_s"], "description": s["visual_description"]} for s in storyboard.get("scenes", [])
    ]
    html_doc = caption_mod.to_html_transcript(
        timings.get("turns", []),
        title=episode["publication"]["title"],
        description=episode["publication"]["description"],
        episode_id=episode["id"],
        sources=sources,
        visual_descriptions=descriptions,
        audio_url="../audio/dialogue.mp3",
        video_url="../video/preview.mp4" if (episode_dir / "video" / "preview.mp4").exists() else None,
        synthetic_voices=True,
        generated_at=iso(),
    )
    (episode_dir / "transcript" / "index.html").write_text(html_doc, encoding="utf-8")
