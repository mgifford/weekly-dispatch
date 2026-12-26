# Contributing

The project is a working prototype with a strict evidence and review model. A
contribution is welcome if it makes the production more honest, more accessible
or easier to reproduce. It is not welcome if it manufactures a number, a
regression, an improvement or a human approval.

## Setup

Supported host: macOS on Apple Silicon, with `uv` and `git`. No Docker, no Node
build. `bootstrap.sh` creates a Python 3.12 virtualenv, keeps caches under
`.cache/`, installs test/browser tooling, and does **not** download model
weights.

```zsh
git clone <this-repo> weekly-dispatch
cd weekly-dispatch
./bootstrap.sh
./bin/dispatch doctor
```

Kokoro's 283 MB 4-bit weights are a separate, explicit download:

```zsh
./bin/dispatch providers install kokoro --allow-download
```

Do not download Dia, CSM, Chatterbox or any multi-gigabyte model without explicit
human approval. Do not call a paid API to “see if it works” without approval and
a cost estimate.

## Tests

```zsh
.venv/bin/python -m pytest             # unit tests; no network, models or paid APIs
.venv/bin/python -m pytest -m browser  # Playwright + axe; starts a local server
./bin/dispatch doctor
./bin/dispatch episode validate episodes/2026-11-26
```

`pytest` is configured to exclude `browser` and `integration` markers. Browser
tests need Chrome or Chromium; they skip if neither is available, except in CI,
where that is a failure. `.github/workflows/tests.yml` runs both suites and
validates the pilot on pull requests that change more than documentation. They assert
zero axe violations on the audition page and dashboard (including dashboard dark
mode), that the skip link is the first Tab target, that the audition page has no
horizontal overflow at 320 px with forced colours, and that the stage keeps its
mouth, grid and reduced-motion behaviour. If you change the UI, add the keyboard
path you changed to the test or document why it is manual.

For a stage change, do not render a whole 1080p episode to check a CSS tweak:

```zsh
.venv/bin/python - <<'PY'
from pathlib import Path
from dispatch.render.video import render_episode
render_episode(Path("episodes/2026-11-26"), preview=True, max_seconds=12)
PY
```

Inspect several timestamps, not one screenshot. Record any new measurement in
`resources.json` rather than in prose.

## Editing rules

- **One canonical source per fact.** `episode.json`, `evidence.json` and
  `claims.json` are authoritative. `script.md`, `script.json`, captions and the
  transcript are generated. Do not hand-edit two copies into agreement.
- **Claims:** every numeric turn needs a claim. A measured claim may cite only a
  key in `evidence.verifiable_metrics`. Interpretation/recommendation claims need
  human review (`dispatch episode claim`); rejection blocks approval. Add the
  metric first, then the claim.
- **Failures are data.** A failed scan is not a pass and not proof the page is
  inaccessible. Missing data stays missing.
- **No fabricated reviews.** Only a human can approve audio, visuals or
  publication. Do not add an approval record, a listener reaction or a “tested
  with users” claim without a real record.
- **No conformance claim.** Axe results are not WCAG or Section 508
  certification. Automated scans cannot establish conformance.
- **Accessibility is a gate.** Keep the skip link, visible focus, semantic
  landmarks, native controls, live regions, forced-colours support,
  reduced-motion handling, captions and transcripts.
- **Timing honesty.** Keep `timing_source: estimated` unless a provider or aligner
  returned real timings.
- **No secrets or media.** Do not commit `.env`, keys, model weights, WAV/MP3,
  MP4, frames, `var/` or `data/cache/`.
- **Energy stays null.** Do not add kWh, CO₂e, offsets or a “sustainable” badge
  without a documented measurement method.

## Pull-request hygiene

A good PR is small enough to review against the evidence:

1. Explain the user-visible or evidence-visible problem and the decision.
2. List what is **implemented**, **experimental** and **planned** separately.
3. Include the commands run and their results (`pytest`, browser tests, doctor,
   schema validation, audio loudness if changed).
4. State artifacts produced and where they live; do not attach large media.
5. Record uncertainties and anything not measured.
6. Update the relevant document and `HANDOFF.md` if a successor needs it.
7. Keep unrelated formatting or refactors out of the diff.
8. Never mark a review approved, and never publish.

Before requesting review:

```zsh
git status --short
git diff --check
.venv/bin/python -m pytest
./bin/dispatch episode validate episodes/2026-11-26
```

## Adding a speech provider

Implement `status`, `voices` and `synthesize` against
`dispatch/providers/base.py`; register it in `dispatch/providers/registry.py`;
declare unsupported capabilities with honest reasons. Verify licences, model
size, peak memory, timing behaviour and publishability. Add an opt-in test that
does not run by default. A provider that cannot be published must return
`publishable: false`, and the assembly path must enforce it.

## Review

Reviewers check evidence, not enthusiasm. Reject a change that turns a coverage
gap into a finding, a page-load count into people, a scan into conformance, or a
clean run into an approval. If a claim cannot be verified, say so and leave the
number out. See [AGENTS.md](AGENTS.md), [EVIDENCE-MODEL.md](EVIDENCE-MODEL.md) and
[SECURITY.md](SECURITY.md).
