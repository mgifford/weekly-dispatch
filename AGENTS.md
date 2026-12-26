# AGENTS.md

Instructions for coding agents working on The Weekly Dispatch. Read this before
changing code, data or media.

## Non-negotiable rules

1. **Do not download large models, commit media, or call paid APIs without
   explicit human approval.** Kokoro's default 4-bit weights are ~283 MB. Dia is
   ~6.4 GB, CSM ~6.2 GB and gated, Chatterbox ~2 GB. Never start those.
2. **Do not fabricate evidence, numbers, regressions, improvements, rankings or
   human reviews.** If the data is missing, say it is missing. A failed scan is
   not a pass and not a failure of the page.
3. **Do not mark a review as approved.** Human approvals are recorded only when
   a human explicitly confirms listening/viewing in the UI or CLI. An agent may
   draft, validate, render, and report; it may not impersonate the listener.
4. **Do not equate automated scans with WCAG or Section 508 conformance.**
5. **Do not put secrets in the repository.** Use `.env` (git-ignored) or the
   environment. `.env.example` is the only committed template.
6. **One canonical source per fact.** Episode truth lives in `episode.json` +
   `evidence.json` + `claims.json`; `script.md`, captions and transcripts are
   derived. Never hand-edit two copies into agreement.
7. **Keep energy/carbon honest.** `energy_wh` stays `null` unless measured with a
   documented method. Never invent kWh or CO₂e for local or remote compute.
8. **A clean lint is not publication approval.** Neither is a rendered preview.

## What "done" means for a change

- `pytest` passes (unit tests; browser tests separately).
- `./bin/dispatch doctor` has no new failures.
- Schema validation passes for any episode you touched.
- `claims.json` has zero failed claims; every numeric turn has a claim.
- If you changed the stage, inspect frames at several timestamps in a real
  browser; do not trust a single screenshot.
- If you changed audio processing, record loudness and true peak.
- Update the relevant document and `HANDOFF.md` if the change affects a
  successor.

## Useful commands

```zsh
./bin/dispatch doctor
./bin/dispatch providers list
./bin/dispatch audition generate --script short --provider mock
./bin/dispatch episode validate episodes/2026-11-26
./bin/dispatch audio review episodes/2026-11-26/audio/master.wav
./bin/dispatch storyboard generate episodes/2026-11-26
./bin/dispatch render preview episodes/2026-11-26
.venv/bin/python -m pytest
.venv/bin/python -m pytest -m browser
```

Rendering a full 1080p episode takes minutes and hundreds of MB of transient
CPU/GPU work. Do not run it to check a CSS tweak; render 10–15 seconds
(`render_episode(..., max_seconds=12)`) or a single frame first.

## Invariants that must stay true

- `evidence.verifiable_metrics` is the only source of values a measured claim
  may cite. Adding a claim metric without adding it there breaks verification.
- `timing_source` in `timings.json` / captions must remain `estimated` unless a
  provider or aligner actually returns word/character timings.
- `publishable: false` on mock/experimental/unconsented audio must be enforced
  by `generate_episode_audio`, not just displayed in the UI.
- All HTML/CSS must keep the skip link, visible focus, semantic landmarks,
  native controls, live status regions, forced-colours support and reduced-motion
  handling.
- The local server binds to `127.0.0.1` and has no authentication; never expose
  it to a network.
- The MCP server is read-only by default and never shells out.

## Where things live

- Provider capabilities and honest limitations: `dispatch/providers/*.py`
- Evidence semantics: `dispatch/data/aggregate.py`, `EVIDENCE-MODEL.md`
- Claims and review gates: `dispatch/editorial/episode.py`
- Audio assembly/caching: `dispatch/audio/dialogue.py`
- Mastering: `dispatch/audio/master.py`
- Captions/transcripts: `dispatch/audio/captions.py`
- Characters and stage: `assets/characters/`, `web/render/`
- Rendering: `dispatch/render/video.py`
- Dashboard HTML: `dispatch/dashboard.py`. Escape every value with `h()`; keep
  actions working without JavaScript; test decisions with `review_server` only,
  never against `episodes/`.
- UI: `web/audition.html`, `web/dashboard.html`, `web/static/`
- Tests: `tests/`

## Reporting

When you finish a milestone, state: what was implemented, what was tested, what
artifacts exist, decisions made, uncertainties, resources consumed, and the next
step. Separate **implemented**, **experimental** and **planned** functionality.
