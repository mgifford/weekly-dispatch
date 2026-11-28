"""Python scene renderer: HTML/CSS/SVG -> Playwright frames -> FFmpeg.

This is the deliberate non-Remotion path. The composition is a self-contained
HTML stage; ``renderAt(ms)`` is deterministic; frames are screenshotted and
streamed into FFmpeg with no intermediate PNG directory. Remotion was evaluated
and rejected for licensing and React reasons (see TECHNOLOGY-EVALUATION.md).
"""

from __future__ import annotations

import json
import math
import subprocess
import time
from pathlib import Path

from ..config import ASSET_DIR, WEB_DIR, Runtime
from ..resources import record as record_resource
from ..util import DispatchError, ffmpeg_exe, iso, read_json, sha256_file, write_json
from .storyboard import refresh_transcript
from ..resources import write_episode_resources


def _read(path: Path) -> str:
    if not path.exists():
        raise DispatchError(f"Renderer asset missing: {path}")
    return path.read_text(encoding="utf-8")


def build_stage_html(
    *,
    episode: dict,
    timings: dict,
    storyboard: dict,
    animation: dict,
    cues: dict,
    captions: bool = True,
    reduced_motion: bool = False,
) -> str:
    css = _read(WEB_DIR / "render" / "stage.css")
    js = _read(WEB_DIR / "render" / "stage.js")
    maya = _read(ASSET_DIR / "characters" / "maya" / "rig.svg")
    devon = _read(ASSET_DIR / "characters" / "devon" / "rig.svg")
    payload = {
        "episode": episode,
        "timings": timings,
        "storyboard": storyboard,
        "animation": animation,
        "cues": cues,
        "meta": {
            "captions": captions,
            "reducedMotion": reduced_motion,
            "renderedAt": iso(),
        },
    }
    data_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    title = episode["publication"]["title"]
    date = episode["reporting_period"]["end"]
    class_name = "stage" if captions else "stage no-captions"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>{css}
[hidden] {{ display: none !important; }}
</style>
</head>
<body>
<main class="{class_name}" id="stage" aria-label="Animated episode: {title}">
  <div class="spotlight" aria-hidden="true"></div>
  <div class="studio-arc" aria-hidden="true"></div>
  <div class="grid-bg" aria-hidden="true"></div>
  <header class="masthead">
    <p class="brand">The Weekly <span class="accent">Dispatch</span></p>
    <p class="week">Evidence desk · {date}</p>
  </header>
  <div id="scene-bug" aria-hidden="true"></div>
  <div class="scene-label" id="scene-label" aria-hidden="true"></div>

  <div class="world">
    <div class="hosts">
      <div class="host host-maya" data-host="maya">{maya}</div>
      <div class="host host-devon" data-host="devon">{devon}</div>
    </div>
    <div class="desk" aria-hidden="true"></div>
  </div>

  <aside class="panel" id="panel" aria-label="Data graphic" hidden></aside>

  <div class="title-overlay" id="title-overlay">
    <div class="series">The Weekly Dispatch</div>
    <h1>{episode["editorial"]["focus_title"]}</h1>
    <div class="date">Reporting week ending {date}</div>
  </div>

  <div class="caption-band" id="caption-band">
    <span class="speaker"></span>
    <span class="text"></span>
  </div>
</main>
<script>window.EPISODE = {data_json};</script>
<script>{js}</script>
</body>
</html>
"""


def _launch_browser(pw):
    errors = []
    for kwargs in ({"channel": "chrome"}, {}):
        try:
            return pw.chromium.launch(headless=True, args=["--hide-scrollbars", "--force-color-profile=srgb"], **kwargs)
        except Exception as exc:  # try the next option
            errors.append(str(exc).splitlines()[0])
    raise DispatchError(
        "Could not launch Chromium for rendering. Install Google Chrome or run "
        "`playwright install chromium`. Tried: " + "; ".join(errors)
    )


def render_episode(
    episode_dir: Path,
    *,
    preview: bool = True,
    captions: bool = True,
    runtime: Runtime | None = None,
    max_seconds: float | None = None,
    reduced_motion: bool = False,
) -> dict:
    runtime = runtime or Runtime()
    episode = read_json(episode_dir / "episode.json", {})
    if not episode:
        raise DispatchError(f"No episode at {episode_dir}")
    if not (episode.get("audio") or {}).get("paths"):
        raise DispatchError("Generate and master audio before rendering video.")
    storyboard = read_json(episode_dir / "scenes" / "storyboard.json", {})
    animation = read_json(episode_dir / "scenes" / "animation.json", {})
    if not storyboard or not animation:
        raise DispatchError("Generate a storyboard first: `dispatch storyboard generate <episode>`.")
    timings = read_json(episode_dir / "audio" / "timings.json", {})
    cues = read_json(episode_dir / "captions" / "cues.json", {})
    audio_path = episode_dir / "audio" / "master.wav"
    if not audio_path.exists():
        raise DispatchError("audio/master.wav is missing.")

    width, height = (1280, 720) if preview else (1920, 1080)
    fps = 24
    duration = float(episode["audio"].get("duration_s") or timings.get("duration_s") or 0)
    if max_seconds:
        duration = min(duration, float(max_seconds))
    total_frames = max(1, int(math.ceil(duration * fps)))

    video_dir = episode_dir / "video"
    video_dir.mkdir(parents=True, exist_ok=True)
    filename = "preview.mp4" if preview else ("episode-captioned.mp4" if captions else "episode-1080p.mp4")
    out_path = video_dir / filename

    html = build_stage_html(
        episode=episode,
        timings=timings,
        storyboard=storyboard,
        animation=animation,
        cues=cues,
        captions=captions,
        reduced_motion=reduced_motion,
    )

    from playwright.sync_api import sync_playwright

    started = time.perf_counter()
    log_path = video_dir / "ffmpeg.log"
    with log_path.open("w", encoding="utf-8") as log:
        command = [
            ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error",
            "-f", "image2pipe", "-vcodec", "mjpeg", "-framerate", str(fps), "-i", "pipe:0",
            "-i", str(audio_path),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-t", f"{duration:.3f}",
            "-movflags", "+faststart", str(out_path),
        ]
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log)
        try:
            with sync_playwright() as pw:
                browser = _launch_browser(pw)
                page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
                page.set_content(html, wait_until="load")
                page.wait_for_function("() => window.__ready === true", timeout=30_000)
                page.evaluate("() => document.fonts.ready")
                for frame in range(total_frames):
                    ms = int(round(frame * 1000 / fps))
                    page.evaluate("(t) => window.renderAt(t)", ms)
                    shot = page.screenshot(type="jpeg", quality=88, animations="disabled", caret="hide")
                    process.stdin.write(shot)
                    if frame % max(1, total_frames // 10) == 0:
                        print(f"  frame {frame}/{total_frames} ({100 * frame / total_frames:.0f}%)", flush=True)
                process.stdin.close()
                browser.close()
            returncode = process.wait(timeout=120)
        except Exception:
            process.kill()
            raise
    elapsed = time.perf_counter() - started
    if returncode != 0:
        tail = "\n".join(log.read_text(encoding="utf-8").splitlines()[-10:])
        raise DispatchError(f"FFmpeg failed while encoding {filename}:\n{tail}")
    if not out_path.exists() or out_path.stat().st_size == 0:
        raise DispatchError("FFmpeg produced no output.")

    # Poster frame for the dashboard (no autoplay video flash).
    poster_path = video_dir / f"{out_path.stem}-poster.jpg"
    poster_time = min(6.0, max(1.0, duration * 0.08))
    try:
        subprocess.run(
            [ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error",
             "-ss", f"{poster_time:.3f}", "-i", str(out_path), "-frames:v", "1",
             "-q:v", "3", str(poster_path)],
            check=True, capture_output=True,
        )
    except Exception:
        poster_path = None

    metadata = {
        "schema_version": 1,
        "generated_at": iso(),
        "file": filename,
        "width": width,
        "height": height,
        "fps": fps,
        "frames": total_frames,
        "duration_s": round(duration, 3),
        "captions": captions,
        "reduced_motion": reduced_motion,
        "render_wall_s": round(elapsed, 2),
        "bytes": out_path.stat().st_size,
        "sha256": sha256_file(out_path),
        "encoder": "libx264 veryfast crf20 + aac 192k",
        "renderer": "html-svg-playwright-ffmpeg",
        "poster": poster_path.name if poster_path else None,
    }
    write_json(video_dir / f"{filename}.json", metadata)
    merged = dict(read_json(video_dir / "render-metadata.json", {}) or {})
    merged[filename] = metadata
    write_json(video_dir / "render-metadata.json", merged)

    episode.setdefault("video", {})
    episode["video"][filename] = {
        "path": f"video/{filename}",
        "sha256": metadata["sha256"],
        "width": width,
        "height": height,
        "fps": fps,
        "duration_s": metadata["duration_s"],
        "captions": captions,
    }
    if preview:
        episode["video"]["preview"] = episode["video"][filename]
    if poster_path:
        episode["video"]["poster"] = f"video/{poster_path.name}"
    if episode["review"]["status"] in {"audio_ready", "audio_approved", "preview_ready"}:
        episode["review"]["status"] = "preview_ready"
    write_json(episode_dir / "episode.json", episode)

    refresh_transcript(episode_dir)
    record_resource(
        stage="video_render",
        wall_s=elapsed,
        episode_id=episode_dir.name,
        video_s=duration,
        notes=f"{total_frames} frames at {width}x{height}, {fps}fps, captions={captions}",
        extra={"file": filename, "bytes": metadata["bytes"]},
    )
    write_episode_resources(episode_dir)
    return metadata
