"""Edge TTS — experimental comparison baseline only.

Edge's online Read Aloud endpoint is an undocumented consumer service. It is
useful for a zero-setup second opinion in auditions, but it must not become an
essential production dependency: the endpoint can change without notice, and
its terms do not clearly permit commercial media production. Audio from this
provider is therefore marked non-publishable by default.
"""

from __future__ import annotations

import asyncio
import time

import numpy as np

from ..audio import codec
from ..config import Runtime, VAR_DIR
from ..util import DispatchError, ProviderUnavailable, iso, read_json, silence_trim_bounds, write_json
from .base import (
    Capability,
    ProviderInfo,
    ProviderKind,
    ProviderStatus,
    SpeechProvider,
    SynthesisRequest,
    SynthesisResult,
    Voice,
    WordTiming,
)

INFO = ProviderInfo(
    id="edge",
    name="Edge TTS (experimental baseline)",
    kind=ProviderKind.REMOTE,
    description="Microsoft Edge Read Aloud voices. Easy comparison baseline; undocumented endpoint, not for production.",
    code_license="LGPL-3.0 (edge-tts client)",
    weights_license="Proprietary Microsoft service",
    voice_license="Microsoft service terms; commercial media use not clearly permitted.",
    model="edge-read-aloud",
    model_size_mb=0,
    docs_url="https://github.com/rany2/edge-tts",
    capabilities=frozenset(
        {
            Capability.SINGLE_SPEAKER,
            Capability.VOICE_SELECTION,
            Capability.SPEECH_RATE,
            Capability.WORD_TIMESTAMPS,
            Capability.STREAMING,
            Capability.REMOTE,
        }
    ),
    unsupported={
        "multi_speaker": "Each turn is an independent request.",
        "contextual_dialogue": "No context input; prosody cannot be conditioned on the other speaker.",
        "style_direction": "edge-tts exposes rate/volume/pitch only, not styles. Pitch shifting is not a style.",
        "seed": "Service-side synthesis is not seedable.",
        "phoneme_timestamps": "Word boundaries are available; phonemes/visemes are not.",
        "pronunciation_dict": "No custom lexicon; respelling substitutions change text, not phonemes.",
        "voice_cloning": "Not supported by this client.",
        "local": "Remote service; requires network.",
    },
    cost_usd_per_1k_chars=0.0,
    cost_note="No published price; it is an undocumented consumer endpoint. Do not build a business on it.",
    notes="experimental baseline only; publishable=False.",
)

VOICE_CACHE = VAR_DIR / "edge_voices.json"


class EdgeTTSProvider(SpeechProvider):
    INFO = INFO

    def __init__(self, runtime: Runtime | None = None, settings=None):
        super().__init__(runtime=runtime)
        self._voices: list[Voice] | None = None

    def status(self) -> ProviderStatus:
        try:
            import edge_tts  # noqa: F401
        except Exception as exc:
            return ProviderStatus(
                self.info.id, False, f"edge-tts not installed ({exc}). Install extras to compare."
            )
        if self.runtime.offline:
            return ProviderStatus(self.info.id, False, "Offline mode: Edge TTS requires the network.")
        return ProviderStatus(
            self.info.id,
            True,
            "Experimental: undocumented endpoint; audio is not approved for publication.",
        )

    def _load_voices(self) -> list[Voice]:
        if self._voices is not None:
            return self._voices
        cached = read_json(VOICE_CACHE, {})
        rows = (cached or {}).get("voices")
        if not rows:
            try:
                import edge_tts

                rows = asyncio.run(edge_tts.list_voices())
                write_json(VOICE_CACHE, {"retrieved_at": iso(), "voices": rows})
            except Exception as exc:
                raise ProviderUnavailable(f"Could not list Edge voices: {exc}") from exc
        voices = []
        for row in rows:
            locale = row.get("Locale", "")
            voices.append(
                Voice(
                    id=row["ShortName"],
                    name=row.get("FriendlyName", row["ShortName"]),
                    provider=self.info.id,
                    locale=locale,
                    gender=row.get("Gender"),
                    grade=None,
                    license="Microsoft service terms",
                )
            )
        voices.sort(key=lambda v: (not v.locale.startswith("en"), v.locale, v.id))
        self._voices = voices
        return voices

    def voices(self) -> list[Voice]:
        try:
            return self._load_voices()
        except ProviderUnavailable:
            return []

    def synthesize(self, request: SynthesisRequest) -> SynthesisResult:
        status = self.status()
        if not status.available:
            raise ProviderUnavailable(status.reason)
        if request.style:
            raise DispatchError(
                "Edge TTS has no style control. Use rate, or audition a provider that declares style."
            )
        import edge_tts

        text = request.text
        rate_percent = int(round((float(request.speed) - 1.0) * 100))
        rate = f"{rate_percent:+d}%"
        started = time.perf_counter()

        async def collect():
            communicate = edge_tts.Communicate(
                text, request.voice, rate=rate, boundary="WordBoundary"
            )
            chunks: list[bytes] = []
            boundaries: list[dict] = []
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    chunks.append(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    boundaries.append(chunk)
            return b"".join(chunks), boundaries

        audio_bytes, boundaries = b"", []
        last_error = None
        for attempt in range(3):
            loop = asyncio.new_event_loop()
            try:
                audio_bytes, boundaries = loop.run_until_complete(collect())
                last_error = None
                break
            except Exception as exc:
                last_error = exc
                time.sleep(0.8 * (attempt + 1))
            finally:
                loop.close()
        if last_error is not None:
            raise ProviderUnavailable(f"Edge TTS failed after retries: {last_error}") from last_error
        if not audio_bytes:
            raise ProviderUnavailable("Edge TTS returned no audio. The endpoint may have changed.")
        audio = codec.decode_to_pcm(audio_bytes, sample_rate=24_000)
        start, end = silence_trim_bounds(audio, 24_000)
        audio = audio[start:end]
        duration = audio.size / 24_000
        # Word offsets are relative to the untrimmed stream.
        lead = start / 24_000
        words = []
        for item in boundaries:
            if not item.get("text"):
                continue
            word_start = max(0.0, float(item.get("offset", 0)) / 1e7 - lead)
            word_end = max(word_start, (float(item.get("offset", 0)) + float(item.get("duration", 0))) / 1e7 - lead)
            words.append(WordTiming(text=item["text"], start_s=word_start, end_s=word_end, source="provider"))
        elapsed = time.perf_counter() - started
        return SynthesisResult(
            provider_id=self.info.id,
            model=self.info.model or "edge-read-aloud",
            voice=request.voice,
            text=request.text,
            audio=audio.astype(np.float32),
            sample_rate=24_000,
            duration_s=duration,
            words=words,
            seed=None,
            parameters={"rate_percent": rate_percent, "boundaries": len(words)},
            resource={
                "wall_s": round(elapsed, 3),
                "rtf": round(elapsed / duration, 3) if duration else None,
                "measured": True,
                "network_bytes": len(audio_bytes),
                "notes": "Network latency included; service-side compute is not observable.",
            },
            cost_usd=0.0,
            publishable=False,
            warnings=[
                "Edge TTS is an experimental baseline: undocumented endpoint, unclear media rights. Not publishable."
            ],
        )
