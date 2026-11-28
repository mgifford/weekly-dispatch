# Resources and measurement

The project records what it can measure — wall time, audio/video duration, cache
behaviour, peak memory where exposed, and estimated API cost — and leaves energy
unmeasured. The distinction is not cosmetic: a modelled number presented as a
meter reading is a false claim.

## Where the numbers live

| Path | Contents |
| --- | --- |
| `var/resource-log.jsonl` | Append-only per-stage entries from every run |
| `episodes/2026-11-26/resources.json` | Snapshot for the pilot, grouped by stage |
| `episodes/2026-11-26/audio/generation-metadata.json` | Per-turn synthesis resources and cache |
| `episodes/2026-11-26/audio/mastering.json` | Loudness, clipping, settings |
| `episodes/2026-11-26/video/render-metadata.json` | Frames, wall time, bytes, hash per output |
| `episodes/2026-11-26/provenance.json` | Report hashes and reproducibility notes |

An entry records `stage`, `wall_s`, optional `audio_s` / `video_s`, `provider`,
`model`, `cost_usd`, `peak_memory_mb`, `energy_wh` (null), an `energy_method`
string explaining why, and free-text notes. A null is information.

## Pilot measurements

The pilot log has 20 entries. Four stages account for the work:

| Stage | Entries | Cumulative wall | What it covers |
| --- | --- | --- | --- |
| `editorial_generation` | 5 | 0.31 s | evidence, five candidates, script, claims |
| `speech_synthesis` | 4 | 36.38 s | cold and warm runs, including model load once |
| `audio_mastering` | 4 | 22.13 s | two-pass loudnorm, verification, MP3 |
| `video_render` | 7 | 424.93 s | three 12 s smoke tests, two preview attempts, two 1080p finals |

The episode snapshot's `measured.wall_s` is **483.75 s** and its audio total is
**691.87 s** because entries include repeated runs and retries. It is a log
total, not the duration of one clean production. Do not present it as a
per-episode cost.

The meaningful single-run figures are:

- **Kokoro warm:** 87.729 s of audio in **12.273 s** (RTF ≈ 0.14); peak memory
  about 1.3 GB. The cold run took **23.968 s** for 82.749 s of audio and included
  model/pipeline load.
- **Cache reuse:** after a one-line change, 2 of 19 turns regenerated and 17 were
  cache hits. A fully warm run produced 19 hits and 0 misses in 0.058 s.
- **720p render:** 2,106 frames / 87.729 s in **79.397 s**, 5,662,048 bytes.
- **1080p captioned:** 2,106 frames / 87.729 s in **111.472 s**, 8,179,649 bytes.
- **1080p clean:** 2,106 frames / 87.729 s in **109.971 s**, 7,997,030 bytes.
- **12 s render:** 288 frames in 14.36 / 14.43 / 15.31 s across three runs.
- **Cost:** `$0` for the local pilot. Provider costs are estimates, not invoices.

`episodes/2026-11-26/audio/master.wav` is about 24 MB, the MP3 about 2 MB, the
preview about 5.66 MB and each 1080p file about 8 MB. Those are file sizes, not
energy or carbon.

## Caching

Speech is content-addressed under `.cache/speech/`. The key includes the cache
schema, provider, model, voice, exact text, speed, style, seed, pronunciations
and language. Changing a line changes only the affected turns. Cache hits are
recorded as measured with `wall_s: 0.0`; they are not free in storage.

```zsh
./bin/dispatch clean --dry-run   # inspect what would be removed
./bin/dispatch clean             # speech caches only
./bin/dispatch resources report
jq '.measured, .by_stage, .energy' episodes/2026-11-26/resources.json
du -sh .cache episodes/2026-11-26/audio episodes/2026-11-26/video
```

`clean` must never remove evidence, claims, masters or renders. The current
implementation targets speech caches; verify before changing it.

## Cost and budget guards

- `DISPATCH_MAX_MODEL_DOWNLOAD_MB` defaults to 1024; the Kokoro model is 283 MB
  and still requires `--allow-download` or `DISPATCH_ALLOW_MODEL_DOWNLOAD=1`.
- `DISPATCH_MAX_COST_USD` defaults to **$0.50 per request**; a cloud call above
  the estimate is refused unless `--allow-cost` is passed.
- Cloud adapters require keys. They are unavailable without them, not silently
  mocked.
- Every cloud result records estimated cost and local wall time. It cannot
  observe the provider's energy, CPU or billing.

## What is not measured

- **Energy.** `energy_wh` is `null` and `energy_method` explains why: CodeCarbon's
  Apple Silicon backend is a TDP model, and `powermetrics` requires root. See
  [SUSTAINABILITY.md](SUSTAINABILITY.md).
- **Human production time.** The 30-minute active human-work target has **not**
  been measured. Do not claim it.
- **Remote provider resources.** Only local wall time and transfer size are
  visible; service-side compute is not.
- **Render total cost across machines.** The 79.4 s figure is one M2 host, one
  build, one 720p preview.

Use wall time to plan capacity, not as a sustainability metric. Use the logged
cost as an estimate, not an invoice. Use the hashes and metadata to compare runs;
do not compare a warm cache hit with a cold synthesis.
