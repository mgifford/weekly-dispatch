# Roadmap

This is a working prototype, not a release train. The list separates what is
implemented, what is deliberately experimental, and what is planned. A feature
moves up only when it has a test, an artifact and an honest measurement.

Phase-by-phase status against the original brief, the acceptance-criteria
scorecard and the reflection are in [HANDOFF.md](HANDOFF.md).

## Implemented

| Capability | Evidence |
| --- | --- |
| Read-only Daily DAP adapter with conditional cache, archive fallback, offline mode | `dispatch/data/dailydap.py`; `data validate` |
| Weekly evidence package with coverage gaps, findings, density, links, statements | `episodes/2026-11-26/evidence.json` |
| Ranked story candidates and deterministic four-beat writer | `dispatch/data/stories.py`, `dispatch/editorial/writer.py` |
| Claim registry with metric verification and lint gates | 11 claims: 7 machine-verified, 4 interpretations pending human review; 0 lint issues |
| Kokoro-82M local speech, per-turn cache, deterministic stitching | 87.729 s in 12.273 s warm, RTF ≈ 0.14 |
| Two-pass loudnorm + ebur128 mastering | −16.9 LUFS, −4.5 dBTP, 0 clipped |
| VTT, SRT, plain-text and HTML transcripts | 22 cues, speaker labels, visual descriptions |
| Storyboard, stylised visemes, 18-scene stage | 443 viseme intervals |
| 720p preview render | 2,106 frames / 87.729 s in 79.4 s, 5.66 MB |
| 1080p captioned and clean renders | 111.47 s / 8.18 MB captioned; 109.97 s / 8.00 MB clean |
| Audition lab and review dashboard | axe 0 violations as tested; human approval empty |
| Local server with loopback enforcement; read-only MCP | No auth by design; no shell |
| Review state machine with explicit confirmations | `audio_approved`, `visual_ready`, `published` gates; pilot is `preview_ready` with no approvals |

## Experimental

| Capability | Status / limit |
| --- | --- |
| Edge TTS baseline | Real provider word timings, but undocumented endpoint and `publishable: false` |
| OpenAI / ElevenLabs / Azure adapters | Implemented against keys; media rights and pricing are plan-dependent; cost guard applies |
| Recorded human provider | Works only with a manifest containing confirmed consent and a licence |
| MCP mutation mode | `--allow-mutations` adds draft/render; still no publish and no shell |
| LLM editorial writer | CLI exposes `--writer llm`, but the adapter is a stub that refuses; no untested generation path |
| Music bed | Implemented behind licence/provenance flags; unused by default |

## Planned

### 1. Pocket TTS audition

Wire `kyutai/pocket-tts` as a second local engine (~236 MB English checkpoint,
MIT code, CC-BY-4.0 weights) and run a blind comparison against Kokoro on the
same scripts. Acceptance: an allow-list of CC0/CC-BY voices, no `expresso/`
paths, measured RTF and peak memory, no regressions in captions, and a recorded
human preference. It stays experimental until the voice licences are audited.

### 2. Forced alignment

Replace estimated word boundaries with measured alignment (for example a local
aligner or Azure word/viseme events) while keeping `timing_source` honest:
`estimated` remains the fallback, `provider` or `aligned` appears only when real
timings exist. Acceptance: cue drift checked against the master's silence
boundaries, re-generated captions/visemes, and a documented failure path when the
aligner is unavailable.

### 3. More episodes

Produce at least two additional reporting windows, including one with a missing
day or a different scan outcome, and verify that the evidence model does not
stitch across the gap. Acceptance: reproducible evidence, claims, audio and a
preview; no copy-paste of stale numbers; each episode reviewed by a human before
any publication claim.

### 4. Vertical recomposition

Add a 9:16 stage composition rather than cropping the 16:9 frame. Acceptance:
safe areas for captions, readable data panel, a full-length preview, and the same
`renderAt(ms)` determinism at the new viewport.

### 5. Visual regression

Capture a small set of reference frames per scene type and compare them on the
same host. Acceptance: documented tolerance, a failure that identifies the frame
and timestamp, and no false “pixel-perfect across machines” claim. Chromium/GPU
output is host-dependent.

### 6. 30-minute human-work measurement — NOT achieved

The README's 30-minute active human production target has **not** been measured.
To claim it, run a time study that separates:

- active human listening, editing and review;
- agent/CPU wall time;
- waiting and re-render time;
- rework caused by failed claims, scans or renders.

Record the method, the number of episodes, the reviewer and the raw timings.
Until then, do not repeat the target as a result. Current evidence only supports
the measured stage times in [RESOURCES.md](RESOURCES.md).

## Near-term hygiene

- Complete the licence package: third-party notices, per-voice provenance, data
  terms. The AGPL text is present.
- Implement the LLM writer behind the same lint and claim-verification gates, or
  keep the explicit stub. Do not enable an ungated generation path.
- Add manual screen-reader and 400% text-zoom records; current automation covers
  axe, dark mode, forced colours, 320 px reflow and the skip link.
- Add pixel-diff baselines for character poses, caption placement and charts.

## Non-goals

Auto-publishing; WCAG/Section 508 certification from scans; energy or carbon
claims without measurement; voice cloning without consent; React/Remotion; a
hosted multi-user service; a per-page weight claim from unpublished data.

See [HANDOFF.md](HANDOFF.md) for the immediate next actions and
[EDITORIAL-GUIDELINES.md](EDITORIAL-GUIDELINES.md) for the quality bar.
