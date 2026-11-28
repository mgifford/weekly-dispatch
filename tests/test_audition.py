from dispatch.audition import redacted_audition
from dispatch.providers.base import estimate_word_timings


def _manifest(**overrides):
    manifest = {
        "id": "20261126-120000-short-kokoro",
        "created_at": "2026-11-26T20:00:00Z",
        "script": {"id": "short", "title": "The bus-stop question", "demo": False},
        "provider": "kokoro",
        "provider_name": "Kokoro-82M (MLX, local)",
        "model": "mlx-community/Kokoro-82M-4bit",
        "voices": {"maya": "af_heart", "devon": "am_michael"},
        "duration_s": 29.0,
        "publishable": True,
        "timing_source": "estimated",
        "generation_s": 1.2,
        "resources": {"rtf": 0.04},
        "loudness": {"integrated_lufs": -16.9},
        "cache": {"hits": 8, "misses": 0},
        "warnings": [],
        "blind": True,
        "revealed": False,
        "label": "A",
        "audio": {"turns": {}, "mp3": "x", "master_wav": "y"},
        "ratings": [],
        "approvals": [],
        "hosts": {"maya": {"name": "Maya"}},
    }
    manifest.update(overrides)
    return manifest


def test_blind_audition_hides_identity_until_revealed():
    hidden = redacted_audition(_manifest())
    assert hidden["provider"] == "hidden"
    assert hidden["voices"] == {}
    assert hidden["label"] == "A"
    revealed = redacted_audition(_manifest(revealed=True))
    assert revealed["provider"] == "kokoro"
    assert revealed["voices"]["maya"] == "af_heart"


def test_non_blind_audition_is_not_redacted():
    data = redacted_audition(_manifest(blind=False))
    assert data["provider"] == "kokoro"


def test_word_timings_are_monotonic_and_marked_estimated():
    words = estimate_word_timings("A short sentence about evidence.", 1.0, 2.5)
    assert len(words) == 5
    assert words[0].start_s >= 1.0
    for previous, current in zip(words, words[1:]):
        assert current.start_s >= previous.start_s - 1e-9
        assert current.end_s >= current.start_s
    assert all(word.source == "estimated" for word in words)
