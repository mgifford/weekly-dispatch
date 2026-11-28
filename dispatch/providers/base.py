"""Common speech-provider contract.

The point of this module is honesty. Providers differ enormously: some are
multi-speaker, some return word timings, some can only render one voice at a
time, some cannot be used commercially, some cannot run on this machine.
Instead of flattening those differences, every adapter declares a capability
set and an explicit reason for anything it cannot do.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Iterable, Sequence

import numpy as np

from ..config import Runtime, Settings, SETTINGS
from ..util import DispatchError, UnsupportedCapability, iso, sha256_text


class Capability(str, Enum):
    SINGLE_SPEAKER = "single_speaker"
    MULTI_SPEAKER = "multi_speaker"
    CONTEXTUAL_DIALOGUE = "contextual_dialogue"
    VOICE_SELECTION = "voice_selection"
    SPEECH_RATE = "speech_rate"
    STYLE_DIRECTION = "style_direction"
    PRONUNCIATION_DICT = "pronunciation_dict"
    SEED = "seed"
    SPEAKER_TIMESTAMPS = "speaker_timestamps"
    WORD_TIMESTAMPS = "word_timestamps"
    PHONEME_TIMESTAMPS = "phoneme_timestamps"
    STREAMING = "streaming"
    LOCAL = "local"
    REMOTE = "remote"
    VOICE_CLONING = "voice_cloning"


class ProviderKind(str, Enum):
    LOCAL = "local"
    REMOTE = "remote"
    HUMAN = "human"
    MOCK = "mock"


@dataclass(frozen=True)
class Voice:
    id: str
    name: str
    provider: str
    locale: str = "en-US"
    gender: str | None = None
    traits: str = ""
    grade: str | None = None
    license: str | None = None
    source: str | None = None

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "provider": self.provider,
            "locale": self.locale,
            "gender": self.gender,
            "traits": self.traits,
            "grade": self.grade,
            "license": self.license,
            "source": self.source,
        }


@dataclass
class ProviderInfo:
    id: str
    name: str
    kind: ProviderKind
    description: str
    code_license: str
    weights_license: str | None = None
    voice_license: str | None = None
    model: str | None = None
    model_size_mb: float | None = None
    docs_url: str | None = None
    env_vars: tuple[str, ...] = ()
    capabilities: frozenset[Capability] = frozenset()
    unsupported: dict[str, str] = field(default_factory=dict)
    cost_usd_per_1k_chars: float | None = None
    cost_note: str | None = None
    implemented: bool = True
    notes: str = ""

    def supports(self, capability: Capability) -> bool:
        return capability in self.capabilities

    def why_not(self, capability: Capability) -> str:
        return self.unsupported.get(
            capability.value,
            "This provider does not document this capability; the adapter does not attempt it.",
        )

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "kind": self.kind.value,
            "description": self.description,
            "implemented": self.implemented,
            "code_license": self.code_license,
            "weights_license": self.weights_license,
            "voice_license": self.voice_license,
            "model": self.model,
            "model_size_mb": self.model_size_mb,
            "docs_url": self.docs_url,
            "env_vars": list(self.env_vars),
            "capabilities": sorted(c.value for c in self.capabilities),
            "unsupported": dict(self.unsupported),
            "cost_usd_per_1k_chars": self.cost_usd_per_1k_chars,
            "cost_note": self.cost_note,
            "notes": self.notes,
        }


@dataclass
class ProviderStatus:
    provider_id: str
    available: bool
    reason: str = ""
    details: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "provider_id": self.provider_id,
            "available": self.available,
            "reason": self.reason,
            "details": self.details,
        }


@dataclass
class SynthesisRequest:
    text: str
    voice: str
    speed: float = 1.0
    style: str | None = None
    seed: int | None = None
    language: str = "en"
    speaker: str | None = None
    pronunciations: dict[str, str] = field(default_factory=dict)
    context_before: Sequence[str] = ()
    context_after: Sequence[str] = ()
    previous_text: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class WordTiming:
    text: str
    start_s: float
    end_s: float
    source: str = "estimated"  # provider | estimated | aligned

    def as_dict(self) -> dict:
        return {
            "text": self.text,
            "start_s": round(self.start_s, 3),
            "end_s": round(self.end_s, 3),
            "source": self.source,
        }


@dataclass
class SegmentTiming:
    text: str
    start_s: float
    end_s: float

    def as_dict(self) -> dict:
        return {"text": self.text, "start_s": round(self.start_s, 3), "end_s": round(self.end_s, 3)}


@dataclass
class SynthesisResult:
    provider_id: str
    model: str
    voice: str
    text: str
    audio: np.ndarray  # float32 mono
    sample_rate: int
    duration_s: float
    words: list[WordTiming] = field(default_factory=list)
    segments: list[SegmentTiming] = field(default_factory=list)
    visemes: list[dict] = field(default_factory=list)
    seed: int | None = None
    parameters: dict[str, Any] = field(default_factory=dict)
    resource: dict[str, Any] = field(default_factory=dict)
    cost_usd: float | None = None
    publishable: bool = True
    warnings: list[str] = field(default_factory=list)
    warnings_display: list[str] = field(default_factory=list)
    created_at: str = field(default_factory=iso)

    @property
    def timing_source(self) -> str:
        if not self.words:
            return "none"
        sources = {w.source for w in self.words}
        if sources == {"provider"}:
            return "provider"
        if "provider" in sources:
            return "mixed"
        return "estimated"

    def metadata(self) -> dict:
        return {
            "provider": self.provider_id,
            "model": self.model,
            "voice": self.voice,
            "text_sha256": sha256_text(self.text),
            "seed": self.seed,
            "parameters": self.parameters,
            "sample_rate": self.sample_rate,
            "duration_s": round(self.duration_s, 3),
            "timing_source": self.timing_source,
            "publishable": self.publishable,
            "created_at": self.created_at,
        }


class SpeechProvider(ABC):
    """Adapters implement ``status``, ``voices`` and ``synthesize``."""

    INFO: ProviderInfo

    def __init__(self, runtime: Runtime | None = None, settings: Settings = SETTINGS):
        self.runtime = runtime or Runtime()
        self.settings = settings

    # -- discovery -------------------------------------------------------
    @property
    def info(self) -> ProviderInfo:
        return self.INFO

    @abstractmethod
    def status(self) -> ProviderStatus:
        ...

    def voices(self) -> list[Voice]:
        return []

    def voice(self, voice_id: str) -> Voice:
        for voice in self.voices():
            if voice.id == voice_id:
                return voice
        raise DispatchError(
            f"Voice '{voice_id}' is not in {self.info.id}'s catalog. "
            f"Try `dispatch voices list --provider {self.info.id}`."
        )

    def require(self, capability: Capability, purpose: str) -> None:
        if not self.info.supports(capability):
            raise UnsupportedCapability(
                f"{self.info.name} cannot {purpose}: {self.info.why_not(capability)}"
            )

    # -- cost ------------------------------------------------------------
    def estimate_cost(self, char_count: int) -> float:
        rate = self.info.cost_usd_per_1k_chars
        return round((char_count / 1000.0) * rate, 4) if rate else 0.0

    # -- synthesis -------------------------------------------------------
    @abstractmethod
    def synthesize(self, request: SynthesisRequest) -> SynthesisResult:
        ...

    def synthesize_dialogue(
        self,
        requests: Sequence[SynthesisRequest],
        *,
        on_progress=None,
    ) -> list[SynthesisResult]:
        """Default: one independent synthesis per turn.

        Providers that can generate a whole conversation should override this.
        The default deliberately does *not* claim contextual continuity.
        """
        results: list[SynthesisResult] = []
        for index, request in enumerate(requests):
            if on_progress:
                on_progress(index, len(requests), request)
            results.append(self.synthesize(request))
        return results


# --------------------------------------------------------------------------
# Text helpers shared by adapters
# --------------------------------------------------------------------------
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'“‘])")
_ABBREVIATIONS = ("Mr.", "Mrs.", "Ms.", "Dr.", "St.", "U.S.", "e.g.", "i.e.", "vs.", "No.")


def split_sentences(text: str) -> list[str]:
    """Conservative sentence splitter that protects common abbreviations."""
    protected = text
    for i, abbr in enumerate(_ABBREVIATIONS):
        protected = protected.replace(abbr, abbr.replace(".", f"\u2024{i}\u2024"))
    parts = _SENTENCE_RE.split(protected.strip())
    restored = []
    for part in parts:
        for i, abbr in enumerate(_ABBREVIATIONS):
            part = part.replace(abbr.replace(".", f"\u2024{i}\u2024"), abbr)
        if part.strip():
            restored.append(part.strip())
    return restored or ([text.strip()] if text.strip() else [])


def apply_pronunciations(text: str, pronunciations: dict[str, str]) -> str:
    """Simple, predictable respelling substitution (not phoneme injection)."""
    if not pronunciations:
        return text
    for source in sorted(pronunciations, key=len, reverse=True):
        target = pronunciations[source]
        text = re.sub(rf"(?<![\w-]){re.escape(source)}(?![\w-])", target, text)
    return text


def _syllable_weight(token: str) -> float:
    core = re.sub(r"[^A-Za-z0-9']", "", token).lower()
    if not core:
        return 0.0
    groups = re.findall(r"[aeiouy]+", core)
    syllables = max(1, len(groups))
    # Long words are usually spoken slightly faster per syllable; numbers and
    # acronyms are spoken letter/word by letter/word and need more time.
    weight = syllables ** 0.92
    if core.isdigit():
        weight *= 1.35
    elif core.isupper() and len(core) > 1:
        weight *= 1.3
    return weight


def estimate_word_timings(text: str, start_s: float, duration_s: float) -> list[WordTiming]:
    """Proportional word timing, explicitly marked as estimated.

    This is good enough to drive captions and stylised lip flaps, but it is not
    an alignment measurement. Callers must keep ``source='estimated'``.
    """
    tokens = [t for t in re.split(r"\s+", text.strip()) if t]
    if not tokens or duration_s <= 0:
        return []
    weights = [_syllable_weight(t) for t in tokens]
    total = sum(w for w in weights if w > 0) or float(len(tokens))
    # Leave a little breath at each end; words do not fill the full waveform.
    speak_start = start_s + min(0.06, duration_s * 0.02)
    speak_duration = max(0.01, duration_s - 2 * min(0.06, duration_s * 0.02))
    cursor = speak_start
    timings: list[WordTiming] = []
    for token, weight in zip(tokens, weights):
        share = max(0.0, weight) / total
        span = speak_duration * share
        timings.append(
            WordTiming(text=token, start_s=cursor, end_s=cursor + span, source="estimated")
        )
        cursor += span
    return timings


def pronunciations_from(value: dict[str, str] | None) -> dict[str, str]:
    return dict(value or {})


def merge_capabilities(*caps: Iterable[Capability]) -> frozenset[Capability]:
    merged: set[Capability] = set()
    for group in caps:
        merged.update(group)
    return frozenset(merged)
