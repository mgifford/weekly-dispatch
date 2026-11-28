from dispatch.config import Runtime
from dispatch.providers import Capability, load_provider
from dispatch.providers.base import SynthesisRequest


def test_kokoro_declares_capabilities_and_limits():
    provider = load_provider("kokoro", runtime=Runtime())
    info = provider.info
    assert info.supports(Capability.LOCAL)
    assert info.supports(Capability.SINGLE_SPEAKER)
    assert not info.supports(Capability.MULTI_SPEAKER)
    assert "single-speaker" in info.why_not(Capability.MULTI_SPEAKER).lower()
    assert not info.supports(Capability.WORD_TIMESTAMPS)
    assert "estimate" in info.why_not(Capability.WORD_TIMESTAMPS).lower()


def test_mock_audio_is_never_publishable():
    provider = load_provider("mock", runtime=Runtime())
    result = provider.synthesize(SynthesisRequest(text="Testing one two.", voice="mock_maya"))
    assert result.publishable is False
    assert any("MOCK" in warning for warning in result.warnings)
    assert result.duration_s > 0


def test_unknown_voice_is_a_helpful_error():
    provider = load_provider("mock", runtime=Runtime())
    try:
        provider.voice("nope")
    except Exception as exc:
        assert "dispatch voices list" in str(exc)
    else:
        raise AssertionError("expected a helpful error")


def test_every_provider_has_license_metadata():
    from dispatch.providers import all_infos

    for info in all_infos():
        assert info.code_license, info.id
        assert info.kind
