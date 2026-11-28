"""Small shared helpers: hashing, JSON, timing, subprocesses, audio probing."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import wave
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator


# --------------------------------------------------------------------------
# Errors
# --------------------------------------------------------------------------
class DispatchError(RuntimeError):
    """Expected, user-facing failure. The CLI prints these without tracebacks."""

    exit_code = 1


class ProviderUnavailable(DispatchError):
    exit_code = 3


class UnsupportedCapability(DispatchError):
    exit_code = 4


class BudgetExceeded(DispatchError):
    exit_code = 5


class ValidationError(DispatchError):
    exit_code = 6


# --------------------------------------------------------------------------
# Time / ids
# --------------------------------------------------------------------------
def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime | None = None) -> str:
    return (dt or now_utc()).isoformat(timespec="seconds").replace("+00:00", "Z")


def today_iso() -> str:
    return now_utc().date().isoformat()


def slugify(value: str, max_length: int = 60) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug[:max_length].rstrip("-") or "untitled"


# --------------------------------------------------------------------------
# Hashing / JSON
# --------------------------------------------------------------------------
def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stable_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def stable_hash(data: Any) -> str:
    return sha256_text(stable_json(data))


def atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp, path)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)


def atomic_write_text(path: Path, text: str) -> None:
    atomic_write_bytes(path, text.encode("utf-8"))


def write_json(path: Path, data: Any, *, indent: int = 2) -> None:
    atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=indent) + "\n")


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValidationError(f"Invalid JSON in {path}: {exc}") from exc


def append_jsonl(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


# --------------------------------------------------------------------------
# Process helpers
# --------------------------------------------------------------------------
@dataclass
class CommandResult:
    args: list[str]
    returncode: int
    stdout: str
    stderr: str
    elapsed_s: float


def run(
    args: Iterable[str | os.PathLike[str]],
    *,
    timeout: float | None = None,
    check: bool = True,
    input_bytes: bytes | None = None,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> CommandResult:
    argv = [str(a) for a in args]
    started = time.perf_counter()
    try:
        proc = subprocess.run(
            argv,
            input=input_bytes,
            capture_output=True,
            timeout=timeout,
            cwd=str(cwd) if cwd else None,
            env={**os.environ, **(env or {})} if env else None,
        )
    except FileNotFoundError as exc:
        raise DispatchError(f"Command not found: {argv[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise DispatchError(f"Command timed out after {timeout}s: {' '.join(argv[:3])} …") from exc
    elapsed = time.perf_counter() - started
    result = CommandResult(
        argv,
        proc.returncode,
        proc.stdout.decode("utf-8", "replace"),
        proc.stderr.decode("utf-8", "replace"),
        elapsed,
    )
    if check and proc.returncode != 0:
        tail = "\n".join(result.stderr.strip().splitlines()[-8:])
        raise DispatchError(f"Command failed ({proc.returncode}): {' '.join(argv[:4])}\n{tail}")
    return result


def run_binary(
    args: Iterable[str | os.PathLike[str]],
    *,
    timeout: float | None = None,
    check: bool = True,
    input_bytes: bytes | None = None,
) -> tuple[int, bytes, str]:
    """Run a command whose stdout is binary (e.g. raw PCM from ffmpeg)."""
    argv = [str(a) for a in args]
    try:
        proc = subprocess.run(argv, input=input_bytes, capture_output=True, timeout=timeout)
    except FileNotFoundError as exc:
        raise DispatchError(f"Command not found: {argv[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise DispatchError(f"Command timed out after {timeout}s: {' '.join(argv[:3])} …") from exc
    stderr = proc.stderr.decode("utf-8", "replace")
    if check and proc.returncode != 0:
        tail = "\n".join(stderr.strip().splitlines()[-8:])
        raise DispatchError(f"Command failed ({proc.returncode}): {' '.join(argv[:4])}\n{tail}")
    return proc.returncode, proc.stdout, stderr


def ffmpeg_exe() -> str:
    """Prefer the bundled static ffmpeg, then PATH.

    Apple Silicon wheels make ``imageio-ffmpeg`` a dependency-free way to get a
    modern ffmpeg with libx264/libmp3lame and the loudnorm/ebur128 filters.
    """
    env = os.environ.get("DISPATCH_FFMPEG")
    if env and Path(env).exists():
        return env
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        found = shutil.which("ffmpeg")
        if found:
            return found
    raise DispatchError(
        "ffmpeg not found. Install the 'imageio-ffmpeg' Python package (./bootstrap.sh) "
        "or set DISPATCH_FFMPEG."
    )


def ffprobe_exe() -> str | None:
    env = os.environ.get("DISPATCH_FFPROBE")
    if env and Path(env).exists():
        return env
    return shutil.which("ffprobe")


# --------------------------------------------------------------------------
# Timing / resources
# --------------------------------------------------------------------------
@dataclass
class Timer:
    label: str = ""
    started: float = field(default_factory=time.perf_counter)
    marks: list[tuple[str, float]] = field(default_factory=list)

    def mark(self, label: str) -> float:
        elapsed = time.perf_counter() - self.started
        self.marks.append((label, elapsed))
        return elapsed

    @property
    def elapsed(self) -> float:
        return time.perf_counter() - self.started

    def as_dict(self) -> dict:
        return {
            "elapsed_s": round(self.elapsed, 3),
            "marks": [{"label": label, "at_s": round(at, 3)} for label, at in self.marks],
        }


def human_duration(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    minutes, secs = divmod(seconds, 60)
    hours, minutes = divmod(int(minutes), 60)
    if hours:
        return f"{hours}h {minutes:02d}m {secs:04.1f}s"
    if minutes:
        return f"{minutes}m {secs:04.1f}s"
    return f"{secs:.1f}s"


def peak_rss_mb() -> float | None:
    """Peak resident set size of this process, in MB (macOS/Linux, best effort)."""
    try:
        import resource

        usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        # macOS reports bytes; Linux reports kilobytes.
        return round(usage / (1024 * 1024) if sys.platform == "darwin" else usage / 1024, 1)
    except Exception:
        return None


def count_words(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'’\-]*", text))


def truncate(text: str, width: int = 90) -> str:
    text = " ".join(text.split())
    return text if len(text) <= width else text[: width - 1].rstrip() + "…"


# --------------------------------------------------------------------------
# Audio probing (stdlib for WAV; ffmpeg fallback for compressed formats)
# --------------------------------------------------------------------------
@dataclass
class AudioInfo:
    duration_s: float
    sample_rate: int | None
    channels: int | None
    codec: str | None = None
    format: str | None = None

    def as_dict(self) -> dict:
        return {
            "duration_s": round(self.duration_s, 3),
            "sample_rate": self.sample_rate,
            "channels": self.channels,
            "codec": self.codec,
            "format": self.format,
        }


def probe_audio(path: Path) -> AudioInfo:
    if path.suffix.lower() == ".wav":
        try:
            with wave.open(str(path), "rb") as handle:
                frames = handle.getnframes()
                rate = handle.getframerate()
                return AudioInfo(
                    duration_s=frames / float(rate) if rate else 0.0,
                    sample_rate=rate,
                    channels=handle.getnchannels(),
                    codec="pcm_s16le" if handle.getsampwidth() == 2 else "pcm",
                    format="wav",
                )
        except wave.Error:
            pass
    ffprobe = ffprobe_exe()
    if ffprobe:
        proc = run(
            [ffprobe, "-v", "error", "-show_entries",
             "format=duration,format_name:stream=codec_name,sample_rate,channels",
             "-of", "json", path],
            check=False,
        )
        if proc.returncode == 0:
            data = json.loads(proc.stdout or "{}")
            stream = (data.get("streams") or [{}])[0]
            fmt = data.get("format", {})
            return AudioInfo(
                duration_s=float(fmt.get("duration") or 0.0),
                sample_rate=int(stream["sample_rate"]) if stream.get("sample_rate") else None,
                channels=int(stream["channels"]) if stream.get("channels") else None,
                codec=stream.get("codec_name"),
                format=fmt.get("format_name"),
            )
    # Last resort: parse `ffmpeg -i` banner.
    proc = run([ffmpeg_exe(), "-hide_banner", "-i", path], check=False)
    text = proc.stderr
    duration = 0.0
    match = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", text)
    if match:
        duration = int(match.group(1)) * 3600 + int(match.group(2)) * 60 + float(match.group(3))
    rate_match = re.search(r"(\d+) Hz", text)
    return AudioInfo(
        duration_s=duration,
        sample_rate=int(rate_match.group(1)) if rate_match else None,
        channels=None,
        format=path.suffix.lstrip("."),
    )


def silence_trim_bounds(
    samples, sample_rate: int, threshold_db: float = -45.0, keep_ms: int = 40
) -> tuple[int, int]:
    """Return (start, end) sample indices that exclude leading/trailing silence."""
    import numpy as np

    if len(samples) == 0:
        return 0, 0
    threshold = 10 ** (threshold_db / 20.0)
    abs_samples = np.abs(samples)
    # Frames of 10 ms reduce false positives from single-sample noise.
    frame = max(1, sample_rate // 100)
    usable = (len(abs_samples) // frame) * frame
    if usable == 0:
        return 0, len(samples)
    frames = abs_samples[:usable].reshape(-1, frame).max(axis=1)
    loud = np.flatnonzero(frames > threshold)
    if loud.size == 0:
        return 0, 0
    keep = int(sample_rate * keep_ms / 1000)
    start = max(0, loud[0] * frame - keep)
    end = min(len(samples), (loud[-1] + 1) * frame + keep)
    return start, end
