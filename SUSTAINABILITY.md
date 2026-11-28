# Sustainability

The honest position is short: **energy and carbon are not measured in this
build.** No kWh figure, no CO₂e figure and no “green episode” claim is published.
Wall time, file size, cache hits and estimated cost are recorded because they are
observable; they are not substitutes for a power measurement.

## Why energy is null

- CodeCarbon's Apple Silicon backend is a **TDP model** (thermal design power ×
  utilisation), not a hardware meter. Its own accuracy documentation reports wide
  deviation from hardware counters.
- `powermetrics` can read Apple Silicon power counters, but requires root. Making
  passwordless `sudo` a dependency of an unattended render pipeline is a security
  decision nobody has made.
- Battery current maths only works on battery and is machine-wide, not per-stage.
- Remote providers do not expose per-request energy. A token-based model of
  someone else's datacentre is an estimate, not a measurement here.

`dispatch/resources.py` therefore writes:

```json
"energy": {
  "wh": null,
  "method": "not measured: CodeCarbon's Apple Silicon backend is a TDP model, and powermetrics requires root. ..."
}
```

A non-null `energy_wh` without a documented measurement method should be treated
as a bug. The configuration contains a grid-intensity constant and an electricity
price for future estimates, but they are not used to produce published output.

## What is measured instead

| Signal | Honest use |
| --- | --- |
| `wall_s` per stage | Capacity planning; regression detection on the same host |
| Audio/video duration | RTF and render-rate comparisons |
| `peak_memory_mb` where exposed | Model and process sizing |
| Cache hits/misses | Avoided synthesis work |
| Output bytes | Storage and transfer planning |
| `cost_usd` | Estimated spend; not an invoice |

Pilot facts: 87.729 s of audio synthesised in 12.273 s warm (RTF ≈ 0.14); 2,106
frames rendered in 79.397 s; 5,662,048-byte 720p preview; 283 MB Kokoro model;
local marginal cost $0. These are not energy numbers.

## Design choices that reduce waste

- **Local model, explicit download.** Kokoro is 283 MB, not a multi-gigabyte
  engine, and is never fetched without `--allow-download`.
- **Content-addressed speech cache.** A changed line regenerates affected turns
  only; the pilot reused 17 of 19 turns after an edit.
- **Preview before final.** 720p at 24 fps is the default review artefact; a
  10–15 second render is enough for most stage checks.
- **No always-on services.** There is no Docker image, no Node build and no
  hosted backend. The local server runs only while reviewing.
- **No music by default.** A music bed adds a licensed asset and another mix
  stage; it is opt-in with provenance.
- **No automatic publishing.** Failed or partial work is not pushed repeatedly
  through a pipeline; a human decides.
- **Cached upstream data.** Daily DAP reports are conditional-fetched and stored
  locally; the adapter does not rescan websites.
- **No fabricated offsets.** The project does not buy credibility with a
  tree-planting or renewable-energy claim.

## If energy measurement is added

Define the method before publishing a number:

1. State the hardware, OS, power source (AC/battery) and measurement tool.
2. Prefer whole-system power sampled during the stage, with idle baseline
   subtracted; document the sampling interval.
3. Record uncertainty and whether the value is measured or modelled.
4. Keep `energy_wh: null` when only a model exists. A separate
   `energy_estimate_wh` field, clearly labelled, is acceptable; mixing the two is
   not.
5. Do not compare devices or providers from modelled values.
6. If a carbon figure is derived, publish the grid-intensity source, region and
   timestamp alongside it. Do not present a yearly average as this run's impact.
7. Update `RESOURCES.md`, `HANDOFF.md` and the episode schema together.

Until then, the correct sustainability sentence is: “Energy was not measured;
wall time, output size and estimated cost are recorded instead.” That is less
satisfying than a dashboard and more useful than a fabricated decimal.

See [RESOURCES.md](RESOURCES.md) for the logs and [TECHNOLOGY-EVALUATION.md](TECHNOLOGY-EVALUATION.md)
for the platform analysis.
