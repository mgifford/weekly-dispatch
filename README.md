# The Weekly Dispatch

An open-source, audio-first production system that turns public digital-quality
monitoring data into a short, two-host animated news segment — with the evidence
attached to every number.

**Audio is the release requirement.** A visually impressive video with robotic
speech is a failed production. A compelling conversation with simple, expressive
illustration is a good episode.

The pilot episode in this repository is real: it was generated from the published
Daily DAP report for **26 November 2026**, the dialogue is **87.7 seconds**, and
every numeric statement is linked to a claim and machine-checked against the
evidence package.

> **Status:** working Phase 1–4 prototype, not a finished broadcast product.
> The audio has **not** been approved by a human listener yet. See
> [Current limitations](#current-limitations).

---

## What it does

```
Daily DAP reports ──► evidence package ──► ranked stories ──► dialogue + claims
        │                   │                    │                 │
        └── read-only, cache└── coverage gaps    └── deterministic  └── human review
                                                      │
                    speech providers ──► mastered audio ──► captions/transcript
                                                      │
                                          SVG characters + scenes ──► video
```

- **Read-only data adapter** for [Daily DAP](https://github.com/mgifford/daily-dap/):
  archived reports, missing days, partial scans, schema drift, per-URL evidence.
- **Speech audition laboratory**: compare engines and voice pairs blind, rate
  them, export the ratings. Kokoro runs locally on Apple Silicon; Edge TTS is a
  comparison baseline; commercial adapters are optional.
- **Two persistent hosts**, Maya and Devon, with versioned editorial and visual
  profiles.
- **Claim registry**: every measured number in the script is verified against a
  metric computed from the evidence. Failed claims block approval.
- **Original SVG character rigs** with layered heads, eyes, brows, mouths, arms
  and hands; deterministic scene rendering through HTML/CSS/SVG → Playwright →
  FFmpeg. No React, no Remotion.
- **Accessible review interfaces** targeting WCAG 2.2 AA: semantic HTML, native
  controls, keyboard operation, visible focus, dark/light, forced colours,
  reduced motion, live status, accessible audio/video.
- **Accessible deliverables**: WAV master, MP3, WebVTT, SRT, plain-text and HTML
  transcripts with speaker labels and visual descriptions.

## Why audio first

The most common failure in “data news” is a synthetic voice reading a report.
Listeners forgive simple graphics; they do not forgive exhaustion. So the
project starts with a listening lab and refuses to let an automated score stand
in for a human judgement. See [AUDIO-QUALITY.md](AUDIO-QUALITY.md).

## Install on macOS (Apple Silicon)

Prerequisites: macOS, `git`, `uv` (`brew install uv`), and about 1 GB of free
disk for the default local model. No Docker. No Node build step is required to
run or render.

```zsh
git clone <this-repo> weekly-dispatch
cd weekly-dispatch
./bootstrap.sh              # Python 3.12 venv, ffmpeg, test tools; no model weights
./bin/dispatch doctor       # hardware, dependencies, model cache, credentials
```

`bootstrap.sh` keeps all caches inside the repository (`.cache/`) and does not
download Kokoro weights. To fetch the 283 MB 4-bit Kokoro model:

```zsh
./bin/dispatch providers install kokoro --allow-download
```

The model and voice licences are documented in
[TECHNOLOGY-EVALUATION.md](TECHNOLOGY-EVALUATION.md) and
[LICENSING.md](LICENSING.md). Nothing is downloaded automatically, and paid
providers are refused above a configurable cost guard.

## Your first audition

```zsh
# The canonical short script, two Kokoro voices
./bin/dispatch audition generate --script short --provider kokoro

# A blind comparison against the Edge baseline
./bin/dispatch audition generate --script short --provider edge --blind

# Open the accessible listening lab
./bin/dispatch audition serve        # http://127.0.0.1:8765/
```

Listen to the complete read and to individual exchanges, rate eight dimensions
per recording, reveal the provider only after rating, approve a voice pairing,
and export JSON/CSV. Ratings live in `auditions/ratings.jsonl` and are never
merged with automated metrics.

```zsh
./bin/dispatch audition list
./bin/dispatch audition export --format csv --out ratings.csv
./bin/dispatch providers inspect kokoro --voices
```

## Generate the pilot

The data is already cached in the repository's local cache after the first run:

```zsh
./bin/dispatch data fetch --days 14
./bin/dispatch stories generate --end 2026-11-26 --days 7   # ranked candidates
./bin/dispatch episode draft --end 2026-11-26 --days 7      # evidence + script + claims
./bin/dispatch episode validate episodes/2026-11-26
./bin/dispatch audio generate episodes/2026-11-26           # Kokoro + mastering + captions
./bin/dispatch storyboard generate episodes/2026-11-26
./bin/dispatch render preview episodes/2026-11-26           # 720p
./bin/dispatch render final episodes/2026-11-26             # 1080p captioned
```

Open the review dashboard:

```zsh
./bin/dispatch audition serve
# http://127.0.0.1:8765/dashboard
```

The dashboard shows coverage, claims, evidence links, audio, video, resource
measurements and a human review form. It does **not** publish anything.

### What exists in `episodes/2026-11-26/`

```
episode.json          canonical, versioned specification
evidence.json         weekly evidence + coverage + limitations
claims.json           11 claims: 7 machine-verified numbers, 4 interpretations awaiting human review
script.md/.json       derived dialogue
review.json           approvals (currently empty)
audio/                master.wav, dialogue.mp3, speaker tracks, timings, metadata
scenes/               storyboard.json, animation.json
captions/             episode.vtt, episode.srt, cues.json
transcript/           index.html, transcript.txt
video/                preview.mp4, episode-captioned.mp4, episode-1080p.mp4
resources.json        measured wall time; energy marked unavailable
provenance.json       report URLs, SHA-256 hashes, licences, disclosure
```

## Measured on this machine

MacBook Air, Apple M2, 16 GB, macOS 27.

| Stage | Measurement |
| --- | --- |
| Kokoro 4-bit, warm | 87.7 s audio in ~12 s (RTF ≈ 0.14), peak memory ≈ 1.3 GB |
| First synthesis (cold) | ~24 s including model/pipeline load |
| One changed line | 2 of 19 turns regenerated; 17 cache hits |
| Audio master | 48 kHz stereo, −16.9 LUFS, −4.5 dBTP, 0 clipped samples |
| 720p preview | 2,106 frames in 79 s; 5.7 MB |
| 1080p captioned | 2,106 frames in 111 s; 8.2 MB |
| 1080p clean | 2,106 frames in 110 s; 8.0 MB |
| Cost | $0 for the local pilot; provider costs are estimates, never invoices |
| Energy | **not measured**; no kWh or carbon figure is claimed |

These numbers are recorded per stage in `resources.json`. The 30-minute active
human production target has **not** been measured and is not claimed.

## Repository map

```
dispatch/            Python package and CLI
  providers/         capability registry + adapters (Kokoro, Edge, cloud, mock, recorded)
  data/              read-only Daily DAP adapter, aggregation, story ranking
  editorial/         dialogue writer, linter, claim verification, episode assembly
  audio/             dialogue stitching, mastering, captions, codec helpers
  render/            storyboard, animation cues, HTML/SVG stage, video renderer
  server.py          local audition + dashboard server
  dashboard.py       server-rendered dashboard HTML (HTMX fragments)
  mcp_server.py      optional read-only MCP server
content/             audition scripts, host profiles, pronunciation policy
assets/characters/   layered SVG rigs
web/                 accessible audition UI, dashboard, render stage
episodes/            canonical episode artifacts
auditions/           generated auditions (media git-ignored)
tests/               fixtures, unit tests, Playwright/axe accessibility tests
docs/research/       technology research notes
```

## Documentation

| Document | What it covers |
| --- | --- |
| [ARCHITECTURE.md](ARCHITECTURE.md) | components, data flow, invariants, extension points |
| [TECHNOLOGY-EVALUATION.md](TECHNOLOGY-EVALUATION.md) | engines, licences, renderer, energy options, decisions |
| [AUDIO-QUALITY.md](AUDIO-QUALITY.md) | listening standard, mastering targets, QA |
| [EDITORIAL-GUIDELINES.md](EDITORIAL-GUIDELINES.md) | voice, structure, claims, forbidden moves |
| [DATA-SOURCES.md](DATA-SOURCES.md) | Daily DAP semantics, gaps, analytics.usa.gov |
| [EVIDENCE-MODEL.md](EVIDENCE-MODEL.md) | counts vs inferences, coverage, confidence |
| [ACCESSIBILITY.md](ACCESSIBILITY.md) | WCAG 2.2 AA, captions, transcripts, testing |
| [ANIMATION.md](ANIMATION.md) | rigs, visemes, scene rules, reduced motion |
| [RESOURCES.md](RESOURCES.md) · [SUSTAINABILITY.md](SUSTAINABILITY.md) | measurement, caching, energy honesty |
| [SECURITY.md](SECURITY.md) | local server, credentials, untrusted data |
| [LICENSING.md](LICENSING.md) | code, weights, voices, characters, music, data |
| [ROADMAP.md](ROADMAP.md) · [HANDOFF.md](HANDOFF.md) | what is next, what a successor needs |
| [AGENTS.md](AGENTS.md) | rules for future coding agents |
| [CONTRIBUTING.md](CONTRIBUTING.md) | how to contribute without breaking evidence |

## Current limitations

- **Human listening is pending.** The audio has been measured and captioned but
  not approved. Four interpretation claims also await editorial review. The dashboard and `review.json` are where that decision belongs.
- **Word timings are estimated**, not aligned. Kokoro returns no timestamps;
  captions correctly declare `timing_source: estimated`.
- **Visemes are stylised**, derived from word timings and spelling. There is no
  phoneme-accurate lip sync, and the characters are illustrations, not simulated
  humans.
- **One local engine is wired.** Pocket TTS is the leading next candidate; Dia,
  CSM and Chatterbox are declared but not implemented (licensing/size reasons).
- **One episode exists.** It covers a seven-day window with 100% of requested
  days present, but every day is marked partial by the source.
- **The published Daily DAP report does not expose per-URL page weight.**
  Aggregate page-weight claims are therefore excluded from the pilot.
- **Automated scans cannot establish WCAG or Section 508 conformance**, and the
  episode says so.

## Contributing

Start with [CONTRIBUTING.md](CONTRIBUTING.md) and [AGENTS.md](AGENTS.md). The
short version: do not manufacture a regression, do not present missing data as a
pass, do not commit media or model weights, and run `pytest` before proposing a
change. The project is intended to be AGPL-3.0-or-later for code and CC BY-SA
4.0 for original documentation and character assets, subject to compatibility
review.
