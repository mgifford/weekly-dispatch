# Accessibility

The project targets **WCAG 2.2 Level AA** for its review interfaces and
deliverables. It does not claim conformance. Automated scans are evidence of
some things and silent about many others; this page separates the two.

## What is tested

`tests/test_ui.py` runs axe-core 4.10.3 against the audition page and the
dashboard (light, plus dashboard dark), restricted to the WCAG 2.0/2.1/2.2 A and
AA tags. All axe runs return **zero violations** as tested. Further tests
press Tab once (skip link is the first focus target), load the audition page at
320 px with forced colours, and check for horizontal overflow. The dashboard is
also checked at 320 px (light and dark) after an error and after a decision, for
where focus lands, for Enter in a text field not recording an approval, and with
JavaScript disabled.
`tests/test_render_stage.py` adds behavioural checks: both hosts render, mouth
shapes change, the coverage grid has 99 tiles with 8 failed, and reduced motion
keeps the camera still and hides captions when disabled.

That is still a narrow harness: two pages, one browser, no screen reader, no
400% text-zoom matrix, no user testing. It is not a WCAG audit.

## What is built in

| Area | Implementation |
| --- | --- |
| Structure | `lang`, one `h1`, landmark `header`/`nav`/`main`/`footer`, labelled sections |
| Bypass | Visible-on-focus “Skip to main content” link as the first focusable element |
| Keyboard | Native links, buttons, selects, range input and checkboxes; no custom widget traps |
| Focus | Global `:focus-visible` outline with offset; forced-colours rules keep control borders and the selected rating state |
| Forms | Visible labels, `aria-describedby` hints, disabled unavailable providers with reasons |
| Status | `role="status"` live regions for progress; `role="alert"` for errors |
| Themes | `color-scheme: light dark`, dark palette, `prefers-contrast: more` overrides |
| Motion | `prefers-reduced-motion` collapses animation and transition duration |
| Forced colours | `@media (forced-colors: active)` borders, `Highlight`/`HighlightText` for selected ratings |
| Tables | Real table markup, captions where used, no layout tables |
| Media | Native `<audio controls>` with a download fallback; captions and transcript alongside |

The HTML transcript is self-contained and readable without JavaScript. The local
review server renders the dashboard as HTML, so reading it and recording
decisions work without JavaScript; HTMX only replaces the parts that changed. The
audition lab still requires JavaScript to fetch state.

After a dashboard decision, focus moves to the recorded result. After an error it
moves to the field that needs attention, which is described by the message. This
has been tested in Chromium only, not with a screen reader.

## Time-based media

- **Captions:** `episode.vtt` and `episode.srt` are generated from the same word
  timings as the video. Speaker labels are included. VTT uses `<v Speaker>`.
- **Transcript:** `transcript/transcript.txt` and `transcript/index.html` include
  every turn with a timestamp and speaker label. The HTML version adds a “Visual
  information” section built from storyboard `visual_description` fields, plus
  evidence links.
- **Audio description:** the visual descriptions in the transcript are the
  current alternative to a separate described audio track. There is no
  produced audio-description mix.
- **Timing honesty:** the pilot's captions carry `timing_source: estimated`
  because Kokoro returns no timestamps. Cue boundaries are approximate. Do not
  describe them as frame-accurate or aligned.

The MP4 preview contains burned-in captions. A clean 1080p variant is produced by
`dispatch render final --clean`; it has no captions, so pair it with the VTT/SRT.

## Deliberate limits

- axe-core covers only a subset of WCAG. Zero violations is not “AA compliant”.
- The stage is a rendered video, not an interactive application. Its accessibility
  is delivered through captions, transcript and the audio master.
- The pilot has no human screen-reader test, no keyboard-only end-to-end session,
  no 400% text-zoom test, and no testing with disabled people recorded.
- The pilot has no human audio approval. Captions existing does not mean the
  recording was reviewed.
- The local server has no authentication and must not be exposed to a network.
  See [SECURITY.md](SECURITY.md).

## Reviewer checklist

Before calling a change accessible:

1. Tab through the page from the top. The skip link appears first; focus is always
   visible; no focus enters a hidden panel.
2. Operate the form with the keyboard only: choose a script, engine and voices,
   adjust speed, submit, then rate and approve without a pointer.
3. Run `pytest -m browser` and confirm all axe checks, the skip-link test, the
   320 px forced-colours check and the stage behavioural tests pass.
4. Toggle OS forced-colours mode and check borders, selected states and focus.
5. Enable reduced motion and confirm transitions and the stage's animated
   movement are removed or reduced.
6. Read the transcript with the audio muted and with the video hidden. It must
   still make sense and identify speakers and visual information.
7. Check colour contrast for any new text or control in light, dark and forced
   colours. Do not use colour alone to carry a status.
8. If captions change, inspect cue overlaps, reading speed and speaker labels in
   the VTT and SRT, not only in the JSON.

```zsh
.venv/bin/python -m pytest -m browser
./bin/dispatch episode validate episodes/2026-11-26
./bin/dispatch audition serve
```

## Claims policy

- Never state or imply WCAG, Section 508 or legal conformance from a scan.
- Never describe axe results as a certification.
- Say “zero axe violations on the audition and dashboard as tested”, not
  “accessible” without qualification.
- Report the test environment and the untested surfaces alongside the result.

The project's accessibility statement is this page plus the disclosure carried in
every episode and transcript. See [AUDIO-QUALITY.md](AUDIO-QUALITY.md) for caption
timing and [HANDOFF.md](HANDOFF.md) for what a successor must re-test.
