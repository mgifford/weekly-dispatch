"""Human-recorded dialogue provider.

This is the escape hatch from synthetic speech: record the same dialogue with
people, drop the files in a manifest, and every downstream stage (mastering,
timings, captions, animation) works unchanged. Recordings are never committed.

Manifest (``recordings/<id>/manifest.json``)::

    {
      "recording_id": "2026-11-26-pilot",
      "consent": {"confirmed": true, "license": "CC BY 4.0", "note": "..."},
      "speakers": {"maya": {"name": "..."}, "devon": {"name": "..."}},
      "turns": [{"turn_id": "t01", "speaker": "maya", "file": "t01.wav", "text": "..."}]
    }
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np

from ..audio import codec
from ..config import RECORDINGS_DIR, Runtime
from ..util import DispatchError, ProviderUnavailable, now_utc, probe_audio, read_json, sha256_file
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
)

INFO = ProviderInfo(
    id="recorded",
    name="Human recordings (import)",
    kind=ProviderKind.HUMAN,
    description="Import consented human dialogue recordings and run them through the same production pipeline.",
    code_license="AGPL-3.0-or-later (adapter only)",
    weights_license=None,
    voice_license="Defined per recording in the manifest; consent is required.",
    model=None,
    model_size_mb=0,
    capabilities=frozenset(
        {
            Capability.SINGLE_SPEAKER,
            Capability.VOICE_SELECTION,
            Capability.LOCAL,
            Capability.SPEAKER_TIMESTAMPS,
        }
    ),
    unsupported={
        "speech_rate": "Real recordings are not time-stretched; re-record or accept the pace.",
        "style_direction": "No synthesis, therefore no direction. Direction happens in the booth.",
        "seed": "Not applicable.",
        "word_timestamps": "No alignment is performed yet; word timings are estimated from turn duration.",
        "phoneme_timestamps": "Not available without forced alignment.",
        "streaming": "Files are read from disk.",
        "voice_cloning": "This provider imports real performances with consent; it never clones.",
        "contextual_dialogue": "The recording is the performance; context is captured in the room.",
    },
    cost_usd_per_1k_chars=0.0,
    notes="Consent and license must be recorded in the manifest; otherwise output is flagged non-publishable.",
)


class RecordedProvider(SpeechProvider):
    INFO = INFO

    def __init__(self, runtime: Runtime | None = None, settings=None):
        super().__init__(runtime=runtime)
        self.manifest_path = self._resolve_manifest()
        self.manifest = read_json(self.manifest_path, {}) if self.manifest_path else {}
        self.base_dir = self.manifest_path.parent if self.manifest_path else RECORDINGS_DIR

    def _resolve_manifest(self) -> Path | None:
        explicit = os.environ.get("DISPATCH_RECORDING_MANIFEST")
        if explicit:
            return Path(explicit).expanduser().resolve()
        if self.runtime and self.runtime.extra.get("recording_manifest"):
            return Path(self.runtime.extra["recording_manifest"]).expanduser().resolve()
        candidates = sorted(RECORDINGS_DIR.glob("*/manifest.json"), key=lambda p: p.stat().st_mtime)
        return candidates[-1] if candidates else None

    def status(self) -> ProviderStatus:
        if not self.manifest_path or not self.manifest_path.exists():
            return ProviderStatus(
                self.info.id,
                False,
                "No recording manifest found. Create recordings/<id>/manifest.json "
                "(see dispatch/providers/recorded.py for the format).",
            )
        missing = [t["file"] for t in self.manifest.get("turns", []) if not (self.base_dir / t["file"]).exists()]
        if missing:
            return ProviderStatus(
                self.info.id, False, f"{len(missing)} recorded turn file(s) missing", {"missing": missing[:5]}
            )
        return ProviderStatus(
            self.info.id,
            True,
            f"{len(self.manifest.get('turns', []))} recorded turns in {self.manifest_path.parent.name}",
            {"manifest": str(self.manifest_path)},
        )

    def voices(self) -> list[Voice]:
        return [
            Voice(
                id=speaker,
                name=data.get("name", speaker.title()),
                provider=self.info.id,
                locale=data.get("locale", "en-US"),
                gender=data.get("gender"),
                license=self.manifest.get("consent", {}).get("license"),
            )
            for speaker, data in (self.manifest.get("speakers") or {}).items()
        ]

    def _turn(self, request: SynthesisRequest) -> dict:
        turns = self.manifest.get("turns", [])
        turn_id = request.extra.get("turn_id")
        if turn_id:
            for turn in turns:
                if turn.get("turn_id") == turn_id:
                    return turn
            raise DispatchError(f"Recording manifest has no turn '{turn_id}'.")
        for turn in turns:
            if turn.get("text", "").strip() == request.text.strip():
                return turn
        raise DispatchError(
            "No recorded turn matches this text. Recorded audio cannot be synthesised on demand; "
            "add the line to the manifest or use a synthetic provider."
        )

    def synthesize(self, request: SynthesisRequest) -> SynthesisResult:
        if not self.status().available:
            raise ProviderUnavailable(self.status().reason)
        turn = self._turn(request)
        path = self.base_dir / turn["file"]
        info = probe_audio(path)
        audio = codec.decode_file(path, sample_rate=48_000)
        consent = self.manifest.get("consent", {})
        publishable = bool(consent.get("confirmed")) and bool(
            (consent.get("license") or "").strip()
        )
        warnings = []
        if not publishable:
            warnings.append("Recording manifest lacks confirmed consent or a license; not publishable.")
        words = estimate_word_timings(request.text, 0.0, audio.size / 48_000)
        return SynthesisResult(
            provider_id=self.info.id,
            model="human-recording",
            voice=turn.get("speaker", request.voice),
            text=request.text,
            audio=audio,
            sample_rate=48_000,
            duration_s=audio.size / 48_000,
            words=words,
            seed=None,
            parameters={
                "turn_id": turn.get("turn_id"),
                "source_file": turn["file"],
                "source_sha256": sha256_file(path),
                "source_sample_rate": info.sample_rate,
                "recorded_at": turn.get("recorded_at"),
                "takes": turn.get("takes", 1),
            },
            resource={"wall_s": 0.0, "measured": True, "notes": "Decode only; no synthesis."},
            cost_usd=0.0,
            publishable=publishable,
            warnings=warnings,
        )
