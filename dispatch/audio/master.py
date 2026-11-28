"""Deterministic audio mastering with FFmpeg.

Target: 48 kHz stereo master, -16 LUFS integrated, true peak below -1 dBTP,
 LRA ~11 LU. Two-pass loudnorm is used (measure, then apply with the measured
values) so the result is repeatable rather than a one-pass guess. Music is off
by default; if supplied, its licence/provenance must be recorded by the caller.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ..config import SETTINGS, Settings
from ..util import DispatchError, ffmpeg_exe, iso, probe_audio, run, run_binary, write_json
from . import codec

_JSON_BLOCK = re.compile(r"\{[^{}]*\"input_i\"[^{}]*\}", re.S)


@dataclass
class Loudness:
    integrated_lufs: float | None = None
    true_peak_dbtp: float | None = None
    lra_lu: float | None = None
    threshold_lufs: float | None = None
    measured: bool = True
    method: str = "ffmpeg loudnorm/ebur128"

    def as_dict(self) -> dict:
        return {
            "integrated_lufs": self.integrated_lufs,
            "true_peak_dbtp": self.true_peak_dbtp,
            "lra_lu": self.lra_lu,
            "threshold_lufs": self.threshold_lufs,
            "measured": self.measured,
            "method": self.method,
        }


@dataclass
class MasterResult:
    master_wav: Path
    mp3: Path
    loudness: Loudness
    clipping: dict
    duration_s: float
    sample_rate: int
    channels: int
    settings: dict
    music: dict | None = None
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "master_wav": str(self.master_wav),
            "mp3": str(self.mp3),
            "loudness": self.loudness.as_dict(),
            "clipping": self.clipping,
            "duration_s": round(self.duration_s, 3),
            "sample_rate": self.sample_rate,
            "channels": self.channels,
            "settings": self.settings,
            "music": self.music,
            "warnings": self.warnings,
        }


def measure_loudness(path: Path, target: Settings = SETTINGS) -> Loudness:
    proc = run(
        [
            ffmpeg_exe(), "-hide_banner", "-nostats", "-i", path,
            "-af", f"loudnorm=I={target.target_lufs}:TP={target.true_peak_dbtp}:LRA={target.loudness_range}:print_format=json",
            "-f", "null", "-",
        ],
        check=False,
    )
    match = _JSON_BLOCK.search(proc.stderr)
    if not match:
        raise DispatchError(f"Could not measure loudness of {path.name}: loudnorm returned no JSON.")
    data = json.loads(match.group(0))
    return Loudness(
        integrated_lufs=float(data["input_i"]),
        true_peak_dbtp=float(data["input_tp"]),
        lra_lu=float(data["input_lra"]),
        threshold_lufs=float(data["input_thresh"]),
    )


def _parse_ebur128(stderr: str) -> Loudness:
    integrated = None
    true_peak = None
    lra = None
    for line in stderr.splitlines():
        stripped = line.strip()
        if stripped.startswith("I:"):
            match = re.search(r"(-?\d+(?:\.\d+)?) LUFS", stripped)
            if match:
                integrated = float(match.group(1))
        elif stripped.startswith("LRA:"):
            match = re.search(r"(-?\d+(?:\.\d+)?) LU", stripped)
            if match:
                lra = float(match.group(1))
        elif stripped.startswith("Peak:"):
            match = re.search(r"(-?\d+(?:\.\d+)?) dBFS", stripped)
            if match:
                true_peak = float(match.group(1))
    return Loudness(integrated_lufs=integrated, true_peak_dbtp=true_peak, lra_lu=lra)


def analyze_clipping(path: Path) -> dict:
    _, stdout, _ = run_binary(
        [ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-i", path,
         "-f", "f32le", "-acodec", "pcm_f32le", "pipe:1"],
    )
    samples = np.frombuffer(stdout, dtype=np.float32)
    if samples.size == 0:
        return {"measured": True, "clipped_samples": 0, "fraction": 0.0, "max_abs": 0.0}
    peaks = np.abs(samples)
    clipped = int(np.count_nonzero(peaks >= 0.9995))
    return {
        "measured": True,
        "clipped_samples": clipped,
        "fraction": round(clipped / peaks.size, 8),
        "max_abs": round(float(peaks.max()), 5),
        "method": "ffmpeg f32le decode; |sample| >= 0.9995",
    }


def master(
    source: Path,
    out_dir: Path,
    *,
    settings: Settings = SETTINGS,
    music: Path | None = None,
    music_provenance: dict | None = None,
) -> MasterResult:
    if not source.exists():
        raise DispatchError(f"Source audio not found: {source}")
    out_dir.mkdir(parents=True, exist_ok=True)
    warnings: list[str] = []
    music_info = None

    working = source
    if music is not None:
        if not music.exists():
            raise DispatchError(f"Music file not found: {music}")
        if not music_provenance or not music_provenance.get("license"):
            raise DispatchError(
                "Music requires provenance: pass --music-license and --music-source. "
                "Only original or appropriately licensed music may be used."
            )
        mixed = out_dir / "dialogue-with-music.wav"
        duration = probe_audio(source).duration_s
        fade_start = max(0.0, duration - 2.0)
        run(
            [
                ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error",
                "-i", source, "-i", music,
                "-filter_complex",
                f"[1:a]volume=-24dB,afade=t=out:st={fade_start:.3f}:d=2[m];"
                f"[0:a][m]amix=inputs=2:duration=first:dropout_transition=2[mix]",
                "-map", "[mix]", "-ar", str(settings.sample_rate), "-ac", "2",
                "-c:a", "pcm_s24le", mixed,
            ]
        )
        working = mixed
        music_info = {
            "file": str(music),
            "gain_db": -24,
            "ducked": False,
            "provenance": music_provenance,
            "note": "Music is mixed at a fixed -24 dB bed; dialogue remains intelligible. Not added by default.",
        }
        warnings.append("Music bed added. Confirm licence and attribution before publication.")

    measurement = measure_loudness(working, settings)
    master_wav = out_dir / "master.wav"
    filter_graph = (
        f"loudnorm=I={settings.target_lufs}:TP={settings.true_peak_dbtp}:"
        f"LRA={settings.loudness_range}:"
        f"measured_I={measurement.integrated_lufs}:measured_LRA={measurement.lra_lu}:"
        f"measured_TP={measurement.true_peak_dbtp}:measured_thresh={measurement.threshold_lufs}:"
        f"offset=0.0:linear=true:print_format=summary"
    )
    run(
        [
            ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error",
            "-i", working,
            "-af", filter_graph,
            "-ar", str(settings.sample_rate), "-ac", "2",
            "-c:a", "pcm_s24le", master_wav,
        ]
    )

    mp3 = out_dir / "dialogue.mp3"
    run(
        [
            ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error",
            "-i", master_wav,
            "-codec:a", "libmp3lame", "-b:a", settings.mp3_bitrate,
            "-ar", str(settings.sample_rate), mp3,
        ]
    )

    verify = run(
        [ffmpeg_exe(), "-hide_banner", "-nostats", "-i", master_wav,
         "-af", "ebur128=peak=true", "-f", "null", "-"],
        check=False,
    )
    loudness = _parse_ebur128(verify.stderr)
    if loudness.integrated_lufs is None:
        loudness = measurement
        warnings.append("Post-master loudness verification failed; reporting pre-master measurement.")
    clipping = analyze_clipping(master_wav)
    duration = probe_audio(master_wav).duration_s

    if loudness.integrated_lufs is not None and abs(loudness.integrated_lufs - settings.target_lufs) > 1.5:
        warnings.append(
            f"Integrated loudness {loudness.integrated_lufs} LUFS misses the {settings.target_lufs} LUFS target by >1.5 LU."
        )
    if loudness.true_peak_dbtp is not None and loudness.true_peak_dbtp > -1.0:
        warnings.append(f"True peak {loudness.true_peak_dbtp} dBTP exceeds -1 dBTP.")
    if clipping["clipped_samples"] > 0:
        warnings.append(f"{clipping['clipped_samples']} clipped samples detected in the master.")

    result = MasterResult(
        master_wav=master_wav,
        mp3=mp3,
        loudness=loudness,
        clipping=clipping,
        duration_s=duration,
        sample_rate=settings.sample_rate,
        channels=2,
        settings={
            "target_lufs": settings.target_lufs,
            "true_peak_dbtp": settings.true_peak_dbtp,
            "loudness_range": settings.loudness_range,
            "sample_rate": settings.sample_rate,
            "mp3_bitrate": settings.mp3_bitrate,
        },
        music=music_info,
        warnings=warnings,
    )
    write_json(
        out_dir / "mastering.json",
        {
            "schema_version": 1,
            "generated_at": iso(),
            "source": str(source),
            "source_sha256_note": "Hash source separately with dispatch provenance.",
            **result.as_dict(),
        },
    )
    return result
