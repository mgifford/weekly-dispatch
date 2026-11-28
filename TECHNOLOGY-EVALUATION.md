# Technology evaluation — The Weekly Dispatch

What this document is: the *decision* record for the four technology choices behind this
repository, written against the shipped code rather than against the original plan. The evidence
base is [docs/research/TECHNOLOGY-NOTES.md](docs/research/TECHNOLOGY-NOTES.md) (primary sources,
collected 2026-11-27); this file adds the measurements taken from this build.

Measured on: MacBook Air `Mac14,2` (Apple M2, 16 GB, macOS 27.2.1, ~4 GB free disk),
Python 3.12. Every number labelled **measured** is read from files in `episodes/2026-11-26/`
(`resources.json`, `video/render-metadata.json`, `audio/generation-metadata.json`). Nothing here is
estimated and presented as measured; where a number is the vendor's, it is marked *(vendor claim)*.

---

## 1. Decisions at a glance

| # | Decision | Chosen | Status in this build | Reversal cost |
| --- | --- | --- | --- | --- |
| 1 | Local speech | **Kokoro-82M, 4-bit, via `mlx-audio`** (283 MB, Apache-2.0) | Working, publishable, cached | Low — adapter interface is 1 class |
| 2 | Optional remote speech | **Azure REST** (audio only), ElevenLabs (character timings), OpenAI (cheap fallback), Edge TTS (baseline only) | Implemented, env-gated, uncalled in the shipped episode | Low |
| 3 | Renderer | **Python scene compiler → HTML/CSS/SVG → Playwright Chromium → FFmpeg/libx264** | Working, 5.66 MB 720p/24 fps master | Low — `render/video.py` is the only encoder |
| 4 | Energy measurement | **Not measured**; recorded as `null` with a stated method | Honest gap, by design | Medium — needs `sudo` policy decision |

Supporting choices: Daily DAP adapter is **read-only over published GitHub Pages** (§6); visemes are
**stylised and derived from estimated word timings** (§4), not phoneme-accurate.

---

## 2. Speech engines

### 2.1 Local engines compared

| Engine | Code licence | Weights licence | Apple Silicon | Weights on disk | Word timings | Dialogue-native | Maintenance | Used here |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) | Apache-2.0 | Apache-2.0 | MLX/Metal, CPU | **283 MB** (4-bit) | No — estimated | No | Frozen: `kokoro` 0.9.4 (2025-04), last commit 2025-08-06 | **Yes — default** |
| [Pocket TTS](https://github.com/kyutai-labs/pocket-tts) | MIT | **CC-BY-4.0** | CPU-first | **236 MB** default EN | Not documented | No | Very active (v4.0.1, 2026-10-21) | No — stub, `implemented=False` |
| [Chatterbox](https://github.com/resemble-ai/chatterbox) | MIT | MIT | Torch MPS/CPU | repo 13.9 GB (variants) | No | No | **Retired Aug 2026** | No — stub |
| [Dia 1.6B](https://huggingface.co/nari-labs/Dia-1.6B) | Apache-2.0 | Apache-2.0 | CPU impractical | **6.4 GB** | No | Yes (`[S1]/[S2]`) | Last commit 2025-11-19 | No — stub |
| [CSM-1B](https://github.com/SesameAILabs/csm) | Apache-2.0 | Apache-2.0, **gated** | README requires CUDA GPU | **6.2 GB** + gated Llama-3.2-1B | No | Yes | Dormant (2025-05-27) | No — stub |

### 2.2 Why Kokoro for *this* build

Stated plainly, because the honest answer is partly circumstantial:

1. **It was already working and cached.** The 4-bit MLX weights were on disk and had produced
   audio before the pipeline existed; re-litigating the engine would have cost days for an
   uncertain gain.
2. **The measured performance is comfortably sufficient.** Measured in this build:
   - cold pass: **24.0 s wall for 82.7 s of audio** (RTF ≈ 0.29 including model load, peak RSS
     2.08 GB);
   - warm pass: **12.3 s wall for 87.7 s of audio** (RTF ≈ 0.14, peak RSS 1.26 GB);
   - fully cached re-run: **0.058 s**.
   That last number matters more than the RTF: an 87.7 s episode re-renders its audio in
   ~60 ms, so iteration cost is dominated by video, not speech.
3. **Licence is unambiguous**: Apache-2.0 code *and* weights, no gating, no per-voice
   non-commercial trap, so `publishable=True` is defensible for a public episode.
4. **It is small enough to coexist** with Chromium + FFmpeg inside a ~4 GB disk budget.

What we gave up: Kokoro is single-speaker, has **no style/emotion control**, no seed, and **no word
or phoneme timestamps** — the model returns audio only
([provider constraints](dispatch/providers/kokoro_mlx.py)). Every caption and viseme in this build
therefore carries `timing_source: "estimated"`.

### 2.3 Why not Pocket TTS — and what would trigger the switch

Pocket TTS is the strongest *next* candidate and no stub should imply otherwise: MIT code,
CC-BY-4.0 weights, **236 MB** default English checkpoint, CPU-only, ~200 ms first chunk
*(vendor claim)*, actively released
([repo](https://github.com/kyutai-labs/pocket-tts), [model](https://huggingface.co/kyutai/pocket-tts)).

It is not the default because it is **not wired**: `dispatch/providers/experimental.py` returns
`implemented=False` with an actionable reason, and wiring it means implementing an adapter,
verifying per-voice licences, and re-measuring — not flipping a flag.

Switch to Pocket TTS when **any** of these becomes true:

| Trigger | Why it would win |
| --- | --- |
| Kokoro's frozen packaging breaks on a future Python/MLX (last release 2025-04-05) | Pocket TTS ships on 3.10–3.14 and is actively maintained |
| Episode length grows past ~5 minutes and prosody drift across 19+ turns becomes audible | Fresh, actively trained model vs a 2025 checkpoint |
| We need a second local timbre without a second 283 MB model | One 236 MB model + voice cloning |
| We need CPU-only rendering (no Metal, e.g. CI) | Pocket TTS is CPU-first by design |

**Blocking condition for the switch:** Kyutai's voice catalogue mixes licences — `voice-donations/`
is CC0, `vctk/` is CC-BY-4.0, and **`expresso/` is CC-BY-NC-4.0, non-commercial only**
([tts-voices](https://huggingface.co/kyutai/tts-voices)). Any Pocket TTS integration must
allow-list CC0/CC-BY voices and refuse `expresso/` paths, or the whole episode becomes
non-commercial.

### 2.4 Remote engines

| Provider | Access used | Licence reality | Cost (verified) | Timing data | Role here |
| --- | --- | --- | --- | --- | --- |
| [Azure Speech](https://azure.microsoft.com/en-us/pricing/details/cognitive-services/speech-services/) | **REST** (`api.cognitive.microsoft.com`), no SDK | Service **and SDK are proprietary** (PyPI classifier "Other/Proprietary License") | $15 / 1 M chars neural; $24 personal voice; 0.5 M free/mo | **Word boundary + viseme** via SDK/websocket only — REST path gets audio only | Premium/timed VO, opt-in |
| [ElevenLabs](https://elevenlabs.io/pricing) | REST `with-timestamps` | Proprietary; **Free tier is non-commercial** | Starter $6/mo for commercial use | Character-level alignment | Audition / timing reference |
| [OpenAI TTS](https://developers.openai.com/api/docs/models/gpt-4o-mini-tts) | REST `/v1/audio/speech` | Proprietary | $0.60/1 M text tokens + $12/1 M audio tokens | None | Cheap fallback, not shipping default |
| [Edge TTS](https://github.com/rany2/edge-tts) | undocumented Edge endpoint | Client is **LGPLv3**; endpoint has no contract | $0 | Word boundaries → SRT | **Baseline only, `publishable=False`** |

Two constraints worth restating because they are load-bearing:

- **Azure's best timing features are not reachable over REST.** Word boundaries and
  `VisemeReceived` need the SDK/websocket path
  ([viseme docs](https://learn.microsoft.com/en-us/azure/ai-services/speech-service/how-to-speech-synthesis-viseme);
  audio-only over REST is what `dispatch/providers/cloud.py` implements and documents). So "Azure
  gives us visemes" is only true after adding a second, proprietary-SDK integration.
- **Edge TTS is deliberately quarantined.** The adapter marks audio `publishable=False` with the
  reason "undocumented endpoint, unclear media rights"; Microsoft's own answer is that commercial
  use without an Azure subscription "could be a violation of our terms of service"
  ([MS Q&A](https://learn.microsoft.com/en-us/answers/questions/2088770/are-opensource-edge-tts-free-for-commercial-use)).
  It exists to compare quality, not to produce episodes.

---

## 3. Rendering

### 3.1 Remotion: why it is not here

| Fact | Consequence |
| --- | --- |
| Free licence covers individuals, non-profits, and for-profit orgs with **≤ 3 employees** ([LICENSE.md](https://github.com/remotion-dev/remotion/blob/main/LICENSE.md)) | Whether it is free depends on *who runs it*, not on our AGPL-3.0 licence |
| Company pricing: **$0.01/render + $100/mo minimum**, **$25/seat/mo**, Enterprise from **$500/mo** ([pricing](https://www.remotion.dev/docs/license/pricing)) | An open-source project cannot absorb a per-seat or per-render fee on behalf of its users |
| Licence forbids copying/modifying Remotion code to sell, rent or **relicense a derivative** | Incompatible with redistributing this repository under AGPL-3.0 |
| Requires React + a Node build | Violates the "no React" constraint outright |

The decisive point is not price — it is that **we could not ship Remotion inside an AGPL-3.0 repo**,
and the free tier is entity-scoped, so "it's free for open source" is simply false.

### 3.2 The non-Remotion path we actually built

`dispatch/render/storyboard.py` compiles the storyboard into a **self-contained HTML stage**
(`web/render/stage.css` + `stage.js`, inline SVG character rigs, no network fetches).
`stage.js` exposes `renderAt(ms)` as a *pure function of time* — no `setTimeout`, no
`requestAnimationFrame`, no `performance.now()` in the render path. `dispatch/render/video.py` then:

1. launches headless Chromium via Playwright (Apache-2.0) with `--hide-scrollbars
   --force-color-profile=srgb`, fixed viewport and `device_scale_factor=1`;
2. waits for `window.__ready` and `document.fonts.ready`;
3. per frame: `page.evaluate("(t) => window.renderAt(t)", ms)` then
   `page.screenshot(type="jpeg", quality=88, animations="disabled", caret="hide")`;
4. **streams JPEG bytes into FFmpeg stdin** (`-f image2pipe -vcodec mjpeg`) and encodes
   `libx264 -preset veryfast -crf 20 -pix_fmt yuv420p` + AAC 192 k.

Measured in this build (1280×720, 24 fps):

| Run | Frames | Video length | Render wall time | Output |
| --- | --- | --- | --- | --- |
| 12 s preview | 288 | 12.0 s | **14.4 s** (three runs: 14.36 / 14.43 / 15.31 s) | ~0.72–0.77 MB |
| Full episode | 2,106 | 87.73 s | **79.4 s** | **5,662,048 bytes**, MP4 + AAC |

So the renderer runs at **≈ 0.9× realtime** at 720p/24 fps on this M2, and the whole 87.7 s episode
is a 5.7 MB file — small enough to commit or publish as a preview. There is no intermediate PNG
directory, which matters on a machine with ~4 GB free.

### 3.3 Known limitations of this renderer

- **`animations="disabled"` does not give you mid-animation frames.** Playwright fast-forwards
  finite CSS animations and cancels infinite ones
  ([API](https://playwright.dev/docs/api/class-page#page-screenshot)); the stage must therefore own
  its timeline via `renderAt()` and not lean on CSS transitions for motion. That constraint is
  enforced by convention, not by a test.
- **No audio clock.** Frame *n* is whatever we asked for; A/V sync is computed from the master WAV's
  duration, not recorded. Drift would be silent if `renderAt()` were ever made non-deterministic.
- **Headless Chromium renders WebGL through SwiftShader** and font/AA output is host-dependent, so
  frames are reproducible per-machine, not bit-identical across machines. Fonts are bundled and
  `document.fonts.ready` is awaited, which reduces — but does not eliminate — the variance.
- **FFmpeg is a build dependency, not a Python one.** It is invoked as a subprocess (never linked),
  so its GPL build (Homebrew typically enables `x264`) does not relicense this codebase; bundling
  the binary with a distributed app *would* trigger the LGPL/GPL checklist
  ([FFmpeg legal](https://www.ffmpeg.org/legal.html)).
- **Licence note for FFmpeg output:** encoding with libx264 produces H.264 whose *patent* licensing
  is a separate question from FFmpeg's copyright licence; fine for this project's scale, worth a
  look before commercial distribution.

---

## 4. Why there is no Rhubarb integration

[Rhubarb Lip Sync](https://github.com/DanielSWolf/rhubarb-lip-sync) is MIT, produces 6–9 mouth
shapes, and its output belongs to you — genuinely attractive. It is not integrated because:

- **No arm64 macOS build was verified.** The macOS release asset (86.9 MB, v1.14.0, 2025-04-03) is
  produced on a `macos-13` CI runner, i.e. x86_64, and there is no arm64 job in
  [the workflow](https://github.com/DanielSWolf/rhubarb-lip-sync/blob/master/.github/workflows/ci.yml).
  Running it means Rosetta 2.
- **Rosetta's future on macOS 27 is unresolved.** Press coverage says macOS 27 is the last release
  with Rosetta 2 ([MacRumors](https://www.macrumors.com/2026/06/10/macos-golden-gate-last-to-support-intel-apps/)),
  while a second report shows Apple's own pages disagreeing about whether it ends at 26 or 27.
  A renderer that may stop working on the target OS is not a dependency to adopt casually.
- Its input needs WAV/OGG and (for best results) the dialogue text, and its English recogniser is
  PocketSphinx-only; the phonetic mode is language-independent but coarser.

**What we do instead:** `scenes/animation.json` contains **stylised visemes** — six shapes
(`REST, AA, EE, OH, MM, FV`) derived from *estimated* word timings and spelling, with the note
"Visemes are stylised, derived from word timings and spelling. They are not phoneme-accurate; the
characters are illustrations, not simulated humans." 443 viseme intervals were generated for the
shipped episode; every caption and turn carries `timing_source: "estimated"`.

That labelling is the design rule: **never let an estimated timing look measured.** If phoneme
accuracy is ever required, the upgrade path is Rhubarb (behind an opt-in flag, Rosetta accepted) or
Azure's viseme events (needs the proprietary SDK).

---

## 5. Resource measurement

**Decision: do not report energy.** `dispatch/resources.py` records wall time, audio/video seconds,
cache hits, peak RSS, API cost — and writes:

```json
"energy": {
  "wh": null,
  "method": "not measured: CodeCarbon's Apple Silicon backend is a TDP model, and powermetrics
             requires root. Record wall time and cost instead; do not present modeled energy as measured."
}
```

Why that is the correct call here:

- **CodeCarbon on Apple Silicon is a model, not a meter.** Its documented backend priority picks
  `cpu_load` (TDP × utilisation) whenever `psutil` is importable — and `psutil` is a CodeCarbon
  dependency — falling back to `powermetrics` only when `psutil` is absent
  ([methodology](https://docs.codecarbon.io/latest/explanation/methodology/)). Its own accuracy page
  reports the TDP path deviating from hardware counters by **−60 % to +190 %**, and labels the macOS
  powermetrics backend "not yet measured against an external reference"
  ([accuracy](https://docs.codecarbon.io/latest/explanation/accuracy/)).
- **`powermetrics` needs root** (`powermetrics must be invoked as the superuser` — local check) and
  its help text warns that average power values "are estimated and may be inaccurate — hence they
  should not be used for any comparison between devices". Requiring passwordless `sudo` for an
  unattended render pipeline is a security decision nobody has made.
- **`ioreg` battery maths only works on battery.** This laptop can compute whole-system watts from
  `AppleSmartBattery` `Voltage` × `Amperage` (local check: 11 718 mV × 650 mA), but on AC that is
  charge current, not system draw — and it is machine-wide, not per-stage.
- **Remote providers publish no per-request energy.** EcoLogits-style numbers are token-based models
  of someone else's datacentre ([EcoLogits](https://ecologits.ai/latest/)), so they cannot be
  "measured" here either.

What this means for the SCI/`CLEER` language: an SCI-style intensity
(`gCO₂e per episode-minute`, ISO/IEC 21031:2024, [GSF](https://greensoftware.foundation/standards/sci/))
would need `E` from a real measurement and `I` from a grid dataset. We have a modelled constant
(`DISPATCH_GRID_INTENSITY_G_PER_KWH=120`) and no `E`. **Nothing energy-related should be published
from this build**; the field exists so that a future measured backend can fill it without a schema
change.

---

## 6. Daily DAP adapter

Read-only, over the published GitHub Pages tree (`https://mgifford.github.io/daily-dap/docs/reports/`),
with conditional caching and offline mode. It never scans websites and writes nothing upstream.

Design rules, each tied to a fact about the upstream corpus:

| Upstream fact | Adapter behaviour |
| --- | --- |
| Reports carry **no `schema_version`**; the file grew 17 → 24 top-level keys between 2026-03-10 and now | Feature-detects keys; a shape mismatch is reported with the key list ("the upstream schema may have changed"), not a crash |
| `report_status` is frequently `"partial"` (3 of 4 sampled days) | Propagates `partial_dates` / `non_complete_dates` into coverage; a failed scan is missing data, never a pass or a fail |
| **54 of 225 dates are missing**, incl. a 49-day gap (2026-07-28 → 2026-09-14) | `missing_dates` is surfaced in coverage and in the episode's evidence notes |
| `source_data_date` can lag `run_date` by days, with `warning_events` explaining it | Both dates are carried; trends are never stitched across a gap |
| Aggregates mix units (`aggregate_scores` 0–100 vs `estimated_impact` traffic share) | Units are named at the point of use |

The one unresolved semantic issue is upstream, not ours: GSA's definitions page labels the metric
`screenPageViews` ([definitions](https://analytics.usa.gov/definitions)) while the DAP API v2 doc
describes the `site` report as "count of visitors"
([GSA docs](https://github.com/GSA/open-gsa-redesign/blob/master/_apidocs/dap.md)). The field is
therefore named `page_load_count` (matching DAP's own aggregation) and **should not be described in
prose as "unique visitors"**. There is no API or MCP server for Daily DAP's reports; the adapter
reads static files.

---

## 7. Verified limitations (including corrections to earlier stubs)

Earlier provider stubs in `dispatch/providers/experimental.py` and the first research notes carried
claims that the sources contradict. Corrections:

| Earlier claim | Verified reality | Source |
| --- | --- | --- |
| Chatterbox is a viable local engine ("MIT (upstream); verify") | **Retired research since Aug 2026** — "no longer maintained", archive only; Resemble no longer sells TTS | [repo README](https://github.com/resemble-ai/chatterbox) |
| Dia is "about 3–4 GB of weights" | **6.4 GB** single checkpoint (repo 12.9 GB with duplicate formats) — exceeds free disk | [HF model](https://huggingface.co/nari-labs/Dia-1.6B) |
| CSM is "roughly 2 GB" | **6.2 GB** checkpoint **plus** a gated Llama-3.2-1B backbone; README requires a CUDA GPU; weights repo is `gated: auto` | [repo](https://github.com/SesameAILabs/csm), [model](https://huggingface.co/sesame/csm-1b) |
| OpenAI `gpt-4o-mini-tts` is the cheap current default | Model page is labelled **"Deprecated"** and lists deprecated snapshots; still cheapest per minute, but pin a snapshot | [model page](https://developers.openai.com/api/docs/models/gpt-4o-mini-tts) |
| Azure Speech SDK can be used freely (assumed MIT) | Service **and SDK are proprietary** ("Other/Proprietary License" on PyPI); hence this build uses **REST only** | [PyPI](https://pypi.org/project/azure-cognitiveservices-speech/) |
| Kokoro/Pocket "give us word timings" | Neither emits word or phoneme timings; captions here are estimated from sentence boundaries | [provider constraints](dispatch/providers/kokoro_mlx.py) |
| "Edge TTS is GPL, so it's fine" | Client is **LGPLv3** (one MIT file); the *endpoint* has no contract — non-publishable here | [repo](https://github.com/rany2/edge-tts) |
| Remotion is "open source / free for open source" | Source-available, entity-scoped free tier, no relicensing; requires React | [LICENSE.md](https://github.com/remotion-dev/remotion/blob/main/LICENSE.md) |
| CodeCarbon measures Apple Silicon power | It usually *models* it (TDP × load); powermetrics path needs root and is unvalidated | [methodology](https://docs.codecarbon.io/latest/explanation/methodology/) |
| Rhubarb ships an Apple Silicon binary | No arm64 build found; macOS CI is Intel, so Rosetta is required | [CI workflow](https://github.com/DanielSWolf/rhubarb-lip-sync/blob/master/.github/workflows/ci.yml) |
| Blender's GPL would infect our output | GPL covers the program, not rendered frames; it matters only if you ship Blender | [Blender README](https://projects.blender.org/blender/blender/raw/branch/main/README.md) |
| The DAP API gives per-URL page loads | No such report in v2; the legacy `data/live/*.json` feeds now return 403 | [DAP docs](https://github.com/GSA/open-gsa-redesign/blob/master/_apidocs/dap.md) |

### What remains unverified

- **Kokoro voice provenance** — `VOICES.md` names voices but not their source datasets; the
  "bundled voices are from permitted datasets" line in `kokoro_mlx.py` is an assumption inherited
  from upstream, not something we checked per voice.
- **CSM licence stacking** — Apache-2.0 weights over a gated Llama-3.2-1B backbone: unresolved, and
  moot only because CSM is not viable on this hardware.
- **Rosetta on macOS 27** — the deciding factor for Rhubarb; sources conflict.
- **`page_load_count` semantics** — see §6; the two GSA documents disagree.
- **Quality** — no controlled listening test was run. The shipped voices are graded `C+` in
  `generation-metadata.json`; that is a human-in-the-loop audition judgement, not a benchmark.
- **Pocket TTS timings** — no alignment API was found in its docs; if it exposes chunk boundaries,
  that would soften the "estimated timing" caveat.

---

## 8. Residual risks and the next three tests

| Risk | Early warning sign | Cheapest mitigation |
| --- | --- | --- |
| Kokoro's packaging rots (frozen since 2025-04) | `dispatch doctor` fails to import `mlx-audio` or the 4-bit repo moves | Pin the model revision + keep a cached snapshot; wire Pocket TTS |
| Render determinism silently breaks | Frames differ between two identical runs on the same host | Hash a 3-frame sample per render and compare (`sha256` already recorded for outputs) |
| Estimated timings read as precise | Captions drift > ~120 ms at the end of a long turn | Compare cue times to the master WAV's silence boundaries; escalate to Rhubarb/Azure |
| Someone publishes an energy number | Any `energy_wh` that is not `null` | Keep the `method` string mandatory; reject non-null energy without a `measured` provenance field |

Ground truth for all of the above is `episodes/2026-11-26/`: 87.7 s of audio in 12.3 s warm, 5.66 MB
of 720p video in 79.4 s, 22 caption cues with `timing_source: "estimated"`, and `energy.wh: null`.
That is the honest state of the system as built.
