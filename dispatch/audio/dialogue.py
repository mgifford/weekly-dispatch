"""Turn-by-turn dialogue synthesis, deterministic stitching and content-addressed caching.

Kokoro and most cloud voices are single-speaker. We render each turn
independently, then assemble with gaps derived from the exchange (speaker
changes, questions, sentence endings) using a seed derived from the episode id.
That is deliberately not claimed to be contextual dialogue synthesis; providers
that can do better can override ``synthesize_dialogue``.
"""

from __future__ import annotations

import hashlib
import random
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ..config import CACHE_DIR
from ..providers.base import SpeechProvider, SynthesisRequest, SynthesisResult, WordTiming
from ..util import (
    DispatchError,
    append_jsonl,
    iso,
    read_json,
    sha256_file,
    stable_json,
    write_json,
)
from . import codec

SPEECH_CACHE = CACHE_DIR / "speech"
CACHE_SCHEMA = 2


@dataclass
class TurnSpec:
    id: str
    speaker: str
    text: str
    speed: float = 1.0
    style: str | None = None
    seed: int | None = None

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "speaker": self.speaker,
            "text": self.text,
            "speed": self.speed,
            "style": self.style,
            "seed": self.seed,
        }


@dataclass
class RenderedTurn:
    spec: TurnSpec
    result: SynthesisResult
    voice: str
    start_s: float = 0.0
    end_s: float = 0.0
    gap_before_s: float = 0.0
    cached: bool = False

    def as_dict(self) -> dict:
        return {
            "id": self.spec.id,
            "speaker": self.spec.speaker,
            "voice": self.voice,
            "text": self.spec.text,
            "start_s": round(self.start_s, 3),
            "end_s": round(self.end_s, 3),
            "gap_before_s": round(self.gap_before_s, 3),
            "cached": self.cached,
            "provider": self.result.provider_id,
            "model": self.result.model,
            "timing_source": self.result.timing_source,
            "parameters": self.result.parameters,
        }


@dataclass
class DialogueAudio:
    samples: np.ndarray
    sample_rate: int
    turns: list[RenderedTurn]
    words: list[WordTiming]
    provider_id: str
    model: str
    generation_s: float
    cache_hits: int
    cache_misses: int
    cost_usd: float = 0.0
    warnings: list[str] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)

    @property
    def duration_s(self) -> float:
        return self.samples.size / self.sample_rate

    def turn_at(self, seconds: float) -> RenderedTurn | None:
        for turn in self.turns:
            if turn.start_s <= seconds < turn.end_s:
                return turn
        return None


def _cache_key(provider: SpeechProvider, request: SynthesisRequest) -> str:
    payload = {
        "schema": CACHE_SCHEMA,
        "provider": provider.info.id,
        "model": provider.info.model,
        "voice": request.voice,
        "text": request.text,
        "speed": round(float(request.speed), 4),
        "style": request.style,
        "seed": request.seed,
        "pronunciations": request.pronunciations,
        "language": request.language,
    }
    return hashlib.sha256(stable_json(payload).encode("utf-8")).hexdigest()[:32]


def _load_cached(key: str, request: SynthesisRequest, provider: SpeechProvider, voice: str) -> SynthesisResult | None:
    audio_path = SPEECH_CACHE / f"{key}.wav"
    meta_path = SPEECH_CACHE / f"{key}.json"
    if not audio_path.exists() or not meta_path.exists():
        return None
    meta = read_json(meta_path, {})
    if not meta or meta.get("schema") != CACHE_SCHEMA:
        return None
    info_duration = meta.get("duration_s", 0.0)
    try:
        import wave

        with wave.open(str(audio_path), "rb") as handle:
            rate = handle.getframerate()
            frames = handle.getnframes()
            raw = handle.readframes(frames)
        audio = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32767.0
    except Exception:
        return None
    if audio.size == 0:
        return None
    words = [WordTiming(**w) for w in meta.get("words", [])]
    from ..providers.base import SegmentTiming

    segments = [SegmentTiming(**s) for s in meta.get("segments", [])]
    return SynthesisResult(
        provider_id=meta["provider"],
        model=meta["model"],
        voice=voice,
        text=request.text,
        audio=audio,
        sample_rate=rate,
        duration_s=frames / rate if rate else info_duration,
        words=words,
        segments=segments,
        seed=request.seed,
        parameters=meta.get("parameters", {}),
        resource={"wall_s": 0.0, "measured": True, "cache_hit": True},
        cost_usd=0.0,
        publishable=meta.get("publishable", True),
        warnings=meta.get("warnings", []),
        created_at=meta.get("created_at", iso()),
    )


def _store_cached(key: str, result: SynthesisResult, request: SynthesisRequest) -> None:
    SPEECH_CACHE.mkdir(parents=True, exist_ok=True)
    codec.write_wav(SPEECH_CACHE / f"{key}.wav", result.audio, result.sample_rate)
    write_json(
        SPEECH_CACHE / f"{key}.json",
        {
            "schema": CACHE_SCHEMA,
            "provider": result.provider_id,
            "model": result.model,
            "voice": result.voice,
            "text": request.text,
            "duration_s": round(result.duration_s, 4),
            "words": [w.as_dict() for w in result.words],
            "segments": [s.as_dict() for s in result.segments],
            "parameters": result.parameters,
            "publishable": result.publishable,
            "warnings": result.warnings,
            "created_at": result.created_at,
            "resource": result.resource,
            "cost_usd": result.cost_usd,
            "text_sha256": hashlib.sha256(request.text.encode()).hexdigest(),
        },
    )


def _gap_for(previous: TurnSpec | None, current: TurnSpec, rng: random.Random) -> float:
    if previous is None:
        return 0.05
    gap = 0.30
    if previous.speaker != current.speaker:
        gap += 0.10
    if previous.text.rstrip().endswith("?"):
        gap += 0.06
    if previous.text.rstrip().endswith(("!", "…")):
        gap += 0.04
    if previous.text.rstrip().endswith((".", ",", ";", ":")):
        gap += 0.02
    if len(previous.text) < 32:
        gap -= 0.04
    if len(previous.text) > 220:
        gap += 0.05
    gap += rng.uniform(-0.04, 0.06)
    return round(max(0.18, min(0.62, gap)), 3)


def render_dialogue(
    turns: list[TurnSpec],
    *,
    provider: SpeechProvider,
    voice_for_speaker: dict[str, str],
    pronunciations: dict[str, str] | None = None,
    episode_seed: str = "",
    use_cache: bool = True,
    regenerate_turn_ids: set[str] | None = None,
    pause_scale: float = 1.0,
) -> DialogueAudio:
    if not turns:
        raise DispatchError("No dialogue turns to render.")
    started = time.perf_counter()
    rng = random.Random(f"{episode_seed}|{provider.info.id}|{stable_json([t.id for t in turns])}")
    rendered: list[RenderedTurn] = []
    words_all: list[WordTiming] = []
    cache_hits = 0
    cache_misses = 0
    total_cost = 0.0
    warnings: list[str] = []
    regenerate = regenerate_turn_ids or set()
    pron = pronunciations or {}

    cursor = 0.0
    previous: TurnSpec | None = None
    for turn in turns:
        if turn.speaker not in voice_for_speaker:
            raise DispatchError(
                f"Turn {turn.id} uses speaker '{turn.speaker}', but no voice is mapped. "
                f"Known speakers: {', '.join(sorted(voice_for_speaker))}"
            )
        voice = voice_for_speaker[turn.speaker]
        request = SynthesisRequest(
            text=turn.text,
            voice=voice,
            speed=turn.speed,
            style=turn.style,
            seed=turn.seed,
            speaker=turn.speaker,
            pronunciations=pron,
            extra={"turn_id": turn.id},
        )
        key = _cache_key(provider, request)
        result = None
        if use_cache and turn.id not in regenerate:
            result = _load_cached(key, request, provider, voice)
        cached = result is not None
        if result is None:
            result = provider.synthesize(request)
            cache_misses += 1
            if use_cache:
                _store_cached(key, result, request)
        else:
            cache_hits += 1
        total_cost += result.cost_usd or 0.0
        warnings.extend(result.warnings)

        gap = _gap_for(previous, turn, rng) * max(0.0, pause_scale)
        cursor += gap if previous is not None else 0.02
        start = cursor
        end = start + result.duration_s
        rendered.append(
            RenderedTurn(
                spec=turn,
                result=result,
                voice=voice,
                start_s=start,
                end_s=end,
                gap_before_s=gap if previous is not None else 0.0,
                cached=cached,
            )
        )
        for word in result.words:
            words_all.append(
                WordTiming(
                    text=word.text,
                    start_s=word.start_s + start,
                    end_s=word.end_s + start,
                    source=word.source,
                )
            )
        cursor = end
        previous = turn

    # Resample to the project master rate and assemble.
    from ..config import SETTINGS

    master_rate = SETTINGS.sample_rate
    total = int(round((cursor + 0.25) * master_rate))
    buffer = np.zeros(max(total, 1), dtype=np.float32)
    for turn in rendered:
        chunk = codec.resample(turn.result.audio, turn.result.sample_rate, master_rate)
        offset = int(round(turn.start_s * master_rate))
        buffer[offset : offset + chunk.size] += chunk

    elapsed = time.perf_counter() - started
    return DialogueAudio(
        samples=buffer,
        sample_rate=master_rate,
        turns=rendered,
        words=words_all,
        provider_id=provider.info.id,
        model=provider.info.model or "",
        generation_s=round(elapsed, 3),
        cache_hits=cache_hits,
        cache_misses=cache_misses,
        cost_usd=round(total_cost, 4),
        warnings=sorted(set(warnings)),
        metadata={
            "provider": provider.info.id,
            "model": provider.info.model,
            "voice_map": voice_for_speaker,
            "pronunciations": pron,
            "cache_hits": cache_hits,
            "cache_misses": cache_misses,
            "generation_s": round(elapsed, 3),
            "turn_count": len(turns),
            "publishable": all(t.result.publishable for t in rendered),
            "timing_sources": sorted({t.result.timing_source for t in rendered}),
            "deterministic": provider.info.id in {"mock", "kokoro", "recorded"},
        },
    )


def write_speaker_tracks(dialogue: DialogueAudio, out_dir: Path) -> dict[str, str]:
    """Write one WAV per speaker with silence where the other speaker talks."""
    out_dir.mkdir(parents=True, exist_ok=True)
    speakers = sorted({t.spec.speaker for t in dialogue.turns})
    paths = {}
    for speaker in speakers:
        track = np.zeros_like(dialogue.samples)
        for turn in dialogue.turns:
            if turn.spec.speaker != speaker:
                continue
            chunk = codec.resample(turn.result.audio, turn.result.sample_rate, dialogue.sample_rate)
            offset = int(round(turn.start_s * dialogue.sample_rate))
            track[offset : offset + chunk.size] += chunk
        path = out_dir / f"{speaker}.wav"
        codec.write_wav(path, np.clip(track, -1.0, 1.0), dialogue.sample_rate)
        paths[speaker] = str(path)
    return paths


def write_timings(dialogue: DialogueAudio, path: Path, extra: dict | None = None) -> dict:
    payload = {
        "schema_version": 1,
        "generated_at": iso(),
        "duration_s": round(dialogue.duration_s, 3),
        "sample_rate": dialogue.sample_rate,
        "provider": dialogue.provider_id,
        "model": dialogue.model,
        "timing_source": (
            "provider"
            if dialogue.words and all(w.source == "provider" for w in dialogue.words)
            else "estimated"
            if dialogue.words
            else "none"
        ),
        "turns": [
            {
                **turn.as_dict(),
                "words": [
                    {
                        "text": w.text,
                        "start_s": round(w.start_s, 3),
                        "end_s": round(w.end_s, 3),
                        "source": w.source,
                    }
                    for w in dialogue.words
                    if turn.start_s - 0.001 <= w.start_s < turn.end_s + 0.001
                ],
            }
            for turn in dialogue.turns
        ],
        "warnings": dialogue.warnings,
    }
    if extra:
        payload.update(extra)
    write_json(path, payload)
    return payload


def write_generation_metadata(dialogue: DialogueAudio, path: Path, extra: dict | None = None) -> dict:
    payload = {
        "schema_version": 1,
        "generated_at": iso(),
        "provider": dialogue.provider_id,
        "model": dialogue.model,
        "generation_s": dialogue.generation_s,
        "cache_hits": dialogue.cache_hits,
        "cache_misses": dialogue.cache_misses,
        "cost_usd": dialogue.cost_usd,
        "audio_duration_s": round(dialogue.duration_s, 3),
        "publishable": all(t.result.publishable for t in dialogue.turns),
        "turns": [t.as_dict() for t in dialogue.turns],
        "resources": [t.result.resource for t in dialogue.turns],
        "warnings": dialogue.warnings,
        "deterministic": dialogue.metadata.get("deterministic"),
    }
    if extra:
        payload.update(extra)
    write_json(path, payload)
    return payload
