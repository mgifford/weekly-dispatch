"""Kokoro-82M via MLX — the default local engine on Apple Silicon.

Why Kokoro first: 82M parameters, Apache-2.0 weights, ~283 MB at 4-bit, runs on
the M2 GPU through MLX, and sounds markedly more natural than formant/robotic
TTS. It is a single-speaker model: we synthesise one turn at a time and stitch,
so we do not claim conversational context preservation.

Timing honesty: Kokoro does not return word or phoneme timestamps. We split each
turn into sentences (exact sentence boundaries) and estimate word boundaries
proportionally inside each sentence. Captions therefore carry
``timing_source: estimated``. Rhubarb/forced alignment is a later upgrade.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np

from ..config import CONTENT_DIR, CACHE_DIR, Runtime
from ..util import (
    DispatchError,
    ProviderUnavailable,
    human_duration,
    peak_rss_mb,
    probe_audio,
    silence_trim_bounds,
)
from .base import (
    Capability,
    ProviderInfo,
    ProviderKind,
    ProviderStatus,
    SegmentTiming,
    SpeechProvider,
    SynthesisRequest,
    SynthesisResult,
    Voice,
    apply_pronunciations,
    estimate_word_timings,
    split_sentences,
)

MODEL_ID = "mlx-community/Kokoro-82M-4bit"
MODEL_FILE = "kokoro-v1_0.safetensors"
MODEL_SIZE_MB = 283.0
VOICE_CATALOG = CONTENT_DIR / "voices" / "kokoro.json"
SENTENCE_GAP_S = 0.12

INFO = ProviderInfo(
    id="kokoro",
    name="Kokoro-82M (MLX, local)",
    kind=ProviderKind.LOCAL,
    description="Small, high-quality single-speaker neural TTS running natively on Apple Silicon via MLX.",
    code_license="Apache-2.0 (mlx-audio, Kokoro)",
    weights_license="Apache-2.0 (Kokoro-82M)",
    voice_license="Voice-specific; see Kokoro VOICES.md. Bundled voices are from permitted datasets, with per-voice provenance listed upstream.",
    model=MODEL_ID,
    model_size_mb=MODEL_SIZE_MB,
    docs_url="https://github.com/hexgrad/kokoro",
    env_vars=("DISPATCH_KOKORO_MODEL",),
    capabilities=frozenset(
        {
            Capability.SINGLE_SPEAKER,
            Capability.VOICE_SELECTION,
            Capability.SPEECH_RATE,
            Capability.PRONUNCIATION_DICT,
            Capability.LOCAL,
        }
    ),
    unsupported={
        "multi_speaker": "Kokoro-82M is a single-speaker model; each turn is synthesised separately.",
        "contextual_dialogue": "No dialogue-conditioning input exists in the model; surroundings cannot be passed.",
        "style_direction": "No emotion/style control. Only speaking rate is adjustable. Do not fake it with SSML.",
        "seed": "The MLX port exposes no sampling seed; outputs are effectively deterministic for a fixed input.",
        "word_timestamps": "The model returns audio only. Word timings are estimated from sentence boundaries.",
        "phoneme_timestamps": "No phoneme or viseme output is exposed by this runtime.",
        "streaming": "mlx-audio can stream, but this adapter deliberately returns complete utterances for deterministic caching.",
        "voice_cloning": "Kokoro voices are fixed embeddings; do not present cloning as supported.",
        "remote": "Runs locally only.",
        "voice_license": "Check VOICES.md per voice; not every voice has the same provenance.",
    },
    cost_usd_per_1k_chars=0.0,
    cost_note="No API cost. Electricity is recorded separately as a modeled estimate.",
    notes="Default local engine. Voice catalog generated from the upstream Apache-2.0 VOICES.md.",
)


def _model_cache_dir() -> Path:
    # huggingface_hub uses HF_HOME/hub when HF_HUB_CACHE is unset.
    import os

    hf_home = Path(os.environ.get("HF_HOME", CACHE_DIR / "hf"))
    return hf_home / "hub" / f"models--{MODEL_ID.replace('/', '--')}"


class KokoroProvider(SpeechProvider):
    INFO = INFO

    def __init__(self, runtime: Runtime | None = None, settings=None):
        super().__init__(runtime=runtime, settings=settings) if settings else super().__init__(runtime=runtime)
        self._model = None
        self._model_load_s: float | None = None
        self._voice_cache: dict[str, Voice] = {}

    # -- status ---------------------------------------------------------
    def status(self) -> ProviderStatus:
        try:
            import mlx_audio  # noqa: F401
            import soundfile  # noqa: F401
        except Exception as exc:
            return ProviderStatus(
                self.info.id,
                False,
                f"mlx-audio/soundfile not importable: {exc}. Run ./bootstrap.sh.",
            )
        cache = _model_cache_dir()
        weights = list(cache.glob(f"snapshots/*/{MODEL_FILE}")) if cache.exists() else []
        if not weights:
            return ProviderStatus(
                self.info.id,
                False,
                f"Model not downloaded ({MODEL_SIZE_MB:.0f} MB). "
                "Run `dispatch providers install kokoro --allow-download` after reviewing the size.",
                {"model": MODEL_ID, "download_mb": MODEL_SIZE_MB},
            )
        return ProviderStatus(
            self.info.id,
            True,
            "Ready (model cached locally)",
            {"model": MODEL_ID, "weights_file": weights[0].name, "cached_mb": MODEL_SIZE_MB},
        )

    def _ensure_model(self):
        if self._model is not None:
            return self._model
        status = self.status()
        if not status.available:
            raise ProviderUnavailable(status.reason)
        allow = self.runtime.allow_download or self.settings.allow_model_download
        if not status.details.get("weights_file") and not allow:
            raise ProviderUnavailable(
                f"Kokoro weighs about {MODEL_SIZE_MB:.0f} MB. Re-run with --allow-download to fetch it."
            )
        started = time.perf_counter()
        try:
            from mlx_audio.tts.utils import load_model
        except ImportError as exc:  # pragma: no cover
            raise ProviderUnavailable(f"mlx-audio is not installed: {exc}") from exc
        model_id = __import__("os").environ.get("DISPATCH_KOKORO_MODEL", MODEL_ID)
        self._model = load_model(model_id)
        self._model_load_s = time.perf_counter() - started
        return self._model

    # -- catalog --------------------------------------------------------
    def voices(self) -> list[Voice]:
        if self._voice_cache:
            return list(self._voice_cache.values())
        catalog = json.loads(VOICE_CATALOG.read_text(encoding="utf-8"))
        for row in catalog["voices"]:
            self._voice_cache[row["id"]] = Voice(
                id=row["id"],
                name=row["id"].replace("_", " ").title(),
                provider=self.info.id,
                locale=row.get("locale", "en-US"),
                gender=row.get("gender"),
                traits=row.get("traits", ""),
                grade=row.get("grade"),
                license="See Kokoro VOICES.md",
                source=catalog.get("source"),
            )
        return list(self._voice_cache.values())

    # -- synthesis ------------------------------------------------------
    def synthesize(self, request: SynthesisRequest) -> SynthesisResult:
        model = self._ensure_model()
        text = apply_pronunciations(request.text, request.pronunciations)
        sentences = split_sentences(text)
        if not sentences:
            raise DispatchError("Nothing to synthesise: empty text.")
        if request.style:
            raise DispatchError(
                "Kokoro has no style/emotion control. Remove --style or use a provider that declares it."
            )
        if request.seed is not None:
            raise DispatchError(
                "Kokoro's MLX runtime exposes no seed. Omit --seed; results are reproducible from the text hash."
            )

        started = time.perf_counter()
        chunks: list[np.ndarray] = []
        segments: list[SegmentTiming] = []
        words = []
        peak_mem = 0.0
        rtfs = []
        cursor = 0.0
        sample_rate = 24_000

        for index, sentence in enumerate(sentences):
            generated = list(
                model.generate(sentence, voice=request.voice, speed=float(request.speed))
            )
            if not generated:
                raise DispatchError(f"Kokoro returned no audio for: {sentence[:80]}")
            pieces = []
            for item in generated:
                arr = np.asarray(item.audio, dtype=np.float32).reshape(-1)
                pieces.append(arr)
                sample_rate = int(item.sample_rate)
                peak_mem = max(peak_mem, float(getattr(item, "peak_memory_usage", 0.0) or 0.0))
                if getattr(item, "real_time_factor", None):
                    rtfs.append(float(item.real_time_factor))
            audio = np.concatenate(pieces) if len(pieces) > 1 else pieces[0]
            start, end = silence_trim_bounds(audio, sample_rate)
            audio = audio[start:end]
            if audio.size == 0:
                raise DispatchError(f"Kokoro produced silence for: {sentence[:80]}")
            # 24 kHz Kokoro audio is float in [-1, 1]; guard against overshoot.
            audio = np.clip(audio, -1.0, 1.0)
            duration = audio.size / sample_rate
            segments.append(SegmentTiming(text=sentence, start_s=cursor, end_s=cursor + duration))
            words.extend(estimate_word_timings(sentence, cursor, duration))
            chunks.append(audio)
            cursor += duration
            if index < len(sentences) - 1:
                gap = np.zeros(int(sample_rate * SENTENCE_GAP_S), dtype=np.float32)
                chunks.append(gap)
                cursor += SENTENCE_GAP_S

        audio = np.concatenate(chunks).astype(np.float32)
        elapsed = time.perf_counter() - started
        duration = audio.size / sample_rate
        resource = {
            "wall_s": round(elapsed, 3),
            "model_load_s": round(self._model_load_s or 0.0, 3),
            "rtf": round(elapsed / duration, 3) if duration else None,
            "provider_rtf": round(sum(rtfs) / len(rtfs), 3) if rtfs else None,
            "peak_memory_mb": round(peak_mem * 1000, 1) if peak_mem else peak_rss_mb(),
            "audio_duration_s": round(duration, 3),
            "measured": True,
            "device": "Apple Silicon GPU (MLX/Metal)",
            "notes": "Wall time includes model load when this call triggered it.",
        }
        return SynthesisResult(
            provider_id=self.info.id,
            model=self.info.model or MODEL_ID,
            voice=request.voice,
            text=request.text,
            audio=audio,
            sample_rate=sample_rate,
            duration_s=duration,
            words=words,
            segments=segments,
            seed=None,
            parameters={
                "speed": request.speed,
                "pronunciations": request.pronunciations,
                "pronunciation_mode": "respell" if request.pronunciations else None,
                "sentence_chunking": True,
                "sentence_gap_s": SENTENCE_GAP_S,
                "voice_grade": self.voice(request.voice).grade,
            },
            resource=resource,
            cost_usd=0.0,
            publishable=True,
            warnings=(
                ["Word timings are estimated from sentence boundaries, not aligned."]
                if any(w.source == "estimated" for w in words)
                else []
            ),
        )
