# Technology notes — The Weekly Dispatch

Research date: 2026-11-27. Target host: MacBook Air `Mac14,2` (Apple M2, 16 GB), macOS 27.2.1,
~4.2 GB free on `/` (verified with `df -h /`). Python core is 3.12 (`.venv` is 3.12.13;
system `python3` is 3.14.5 — do not use it).

Method: primary sources only (GitHub repo metadata/licence files via the GitHub API, HF model
API and model cards, vendor pricing/ToS pages, Apple/MS docs). No packages installed, no models
downloaded. Where a number comes from a single command run on this machine it is marked
**local check**. Where a claim is only the vendor's own marketing it is marked *(vendor claim)*.

---

## TL;DR recommendations

| Slot | Recommendation | Why (short) |
| --- | --- | --- |
| **(a) Local engine** | **Kyutai Pocket TTS** (default English model, 236 MB) with **Kokoro-82M via `mlx-audio`** as the second voice/audition path | Pocket TTS: MIT code + CC-BY-4.0 weights, 236 MB default checkpoint, CPU-only, ~200 ms first chunk, actively released (v4.0.1, 2026-10-21). Kokoro is Apache-2.0 code+weights but the `kokoro` package froze at 0.9.4 (2025-04) and upstream has not committed since 2025-08-06. Both are single-speaker; neither emits word/viseme timings. |
| **(b) Optional remote engine** | **Azure Speech** for timed/premium VO; **ElevenLabs Starter ($6/mo)** only as an audition/escape hatch | Azure is the only option here with first-class word-boundary **and** viseme/blend-shape events, a real macOS arm64 wheel, and usage-based pricing ($15/1M chars). ElevenLabs needs a paid plan for commercial use *and* per-clone consent attestation. OpenAI TTS is cheap but has no timing data and its model page is labelled **Deprecated**. |
| **(c) Renderer** | **Python → HTML/CSS/SVG scene + Playwright Chromium frame capture → FFmpeg** | No React, no Node build, no per-seat licence. Remotion's licence is entity-based (free only for individuals / ≤3-employee orgs) and forbids relicensing its code, which is incompatible with shipping this AGPL-3.0 repo to other organisations. |
| **(d) Energy measurement** | **Two-tier, provenance-labelled**: `powermetrics` (opt-in, needs root) when available; otherwise CodeCarbon's documented TDP×load fallback — and always label which one produced the number | On Apple Silicon CodeCarbon *prefers* TDP×load whenever `psutil` is importable, and its fallback deviated from hardware counters by **−60 % to +190 %** on the Intel machines it profiled. `powermetrics` itself prints that its power values are estimates. |

Consequence for scope: **do not** plan on Dia or CSM as the local engine — their weight files
alone (6.4 GB and 6.2 GB) exceed the free disk budget, and CSM's README requires a CUDA GPU.
Chatterbox is rejected for a different reason: it is retired.

---

## 1. Speech engines

### 1.1 Local / open-weight

| Engine | Code licence | Weights licence | Apple Silicon | Size on disk | Timestamps | Dialogue-native | Status | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) | Apache-2.0 ([repo](https://github.com/hexgrad/kokoro)) | Apache-2.0 | MLX via `mlx-audio`; MPS fallback env var; CPU | 327 MB single ckpt (repo 363 MB) | **No** — pipeline yields `(graphemes, phonemes, audio)` only | No (one voice per call; 54 voices) | Code frozen: `kokoro` 0.9.4 (2025-04-05), last commit 2025-08-06 | Best size/quality-per-MB; treat as *finished*, not *supported* |
| [Pocket TTS](https://github.com/kyutai-labs/pocket-tts) | MIT | **CC-BY-4.0** ([model](https://huggingface.co/kyutai/pocket-tts)) | CPU-first (no GPU needed); also browser/WASM | 236 MB default EN; 1.3 GB for 24-layer EN; HF repo is 18 GB if you clone everything | **Not documented** (streaming chunks, no alignment API found) | No (single speaker + voice cloning) | Very active: v4.0.1 2026-10-21, commit 2026-11-27 | **Primary local engine.** Vendor claims 100 M params, ~6× realtime on an M4, 2 cores, ~200 ms first chunk *(vendor claim)* |
| [Chatterbox](https://github.com/resemble-ai/chatterbox) | MIT | MIT | Torch MPS/CPU; Nano targets CPU | HF repo 13.9 GB (many variants); Turbo 350 M / Nano 110 M params | No | No (cloning; Turbo has paralinguistic tags) | **RETIRED**: README banner, Aug 2026 — "no longer maintained", archive only | Reject for new work: no fixes, no support |
| [Dia 1.6B](https://huggingface.co/nari-labs/Dia-1.6B) | Apache-2.0 | Apache-2.0 | CPU possible, impractical | 6.4 GB weights | No | **Yes** — `[S1]`/`[S2]` tags, one-pass dialogue | Semi-dormant: last commit 2025-11-19 (README pointing at Dia2) | Not viable on 6 GB free disk |
| [Dia2](https://github.com/nari-labs/dia2) | Apache-2.0 | Apache-2.0 (Dia2-2B) | README requires CUDA 12.8 | 1 B / 2 B ckpts | No | Yes | Active-ish (2025-11-29) | Research-grade; CUDA-first |
| [CSM-1B](https://github.com/SesameAILabs/csm) | Apache-2.0 | Apache-2.0, **gated** (`gated: auto`) | README: "A CUDA-compatible GPU"; code has an MPS branch | 6.2 GB + gated Llama-3.2-1B backbone | No | **Yes** — per-speaker context segments | Dormant: last commit 2025-05-27 | Reject: size + GPU requirement + licence stacking (below) |
| [mlx-audio](https://github.com/Blaizzy/mlx-audio) (→ [Neywa-Labs/mlx-audio](https://github.com/Neywa-Labs/mlx-audio)) | MIT | n/a (runner) | Native MLX/Metal | n/a | Per-model only | n/a | Active: PyPI 0.6.8 (2026-11-23) | **Use it as the MLX runtime**, not as "an engine" |

Notes and gotchas:

- **Kokoro** is Apache-2.0 for code *and* weights, and the model card explicitly welcomes
  commercial deployment. But `pip install kokoro` pins `requires_python <3.13` and last shipped
  2025-04-05, and the repo's last commit is 2025-08-06 — there is no maintainer activity to rely
  on. Voice *provenance* is not documented in [VOICES.md](https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md)
  (it lists voices, not their source datasets) — see Open questions.
- **Pocket TTS voice licences are mixed and this is the real trap.** The
  [voices repo](https://huggingface.co/kyutai/tts-voices) states: `voice-donations/` are CC0,
  `vctk/` is CC-BY-4.0, and **`expresso/` is CC-BY-NC-4.0 — "Non-commercial use only"**. Any
  voice whose file path starts `expresso/` (e.g. `cosette`) must be excluded from a commercially
  licensed dispatch, or the whole episode inherits a non-commercial restriction.
- **Chatterbox being retired is the single most important status fact here** — most blog posts
  and comparison tables still describe it as a live SoTA option.
- **CSM licence stacking**: the weights are Apache-2.0, but the architecture is a Llama-3.2-1B
  backbone and the README tells you to request access to
  [meta-llama/Llama-3.2-1B](https://huggingface.co/meta-llama/Llama-3.2-1B) (gated, Llama 3.2
  Community Licence with its own acceptable-use and scale clauses). Treat "Apache-2.0 CSM" as
  unverified for commercial use until someone reads both licences together.
- **`mlx-audio` moved**: `api.github.com/repos/Blaizzy/mlx-audio` returns HTTP 301 to
  `Neywa-Labs/mlx-audio`; the README still points at `Blaizzy/mlx-audio` URLs. Pin the PyPI name
  (`mlx-audio`), not the old GitHub path.
- Also seen, judged not worth adopting now: [KittenTTS](https://github.com/KittenML/KittenTTS)
  (Apache-2.0, CPU, active; PyPI `kittentts` 0.1.3 is from 2025-08), and
  [VibeVoice](https://github.com/microsoft/VibeVoice) (MIT, active) — both unmeasured here.
  [Piper](https://github.com/rhasspy/piper) is **archived** (Aug 2025) although a `piper-tts`
  1.8.0 wheel with `macosx_11_0_arm64` appeared on PyPI 2026-09-04; provenance of that release
  was not verified.

### 1.2 Remote / hosted

| Provider | Code/terms licence | Apple Silicon | Cost (verified) | Timestamps / visemes | Commercial constraints | Verdict |
| --- | --- | --- | --- | --- | --- | --- |
| [Azure Speech](https://azure.microsoft.com/en-us/pricing/details/cognitive-services/speech-services/) | Proprietary service **and** proprietary SDK (PyPI classifiers it "Other/Proprietary License") | `macosx_11_0_arm64` wheel ([PyPI 1.53.1](https://pypi.org/project/azure-cognitiveservices-speech/)) | $15 / 1 M chars neural; $24 personal voice; $48 CNV HD; 0.5 M chars/mo free | **Word boundary + viseme events** ([docs](https://learn.microsoft.com/en-us/azure/ai-services/speech-service/how-to-speech-synthesis-viseme)): 55 blend shapes @ 60 fps; SVG viseme only `en-US` | Standard neural voices: commercial use under Azure terms. Custom/Personal voice need approval + consent | **Best timed/premium option**; only one with visemes |
| [ElevenLabs](https://elevenlabs.io/pricing) | Proprietary; [ToS](https://elevenlabs.io/terms-of-use) | n/a (HTTP) | Free $0 (10 k credits); Starter $6/mo; Creator $22/mo; Pro $99; Scale $299; Business $990 | Character-level alignment via [`/with-timestamps`](https://elevenlabs.io/docs/api-reference/text-to-speech/convert-with-timestamps) | **Free tier is non-commercial only**; paid tier grants commercial use. Cloning requires attesting "you have the right and consent" ([docs](https://elevenlabs.io/docs/product-guides/voices/voice-cloning/instant-voice-cloning)); PVC also needs verification | Good quality/voice control; **not** free, and clone consent is on you |
| [OpenAI TTS](https://developers.openai.com/api/docs/models/gpt-4o-mini-tts) | Proprietary | n/a (HTTP) | `gpt-4o-mini-tts`: $0.60 / 1 M text tokens + $12.00 / 1 M audio tokens | **None** — audio out only | Preset voices only; no cloning | Cheapest per minute, but **model page is labelled "Deprecated"** with deprecated snapshots — pin a snapshot, expect churn |
| [edge-tts](https://github.com/rany2/edge-tts) | **LGPLv3** (whole repo) except `srt_composer.py` (MIT) | pure Python | $0 | **Word boundaries → SRT** (`--write-subtitles`) | **Undocumented Edge endpoint, no contract**: Microsoft answers that commercial use without an Azure subscription "could be a violation of our terms of service" ([MS Q&A](https://learn.microsoft.com/en-us/answers/questions/2088770/are-opensource-edge-tts-free-for-commercial-use)) | Great for auditions/prototypes, **unacceptable as a shipping dependency** |

Notes:

- Azure prices above were read from the Azure **Retail Prices API** (`prices.azure.com`,
  `S1 Neural Text To Speech Characters = $15.00 / 1M`, `CNV Neural HD = $48.00`,
  `Text to Speech - Personal Voice Characters = $24.00`) because the marketing pricing page renders
  prices client-side as `$-`. The marketing page confirms the **0.5 M free chars/month** tier.
- OpenAI: the pricing figures are token-billed, and OpenAI publishes no per-character or
  per-minute rate — any "$X per minute" figure you see elsewhere is a derived estimate.
- ElevenLabs **MCP server** exists and is official: [elevenlabs/elevenlabs-mcp](https://github.com/elevenlabs/elevenlabs-mcp),
  MIT, 1.5 k stars, last push 2026-08-20. It is a convenience wrapper over the same paid API, not
  an alternative licensing path. No equivalent official MCP exists for Azure/OpenAI TTS.
- **Quality verdicts** (judgement, not measurement): Pocket TTS and Kokoro are both clearly
  "good enough for a news read" at their size; ElevenLabs/Azure neural remain audibly ahead on
  prosody and long-form stability. I did not run a controlled listening test and did not verify
  any 2026 arena ranking — see Open questions.

---

## 2. Animation and rendering

| Option | Licence | Apple Silicon | What it gives you | Verdict |
| --- | --- | --- | --- | --- |
| [Remotion](https://github.com/remotion-dev/remotion) | Source-available custom licence ([LICENSE.md](https://github.com/remotion-dev/remotion/blob/main/LICENSE.md)) — **not** OSI open source | Node/Chromium | React components → video, deterministic frame render | Rejected: React (excluded by design), entity-based licence, no relicensing |
| [Playwright](https://github.com/microsoft/playwright) + Chromium | Apache-2.0 (Playwright), BSD-style (Chromium) | arm64 native | Headless page → `page.screenshot()` per frame → FFmpeg | **Recommended** |
| [Rhubarb Lip Sync](https://github.com/DanielSWolf/rhubarb-lip-sync) | MIT (all deps permissive) | **x86_64 only** (see below) | Audio → 6–9 mouth shapes, TSV/XML/JSON/DAT | Use for visemes only if you accept Rosetta |
| [Blender](https://projects.blender.org/blender/blender/raw/branch/main/README.md) | GPL ("as a whole … Version 3") | arm64 native | Full 3D/2D scene render, EEVEE/Cycles | Overkill + heavy; GPL only matters if you *ship* Blender |
| [OpenToonz](https://github.com/opentoonz/opentoonz) | BSD-3-Clause | macOS builds exist; arm64 support not verified | 2D animation suite; understands Rhubarb's Preston Blair names | GUI-first, not headless-friendly; skip |
| [Lottie](https://github.com/airbnb/lottie-web) | Players: lottie-web **MIT**, lottie-ios / lottie-android **Apache-2.0** | n/a (JSON) | Vector animation as JSON; render via lottie-web in Chromium | Good *output format* for the web page; not a renderer |
| [FFmpeg](https://www.ffmpeg.org/legal.html) | **LGPL-2.1+** by default; **GPL** if built with `--enable-gpl` (e.g. libx264) | arm64 (Homebrew) | Encode/capture | Fine as a **subprocess**; see licence note |

### Remotion: the numbers, and what a non-Remotion path looks like

- Free licence covers: individuals, non-profits, and **for-profit organisations with up to
  3 employees**. Everyone else needs a Company Licence.
- Published company pricing ([remotion.dev/docs/license/pricing](https://www.remotion.dev/docs/license/pricing)):
  **Remotion for Automators $0.01/render with a $100/month minimum**; **Remotion for Creators
  $25/month/seat**; Enterprise **from $500/month**.
- The licence forbids copying/modifying Remotion code "for the purpose of selling, renting,
  licensing, relicensing, or sublicensing your own derivative". An AGPL-3.0 project cannot
  redistribute Remotion code, and the free tier is tied to *who you are*, not to the licence of
  your repo — so "it's free because our project is open source" is wrong.
- **Non-Remotion path (recommended)**: a Python scene compiler emits one HTML page per scene
  (CSS/SVG/Canvas, pure declarative animation driven by a `seek(t)` JS function), Playwright opens
  it headlessly at a fixed viewport, calls `seek(frame/fps)` then `page.screenshot()`, and FFmpeg
  muxes PNGs + the WAV track. Optional Lottie JSON for vector assets, rendered by lottie-web
  inside the same page.

### Playwright/Chromium frame capture — limitations

- `page.screenshot({ animations: "disabled" })` *fast-forwards finite animations* and cancels
  infinite ones ([API docs](https://playwright.dev/docs/api/class-page#page-screenshot)); default
  is `"allow"`. So you must drive animation yourself (`seek()`) and never let CSS transitions
  own the timeline.
- No audio clock: frame *n* is whatever you requested, so audio/video sync must be computed, not
  recorded. Rendering is offline; expect ~10–100 ms per screenshot depending on scene complexity
  and compositing — budget minutes, not seconds, per minute of video.
- Headless Chromium uses SwiftShader for WebGL by default (slow, and GPU-dependent effects can
  differ from the visible browser). Fonts, subpixel AA and colour profiles vary by machine, so
  frames are only reproducible per-host unless you pin a font bundle and `deviceScaleFactor`.
- Video recording built into Playwright writes WebM via its bundled FFmpeg; that path gives you
  no per-frame control, so use screenshots for the master render.
- Disk: PNG frames at 1920×1080 are typically a few hundred KB each (scene-dependent); 30 fps ×
  3 min ≈ 5,400 frames. Render to a scratch dir, encode incrementally (or pipe PNGs to FFmpeg
  stdin) — do **not** keep every frame given the ~4 GB free.

### Rhubarb Lip Sync specifics

- Licence **MIT**, and the repo's own summary adds: lip-sync data produced from *your* audio
  belongs to you alone, so shipping the resulting animation needs no attribution.
- Latest release **v1.14.0 (2025-04-03)**; assets are `macOS.zip` (86.9 MB), `Windows.zip`,
  `Linux.zip`. CI builds macOS on `macos-13` — an **Intel** runner — and there is no arm64 job, so
  the shipped macOS binary is x86_64 and needs Rosetta 2. No arm64 build was found.
- Input: **WAV or Ogg Vorbis**, plus optional dialog text (improves accuracy). Output: `tsv`
  (default), `xml`, `json`, `dat`; 6 basic + 3 extended mouth shapes; `-r pocketSphinx` (English
  only) or `-r phonetic` (language-independent, less precise); `--machineReadable` emits JSON
  status on stderr; `--quiet` for batch.
- **macOS 27 risk**: press coverage says macOS 27 is the last release with Rosetta 2 and that it
  is not carried forward
  ([MacRumors](https://www.macrumors.com/2026/06/10/macos-golden-gate-last-to-support-intel-apps/),
  [MacObserver](https://www.macobserver.com/news/macos-27-golden-gate-drops-intel-macs-rosetta/)),
  but a second MacObserver piece reports Apple's own pages contradicting each other on whether
  Rosetta persists through 27 or ends at 26. **Unresolved** — so a Rhubarb dependency is a
  platform bet, not a safe default.

### Embedded licence notes (FFmpeg / Blender)

- FFmpeg: LGPL-2.1+ unless built with `--enable-gpl` (libx264 and friends) or `--enable-nonfree`;
  FFmpeg is explicitly **not** available under proprietary terms. Their own compliance checklist
  wants dynamic linking + source availability *if you distribute binaries*. Homebrew's `ffmpeg`
  formula typically enables `--enable-gpl` (so: GPL build). Calling it as a **subprocess** from
  Python does not relicense this project; bundling the binary inside a distributed app would.
- Blender: GPL-3.0 "as a whole" per its README (the project historically said GPL-2.0-or-later —
  cite the README, not folklore). Rendered **output** is not GPL; shipping/augmenting the Blender
  binary is.

---

## 3. Resource measurement

### CodeCarbon

- Active and current: **v3.3.3, released 2026-11-22**, MIT, ~2 k stars, 137 open issues.
- Model: `Emissions (kgCO₂eq) = Σ(power × Δt × PUE) × carbon_intensity`, sampling every
  `measure_power_secs` (default 15 s).
- Boundary, stated by the docs: CPU, GPU and RAM only. **Excluded**: disk I/O, network transfer,
  displays, cooling, PSU/datacentre overhead (unless you set PUE), and embodied emissions.
- **Apple Silicon reality (the important part)**. The documented backend priority is:
  macOS+Apple Silicon+`psutil` present → **`cpu_load` (TDP × utilisation)**;
  macOS+Apple Silicon+no `psutil`+powermetrics → **`powermetrics`**. Since `psutil` is a
  CodeCarbon dependency, a normal install on this laptop lands on the *estimate*, not the sensor.
  To use powermetrics you must bypass that ordering, and the powermetrics path shells out to
  `sudo powermetrics --samplers cpu_power …`, i.e. it needs non-interactive sudo.
- The estimate is coarse: `codecarbon/data/hardware/cpu_power.csv` contains `Apple M2,22` (watts TDP)
  — a single number for the whole SoC, multiplied by CPU load.
- Documented accuracy: in machine mode the TDP×load estimate deviated from RAPL by **−60 % to
  +190 %** across load points on the Intel machines profiled; process mode is "uncharacterised";
  and the macOS powermetrics backend is listed as **"Not yet measured against an external
  reference"**. Apple Silicon GPU/ANE power is *not counted* (no NVML/AMDSMI equivalent).
- Practical read: CodeCarbon is a *consistent relative* signal (same machine, same backend,
  same run length) and a *poor absolute* one.

### macOS power measurement options

| Path | Privilege | What you get | Caveat |
| --- | --- | --- | --- |
| `powermetrics` | **root required** (verified: `powermetrics must be invoked as the superuser`) | Per-subsystem CPU/GPU/ANE power estimates, per-process energy, sample intervals ≥ 1 ms | Its own help text: "Average power values … are estimated and may be inaccurate — hence they should not be used for any comparison between devices" |
| `pmset -g` / `pmset -g log` | user | Power source, battery %, charge state, sleep/wake history | No instantaneous system wattage |
| `ioreg -rn AppleSmartBattery` | user | `Voltage` (mV) × `Amperage` (mA) → whole-system draw; **local check**: `Voltage = 11718`, `Amperage = 650` today | Only on portables, and only meaningful on battery — on AC you see charge current, not system draw (this machine currently reports "AC Power, 47 %, charging") |
| `system_profiler SPPowerDataType` | user | Battery health/cycle count | Not an energy meter |

### Why API-based remote energy estimates are unreliable

- Providers do not publish per-request energy; tools like
  [EcoLogits](https://ecologits.ai/latest/) *model* it per provider from published model
  parameters and assumed hardware — it is an estimate layered on estimates.
- The datacentre side hides PUE, hardware generation, batching and scheduling; a token-count
  model cannot see whether your request ran on a nearly idle A100 or a busy H100.
- The network and client side (which for a 3-minute video is not negligible) is outside every
  such model.
- Therefore: remote calls in this project should record **what the provider reports** (characters,
  tokens, duration) and label energy as "modelled", never as "measured".

### CLEER and SCI — what can honestly be mapped

- **SCI** is a real standard: ISO/IEC **21031:2024**, `SCI = ((E × I) + M) / R`, an *intensity*
  (per functional unit), not a footprint
  ([Green Software Foundation](https://greensoftware.foundation/standards/sci/)).
- **CLEER** (Closed-model Latent Energy Estimation Range) is the Sustainable AI Group's
  methodology for estimating energy of *closed* models from token counts and published testing —
  again a modelled estimate, aimed at enterprise AI spend, not at local rendering
  ([GSF interview](https://greensoftware.foundation/articles/shifting-ais-trajectorymeet-boris-gamazaychikov-of-sustainable-ai-group/)).
- Honest mapping for this project: you can compute an **estimated** SCI-like intensity per
  published episode (`gCO₂e per episode-minute`) from measured local energy + a *modelled* grid
  intensity constant, and you must publish the denominators, the backend used, and the
  excluded terms. You cannot claim "SCI compliant", cannot claim measured remote emissions, and
  must not present the number as comparable across machines (Apple's own powermetrics warning).

---

## 4. Daily DAP

### What analytics.usa.gov / the DAP API provides

- The DAP API is **v2** at `https://api.gsa.gov/analytics/dap`, requires an `x-api-key` header,
  and is explicitly **in BETA**: "breaking changes may be made without warning"
  ([GSA docs](https://github.com/GSA/open-gsa-redesign/blob/master/_apidocs/dap.md)).
- Shapes: `/v2/reports/<report>/data`, `/v2/agencies/<agency>/reports/<report>/data`,
  `/v2/domain/<domain>/reports/<report>/data`. Params: `after`, `before`, `limit` (default 1000,
  **max 10 000**), `page`.
- Reports available: `download`, `traffic-source`, `device-model`, `domain`, `site`,
  `second-level-domain`, `language`, `os-browser`, `windows-browser`, `browser`, `os`, `windows`,
  `device` (plus `ie`/`windows-ie`, documented as v1.1-only while the examples link to v2.0.0 —
  a doc inconsistency worth coding defensively around).
- Semantics you must not paper over:
  - Report scope is limited to sites with **≥ 50 visits** in the period, and GSA states the data
    "may be subject to sampling and should not be relied upon for 100% accuracy".
  - The API is a *visitor/aggregate* surface. GSA's definitions page labels the underlying DAP
    metric as GA4 **`screenPageViews`** ("Total Views", "Top hostnames … Metric: screen page
    views") — [analytics.usa.gov/definitions](https://analytics.usa.gov/definitions) — while the
    v2 API doc describes the `site` report as "the count of visitors for each hostname". Those
    two statements do not agree.
  - **There is no per-URL page-load report in the documented v2 list**, and the legacy static
    feeds are gone: **local check** — `https://analytics.usa.gov/data/live/all-pages-24h.json` and
    `top-1000-7-days.json` return S3 `AccessDenied` (403); only `data/live/realtime.json` still
    answers (GA4 `activeUsers` + `screenPageViews`).
  - Rate limiting is api.data.gov's standard per-key quota (GSA's own docs point at the
    api.data.gov developer manual); treat 1 000 req/hour as the planning number and back off on 429.
    This was **not** verified by exhausting a key.

### What Daily DAP actually publishes (local evidence, `build/tmp/*` + repo tree)

- `docs/reports/daily/YYYY-MM-DD/` with `report.json`, `axe-findings.json`,
  `lighthouse-history.csv`, plus monthly `docs/reports/archive/YYYY-MM-DD.zip`, and
  `docs/reports/history.json` (`lookback_days: 31`).
- `report.json` today has **24** top-level keys (`run_date`, `run_id`, `url_limit`, `url_counts`,
  `aggregate_scores`, `estimated_impact`, `fpc_exclusion`, `performance_impact`,
  `source_data_date`, `top_urls`, `tech_summary`, `code_quality_summary`, `readability_summary`,
  `webpagetest_summary`, `environmental_conditions`, `trend_window_days`, `history_series`,
  `generated_at`, `report_status`, `slow_risk_summary`, `warning_events`, `scan_diagnostics`,
  `scan_mode`, `scanner_notes`).
- **Schema evolution is real and undated**: the same file on 2026-03-10 had **17** keys;
  `code_quality_summary`, `fpc_exclusion`, `performance_impact`, `readability_summary`,
  `tech_summary` and `webpagetest_summary` appear by 2026-06-01. **No `schema_version` field
  exists in any report** — the repo instead keeps a JSON Schema contract at
  `kitty-specs/002-daily-dap-quality-benchmarking/contracts/daily-report.schema.json` whose
  `required` list is only 8 fields and does not mention `report_status`, `scan_diagnostics` or
  `warning_events`.
- **Partial scans are the norm, not the exception**: of four sampled days, three have
  `report_status: "partial"` (e.g. 2026-11-27: 99 processed / 90 succeeded / 9 failed;
  2026-06-01: 100 / 82 / 18). Failed URLs carry `scan_status: "failed"` and a `failure_reason`
  (`all_scores_zero`, `timeout`), and `scan_diagnostics` counts timeouts/retries.
- **Missing days are structural**: 225 daily directories exist between 2026-02-22 and 2026-11-27,
  i.e. **54 dates have no report**, including a **49-day gap (2026-07-28 → 2026-09-14)** and
  isolated holes (2026-05-26, 2026-10-13, 2026-11-10/11, 2026-11-16).
- Data-window fields: `source_data_date` can lag `run_date` (2026-11-26 → source 2026-11-24) and
  `warning_events` explains it (`target_source_date_unavailable`). `trend_window_days: 31`
  matches `history.json`'s `lookback_days`.
- DAP's own aggregation is **JavaScript** (`src/aggregation/history-series.js`,
  `src/publish/build-history-index.js`), and it pulls from
  `https://api.gsa.gov/analytics/dap/v2.0.0/reports/site/data` (`src/config/prevalence.yaml`),
  falling back to the latest available source date when the requested one is missing.

### What a read-only adapter must handle

1. **Discover by listing**, not by assuming a contiguous series: iterate `history.json` entries
   *and* verify each `report_path` exists; treat 404 as "no episode", not as an error.
2. **Never trust `report_status` alone**: `success` does not mean complete coverage (check
   `url_counts.failed`, `scan_diagnostics.timeout_count`, per-URL `failure_reason`), and `partial`
   does not mean unusable. Carry a confidence/provenance block into the script.
3. **Feature-detect, don't version-check**: no `schema_version` exists, so read optional keys with
   `.get()` and record which keys were present (that set is your de-facto schema fingerprint).
4. **Respect the lag**: `source_data_date` may precede `run_date` by 0–3 days; label the episode
   with both dates and never compare trends across different source dates without saying so.
5. **Reconcile the money quotes**: `aggregate_scores` (0–100) and `estimated_impact`
   (affected share %, FPC categories) are different units — do not put them in the same sentence
   without naming the unit, and note `pwa: 0` is a constant, not a regression.
6. **Archive zips are a fallback, not the source of truth** — they are monthly per-day zips; only
   use them when the raw directory is unavailable, and verify the SHA-256 in the artifact manifest
   when present.
7. **No API/MCP found**: the repo has no `mcp/` or HTTP server for its own reports; consumers read
   static files from GitHub Pages/raw. So the adapter is GitHub-raw + optional DAP API enrichment;
   a DAP MCP server was **not** found.

---

## Verified limitations (commonly claimed, but false or unproven)

1. **"Chatterbox is a maintained SoTA option."** False — README banner (Aug 2026): retired
   research, "no longer maintained", archive only, and Resemble no longer sells TTS at all.
2. **"Kyutai's voices are permissively licensed."** Overstated — the voices page marks `expresso/`
   as **CC-BY-NC-4.0, non-commercial only**; CC0 and CC-BY-4.0 apply to other folders only.
3. **"Kokoro gives word-level timestamps."** No — the pipeline returns
   `(graphemes, phonemes, audio)`; there is no alignment or viseme output.
4. **"`edge-tts` is GPL and therefore fine."** Two errors: the repo is **LGPLv3** (bar one MIT
   file), and the licence of the client says nothing about Microsoft's endpoint — MS states
   commercial use without Azure may breach their ToS.
5. **"CodeCarbon measures power on Apple Silicon."** It usually doesn't: with `psutil` installed
   it prefers a TDP×load *estimate*, and only the powermetrics path (needs passwordless sudo,
   CPU package only) is a measurement — one Apple itself says not to compare across devices.
6. **"Dia/CSM are usable on an M2 with 16 GB."** Unproven for our disk budget: 6.4 GB and 6.2 GB
   weight files vs ~4.2 GB free; CSM's README requires a CUDA GPU, and it is gated.
7. **"Remotion is open source / free for open-source projects."** It is source-available under an
   entity-based licence; free only for individuals, non-profits and ≤3-employee companies, and it
   forbids relicensing derivatives.
8. **"Blender's GPL infects rendered output."** False — the GPL covers the program; rendered frames
   are yours. The GPL matters when you redistribute the Blender binary.
9. **"Rhubarb ships an Apple Silicon binary."** No arm64 build found; macOS CI is Intel and the
   release zip is 86.9 MB of x86_64 tooling. Its viability on macOS 27 depends on Rosetta, which
   Apple's own pages reportedly disagree about.
10. **"The DAP API gives per-URL page loads."** Not in the documented v2 report list; the legacy
    `data/live/*.json` feeds now 403. Daily DAP's `page_load_count` comes from the `site` report,
    whose own doc says "visitors" while GSA's definitions say `screenPageViews`.
11. **"SCI gives you a carbon footprint."** SCI is an intensity score
    (`((E×I)+M)/R`), not an offsettable footprint; and this project can only feed it *estimated*
    `E` and a modelled `I`.
12. **"The Azure Speech SDK is MIT-licensed."** The service *and* the SDK are proprietary — the
    PyPI metadata classifiers the package as "Other/Proprietary License", so vendor SDK terms
    apply even in an otherwise AGPL-3.0 codebase.
13. **"The provider reports energy per API call."** None of Azure/ElevenLabs/OpenAI publish
    per-request energy; EcoLogits-style numbers are models, not measurements.

## Open questions / cannot verify

- **Kokoro voice provenance**: `VOICES.md` lists the 54 voices without source datasets or
  licences, so "Apache-2.0 weights ⇒ all voices commercially usable" is an assumption, not a fact.
- **CSM licence stacking**: Apache-2.0 weights over a gated Llama-3.2-1B backbone — whether the
  Llama Community Licence's acceptable-use/scale terms travel with CSM output is unresolved.
- **Rosetta on macOS 27**: two outlets, contradictory readings of Apple's pages; nothing on
  `developer.apple.com` was found to settle it. This decides whether Rhubarb is usable.
- **`page_load_count` semantics**: whether the `site` report's number is GA4 `screenPageViews`
  or unique visitors changes every per-episode traffic claim. GSA's two documents conflict.
- **DAP API rate limits**: api.data.gov's default per-key quota was not tested against a real key.
- **Quality rankings**: no controlled listening test was run here, and no 2026 arena/leaderboard
  numbers were verified — all "quality verdicts" above are editorial judgement plus vendor claims.
- **Pocket TTS timings**: no alignment/timestamp API was found in the README; the streaming design
  may still expose chunk boundaries that could be turned into coarse cues — unverified.
- **`mlx-audio` Kokoro path**: whether its Kokoro implementation exposes anything better than
  whole-segment audio was not verified beyond the README.
- **Piper's PyPI 1.8.0** (Sept 2026) provenance versus the archived `rhasspy/piper` repo.
- **Azure list-price accuracy**: figures came from the Retail Prices API for `centralus`/`Global`;
  the marketing page's per-unit prices are client-rendered and could not be read directly.
- **Whether Remotion's licence permits using it inside an AGPL project's test suite** — a legal
  question, not a technical one; flagged, not answered.

---

## Recommended initial implementation

Constraints honoured: Python core, **no React**, **no Docker**, M2/16 GB, ~4 GB free disk,
macOS 27.

**Speech.** Ship two local adapters behind one interface (`synthesize(text, voice, speed) -> wav +
spans`):

- Default: **Pocket TTS** (`pip install pocket-tts`, MIT) — download only the default English
  checkpoint (236 MB), never the 18 GB repo; allow-list CC0 and CC-BY-4.0 voices and hard-block
  any `expresso/` path with a clear error.
- Second: **Kokoro via `mlx-audio`** (327 MB) — there is already local evidence: `build/tmp/`
  holds `test_af_heart.wav` and `test_am_michael.wav` (~3 s each) and a `kokoro_test.log` that
  reaches `Creating new KokoroPipeline for language: a` after a non-fatal `uv` cache error. Audio
  exists; the log alone does not prove quality, so treat it as "wired up", not "evaluated".
- Timing: treat **segment boundaries** as the only trustworthy timestamps. Do not claim word-level
  sync. If the episode needs mouth shapes, either (a) call **Azure** and consume `WordBoundary` +
  `VisemeReceived`, or (b) run Rhubarb on the rendered WAV with `-r phonetic --machineReadable`
  and accept the Rosetta dependency behind an opt-in flag.
- Optional remote adapter: Azure (env-gated, cost-capped); ElevenLabs Starter only as a manual
  audition tool, never in the unattended path.

**Renderer.** One Python scene compiler → static HTML+CSS+SVG (or Lottie JSON via lottie-web) with
an explicit `window.seek(frame)`; Playwright (Apache-2.0) drives a pinned Chromium at a fixed
viewport and `deviceScaleFactor`, screenshots each frame, and FFmpeg (Homebrew, invoked as a
subprocess) encodes H.264 + the WAV. No Node build step, no composer, no per-seat licence, nothing
to un-bundle if the project is later redistributed. Keep frames out of git (already ignored) and
pipe PNGs rather than accumulating them.

**Energy.** Record per-stage wall time always; attempt `powermetrics` only when an explicit
`--measure-power` flag is passed *and* non-interactive sudo works, otherwise fall back to
CodeCarbon 3.3.3's documented TDP×load estimate. Persist `{backend, cpu_model, tdp_w, seconds,
kwh, grid_intensity_g_per_kwh, method: measured|estimated, exclusions[]}` with every run, print
the exclusions in the episode notes, and expose a SCI-*like* intensity (`gCO₂e per episode-minute`)
explicitly labelled an estimate. `DISPATCH_GRID_INTENSITY_G_PER_KWH=120` in `.env.example` is a
modelled constant — say so wherever the number is shown.

**DAP.** Read-only adapter over `docs/reports/` (raw.githubusercontent or GitHub Pages):
list `history.json`, verify each `report_path`, feature-detect keys, propagate
`report_status` + `scan_diagnostics` + `source_data_date` into the episode metadata, skip or
clearly caption missing days (54 holes including a 49-day gap), and never synthesise a trend
across a gap. Optional enrichment via the DAP API `site` report with a user-supplied key, cached
and rate-limited.

**Disk budget.** Pocket TTS 0.24 GB + Kokoro 0.33 GB + Chromium ~0.4 GB + FFmpeg ~0.1 GB ≈ 1.1 GB
— fits. Adding Dia (6.4 GB) or CSM (6.2 GB + 2.5 GB backbone) does not, and their GPU expectations
make them a poor fit regardless.
