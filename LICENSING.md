# Licensing

The repository declares open licences. The full **AGPL-3.0-or-later** text is in
the root [`LICENSE`](LICENSE); original documentation, editorial content and
character artwork are declared CC BY-SA 4.0. A consolidated third-party notices
file and a final compatibility review are still outstanding before
redistribution. This page is a practical inventory, not legal advice.

## Declared licences

| Material | Declared licence | Status |
| --- | --- | --- |
| Python package, CLI, renderer, tests | AGPL-3.0-or-later | Declared in `pyproject.toml`; full text in `LICENSE` |
| Original documentation | CC BY-SA 4.0 | Declared in `provenance.json` and README |
| Original character artwork (`assets/characters/`) | CC BY-SA 4.0 | Declared; original to this project |
| Episode editorial content | CC BY-SA 4.0 | Declared in `publication.license` |
| Daily DAP data | Publisher's terms | Not relicensed here; check the source repository |
| Kokoro code and weights | Apache-2.0 | Upstream; voice provenance per voice |
| mlx-audio | MIT | Runtime dependency |
| Edge TTS client | LGPL-3.0 (client) | Experimental; endpoint is undocumented Microsoft service |
| Cloud providers | Proprietary service terms | Plan-dependent; verify media rights |
| htmx 2.0.11 (`web/static/vendor/`) | 0BSD | Vendored unmodified for the dashboard; licence alongside |
| FFmpeg / libx264 | Build-dependent (GPL/LGPL) | Invoked as a subprocess, not linked |

The AGPL and CC BY-SA texts/notices should ship together. The AGPL text is now
present; a third-party notices file is still needed for the vendored axe-core,
FFmpeg/libx264 and Python dependencies.

## Speech engines and voices

- **Kokoro-82M** is Apache-2.0 for code and weights. The model card welcomes
  commercial deployment, but the upstream `VOICES.md` does not document the
  source dataset for every voice. The “bundled voices are from permitted
  datasets” line in `kokoro_mlx.py` is inherited upstream, not verified per
  voice. Confirm the voices you ship.
- **Edge TTS** is a comparison baseline only. The client is LGPL-3.0; the Read
  Aloud endpoint is undocumented and its terms do not clearly permit commercial
  media. The adapter sets `publishable: false` and `generate_episode_audio`
  refuses it.
- **OpenAI, ElevenLabs, Azure** are proprietary services. Rights depend on your
  plan, voice and use. ElevenLabs cloned voices require explicit consent; this
  project does not clone voices.
- **Pocket TTS** (declared, not wired) is MIT code with CC-BY-4.0 weights, but its
  voice catalogue mixes licences: `expresso/` voices are non-commercial. An
  integration must allow-list CC0/CC-BY voices.
- **Chatterbox** (declared, not wired) is MIT upstream but retired in 2026. **Dia**
  and **CSM** are declared but not wired; CSM adds a gated Llama backbone.
- **Recorded provider** imports human performances only when the manifest records
  confirmed consent and a licence. Without both, output is flagged
  non-publishable.

No voice cloning is used in the pilot. Synthetic presenters are illustrations,
and their voices are synthetic unless replaced by consented recordings. Do not
describe them as human.

## Music and assets

No music is used by default. Supplying a music bed requires `--music-license` and
`--music-source`; the mastering metadata carries the provenance and the result
warns that attribution must be confirmed. Do not add a track whose licence you
cannot name.

The character rigs are original SVG artwork. Do not substitute third-party
character art without recording its licence and provenance.

## Data

Daily DAP is published by its maintainers. The project reads the published JSON;
it does not relicense it. Report hashes and source URLs are in
`episodes/2026-11-26/provenance.json`. Check the Daily DAP repository for its
terms and attribution requirements before republishing derived data.

## Tooling

Playwright is Apache-2.0; Chromium and Google Chrome have their own terms.
`tests/vendor/axe.min.js` is a vendored test dependency (axe-core, MPL-2.0);
keep its notice when updating it. FFmpeg is a subprocess dependency: a GPL build
does not automatically relicense this Python code, but bundling the binary in a
distributed application triggers the LGPL/GPL checklist. Encoding with libx264
also raises H.264 patent questions separate from copyright.

## Before publishing anything

1. Add a consolidated third-party notices file (the AGPL text is present).
2. Record the exact Kokoro voice IDs and verify their provenance.
3. Confirm the data terms for the reporting window.
4. Confirm every music track and image has a recorded licence.
5. Keep the synthetic-media disclosure and the non-conformance statement.
6. Do not claim a licence for a provider's output that the provider does not
   grant.
7. Get human review; a licence review does not replace audio approval.

See [TECHNOLOGY-EVALUATION.md](TECHNOLOGY-EVALUATION.md) for the source-by-source
analysis and [SECURITY.md](SECURITY.md) for secrets handling.
