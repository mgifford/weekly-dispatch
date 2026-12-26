# Handoff

Snapshot: **2026-12-01**, code commit `5ac2b7d` (base `2b1a825`), clean synced tree.
Exact-media archive: <https://github.com/mgifford/weekly-dispatch/releases/tag/archive-2026-12-01>.
This is the state a successor inherits. The short version: the pilot is
technically complete as a **preview**, and the audio has **not** been approved by
a human. The next action is a listening review, not another render, and not
another engine.

## Where we are against the original brief

The brief defined six phases. Status is deliberately not rounded up.

| Phase | Status | What exists | What is missing |
| --- | --- | --- | --- |
| 0. Discovery | **Complete** | Daily DAP schema and archive inspected; hardware, licences, engines and renderer evaluated; `TECHNOLOGY-EVALUATION.md`; 13 days of reports cached | Nothing blocking |
| 1. Audio audition laboratory | **Complete, human ratings pending** | Capability registry; Kokoro, Edge, mock and recorded adapters; three cloud adapters implemented but uncalled; five standard scripts; blind UI; ratings/approvals/export; measured RTF and memory | No human has rated a pairing yet; recorded provider needs a consented manifest; cloud adapters are uncalled without credentials |
| 2. Conversational audio production | **Complete, approval pending** | Maya/Devon profiles; 87.729 s conversation; per-turn cache; mastering; timings; VTT/SRT/transcript | Audio is `generated`, not `audio_approved` |
| 3. Reusable animated characters | **Complete technically, strict precondition unmet** | Two layered SVG rigs; visemes, blinks, nods, gestures, listening poses; newsroom stage | The brief says “approved audio from Phase 2”; the audio is not approved, so this phase cannot be called closed in the brief’s terms |
| 4. Complete animated pilot | **Complete technically, review pending** | 18 scenes, data graphics, camera changes, captions, transcript, audio-only MP3, 720p/1080p renders, real 2026-11-20→26 evidence | No human review, no publication; not “done” by the brief’s editorial bar |
| 5. Daily DAP automation | **Partial** | Read-only adapter, deterministic aggregation, story ranking, claim verification, repeatable weekly draft from a window | Only one window has been exercised; no second/third week; the approval loop has not been run by a real reviewer |
| 6. Operational production | **Partial** | Speech cache, resume, resource log, dashboard, read-only MCP, cost/download guards | No scene-level incremental video render; no runtime budget; weekly operating procedure not exercised; <30-minute human target unmeasured |

## Acceptance criteria scorecard

Legend: **yes** = demonstrated; **partial** = capability exists but a human,
second window, or measurement is missing; **no** = not done.

| # | Criterion | Status | Evidence / gap |
| --- | --- | --- | --- |
| 1 | Two neural approaches comparable with real recordings | **yes** | Kokoro and Edge auditions exist; blind UI works; human comparison not yet recorded |
| 2 | Hosts natural enough to pass human listening | **unverified** | No listening review; this is the central open question |
| 3 | Voices distinguishable and consistent | **partial** | Distinct provisional voices; no human rating of distinction or consistency |
| 4 | Complete conversation without hand-editing every segment | **yes** | 19 turns generated, stitched, cached, mastered automatically |
| 5 | Speech reviewable independently of video | **yes** | Audition lab, per-exchange playback, MP3 master, ratings |
| 6 | Animation follows approved audio timing | **partial** | Animation follows generated audio; audio is not approved; word timings estimated |
| 7 | Believable listening/speaking behaviour | **unverified** | Deterministic blinks, nods, gestures, gaze; no human review |
| 8 | Pilot includes meaningful visual changes | **yes** | 18 scenes cut on turns and data moments; three data scenes |
| 9 | Every factual numerical claim traceable | **yes** | 7 measured claims machine-verified; 0 failed; 4 interpretations explicitly flagged |
| 10 | Captions and transcripts available | **yes** | 22 VTT/SRT cues, plain text, HTML transcript, visual descriptions |
| 11 | Interface supports keyboard and screen reader | **partial** | Keyboard, skip link, focus, axe 0 (light/dark), forced colours, 320 px reflow; no screen-reader session |
| 12 | Resource consumption recorded with uncertainty | **yes** | Wall time, RTF, memory, cost, cache; energy deliberately unavailable |
| 13 | Unchanged assets not needlessly regenerated | **partial** | Speech is content-addressed (17/19 cache hits on a 2-line edit); video re-renders the whole episode |
| 14 | Complete pilot rendered locally | **yes** | 720p preview; 1080p captioned and clean; no paid service used |
| 15 | No proprietary speech provider is unavoidable | **yes** | Kokoro runs locally with Apache-2.0 weights; cloud adapters are optional |

## Current state (2026-11-26 pilot)

| Item | State |
| --- | --- |
| Episode | `episodes/2026-11-26/` |
| Review | `preview_ready`; `approvals: []`, `overrides: []`, `notes: []` |
| Audio | Kokoro-82M 4-bit, 87.729 s, 48 kHz stereo; **not approved** |
| Loudness | −16.9 LUFS, −4.5 dBTP, LRA 2.5, 0 clipped samples |
| Script | 19 turns, 229 words |
| Claims | 11: 7 `verified` measurements + 4 interpretations awaiting human review; 0 failed |
| Lint | 0 errors, 0 warnings, 0 info |
| Captions | 22 cues; `timing_source: estimated`; VTT and SRT present |
| Transcript | Plain text and HTML with speaker labels and visual descriptions |
| Scenes | 18 scenes; 443 stylised viseme intervals |
| Video | 720p `preview.mp4`: 2,106 frames / 87.729 s, 79.4 s, 5.66 MB |
| 1080p | `episode-captioned.mp4`: 2,106 frames, 111.472 s, 8,179,649 bytes; `episode-1080p.mp4`: 2,106 frames, 109.971 s, 7,997,030 bytes; neither is human-approved |
| Human listening | **None recorded** |
| Publication | `publication.published: false` |

## Next action: the pending human audio review

An agent may not perform this. A human should:

1. Listen to the complete `audio/dialogue.mp3` and the individual exchanges in
   the dashboard.
2. Check pronunciation of “tools dot U S P S dot com” and the numbers against
   the script. (“WCAG” and “Section 508” appear in the longer technical audition,
   not in this episode.)
3. Check speaker distinction, pacing, listening fatigue and overall suitability.
4. Read the captions and transcript while listening; note any timing drift or
   speaker-label error.
5. Review the four interpretation/recommendation claims (c08–c11) against the
   cited evidence. Approve or reject each with a note.
6. Record audio approval or rejection with a name and a note.

```zsh
for id in c08 c09 c10 c11; do
  ./bin/dispatch episode claim episodes/2026-11-26 --claim "$id" --decision approved \
    --reviewer "Your Name" --note "Reviewed against the cited evidence."
done
./bin/dispatch audio review episodes/2026-11-26/audio/master.wav
./bin/dispatch audition serve        # http://127.0.0.1:8765/dashboard
./bin/dispatch episode review episodes/2026-11-26 \
  --status audio_approved --reviewer "Your Name" \
  --note "Listened end to end; pronunciation and captions checked." \
  --confirm-audio
```

Audio approval does not require the interpretation reviews; **visual approval
does**. Approve or reject each of c08–c11 before the next step. After audio
approval and claim review, the visuals can be approved:

```zsh
./bin/dispatch episode review episodes/2026-11-26 \
  --status visual_ready --reviewer "Your Name" --confirm-visuals
```

`published` is a further review status requiring `--confirm-publication`; it
marks publication-ready. Nothing is uploaded by this repository. Do not use
these flags unless the human actually did the review.

## Reflection

### What worked

- **Audio before animation.** The decision to build the listening lab first kept
  the expensive visual work anchored to a real conversation. It also exposed the
  true cost profile: cached speech is nearly free; video is the slow stage.
- **Kokoro on MLX.** Warm synthesis ran at RTF ≈ 0.14 with ~1.3 GB peak memory.
  The 283 MB 4-bit checkpoint was the right size for a 16 GB laptop. It is not
  the most expressive engine available, but it made iteration practical.
- **The claim registry.** It turned “be careful with numbers” into a mechanism.
  It also forced the page-weight problem into the open: Daily DAP publishes an
  aggregate weight impact but not per-URL weights, so the pilot does not make a
  per-page weight claim.
- **A boring renderer.** HTML/CSS/SVG plus `renderAt(ms)` plus Playwright and
  FFmpeg produced deterministic frames without React, Remotion, or a build
  system. The whole stage is inspectable in a browser.
- **Accessibility as structure, not a bolt-on.** Native controls, landmarks,
  skip link, live regions, forced-colours handling and a transcript fell out of
  building it accessibly from the start.

### What did not work, or surprised us

- **The core hypothesis is still untested.** Nobody has listened to the pilot in
  a recorded review. “Natural enough” is not a property of the code; it is a
  human judgement, and it is absent.
- **Kokoro’s missing timestamps constrain everything downstream.** Captions and
  visemes are honest estimates. They are usable, but they are not the “accurate
  timing” the brief prefers. Forced alignment is the highest-value audio upgrade.
- **Daily DAP is messier than the first schema read suggested.** All seven days in
  the chosen window are `partial`; one day is missing from the 14-day fetch; the
  published page-weight field is null per URL. The strongest honest story became
  the coverage gap, not an accessibility regression.
- **The visual bar is early.** The rigs are recognisable and animated, but hands,
  gesture range and expression are prototype-grade. They should not be sold as
  broadcast-quality character animation.
- **Video is the bottleneck.** 1080p takes ~1.27× real time (111 s for 87.7 s)
  and every variant re-renders the full episode. Scene-segment caching and a
  vertical composition are real engineering work, not tweaks.
- **Human approval is procedural.** `review.json` records a self-asserted
  reviewer name; an agent *can* pass `--confirm-audio`. The gate is discipline
  and auditability, not authentication. During development one approval was
  recorded by an agent and immediately reverted; treat `reviewer` as a claim to
  verify, not proof.

### If I were starting again

1. Run one human listening session before building any character rig.
2. Choose the voice pair from blind ratings, not from catalogue grades.
3. Wire forced alignment before visemes.
4. Build the vertical stage alongside the landscape one, not after.
5. Measure the reviewer’s actual minutes from the first week; the 30-minute target
   is a hypothesis until timed.

## Where decisions live

| Question | Authoritative file |
| --- | --- |
| What was said, with which claims? | `episode.json`, `script.json`, `claims.json` |
| What is the evidence, and what is missing? | `evidence.json` |
| Did a human approve it? | `review.json` |
| What did the audio measure? | `audio/mastering.json`, `audio/generation-metadata.json` |
| What was rendered, with which hash? | `video/render-metadata.json` |
| Where did the data come from? | `provenance.json`, `data/cache/dailydap/` |
| What did it cost in time/money? | `resources.json`, `var/resource-log.jsonl` |
| What are the rules? | `AGENTS.md`, [EDITORIAL-GUIDELINES.md](EDITORIAL-GUIDELINES.md) |

## Known gaps and discrepancies

- **Post-handoff fixes:** `1ddf0ee` makes `bootstrap.sh` find `uv` when Homebrew is not on `PATH`; `5ac2b7d` accepts `providers install kokoro --allow-download`. Both were found by a full restore rehearsal and are included in the release archive.
- **Human audio approval is absent.** `review.json` has no approvals; the episode
  is `preview_ready`, not `audio_approved`. This is the next action, not a bug.
- **Four interpretation claims are pending.** `claims.json` contains seven
  machine-verified measurements and four interpretation/recommendation claims
  (c08–c11). A human must approve or reject those in the dashboard before visual
  approval; visual approval is blocked while they are pending.
- **Captions are estimated.** No forced alignment. Do not describe cue times as
  frame-accurate.
- **`--writer llm` refuses.** `dispatch/editorial/llm.py` is an explicit stub;
  the deterministic writer is the only working path. Do not enable an untested
  generation path without claim verification.
- **No pixel-diff visual regression suite.** There are behavioural browser tests
  (mouth changes, coverage grid counts, reduced motion) but no committed image
  baselines. Vertical recomposition and a measured 30-minute human production
  time are not implemented. See [ROADMAP.md](ROADMAP.md).
- **Energy is not measured.** Do not add kWh or CO₂e. See
  [SUSTAINABILITY.md](SUSTAINABILITY.md).
- **The dashboard is server-rendered with HTMX.** `dispatch/dashboard.py` replaced
  the JavaScript renderer. The audition lab still uses JavaScript and JSON. The
  `/api/dashboard` and `/api/episode/*` JSON routes remain for other clients.
- **Accessibility testing is still narrow.** Axe returned 0 on the audition page
  (light) and the dashboard (light and dark); there is a skip-link test, a
  320 px forced-colours reflow check and behavioural stage tests. No
  screen-reader session or 400% text-zoom test is recorded. Do not claim
  conformance.

## Regenerate safely

Do not rerun `episode draft` just to regenerate media. It rewrites
`evidence.json`, `claims.json`, `script.*`, `review.json` and `episode.json`, and
will reset the review to `draft` unless lint has errors. Use the smallest command
that matches the change.

```zsh
# Refresh the upstream window and rebuild the canonical episode (resets review)
./bin/dispatch data fetch --days 14
./bin/dispatch episode draft --end 2026-11-26 --days 7
./bin/dispatch episode validate episodes/2026-11-26

# Regenerate audio; refuses if already audio_approved or published
./bin/dispatch audio generate episodes/2026-11-26

# Rebuild scenes and the preview without touching evidence
./bin/dispatch storyboard generate episodes/2026-11-26
./bin/dispatch render preview episodes/2026-11-26

# Full 1080p captioned and clean variants (minutes, hundreds of MB transient)
./bin/dispatch render final episodes/2026-11-26
./bin/dispatch render final episodes/2026-11-26 --clean
```

The speech cache is content-addressed. A changed line regenerates only affected
turns; a fully warm run is fast. `./bin/dispatch clean` removes speech caches,
not evidence, masters or renders.

## Verification before claiming done

```zsh
./bin/dispatch doctor
./bin/dispatch episode validate episodes/2026-11-26
.venv/bin/python -m pytest
.venv/bin/python -m pytest -m browser
jq '.review, .claims, .audio.loudness, .audio.clipping' episodes/2026-11-26/episode.json
jq . episodes/2026-11-26/video/render-metadata.json
```

If a check fails, report the failure. Do not manufacture a pass, a regression or
a review. The evidence package is the record; prose is not.

## Starting the next session

This handoff is self-contained. Start a new session in the same workspace and
paste the brief below. The point of the new session is to **stop building and
close the human review**, not to add another engine or another visual feature.

```text
We are continuing The Weekly Dispatch in /Users/mgifford/weekly-dispatch.

Read HANDOFF.md, README.md, AGENTS.md, AUDIO-QUALITY.md and
EDITORIAL-GUIDELINES.md before doing anything. Do not change code until you have
inspected the current tree and run the verification commands.

Current facts: commit 5ac2b7d (or later), pilot at episodes/2026-11-26,
review status preview_ready with zero approvals, 7 measured claims verified and
4 interpretation claims (c08–c11) pending, audio generated but not approved,
18 scenes, 1080p captioned and clean renders present, tests passing, local
server stopped.

The next milestone is a human-owned review, not a feature:
1. Help me run the listening review and record only decisions I explicitly make.
   Do not approve audio, visuals, claims or publication on my behalf.
2. If I reject the audio, diagnose whether the cause is voice choice, pacing,
   pronunciation, stitching or script; propose the smallest change and regenerate
   only affected turns.
3. If I approve, review c08–c11, then record audio_approved and visual_ready and
   update the handoff.
Do not download new models or call paid APIs without asking. Do not add features
before the review is recorded.
```

### First commands in the new session

```zsh
cd /Users/mgifford/weekly-dispatch
./bin/dispatch doctor
./bin/dispatch episode validate episodes/2026-11-26
.venv/bin/python -m pytest
./bin/dispatch audition serve   # http://127.0.0.1:8765/dashboard
```

### Environment at handoff

| Item | State |
| --- | --- |
| Working tree | clean and synced at `5ac2b7d`; base code `2b1a825` |
| Python | 3.12.13 in `.venv` |
| Tests | At handoff: 33 unit + 8 browser, all passing. After the HTMX dashboard change: 64 unit + 15 browser, passing on Linux with Chromium |
| Model cache | Kokoro 4-bit, 283 MB, present under `.cache/hf/` |
| Data cache | 13 Daily DAP days cached for 2026-11-13→26 (2026-11-16 missing upstream) |
| Auditions | 4 local auditions with audio under `auditions/` |
| Disk | ~11 GiB free at audit time |
| Review server | stopped; restart with `./bin/dispatch audition serve` |
| Media archive | [release `archive-2026-12-01`](https://github.com/mgifford/weekly-dispatch/releases/tag/archive-2026-12-01), 97.86 MiB |
| Paid API spend | $0; no credentials configured |
| Energy | not measured; do not add a figure |

## What not to do

Do not approve audio or visuals on behalf of a human. Do not publish. Do not
expose the local server to a network. Do not commit media, model weights, `.env`
or caches. Do not download multi-gigabyte models. Do not turn a failed scan into
an accessibility finding, or a page load into a person. Do not add an energy
number without a measurement method.

See [ARCHITECTURE.md](ARCHITECTURE.md) for the system, [AUDIO-QUALITY.md](AUDIO-QUALITY.md)
for the listening standard, and [SECURITY.md](SECURITY.md) for the local-server
boundary.
