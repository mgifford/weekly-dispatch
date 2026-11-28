"""Caption and transcript generation from measured/estimated word timings."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from pathlib import Path

from ..util import iso, write_json

MAX_LINE_CHARS = 50
MAX_CUE_CHARS = MAX_LINE_CHARS * 2


@dataclass
class Cue:
    index: int
    start_s: float
    end_s: float
    speaker: str
    text: str
    turn_id: str = ""
    timing_source: str = "estimated"

    def lines(self) -> list[str]:
        return wrap_lines(self.text)

    def as_dict(self) -> dict:
        return {
            "index": self.index,
            "start_s": round(self.start_s, 3),
            "end_s": round(self.end_s, 3),
            "speaker": self.speaker,
            "text": self.text,
            "turn_id": self.turn_id,
            "timing_source": self.timing_source,
        }


def wrap_lines(text: str, width: int = MAX_LINE_CHARS) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) <= width or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def _ts_vtt(seconds: float) -> str:
    seconds = max(0.0, seconds)
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    return f"{int(hours):02d}:{int(minutes):02d}:{secs:06.3f}"


def _ts_srt(seconds: float) -> str:
    return _ts_vtt(seconds).replace(".", ",")


def build_cues(
    turns: list[dict],
    *,
    max_chars: int = MAX_CUE_CHARS,
    max_duration_s: float = 6.0,
) -> list[Cue]:
    """Build caption cues from turns with ``words`` (absolute timings).

    ``turns`` items need: id, speaker, text, start_s, end_s, words[].
    """
    cues: list[Cue] = []
    for turn in turns:
        words = turn.get("words") or []
        speaker = turn.get("speaker", "").title()
        if not words:
            # Fallback: one cue for the turn, split by character budget.
            text = turn.get("text", "").strip()
            if not text:
                continue
            duration = max(0.8, float(turn["end_s"]) - float(turn["start_s"]))
            chunks = _split_text_chunks(text, max_chars)
            per = duration / max(1, len(chunks))
            for idx, chunk in enumerate(chunks):
                start = float(turn["start_s"]) + idx * per
                cues.append(
                    Cue(len(cues) + 1, start, start + per, speaker, chunk,
                        turn.get("id", ""), turn.get("timing_source", "estimated"))
                )
            continue

        group: list[dict] = []
        group_chars = 0

        def flush() -> None:
            nonlocal group, group_chars
            if not group:
                return
            text = " ".join(w["text"] for w in group)
            start = float(group[0]["start_s"])
            end = float(group[-1]["end_s"])
            cues.append(
                Cue(
                    len(cues) + 1,
                    max(float(turn["start_s"]), start - 0.04),
                    min(float(turn["end_s"]) + 0.35, end + 0.18),
                    speaker,
                    text,
                    turn.get("id", ""),
                    group[0].get("source", "estimated"),
                )
            )
            group = []
            group_chars = 0

        for word in words:
            token = word["text"]
            extra = len(token) + (1 if group else 0)
            duration = (float(group[-1]["end_s"]) - float(group[0]["start_s"])) if group else 0.0
            gap = float(word["start_s"]) - float(group[-1]["end_s"]) if group else 0.0
            if group and (
                group_chars + extra > max_chars
                or duration > max_duration_s
                or gap > 0.45
                or (group[-1]["text"].rstrip().endswith((".", "?", "!", "…")) and group_chars > 24)
            ):
                flush()
            group.append(word)
            group_chars += len(token) + (1 if len(group) > 1 else 0)
            if re.search(r"[.!?…]$", token) and group_chars > 60:
                flush()
        flush()

    # Merge orphan fragments (a trailing "fail." or "this week.") back into the
    # previous cue when the result still fits comfortably on screen.
    merged: list[Cue] = []
    for cue in cues:
        if (
            merged
            and (cue.end_s - cue.start_s) < 1.1
            and len(cue.text) <= 20
            and len(merged[-1].text) + len(cue.text) + 1 <= 120
            and (cue.end_s - merged[-1].start_s) <= 9.0
        ):
            merged[-1].text = f"{merged[-1].text} {cue.text}".strip()
            merged[-1].end_s = cue.end_s
        else:
            merged.append(cue)
    cues = merged
    for index, cue in enumerate(cues):
        cue.index = index + 1

    # Prevent overlaps and enforce a minimum duration where possible.
    for index, cue in enumerate(cues):
        if cue.end_s - cue.start_s < 0.7:
            cue.end_s = cue.start_s + 0.7
        if index + 1 < len(cues):
            next_start = cues[index + 1].start_s
            if cue.end_s > next_start - 0.04:
                cue.end_s = max(cue.start_s + 0.3, next_start - 0.04)
    return cues


def _split_text_chunks(text: str, max_chars: int) -> list[str]:
    words = text.split()
    chunks: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) > max_chars and current:
            chunks.append(current)
            current = word
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


def to_vtt(cues: list[Cue], *, title: str = "", notes: list[str] | None = None) -> str:
    lines = ["WEBVTT", ""]
    if title:
        lines.append(f"NOTE {title}")
    for note in notes or []:
        lines.append(f"NOTE {note}")
    if title or notes:
        lines.append("")
    for cue in cues:
        lines.append(f"{cue.index}")
        lines.append(f"{_ts_vtt(cue.start_s)} --> {_ts_vtt(cue.end_s)}")
        voice = f"<v {cue.speaker}>" if cue.speaker else ""
        for idx, line in enumerate(cue.lines()):
            prefix = voice if idx == 0 else ""
            lines.append(f"{prefix}{line}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def to_srt(cues: list[Cue], *, speaker_labels: bool = True) -> str:
    blocks = []
    for cue in cues:
        header = f"{cue.speaker.upper()}: " if speaker_labels and cue.speaker else ""
        text = "\n".join(cue.lines())
        blocks.append(
            f"{cue.index}\n{_ts_srt(cue.start_s)} --> {_ts_srt(cue.end_s)}\n{header}{text}\n"
        )
    return "\n".join(blocks).strip() + "\n"


def to_plain_transcript(
    turns: list[dict],
    *,
    title: str = "",
    description: str = "",
    sources: list[dict] | None = None,
    synthetic_voices: bool = True,
) -> str:
    lines = []
    if title:
        lines += [title, "=" * len(title), ""]
    if description:
        lines += [description, ""]
    if synthetic_voices:
        lines += [
            "Disclosure: the presenters in this episode are animated characters. "
            "Their voices are synthetic unless stated otherwise.",
            "",
        ]
    for turn in turns:
        stamp = _ts_vtt(float(turn["start_s"]))[:8]
        lines.append(f"[{stamp}] {turn.get('speaker', '').title()}: {turn.get('text', '').strip()}")
    if sources:
        lines += ["", "Sources"]
        for source in sources:
            lines.append(f"- {source.get('label', 'Source')}: {source.get('url', '')}")
    lines.append("")
    return "\n".join(lines)


def to_html_transcript(
    turns: list[dict],
    *,
    title: str,
    description: str = "",
    episode_id: str = "",
    sources: list[dict] | None = None,
    visual_descriptions: list[dict] | None = None,
    audio_url: str = "../audio/dialogue.mp3",
    video_url: str | None = None,
    synthetic_voices: bool = True,
    generated_at: str | None = None,
) -> str:
    esc = html.escape
    parts: list[str] = []
    parts.append("<!doctype html>")
    parts.append('<html lang="en">')
    parts.append("<head>")
    parts.append('<meta charset="utf-8">')
    parts.append('<meta name="viewport" content="width=device-width, initial-scale=1">')
    parts.append(f"<title>{esc(title)} — transcript</title>")
    parts.append(
        "<style>"
        ":root{color-scheme:light dark;--bg:#fff;--fg:#171717;--muted:#4a4a4a;--accent:#0b5cab;"
        "--surface:#f4f6f8;--focus:#b3261e}"
        "@media (prefers-color-scheme:dark){:root{--bg:#121417;--fg:#f2f4f7;--muted:#c3c9d1;"
        "--accent:#8ab4f8;--surface:#1d2229;--focus:#ffb4a9}}"
        "html{background:var(--bg);color:var(--fg);font:1rem/1.6 system-ui,-apple-system,Segoe UI,sans-serif}"
        "body{max-width:48rem;margin:0 auto;padding:1.5rem}"
        "a{color:var(--accent)}:focus-visible{outline:3px solid var(--focus);outline-offset:2px}"
        ".turn{display:grid;grid-template-columns:7rem 1fr;gap:1rem;padding:.6rem 0;border-bottom:1px solid var(--surface)}"
        ".speaker{font-weight:700}.time{color:var(--muted);font-variant-numeric:tabular-nums;font-size:.9rem}"
        ".note{background:var(--surface);padding:1rem;border-radius:.5rem}"
        "@media (max-width:32rem){.turn{grid-template-columns:1fr}}"
        "@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}"
        "</style>"
    )
    parts.append("</head><body>")
    parts.append("<main>")
    parts.append(f"<h1>{esc(title)}</h1>")
    if description:
        parts.append(f"<p>{esc(description)}</p>")
    parts.append(
        '<p class="note">This is a human-readable transcript of an animated episode. '
        "Captions are available as WebVTT and SRT alongside it. "
        + ("The presenting characters and voices are synthetic." if synthetic_voices else "")
        + "</p>"
    )
    parts.append("<h2>Listen</h2>")
    parts.append(
        f'<audio controls preload="metadata" src="{esc(audio_url)}">'
        "Your browser does not support audio. "
        '<a href="' + esc(audio_url) + '">Download the audio (MP3)</a>.</audio>'
    )
    if video_url:
        parts.append(f'<p><a href="{esc(video_url)}">Watch the captioned video</a></p>')
    parts.append("<h2>Transcript</h2>")
    for turn in turns:
        stamp = _ts_vtt(float(turn["start_s"]))[:8]
        speaker = esc(turn.get("speaker", "").title())
        text = esc(turn.get("text", "").strip())
        parts.append('<div class="turn">')
        parts.append(f'<div><div class="speaker">{speaker}</div><div class="time">{stamp}</div></div>')
        parts.append(f"<p>{text}</p>")
        parts.append("</div>")
    if visual_descriptions:
        parts.append("<h2>Visual information</h2>")
        parts.append("<ul>")
        for item in visual_descriptions:
            at = _ts_vtt(float(item.get("start_s", 0)))[:8]
            parts.append(f"<li><span class=\"time\">{at}</span> {esc(item.get('description', ''))}</li>")
        parts.append("</ul>")
    if sources:
        parts.append("<h2>Evidence and sources</h2>")
        parts.append("<ul>")
        for source in sources:
            label = esc(source.get("label", "Source"))
            url = esc(source.get("url", ""))
            parts.append(f'<li><a href="{url}">{label}</a></li>')
        parts.append("</ul>")
    parts.append("</main>")
    parts.append("<footer>")
    parts.append(f"<p>Episode {esc(episode_id)} · generated {esc(generated_at or iso())}</p>")
    parts.append("</footer>")
    parts.append("</body></html>")
    return "\n".join(parts) + "\n"


def write_captions(
    cues: list[Cue],
    out_dir: Path,
    *,
    title: str,
    timing_source: str = "estimated",
    warnings: list[str] | None = None,
) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    notes = [
        "Generated from the episode audio master; human approval is recorded separately.",
        f"Word timing source: {timing_source}.",
        "Speaker labels are included for accessibility.",
    ]
    if timing_source != "provider":
        notes.append(
            "Word-level timing is estimated from sentence boundaries; cue boundaries are approximate."
        )
    for warning in warnings or []:
        notes.append(warning)
    vtt = to_vtt(cues, title=title, notes=notes)
    srt = to_srt(cues)
    (out_dir / "episode.vtt").write_text(vtt, encoding="utf-8")
    (out_dir / "episode.srt").write_text(srt, encoding="utf-8")
    write_json(
        out_dir / "cues.json",
        {
            "schema_version": 1,
            "generated_at": iso(),
            "timing_source": timing_source,
            "count": len(cues),
            "cues": [c.as_dict() for c in cues],
        },
    )
    return {
        "vtt": str(out_dir / "episode.vtt"),
        "srt": str(out_dir / "episode.srt"),
        "cues": str(out_dir / "cues.json"),
        "count": len(cues),
        "timing_source": timing_source,
    }
