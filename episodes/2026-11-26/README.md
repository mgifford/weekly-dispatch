# The Weekly Dispatch — 2026-11-26

This directory is a complete, reproducible production unit for The Weekly Dispatch.

## Current status

Review status: **preview_ready**. No human approvals are recorded. Seven measured
claims are machine-verified; four interpretation/recommendation claims await
review. Audio and visuals must be listened to and watched before approval.

## Files

| File | Purpose |
| --- | --- |
| `episode.json` | Canonical episode specification (renderer- and provider-independent). |
| `evidence.json` | Compact weekly evidence package with coverage and limitations. |
| `claims.json` | Every factual statement and its evidence links + verification. |
| `script.json` / `script.md` | Derived dialogue artefacts; edit the canonical JSON via tooling. |
| `review.json` | Human approvals, overrides and review notes. |
| `audio/` | Master WAV, MP3, speaker tracks, timings, generation metadata. |
| `captions/` | WebVTT and SRT captions plus cue data. |
| `transcript/` | Plain-text and accessible HTML transcript. |
| `scenes/` | Storyboard and animation cues (generated later). |
| `provenance.json` | Sources, hashes, licences and synthetic-media disclosure. |
| `resources.json` | Wall time, cost, cache behaviour; energy marked unavailable. |

## Review workflow

1. `dispatch episode validate <dir>`
2. Read `script.md`; inspect `claims.json` and open the cited evidence.
3. `dispatch audio generate <dir>` then listen to `audio/dialogue.mp3`.
4. Approve or reject the recording in `review.json` (never implied by a clean lint).
5. Generate captions/transcript, then the storyboard and preview render.

## Disclosure

The presenters are animated characters. Their voices are synthetic unless stated otherwise. This episode is generated from published monitoring data; it does not establish WCAG or Section 508 conformance.

## Limitations

- A failed scan does not establish that the page is inaccessible.
- Page-load volume is not the number of people affected.
- The monitored URL set is a limited, changing sample.
- 7 of 7 available days are marked partial by the source.
- Automated scans cannot establish WCAG, Section 508, or any legal conformance.
- A failed scan is missing data, not a failure of the page or a pass.
- Page-load counts are not counts of people and do not measure who was blocked.
- Rule-count changes may reflect scan coverage, extractor versions or page changes.
- The monitored URL set is a limited, high-traffic sample, not all government pages.
- Words per megabyte is an experimental indicator and can mislead on interactive pages.
- Per-URL page weight is not published; only an aggregate performance-impact figure is available.
