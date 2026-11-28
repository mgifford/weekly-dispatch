from dispatch.audio.captions import build_cues, to_srt, to_vtt


def _turn():
    text = "Eight of the ninety-nine pages produced no usable results. A failed scan is missing data."
    words = text.split()
    start = 0.0
    timings = []
    for word in words:
        end = start + 0.3
        timings.append({"text": word, "start_s": start, "end_s": end, "source": "estimated"})
        start = end + 0.04
    return {
        "id": "t01", "speaker": "devon", "text": text,
        "start_s": 0.0, "end_s": timings[-1]["end_s"] + 0.2,
        "words": timings, "timing_source": "estimated",
    }


def test_cues_are_ordered_and_do_not_overlap():
    cues = build_cues([_turn()])
    assert len(cues) >= 2
    for previous, current in zip(cues, cues[1:]):
        assert current.start_s >= previous.end_s - 0.001
        assert current.start_s >= previous.start_s


def test_speaker_labels_and_caption_formats():
    cues = build_cues([_turn()])
    vtt = to_vtt(cues, title="Test")
    srt = to_srt(cues)
    assert vtt.startswith("WEBVTT")
    assert "<v Devon>" in vtt
    assert "DEVON:" in srt
    assert "-->" in srt
    assert "00:00:00,000" in srt


def test_long_sentence_is_split_within_cue_budget():
    cues = build_cues([_turn()])
    for cue in cues:
        assert len(cue.text) <= 130
