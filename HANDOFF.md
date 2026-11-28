# Handoff

This is the state a successor inherits. The short version: the pilot is
technically complete as a **preview**, and the audio has **not** been approved by
a human. The next action is a listening review, not another render.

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

## What not to do

Do not approve audio or visuals on behalf of a human. Do not publish. Do not
expose the local server to a network. Do not commit media, model weights, `.env`
or caches. Do not download multi-gigabyte models. Do not turn a failed scan into
an accessibility finding, or a page load into a person. Do not add an energy
number without a measurement method.

See [ARCHITECTURE.md](ARCHITECTURE.md) for the system, [AUDIO-QUALITY.md](AUDIO-QUALITY.md)
for the listening standard, and [SECURITY.md](SECURITY.md) for the local-server
boundary.
