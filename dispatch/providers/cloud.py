"""Optional commercial speech adapters: OpenAI, ElevenLabs, Azure.

None of these is required by the architecture. They are implemented behind the
same interface so a production can audition them, and every call records the
model, voice, parameters and estimated cost. Credentials come from the
environment (see .env.example). Nothing is sent anywhere without a key.
"""

from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

import numpy as np

from ..audio import codec
from ..config import Runtime, VAR_DIR
from ..util import BudgetExceeded, DispatchError, ProviderUnavailable, iso, read_json, write_json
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


@dataclass
class HttpResponse:
    status: int
    body: bytes
    headers: dict

    def json(self) -> dict:
        try:
            return json.loads(self.body.decode("utf-8"))
        except Exception as exc:
            raise DispatchError(
                f"Expected JSON from provider (HTTP {self.status}): {self.body[:300]!r}"
            ) from exc


def http_json(
    url: str,
    payload: dict | None = None,
    *,
    headers: dict | None = None,
    method: str | None = None,
    timeout: float = 120.0,
) -> HttpResponse:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(
        url,
        data=data,
        method=method or ("POST" if data is not None else "GET"),
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return HttpResponse(response.status, response.read(), dict(response.headers))
    except urllib.error.HTTPError as exc:
        body = exc.read()
        raise DispatchError(
            f"Provider returned HTTP {exc.code} for {url.split('?')[0]}: {body[:400].decode('utf-8', 'replace')}"
        ) from exc
    except urllib.error.URLError as exc:
        raise ProviderUnavailable(f"Network error contacting {url.split('?')[0]}: {exc.reason}") from exc


def _http_bytes(
    url: str,
    payload: dict,
    *,
    headers: dict,
    timeout: float = 120.0,
    accept: str = "audio/wav",
) -> bytes:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json", "Accept": accept, **headers},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        body = exc.read()
        raise DispatchError(
            f"Provider returned HTTP {exc.code} for {url.split('?')[0]}: {body[:400].decode('utf-8', 'replace')}"
        ) from exc
    except urllib.error.URLError as exc:
        raise ProviderUnavailable(f"Network error contacting {url.split('?')[0]}: {exc.reason}") from exc


class _CloudProvider(SpeechProvider):
    env_var = ""
    estimated_chars_per_minute = 150.0

    def _guard(self, char_count: int) -> float:
        cost = self.estimate_cost(char_count)
        if cost > self.settings.max_cost_usd and not self.runtime.allow_cost:
            raise BudgetExceeded(
                f"{self.info.name} would cost about ${cost:.2f}, above the "
                f"${self.settings.max_cost_usd:.2f} guard. Pass --allow-cost to proceed."
            )
        if self.runtime.offline:
            raise ProviderUnavailable("Offline mode: remote providers are disabled.")
        return cost

    def _key(self) -> str:
        return os.environ.get(self.env_var, "").strip()

    def _resource(self, started: float, duration: float, char_count: int) -> dict:
        return {
            "wall_s": round(time.perf_counter() - started, 3),
            "rtf": round((time.perf_counter() - started) / duration, 3) if duration else None,
            "measured": True,
            "notes": "Wall time and transfer measured locally. Service-side energy/CPU is not observable.",
            "characters": char_count,
        }


# --------------------------------------------------------------------------
# OpenAI
# --------------------------------------------------------------------------
OPENAI_VOICES = [
    ("alloy", "neutral"), ("ash", "neutral"), ("ballad", "warm"), ("coral", "warm"),
    ("echo", "neutral"), ("fable", "expressive"), ("nova", "warm"), ("onyx", "deep"),
    ("sage", "calm"), ("shimmer", "bright"), ("verse", "expressive"),
]


class OpenAIProvider(_CloudProvider):
    env_var = "OPENAI_API_KEY"
    INFO = ProviderInfo(
        id="openai",
        name="OpenAI speech",
        kind=ProviderKind.REMOTE,
        description="Hosted neural TTS with optional natural-language style instructions (gpt-4o-mini-tts).",
        code_license="Proprietary service; adapter AGPL-3.0-or-later",
        weights_license="Proprietary",
        voice_license="OpenAI terms; check your plan for media use",
        model=os.environ.get("OPENAI_TTS_MODEL", "gpt-4o-mini-tts"),
        docs_url="https://platform.openai.com/docs/guides/text-to-speech",
        env_vars=("OPENAI_API_KEY", "OPENAI_TTS_MODEL"),
        capabilities=frozenset(
            {
                Capability.SINGLE_SPEAKER,
                Capability.VOICE_SELECTION,
                Capability.SPEECH_RATE,
                Capability.STYLE_DIRECTION,
                Capability.REMOTE,
            }
        ),
        unsupported={
            "multi_speaker": "One voice per request; no dialogue endpoint.",
            "contextual_dialogue": "Only a free-text style instruction, not the other speaker's audio.",
            "seed": "Not exposed by the API.",
            "word_timestamps": "The speech endpoint returns audio only; timestamps require transcription.",
            "phoneme_timestamps": "Not exposed.",
            "streaming": "Batch requests in this adapter.",
            "pronunciation_dict": "No phoneme/lexicon input. Respelling changes text only.",
            "voice_cloning": "Not offered by this endpoint.",
        },
        cost_usd_per_1k_chars=0.015,
        cost_note="Approximate; actual pricing varies by model and audio tokens. Verify before production.",
        notes=(
            "Style instructions only work on instruction-following models. OpenAI labelled "
            "gpt-4o-mini-tts deprecated in 2026; keep the model configurable and verify "
            "current availability before production."
        ),
    )

    def status(self) -> ProviderStatus:
        if not self._key():
            return ProviderStatus(self.info.id, False, "OPENAI_API_KEY is not set.")
        return ProviderStatus(self.info.id, True, "Credential present; calls are billed by OpenAI.")

    def voices(self) -> list[Voice]:
        return [
            Voice(id=name, name=name.title(), provider=self.info.id, traits=traits,
                  license="OpenAI terms")
            for name, traits in OPENAI_VOICES
        ]

    def synthesize(self, request: SynthesisRequest) -> SynthesisResult:
        status = self.status()
        if not status.available:
            raise ProviderUnavailable(status.reason)
        if request.seed is not None:
            raise DispatchError("OpenAI's speech endpoint does not accept a seed.")
        cost = self._guard(len(request.text))
        model = os.environ.get("OPENAI_TTS_MODEL", "gpt-4o-mini-tts")
        payload = {
            "model": model,
            "voice": request.voice,
            "input": request.text,
            "response_format": "wav",
            "speed": max(0.25, min(4.0, float(request.speed))),
        }
        if request.style:
            payload["instructions"] = request.style
        started = time.perf_counter()
        audio_bytes = _http_bytes(
            "https://api.openai.com/v1/audio/speech",
            payload,
            headers={"Authorization": f"Bearer {self._key()}"},
        )
        audio = codec.decode_to_pcm(audio_bytes, 24_000)
        duration = audio.size / 24_000
        return SynthesisResult(
            provider_id=self.info.id,
            model=model,
            voice=request.voice,
            text=request.text,
            audio=audio,
            sample_rate=24_000,
            duration_s=duration,
            words=[],
            parameters={"speed": request.speed, "style": request.style},
            resource=self._resource(started, duration, len(request.text)),
            cost_usd=cost,
            publishable=True,
            warnings=["Confirm your OpenAI plan permits this media use; service-side metrics unavailable."],
        )


# --------------------------------------------------------------------------
# ElevenLabs
# --------------------------------------------------------------------------
class ElevenLabsProvider(_CloudProvider):
    env_var = "ELEVENLABS_API_KEY"
    INFO = ProviderInfo(
        id="elevenlabs",
        name="ElevenLabs",
        kind=ProviderKind.REMOTE,
        description="High-quality hosted voices with character-level timing alignment from the with-timestamps endpoint.",
        code_license="Proprietary service; adapter AGPL-3.0-or-later",
        weights_license="Proprietary",
        voice_license="ElevenLabs terms and plan-dependent commercial rights; cloned voices need consent",
        model=os.environ.get("ELEVENLABS_MODEL_ID", "eleven_multilingual_v2"),
        docs_url="https://elevenlabs.io/docs",
        env_vars=("ELEVENLABS_API_KEY", "ELEVENLABS_MODEL_ID"),
        capabilities=frozenset(
            {
                Capability.SINGLE_SPEAKER,
                Capability.VOICE_SELECTION,
                Capability.SPEECH_RATE,
                Capability.STYLE_DIRECTION,
                Capability.WORD_TIMESTAMPS,
                Capability.REMOTE,
            }
        ),
        unsupported={
            "multi_speaker": "Adapter uses the single-voice endpoint; multi-speaker dialogue is not wired in.",
            "contextual_dialogue": "No cross-turn context is sent; each turn is independent.",
            "seed": "Not exposed consistently by the API.",
            "phoneme_timestamps": "Character alignment is returned, not phonemes.",
            "pronunciation_dict": "No lexicon in this adapter; use respelling.",
            "streaming": "Batch requests in this adapter.",
            "local": "Remote only.",
        },
        cost_usd_per_1k_chars=0.22,
        cost_note="Rough Creator-plan estimate; verify current pricing and your plan's media rights.",
        notes="Character alignment is converted to word timings and marked source='provider'.",
    )

    def status(self) -> ProviderStatus:
        if not self._key():
            return ProviderStatus(self.info.id, False, "ELEVENLABS_API_KEY is not set.")
        return ProviderStatus(self.info.id, True, "Credential present; calls are billed by ElevenLabs.")

    def voices(self) -> list[Voice]:
        if not self._key():
            return []
        cache = VAR_DIR / "elevenlabs_voices.json"
        rows = (read_json(cache, {}) or {}).get("voices")
        if not rows:
            response = http_json(
                "https://api.elevenlabs.io/v1/voices",
                headers={"xi-api-key": self._key()},
                method="GET",
            )
            rows = response.json().get("voices", [])
            write_json(cache, {"retrieved_at": iso(), "voices": rows})
        voices = []
        for row in rows:
            labels = row.get("labels") or {}
            voices.append(
                Voice(
                    id=row["voice_id"],
                    name=row.get("name", row["voice_id"]),
                    provider=self.info.id,
                    locale=labels.get("language", "en-US"),
                    gender=labels.get("gender"),
                    traits=", ".join(f"{k}:{v}" for k, v in labels.items() if v),
                    license="ElevenLabs terms",
                )
            )
        return voices

    def _word_timings(self, alignment: dict) -> list[WordTiming]:
        chars = alignment.get("characters") or []
        starts = alignment.get("character_start_times_seconds") or []
        ends = alignment.get("character_end_times_seconds") or []
        words: list[WordTiming] = []
        current: list[str] = []
        start = end = None
        for char, s, e in zip(chars, starts, ends):
            if char.isspace():
                if current:
                    words.append(WordTiming("".join(current), float(start), float(end), "provider"))
                    current, start, end = [], None, None
            else:
                current.append(char)
                start = float(s) if start is None else start
                end = float(e)
        if current:
            words.append(WordTiming("".join(current), float(start), float(end), "provider"))
        return words

    def synthesize(self, request: SynthesisRequest) -> SynthesisResult:
        status = self.status()
        if not status.available:
            raise ProviderUnavailable(status.reason)
        cost = self._guard(len(request.text))
        model = os.environ.get("ELEVENLABS_MODEL_ID", "eleven_multilingual_v2")
        payload = {"text": request.text, "model_id": model}
        if request.style:
            payload["voice_settings"] = {"stability": 0.45, "similarity_boost": 0.8, "style": 0.6}
        started = time.perf_counter()
        response = http_json(
            f"https://api.elevenlabs.io/v1/text-to-speech/{request.voice}/with-timestamps"
            "?output_format=mp3_44100_128",
            payload,
            headers={"xi-api-key": self._key()},
        )
        data = response.json()
        if "audio_base64" not in data:
            raise DispatchError(f"Unexpected ElevenLabs response keys: {sorted(data)}")
        audio = codec.decode_to_pcm(base64.b64decode(data["audio_base64"]), 24_000)
        duration = audio.size / 24_000
        words = self._word_timings(data.get("alignment") or {})
        return SynthesisResult(
            provider_id=self.info.id,
            model=model,
            voice=request.voice,
            text=request.text,
            audio=audio,
            sample_rate=24_000,
            duration_s=duration,
            words=words,
            parameters={"speed": 1.0, "style": request.style},
            resource=self._resource(started, duration, len(request.text)),
            cost_usd=cost,
            publishable=True,
            warnings=["Confirm your ElevenLabs plan grants commercial media rights for this voice."],
        )


# --------------------------------------------------------------------------
# Azure Speech
# --------------------------------------------------------------------------
class AzureProvider(_CloudProvider):
    env_var = "AZURE_SPEECH_KEY"
    INFO = ProviderInfo(
        id="azure",
        name="Azure AI Speech",
        kind=ProviderKind.REMOTE,
        description="Hosted neural voices with SSML control (rate, pitch, phonemes) and broad locale coverage.",
        code_license="Proprietary service; adapter AGPL-3.0-or-later",
        weights_license="Proprietary",
        voice_license="Microsoft terms; commercial use generally permitted for standard neural voices",
        model="azure-neural-tts",
        docs_url="https://learn.microsoft.com/azure/ai-services/speech-service/",
        env_vars=("AZURE_SPEECH_KEY", "AZURE_SPEECH_REGION"),
        capabilities=frozenset(
            {
                Capability.SINGLE_SPEAKER,
                Capability.VOICE_SELECTION,
                Capability.SPEECH_RATE,
                Capability.STYLE_DIRECTION,
                Capability.REMOTE,
            }
        ),
        unsupported={
            "multi_speaker": "One voice per SSML request.",
            "contextual_dialogue": "No cross-turn context; SSML only.",
            "seed": "Not exposed by the REST endpoint.",
            "word_timestamps": "Word boundaries require the SDK/websocket; this adapter uses REST audio only.",
            "phoneme_timestamps": "Not exposed by this adapter.",
            "streaming": "Batch requests in this adapter.",
            "pronunciation_dict": "SSML phonemes are possible but not wired into the generic dictionary.",
            "voice_cloning": "Only via separately provisioned custom neural voice with consent.",
        },
        cost_usd_per_1k_chars=0.015,
        cost_note="Approximate neural TTS list price; verify current Azure pricing and region.",
        notes="Styles are available only on voices that document them; unsupported styles fail at the service.",
    )

    def _region(self) -> str:
        return os.environ.get("AZURE_SPEECH_REGION", "").strip()

    def status(self) -> ProviderStatus:
        if not self._key():
            return ProviderStatus(self.info.id, False, "AZURE_SPEECH_KEY is not set.")
        if not self._region():
            return ProviderStatus(self.info.id, False, "AZURE_SPEECH_REGION is not set.")
        return ProviderStatus(
            self.info.id, True, f"Credential present for region {self._region()}."
        )

    def voices(self) -> list[Voice]:
        if not self.status().available:
            return []
        cache = VAR_DIR / f"azure_voices_{self._region()}.json"
        rows = (read_json(cache, {}) or {}).get("voices")
        if not rows:
            response = http_json(
                f"https://{self._region()}.tts.speech.microsoft.com/cognitiveservices/voices/list",
                headers={"Ocp-Apim-Subscription-Key": self._key()},
                method="GET",
            )
            rows = response.json()
            write_json(cache, {"retrieved_at": iso(), "voices": rows})
        return [
            Voice(
                id=row["ShortName"],
                name=row.get("LocalName") or row.get("DisplayName", row["ShortName"]),
                provider=self.info.id,
                locale=row.get("Locale", ""),
                gender=row.get("Gender"),
                license="Microsoft terms",
            )
            for row in rows
        ]

    def synthesize(self, request: SynthesisRequest) -> SynthesisResult:
        status = self.status()
        if not status.available:
            raise ProviderUnavailable(status.reason)
        cost = self._guard(len(request.text))
        rate_pct = int(round((float(request.speed) - 1.0) * 100))
        rate = f"{rate_pct:+d}%"
        from xml.sax.saxutils import escape

        style_open = style_close = ""
        if request.style:
            style_open = f'<mstts:express-as style="{escape(request.style, {chr(34): "&quot;"})}">'
            style_close = "</mstts:express-as>"
        ssml = (
            '<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" '
            'xmlns:mstts="https://www.w3.org/2001/mstts" xml:lang="en-US">'
            f'<voice name="{escape(request.voice)}">'
            f'<prosody rate="{rate}">{style_open}{escape(request.text)}{style_close}</prosody>'
            "</voice></speak>"
        )
        started = time.perf_counter()
        request_obj = urllib.request.Request(
            f"https://{self._region()}.tts.speech.microsoft.com/cognitiveservices/v1",
            data=ssml.encode("utf-8"),
            method="POST",
            headers={
                "Ocp-Apim-Subscription-Key": self._key(),
                "Content-Type": "application/ssml+xml",
                "X-Microsoft-OutputFormat": "riff-24khz-16bit-mono-pcm",
                "User-Agent": "weekly-dispatch",
            },
        )
        try:
            with urllib.request.urlopen(request_obj, timeout=120) as response:
                audio_bytes = response.read()
        except urllib.error.HTTPError as exc:
            raise DispatchError(
                f"Azure returned HTTP {exc.code}: {exc.read()[:400].decode('utf-8', 'replace')}"
            ) from exc
        audio = codec.decode_to_pcm(audio_bytes, 24_000)
        duration = audio.size / 24_000
        return SynthesisResult(
            provider_id=self.info.id,
            model="azure-neural-tts",
            voice=request.voice,
            text=request.text,
            audio=audio,
            sample_rate=24_000,
            duration_s=duration,
            words=[],
            parameters={"speed": request.speed, "style": request.style, "ssml_rate": rate},
            resource=self._resource(started, duration, len(request.text)),
            cost_usd=cost,
            publishable=True,
            warnings=["No word timings from this adapter; captions use estimated word boundaries."],
        )
