"""Audio I/O and codec helpers (no ffmpeg-python dependency)."""

from __future__ import annotations

import io
import wave
from pathlib import Path

import numpy as np

from ..util import DispatchError, ffmpeg_exe, run_binary


def decode_to_pcm(data: bytes, sample_rate: int = 24_000) -> np.ndarray:
    """Decode arbitrary audio bytes to float32 mono at ``sample_rate``."""
    _, stdout, _ = run_binary(
        [
            ffmpeg_exe(), "-hide_banner", "-loglevel", "error",
            "-i", "pipe:0",
            "-f", "f32le", "-acodec", "pcm_f32le",
            "-ac", "1", "-ar", str(sample_rate), "pipe:1",
        ],
        input_bytes=data,
    )
    audio = np.frombuffer(stdout, dtype=np.float32).copy()
    if audio.size == 0:
        raise DispatchError("Decoded audio is empty; the provider returned no usable sound.")
    return audio


def decode_file(path: Path, sample_rate: int = 24_000) -> np.ndarray:
    return decode_to_pcm(path.read_bytes(), sample_rate=sample_rate)


def resample(samples: np.ndarray, src_rate: int, dst_rate: int) -> np.ndarray:
    if src_rate == dst_rate:
        return samples.astype(np.float32, copy=False)
    # Linear interpolation is adequate for resampling synthetic speech between
    # 22.05/24/44.1/48 kHz when followed by the mastering chain's filters; it is
    # not used for archival analysis.
    duration = samples.size / src_rate
    target = max(1, int(round(duration * dst_rate)))
    x_old = np.linspace(0.0, 1.0, num=samples.size, endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=target, endpoint=False)
    return np.interp(x_new, x_old, samples).astype(np.float32)


def wav_bytes(samples: np.ndarray, sample_rate: int) -> bytes:
    pcm = np.clip(samples, -1.0, 1.0)
    pcm16 = (pcm * 32767.0).astype("<i2")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(pcm16.tobytes())
    return buffer.getvalue()


def write_wav(path: Path, samples: np.ndarray, sample_rate: int) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(wav_bytes(samples, sample_rate))
    return path


def to_stereo(samples: np.ndarray) -> np.ndarray:
    if samples.ndim == 1:
        return np.stack([samples, samples], axis=1)
    return samples


def concat_with_gaps(
    chunks: list[np.ndarray],
    sample_rate: int,
    gaps_s: list[float],
) -> np.ndarray:
    """Concatenate chunks, inserting a silence gap *before* each chunk after the first.

    ``gaps_s[i]`` is the gap before chunk i (index 0 ignored).
    """
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    pieces = [chunks[0]]
    for index in range(1, len(chunks)):
        gap = max(0.0, gaps_s[index] if index < len(gaps_s) else 0.0)
        if gap:
            pieces.append(np.zeros(int(round(gap * sample_rate)), dtype=np.float32))
        pieces.append(chunks[index])
    return np.concatenate(pieces).astype(np.float32)


def rms_dbfs(samples: np.ndarray) -> float:
    if samples.size == 0:
        return float("-inf")
    rms = float(np.sqrt(np.mean(np.square(samples, dtype=np.float64))))
    return 20.0 * np.log10(max(rms, 1e-12))


def peak_dbfs(samples: np.ndarray) -> float:
    if samples.size == 0:
        return float("-inf")
    return 20.0 * np.log10(max(float(np.max(np.abs(samples))), 1e-12))
