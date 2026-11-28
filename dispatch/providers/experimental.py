"""Explicitly declared but not-yet-wired local engines.

These appear in the capability registry so users can see what exists and why it
is not the default. They do not pretend to work: ``implemented=False``, they
report an actionable reason, and synthesis refuses rather than silently falling
back to a different engine.

Wiring one of these in means: (1) verify the model/voice licences, (2) measure
the download and peak memory, (3) implement ``synthesize`` against mlx-audio,
(4) add an opt-in integration test that does not run in CI by default.
"""

from __future__ import annotations

from ..config import Runtime
from ..util import ProviderUnavailable
from .base import (
    Capability,
    ProviderInfo,
    ProviderKind,
    ProviderStatus,
    SpeechProvider,
    SynthesisRequest,
    SynthesisResult,
    Voice,
)


class _DeclaredOnly(SpeechProvider):
    REASON = "Adapter not implemented in this build."

    def status(self) -> ProviderStatus:
        return ProviderStatus(self.info.id, False, self.REASON)

    def voices(self) -> list[Voice]:
        return []

    def synthesize(self, request: SynthesisRequest) -> SynthesisResult:
        raise ProviderUnavailable(self.REASON)


class PocketTTSProvider(_DeclaredOnly):
    REASON = (
        "Pocket TTS is not wired into this build. It is the leading next local candidate "
        "(~236 MB English checkpoint, MIT code, CC-BY-4.0 weights, active in late 2026), "
        "but its voice subsets differ in licence: expresso/ voices are non-commercial. "
        "An integration must allow-list CC0/CC-BY voices. See TECHNOLOGY-EVALUATION.md."
    )
    INFO = ProviderInfo(
        id="pocket",
        name="Pocket TTS (Kyutai) — not wired",
        kind=ProviderKind.LOCAL,
        description="Small streaming TTS from Kyutai; candidate second local engine.",
        code_license="See kyutai-labs/pocket-tts",
        weights_license="See upstream model card",
        model="kyutai/pocket-tts",
        model_size_mb=236,
        docs_url="https://github.com/kyutai-labs/pocket-tts",
        capabilities=frozenset(
            {Capability.SINGLE_SPEAKER, Capability.VOICE_SELECTION, Capability.SPEECH_RATE,
             Capability.STREAMING, Capability.LOCAL}
        ),
        unsupported={
            "multi_speaker": "Upstream is single-speaker.",
            "word_timestamps": "Not exposed through the planned adapter.",
            "phoneme_timestamps": "Not exposed.",
            "seed": "Unknown/unverified.",
            "style_direction": "Not documented.",
        },
        implemented=False,
        notes="Declared for planning; no model download or synthesis is attempted.",
    )


class ChatterboxProvider(_DeclaredOnly):
    REASON = (
        "Chatterbox is not wired in this build. Its upstream README marked the project "
        "as no longer maintained in August 2026 (archive only), the checkpoint plus s3gen "
        "is roughly 2 GB, and it needs a reference voice. Treat it as retired, not as "
        "state-of-the-art, and request approval before adding it."
    )
    INFO = ProviderInfo(
        id="chatterbox",
        name="Chatterbox (Resemble) — retired, not wired",
        kind=ProviderKind.LOCAL,
        description="Expressive English TTS with emotion exaggeration control and reference-voice conditioning.",
        code_license="MIT (upstream)",
        weights_license="MIT (upstream); verify",
        model="resemble-ai/chatterbox",
        model_size_mb=2000,
        docs_url="https://github.com/resemble-ai/chatterbox",
        capabilities=frozenset(
            {Capability.SINGLE_SPEAKER, Capability.STYLE_DIRECTION, Capability.LOCAL,
             Capability.VOICE_CLONING}
        ),
        unsupported={
            "multi_speaker": "Single speaker per generation.",
            "word_timestamps": "No timestamps from the model; alignment would be required.",
            "seed": "Not exposed by the planned adapter.",
            "remote": "Local only.",
        },
        implemented=False,
        notes="Would be the strongest local emotional-performance candidate if disk allows.",
    )


class DiaProvider(_DeclaredOnly):
    REASON = (
        "Dia is a 1.6B native dialogue model with about 6.4 GB of weights. It is the most "
        "interesting option for contextual two-speaker audio, but it is too large to "
        "download without explicit approval and has no verified Apple-Silicon path here."
    )
    INFO = ProviderInfo(
        id="dia",
        name="Dia (Nari Labs) — not wired",
        kind=ProviderKind.LOCAL,
        description="Native multi-speaker dialogue TTS with non-verbal sounds; licence and hardware caveats apply.",
        code_license="Apache-2.0 (upstream)",
        weights_license="Apache-2.0 (upstream); verify",
        model="nari-labs/Dia-1.6B",
        model_size_mb=6400,
        docs_url="https://github.com/nari-labs/dia",
        capabilities=frozenset(
            {Capability.MULTI_SPEAKER, Capability.CONTEXTUAL_DIALOGUE, Capability.LOCAL}
        ),
        unsupported={
            "word_timestamps": "Not provided by the planned adapter.",
            "phoneme_timestamps": "Not provided.",
            "seed": "Unverified.",
            "voice_selection": "Speaker tags, not a voice catalogue.",
        },
        implemented=False,
        notes="Represents the contextual-dialogue branch of the architecture, not a working engine.",
    )


class SesameProvider(_DeclaredOnly):
    REASON = (
        "Sesame CSM is not wired in this build. It is a speech-to-speech conversational "
        "model with roughly 6.2 GB of weights and a gated Llama backbone; its README "
        "assumes CUDA. Using it for narrated dialogue needs careful evaluation."
    )
    INFO = ProviderInfo(
        id="sesame",
        name="Sesame CSM — not wired",
        kind=ProviderKind.LOCAL,
        description="Conversational speech model with context conditioning; heavy and not a drop-in TTS.",
        code_license="Apache-2.0 (upstream)",
        weights_license="Apache-2.0 (upstream); verify",
        model="sesame/csm-1b",
        model_size_mb=6200,
        docs_url="https://github.com/SesameAILabs/csm",
        capabilities=frozenset(
            {Capability.SINGLE_SPEAKER, Capability.CONTEXTUAL_DIALOGUE, Capability.LOCAL}
        ),
        unsupported={"word_timestamps": "Not exposed.", "phoneme_timestamps": "Not exposed."},
        implemented=False,
        notes="Declared for evaluation completeness.",
    )


class GenericMLXProvider(_DeclaredOnly):
    REASON = (
        "Generic MLX provider is a placeholder for other mlx-audio models. "
        "Set a supported model id and implement its voice/timing contract before use."
    )
    INFO = ProviderInfo(
        id="mlx",
        name="Generic MLX model — not wired",
        kind=ProviderKind.LOCAL,
        description="Escape hatch for additional mlx-audio TTS models.",
        code_license="AGPL-3.0-or-later (adapter)",
        weights_license="Depends on the chosen model",
        model="(configured at runtime)",
        model_size_mb=None,
        docs_url="https://github.com/Blaizzy/mlx-audio",
        capabilities=frozenset({Capability.SINGLE_SPEAKER, Capability.LOCAL}),
        unsupported={},
        implemented=False,
        notes="Deliberately not a magic universal adapter: model-specific contracts must be verified.",
    )
