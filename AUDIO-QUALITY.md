# Audio quality

Audio is the release requirement. A visually polished video with exhausting or
robotic speech is a failed production; simple illustration with a compelling,
intelligible conversation is the acceptable trade. This page defines the
measurable gate and the human gate. Neither gate is currently closed for the
pilot.

## The release gate

An episode recording may be described as ready only when **all** of these hold:

1. A real listener has heard the complete master and the individual exchanges.
2. Pronunciation, speaker distinction, pacing and listening fatigue have been
   rated in the audition lab or dashboard.
3. Loudness and true peak pass the targets below.
4. The recording is publishable: not mock, not experimental Edge, not an
   unconsented recording.
5. `review.json` records the approval with a reviewer name and explicit
   confirmation.

`audio_ready` means generated. It does not mean approved. `episode validate`
reports `preview_ready` as “audio and visuals still need explicit human
approval.” The pilot is in that state, with `approvals: []`.

## Speech engines

| Engine | Role | Publishable | Timing |
| --- | --- | --- | --- |
| Kokoro-82M 4-bit via `mlx-audio` | Default local engine; 283 MB | Yes | Estimated, not aligned |
| Edge TTS | Blind comparison baseline only | **No** by default | Provider word boundaries |
| OpenAI / ElevenLabs / Azure | Optional auditions with keys | Per provider terms | ElevenLabs provider timings; OpenAI/Azure adapter returns none |
| Recorded (human) | Escape hatch from synthetic speech | Only with confirmed consent and a licence | Estimated from turn duration |
| Mock | Tests only; a tone, not speech | **No** | Estimated |

Kokoro is single-speaker. Each turn is synthesised independently, then stitched
with deterministic gaps derived from speaker changes, questions and sentence
endings. Do not describe this as contextual dialogue synthesis.

Measured on the pilot machine (Apple M2, 16 GB): 87.729 s of audio in about 12 s
warm, RTF ≈ 0.14; the first cold synthesis took about 24 s including model and
pipeline load. Those are measured wall times, not energy measurements.

## Master targets

| Property | Target | Pilot actual |
| --- | --- | --- |
| Sample rate / channels | 48 kHz stereo | 48 kHz stereo |
| Integrated loudness | −16 LUFS | **−16.9 LUFS** |
| True peak | below −1 dBTP | **−4.5 dBTP** |
| Loudness range | ≈ 11 LU | **2.5 LU** |
| Clipped samples | 0 | **0** |
| Duration | programme length | **87.729 s** |

The mastering configuration sets the true-peak ceiling to −1.5 dBTP and emits a
warning above −1.0 dBTP; the release rule is “below −1 dBTP.” The pilot's −4.5
dBTP leaves substantial headroom. The 2.5 LU range is narrower than the 11 LU
target; do not call it “dynamic” without measuring again.

The chain in `dispatch/audio/master.py` is deterministic:

1. Measure with `loudnorm` in JSON mode.
2. Apply a second `loudnorm` pass using the measured I, LRA, TP and threshold
   values, with `linear=true`.
3. Write 48 kHz stereo PCM s24le `master.wav` and a 192k MP3.
4. Re-measure the master with `ebur128=peak=true` and count clipped samples by
   decoding to float32 and testing `|sample| ≥ 0.9995`.
5. Write `audio/mastering.json` with the measurement, method and warnings.

Music is off by default. Supplying it requires `--music-license` and
`--music-source`; it is mixed as a fixed −24 dB bed and the warning remains in
the metadata. No music is used in the pilot.

## Verify a master

```zsh
./bin/dispatch audio review episodes/2026-11-26/audio/master.wav
./bin/dispatch audio generate episodes/2026-11-26
jq '.loudness, .clipping, .duration_s' episodes/2026-11-26/audio/mastering.json
```

`audio generate` refuses to run once the review state is `audio_approved` or
`published`; reopening approved audio is an explicit editorial action. It also
refuses any provider result that is not publishable.

## Captions and transcripts

Captions are generated from word timings, not typed separately. Kokoro supplies
no timestamps, so `timing_source` is `estimated` in `audio/timings.json`,
`captions/cues.json`, the VTT/SRT notes and `episode.json`. Sentence boundaries
are exact; word boundaries inside a sentence are proportional estimates. Cues
are capped at roughly two lines of 50 characters, prevented from overlapping,
and given a minimum duration.

Edge TTS returns real word boundaries and reports `timing_source: provider`.
That does not make Edge audio publishable.

The pilot has 22 cues, speaker labels in VTT and SRT, a plain-text transcript,
and an HTML transcript with visual descriptions from the storyboard. The VTT
header correctly says the audio master exists and that human approval is recorded
separately; `review.json` is the authority for approval.

## Human listening checklist

Rate these eight dimensions from 1 to 5, blind where possible:

- naturalness
- intelligibility
- conversational flow
- emotional appropriateness
- pronunciation
- distinction between speakers
- listening fatigue (higher is better)
- overall suitability for publication

The lab stores ratings in `auditions/ratings.jsonl` and never merges them with
automated metrics. A recording approval requires confirmation that the reviewer
listened, checked pronunciation, and checked captions. **No human listening
approval has been recorded for the pilot.**

## Known limits

- Stylised prosody and no emotion control on Kokoro; only speaking rate is
  adjustable. Do not fake style with SSML.
- Estimated word timing; no forced alignment yet.
- No controlled listening test or benchmark has been run.
- No music, no loudness normalisation across multiple episodes, and no
  distribution-platform delivery spec beyond the master and MP3.

See [ACCESSIBILITY.md](ACCESSIBILITY.md) for captions as an accessibility
requirement and [ROADMAP.md](ROADMAP.md) for forced alignment and Pocket TTS.
