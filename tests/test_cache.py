from dispatch.audio import dialogue as dialogue_module
from dispatch.audio.dialogue import TurnSpec, render_dialogue
from dispatch.config import Runtime
from dispatch.providers import load_provider


def _turns():
    return [
        TurnSpec("t01", "maya", "A short question about the page.", 1.0),
        TurnSpec("t02", "devon", "A short answer about the evidence.", 1.0),
    ]


def test_second_render_hits_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(dialogue_module, "SPEECH_CACHE", tmp_path)
    provider = load_provider("mock", runtime=Runtime())
    voices = {"maya": "mock_maya", "devon": "mock_devon"}
    first = render_dialogue(_turns(), provider=provider, voice_for_speaker=voices, episode_seed="test")
    assert first.cache_hits == 0 and first.cache_misses == 2
    second = render_dialogue(_turns(), provider=provider, voice_for_speaker=voices, episode_seed="test")
    assert second.cache_hits == 2 and second.cache_misses == 0
    assert abs(first.duration_s - second.duration_s) < 0.05


def test_regenerating_one_turn_only_synthesises_that_turn(tmp_path, monkeypatch):
    monkeypatch.setattr(dialogue_module, "SPEECH_CACHE", tmp_path)
    provider = load_provider("mock", runtime=Runtime())
    voices = {"maya": "mock_maya", "devon": "mock_devon"}
    render_dialogue(_turns(), provider=provider, voice_for_speaker=voices, episode_seed="test")
    again = render_dialogue(
        _turns(), provider=provider, voice_for_speaker=voices, episode_seed="test",
        regenerate_turn_ids={"t02"},
    )
    assert again.cache_hits == 1
    assert again.cache_misses == 1
