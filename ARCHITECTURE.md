# Architecture

The Weekly Dispatch is a local, audio-first production system: a Python 3.12
package (`dispatch/`) that turns published Daily DAP reports into an
evidence-linked, two-host animated episode. It has one working episode
(`episodes/2026-11-26/`) and no publication pipeline. A render is a preview, not
an approval.

## Constraints that shape the design

| Decision | Consequence |
| --- | --- |
| Python 3.12 via `bootstrap.sh`; `pyproject.toml` allows `>=3.11` | No Node build, no React, no Docker. `ffmpeg` is a subprocess dependency. |
| Local speech first: Kokoro-82M 4-bit through `mlx-audio` | 283 MB of weights, downloaded only with `--allow-download`; Apple Silicon is the supported host. |
| Evidence is read-only | The adapter fetches and caches Daily DAP JSON; it never scans or writes upstream. |
| One canonical source per fact | `episode.json`, `evidence.json` and `claims.json` are authoritative; `script.md`, captions and transcripts are derived. |
| Human review gates publication | No command marks audio, visuals or publication approved without an explicit confirmation flag. |
| Energy is not measured | `energy_wh` stays `null`; wall time and estimated cost are recorded instead. |

## Data flow

```text
Daily DAP reports (GitHub Pages JSON)
        |
        v
dispatch/data/dailydap.py       read-only fetch + content-addressed cache
        |
        v
dispatch/data/aggregate.py      weekly evidence package + verifiable_metrics
        |
        v
dispatch/data/stories.py        ranked story candidates + bright spots
        |
        v
dispatch/editorial/writer.py    deterministic four-beat dialogue + claims
dispatch/editorial/episode.py   claim verification, lint, episode.json
        |
        v
dispatch/audio/dialogue.py      per-turn synthesis, stitching, speech cache
dispatch/audio/master.py        two-pass loudnorm, ebur128 verification
dispatch/audio/captions.py      VTT, SRT, transcript with visual descriptions
        |
        v
dispatch/render/storyboard.py   scenes + stylised animation cues
dispatch/render/video.py        HTML stage -> Playwright frames -> FFmpeg
        |
        v
dispatch/dashboard.py           human review; nothing is auto-published
```

## Components

| Path | Responsibility |
| --- | --- |
| `dispatch/cli.py` | Every command. Works without MCP, a browser or credentials. |
| `dispatch/providers/` | Capability registry and adapters: Kokoro, Edge, cloud, recorded, mock, declared-only engines. |
| `dispatch/data/` | Daily DAP adapter, weekly aggregation, story ranking. |
| `dispatch/editorial/` | Deterministic writer, linter, claim verification, review gates. |
| `dispatch/audio/` | Dialogue assembly, mastering, captions, codec helpers. |
| `dispatch/render/` | Storyboard, animation cues, HTML/SVG stage renderer. |
| `dispatch/server.py` | Local audition and dashboard server on `127.0.0.1`. |
| `dispatch/dashboard.py` | Escaped, server-rendered dashboard HTML: the full page (shell in `web/dashboard.html`) and the fragments HTMX swaps in. |
| `dispatch/mcp_server.py` | Optional stdio MCP server, read-only unless explicitly widened. |
| `dispatch/resources.py` | Measured wall time, cost, cache behaviour; unavailable energy. |
| `web/render/` | Self-contained stage CSS and `renderAt(ms)` JavaScript. |
| `episodes/2026-11-26/` | The canonical pilot production unit. |

## The renderer contract

`web/render/stage.js` exposes `window.renderAt(ms)` as a pure function of episode
data and time. It uses no `setTimeout`, `requestAnimationFrame` or
`performance.now()` in the render path. `dispatch/render/video.py` builds one
self-contained HTML document, launches headless Chrome through Playwright,
waits for `window.__ready` and `document.fonts.ready`, then for each frame calls
`renderAt(ms)`, screenshots JPEG quality 88, and pipes the bytes into FFmpeg
(`libx264 veryfast crf20` plus AAC 192k). There is no intermediate PNG
directory. Details and measurements: [ANIMATION.md](ANIMATION.md).

## Invariants

- `evidence.verifiable_metrics` is the only source a measured claim may cite.
  Adding a claim metric without adding it there fails verification.
- `timing_source` remains `estimated` unless a provider or aligner returned real
  word or character timings. Kokoro returns none; Edge returns provider word
  boundaries.
- `publishable: false` is enforced by `generate_episode_audio`, not merely shown
  in the UI. Mock, experimental Edge, and unconsented recordings cannot become a
  master.
- Captions and transcripts carry speaker labels; the HTML transcript carries
  visual descriptions from the storyboard.
- The review state machine is `draft → audio_ready → audio_approved →
  preview_ready → visual_ready → published`, with explicit confirmations for the
  last three human gates.
- All UI HTML/CSS keeps the skip link, visible focus, semantic landmarks, native
  controls, live status regions, forced-colours rules and reduced-motion rules.

## Extension points

- **A new speech engine:** implement `status`, `voices` and `synthesize` against
  `dispatch/providers/base.py`, register it in `dispatch/providers/registry.py`,
  and declare unsupported capabilities with reasons.
- **A new story:** add a candidate in `dispatch/data/stories.py` with evidence
  IDs that exist in the evidence index. Ranking does not replace editorial
  choice.
- **A new scene type:** extend `dispatch/render/storyboard.py` and the
  `renderAt` switch in `web/render/stage.js`; keep the function deterministic.
- **A new measurement:** write it to `verifiable_metrics`, then cite it from a
  claim. Never hard-code a number into dialogue.

## Failure boundaries

A failed scan is missing data, not a failed page. A failed claim blocks approval.
A clean lint is not approval. A rendered preview is not approval. The local
server is unauthenticated and must stay bound to loopback. See
[EVIDENCE-MODEL.md](EVIDENCE-MODEL.md), [SECURITY.md](SECURITY.md) and
[HANDOFF.md](HANDOFF.md).

## Verify the shape of the system

```zsh
./bin/dispatch doctor
./bin/dispatch providers list
./bin/dispatch episode validate episodes/2026-11-26
.venv/bin/python -m pytest
.venv/bin/python -m pytest -m browser
```

The pilot's measured state is summarised in [RESOURCES.md](RESOURCES.md) and the
review status in [HANDOFF.md](HANDOFF.md).
