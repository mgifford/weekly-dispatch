# Animation and rendering

The visual system is deliberately simple: two original illustrated characters
behind a desk, a data panel, captions and a closing citation. The characters are
illustrations, not simulated humans. Their mouths are driven by stylised shapes,
not phonemes, and no claim of lip-sync accuracy is made.

## The stage

`dispatch/render/video.py` composes one self-contained HTML document from:

- `web/render/stage.css` and `web/render/stage.js`
- `assets/characters/maya/rig.svg` and `assets/characters/devon/rig.svg`
- `episode.json`, `audio/timings.json`, `scenes/storyboard.json`,
  `scenes/animation.json` and `captions/cues.json`
- no network requests, no external fonts, no React, no Node build

`stage.js` exposes `window.renderAt(ms)` as a pure function of episode data and
time. It does not use `setTimeout`, `requestAnimationFrame` or
`performance.now()` in the render path. The only state is a scene/cue cache;
asking for the same millisecond twice produces the same drawing.

The renderer launches headless Chrome through Playwright, waits for
`window.__ready` and `document.fonts.ready`, then for every frame:

```text
page.evaluate("(t) => window.renderAt(t)", ms)
page.screenshot(type="jpeg", quality=88, animations="disabled", caret="hide")
    -> JPEG bytes -> ffmpeg stdin
```

FFmpeg encodes `libx264 -preset veryfast -crf 20 -pix_fmt yuv420p` with AAC
192k. There is no intermediate PNG directory. `animations="disabled"` means the
stage must own its timeline; a CSS animation would not produce reliable
mid-animation frames.

## Storyboard and cues

`dispatch/render/storyboard.py` derives scenes from conversational turns and data
moments, not a fixed timer. The pilot has **18 scenes**: title, wide, split,
close-ups, a coverage grid, a required-links ratio and a closing citation card.
Scene records carry `visual_description`, which feeds the HTML transcript.

`scenes/animation.json` contains:

- six mouth shapes: `REST`, `AA`, `EE`, `OH`, `MM`, `FV`
- blink times per host
- 443 viseme intervals for the pilot (128 Maya, 315 Devon)
- per-turn gesture, gaze, brow and head-motion cues

Visemes are derived from word timings and spelling. Vowel groups map to `AA`,
`EE` or `OH`; bilabials map to `MM`; `f`/`v` map to `FV`. This reads as
illustration at normal viewing size and avoids pretending to be phoneme-accurate
animation. Forced alignment is a roadmap item, not a current capability.

## Motion rules

- **Reduced motion:** `renderAt` reads `meta.reducedMotion`. When true, camera
  transforms, head sway, arm gestures and breathing stop; the scene and captions
  still update. The web UI separately honours `prefers-reduced-motion` in CSS.
- **Camera:** scene type selects a fixed transform (for example a 1.2× close-up
  or a 0.95× data pull-back). There is no physics or easing simulation.
- **Blink:** deterministic times from a hash-seeded generator, not real-time
  randomness.
- **Captions:** drawn in the stage from the VTT cue data, with speaker and text.
  The clean render omits the caption band.
- **Title/closing:** the title is a timed overlay; the closing card cites Daily
  DAP and states the conformance limit.

## Measured render

The pilot's 720p preview at 24 fps:

| Measurement | Value |
| --- | --- |
| Resolution | 1280 × 720 |
| Frames | 2,106 |
| Duration | 87.729 s |
| Render wall time | 79.4 s |
| File size | 5,662,048 bytes (≈5.66 MB) |
| Encoder | libx264 veryfast crf20 + AAC 192k |
| Captions | burned in |

A 12-second smoke render (288 frames) takes roughly 14–15 s and produces about
0.72–0.77 MB. The full render is about 0.9× realtime at 720p on the M2 host.
The completed 1080p renders, both 2,106 frames / 87.729 s:

| Output | Captions | Wall time | Bytes |
| --- | --- | --- | --- |
| `episode-captioned.mp4` | burned in | 111.47 s | 8,179,649 (≈8.18 MB) |
| `episode-1080p.mp4` | none (clean) | 109.97 s | 7,997,030 (≈8.00 MB) |

The authoritative per-file metadata is in `video/render-metadata.json`; the
episode record and hashes are updated by the renderer.

## Quality checks

Do not judge animation from one screenshot. When the stage changes, inspect
frames at several timestamps, including a title, a close-up, the data panel, the
closing card and a caption boundary. For CSS or layout work, render 10–15 seconds
first, not a full episode.

```zsh
./bin/dispatch storyboard generate episodes/2026-11-26
./bin/dispatch render preview episodes/2026-11-26
./bin/dispatch render final episodes/2026-11-26
./bin/dispatch render final episodes/2026-11-26 --clean
.venv/bin/python - <<'PY'
from pathlib import Path
from dispatch.render.video import render_episode
render_episode(Path("episodes/2026-11-26"), preview=True, max_seconds=12)
PY
jq . episodes/2026-11-26/video/render-metadata.json
```

## Known limits

- No phoneme-accurate lip sync and no forced alignment.
- No audio clock: frame *n* is the requested time; A/V sync comes from the master
  duration. A non-deterministic `renderAt` would drift silently.
- Frames are reproducible per host, not bit-identical across machines or GPU
  drivers.
- No vertical recomposition, no alternate aspect ratios and no visual regression
  suite. Those are [ROADMAP.md](ROADMAP.md) items.
- The caption band is burned into the preview; the clean render needs the
  external VTT/SRT for accessibility.
- The characters and voices are synthetic; see [LICENSING.md](LICENSING.md).
