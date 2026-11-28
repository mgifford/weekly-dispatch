"""Deterministic mock provider for tests — deliberately not publishable.

The output is a speech-shaped tone pattern with a clear alert chime, never a
synthesised human voice. It exists so the whole pipeline (timing, caching,
mixing, captioning, approval gates) can be exercised offline and in CI without
downloading models or spending money.
"""

from __future__ import annotations

import hashlib

import numpy as np

from ..config import Runtime
from ..util import count_words, sha256_text
from .base import (
    Capability,
    ProviderInfo,
    ProviderKind,
    ProviderStatus,
    SpeechProvider,
    SynthesisRequest,
    SynthesisResult,
    Voice,
    estimate_word_timings,
    split_sentences,
)

INFO = ProviderInfo(
    id="mock",
    name="Mock (test tone, NOT speech)",
    kind=ProviderKind.MOCK,
    description="Deterministic synthetic tone pattern for automated tests. Never publishable.",
    code_license="AGPL-3.0-or-later (this repository)",
    weights_license=None,
    model="dispatch-mock-v1",
    model_size_mb=0,
    capabilities=frozenset(
        {Capability.SINGLE_SPEAKER, Capability.VOICE_SELECTION, Capability.SPEECH_RATE,
         Capability.SEED, Capability.WORD_TIMESTAMPS, Capability.LOCAL}
    ),
    unsupported={
        "multi_speaker": "Mock provider has no notion of speakers, only test voices.",
        "contextual_dialogue": "Not applicable.",
        "style_direction": "Not applicable.",
        "phoneme_timestamps": "Not applicable.",
        "streaming": "Batch only.",
        "voice_cloning": "Not applicable.",
    },
    cost_usd_per_1k_chars=0.0,
    notes="Produces an audible 880 Hz alert tone plus noise bursts. publishable=False.",
)


class MockProvider(SpeechProvider):
    INFO = INFO

    def status(self) -> ProviderStatus:
        return ProviderStatus(self.info.id, True, "Always available; output is not speech.")

    def voices(self) -> list[Voice]:
        return [
            Voice("mock_maya", "Mock Maya", self.info.id, gender="female", traits="tone"),
            Voice("mock_devon", "Mock Devon", self.info.id, gender="male", traits="tone"),
        ]

    def synthesize(self, request: SynthesisRequest) -> SynthesisResult:
        seed = request.seed if request.seed is not None else int(sha256_text(request.text)[:8], 16)
        rng = np.random.default_rng(seed)
        rate = 16_000
        words = split_sentences(request.text)
        count = max(1, count_words(request.text))
        # ~0.30 s per word at speed 1.0, clamped to a sane audition length.
        duration = max(0.6, min(60.0, count * 0.30 / max(0.5, request.speed)))
        n = int(rate * duration)
        t = np.arange(n) / rate
        base = 165.0 if request.voice.endswith("devon") else 220.0
        # Speech-like syllable envelope, not intelligible by design.
        envelope = (np.sin(2 * np.pi * 3.2 * t) * 0.5 + 0.5) ** 2
        tone = 0.12 * np.sin(2 * np.pi * base * t + 0.3 * np.sin(2 * np.pi * 2.0 * t))
        noise = 0.02 * rng.standard_normal(n)
        audio = (tone * envelope + noise).astype(np.float32)
        # Unmissable alert chime at the start.
        chime_n = min(n, int(rate * 0.35))
        audio[:chime_n] += 0.25 * np.sin(2 * np.pi * 1000.0 * t[:chime_n])
        audio = np.clip(audio, -0.9, 0.9)
        timing_words = estimate_word_timings(request.text, 0.0, duration)
        for word in timing_words:
            word.source = "estimated"
        return SynthesisResult(
            provider_id=self.info.id,
            model=self.info.model or "dispatch-mock-v1",
            voice=request.voice,
            text=request.text,
            audio=audio,
            sample_rate=rate,
            duration_s=duration,
            words=timing_words,
            seed=seed,
            parameters={"speed": request.speed, "mock": True},
            resource={"wall_s": 0.0, "measured": False, "notes": "Synthetic; no real synthesis cost."},
            cost_usd=0.0,
            publishable=False,
            warnings=["MOCK AUDIO — a test tone, not speech. Never publish."],
        )
