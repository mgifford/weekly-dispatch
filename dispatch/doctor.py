"""`dispatch doctor`: what this machine can actually do.

The doctor never downloads models or calls paid APIs. It reports what is
present, what is missing, and the exact next command. Checks are grouped by
severity so CI can use ``--strict``.
"""

from __future__ import annotations

import importlib.util
import os
import platform
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__
from .config import (
    AUDITIONS_DIR,
    CACHE_DIR,
    DATA_DIR,
    EPISODES_DIR,
    ROOT,
    SETTINGS,
    VAR_DIR,
    load_dotenv,
)
from .util import DispatchError, ffmpeg_exe, human_duration, run

OK = "ok"
WARN = "warn"
FAIL = "fail"


@dataclass
class Check:
    name: str
    status: str
    detail: str
    hint: str = ""
    group: str = "general"

    def as_dict(self) -> dict:
        return {
            "name": self.name,
            "status": self.status,
            "detail": self.detail,
            "hint": self.hint,
            "group": self.group,
        }


@dataclass
class DoctorReport:
    checks: list[Check] = field(default_factory=list)

    def add(self, *args, **kwargs) -> None:
        self.checks.append(Check(*args, **kwargs))

    @property
    def ok(self) -> bool:
        return not any(c.status == FAIL for c in self.checks)

    def counts(self) -> dict:
        return {
            "ok": sum(c.status == OK for c in self.checks),
            "warn": sum(c.status == WARN for c in self.checks),
            "fail": sum(c.status == FAIL for c in self.checks),
        }

    def as_dict(self) -> dict:
        return {
            "generated_at": __import__("dispatch.util", fromlist=["iso"]).iso(),
            "version": __version__,
            "ok": self.ok,
            "counts": self.counts(),
            "checks": [c.as_dict() for c in self.checks],
        }


def _module(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def _disk_free_gb(path: Path) -> float:
    target = path
    while not target.exists() and target != target.parent:
        target = target.parent
    usage = shutil.disk_usage(target)
    return usage.free / (1024**3)


def _model_cached() -> Path | None:
    cache = Path(os.environ.get("HF_HOME", CACHE_DIR / "hf")) / "hub"
    model_dir = cache / "models--mlx-community--Kokoro-82M-4bit"
    if not model_dir.exists():
        return None
    matches = list(model_dir.glob("snapshots/*/kokoro-v1_0.safetensors"))
    return matches[0] if matches else None


def run_doctor(*, offline: bool = False, check_network: bool = True) -> DoctorReport:
    load_dotenv()
    report = DoctorReport()

    # -- platform ------------------------------------------------------
    report.add(
        "Operating system",
        OK,
        f"{platform.system()} {platform.release()} ({platform.machine()})",
        group="platform",
    )
    report.add("Python", OK, f"{platform.python_version()} at {sys.executable}", group="platform")
    report.add("Repository", OK, str(ROOT), group="platform")

    try:
        mem_bytes = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
        mem_gb = mem_bytes / (1024**3)
        status = OK if mem_gb >= 8 else WARN
        report.add("Memory", status, f"{mem_gb:.1f} GB", group="platform")
    except (ValueError, OSError):
        report.add("Memory", WARN, "Could not determine installed memory", group="platform")

    free_gb = _disk_free_gb(ROOT)
    report.add(
        "Free disk",
        OK if free_gb >= 5 else WARN,
        f"{free_gb:.1f} GB free at {ROOT}",
        "Audio/video rendering and models need headroom. `dispatch clean` removes caches, not masters."
        if free_gb < 5
        else "",
        group="platform",
    )

    # -- acceleration --------------------------------------------------
    if platform.machine() == "arm64" and platform.system() == "Darwin":
        report.add("Apple Silicon", OK, "arm64 macOS", group="acceleration")
        try:
            import mlx.core as mx

            metal = getattr(getattr(mx, "metal", None), "is_available", lambda: False)()
            report.add(
                "MLX / Metal GPU",
                OK if metal else WARN,
                "MLX importable" + ("; Metal device available" if metal else "; Metal not reported"),
                group="acceleration",
            )
        except Exception as exc:
            report.add(
                "MLX / Metal GPU",
                WARN,
                f"mlx not importable: {exc}",
                "Kokoro needs mlx-audio. Run ./bootstrap.sh.",
                group="acceleration",
            )
    else:
        report.add(
            "Apple Silicon",
            WARN,
            f"{platform.machine()} {platform.system()}",
            "The local Kokoro path is tuned for Apple Silicon; other platforms can use cloud providers.",
            group="acceleration",
        )

    # -- Python packages ----------------------------------------------
    for module, label, hint in [
        ("numpy", "numpy", "Core audio array handling."),
        ("soundfile", "soundfile", "WAV I/O."),
        ("mlx_audio", "mlx-audio", "Local Kokoro synthesis."),
        ("misaki", "misaki", "Grapheme-to-phoneme for Kokoro."),
        ("edge_tts", "edge-tts", "Optional experimental comparison baseline."),
        ("jsonschema", "jsonschema", "Schema validation."),
        ("playwright", "playwright", "Frame rendering and browser accessibility tests."),
    ]:
        present = _module(module)
        optional = module in {"edge_tts", "playwright", "jsonschema"}
        report.add(
            label,
            OK if present else (WARN if optional else FAIL),
            "importable" if present else "not installed",
            hint if not present else "",
            group="dependencies",
        )

    # -- ffmpeg --------------------------------------------------------
    try:
        ffmpeg = ffmpeg_exe()
        proc = run([ffmpeg, "-hide_banner", "-version"], check=False)
        first = (proc.stdout or proc.stderr).splitlines()[0] if proc.stdout or proc.stderr else "ffmpeg"
        filters = run([ffmpeg, "-hide_banner", "-filters"], check=False).stdout
        encoders = run([ffmpeg, "-hide_banner", "-encoders"], check=False).stdout
        needed = {
            "loudnorm": "loudnorm" in filters,
            "ebur128": "ebur128" in filters,
            "libx264": "libx264" in encoders,
            "libmp3lame": "libmp3lame" in encoders,
            "aac": "aac" in encoders,
        }
        missing = [name for name, ok in needed.items() if not ok]
        report.add(
            "FFmpeg",
            OK if not missing else WARN,
            first,
            f"Missing filters/encoders: {', '.join(missing)}" if missing else "",
            group="media",
        )
        report.add("FFmpeg path", OK, ffmpeg, group="media")
    except DispatchError as exc:
        report.add(
            "FFmpeg", FAIL, str(exc), "Run ./bootstrap.sh or `brew install ffmpeg`.", group="media"
        )

    # -- models --------------------------------------------------------
    weights = _model_cached()
    if weights:
        size_mb = weights.stat().st_size / 1e6
        report.add(
            "Kokoro model",
            OK,
            f"cached ({size_mb:.0f} MB) at {weights.parent}",
            group="models",
        )
    else:
        report.add(
            "Kokoro model",
            WARN,
            "not downloaded",
            "Run `dispatch providers install kokoro --allow-download` (about 283 MB).",
            group="models",
        )

    # -- credentials (presence only, never values) ---------------------
    keys = ["OPENAI_API_KEY", "ELEVENLABS_API_KEY", "AZURE_SPEECH_KEY", "AZURE_SPEECH_REGION"]
    present = [k for k in keys if os.environ.get(k)]
    report.add(
        "Remote speech credentials",
        OK if present else WARN,
        ", ".join(present) if present else "none set (local-only mode is fine)",
        "Copy .env.example to .env and fill in only what you intend to use.",
        group="credentials",
    )

    # -- writable directories -----------------------------------------
    problems = []
    for directory, label in [
        (CACHE_DIR, "cache"),
        (VAR_DIR, "state"),
        (AUDITIONS_DIR, "auditions"),
        (EPISODES_DIR, "episodes"),
        (DATA_DIR, "data"),
    ]:
        try:
            directory.mkdir(parents=True, exist_ok=True)
            probe = directory / ".write-test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
        except OSError as exc:
            problems.append(f"{label}: {exc}")
    report.add(
        "Writable directories",
        OK if not problems else FAIL,
        "cache, state, auditions, episodes and data are writable"
        if not problems
        else "; ".join(problems),
        group="platform",
    )

    # -- network -------------------------------------------------------
    if offline or not check_network:
        report.add("Network", WARN, "skipped (offline/--no-network)", group="network")
    else:
        try:
            from .util import ProviderUnavailable

            import urllib.request

            with urllib.request.urlopen(
                "https://mgifford.github.io/daily-dap/docs/reports/history.json", timeout=8
            ) as response:
                status = response.status
            report.add("Daily DAP reachable", OK, f"HTTP {status}", group="network")
        except Exception as exc:
            report.add(
                "Daily DAP reachable",
                WARN,
                f"unreachable: {exc}",
                "Use `--offline` with cached archives, or check the source URL.",
                group="network",
            )

    report.add(
        "Budget guards",
        OK,
        f"model download ≤ {SETTINGS.max_model_download_mb} MB; "
        f"per-call cost ≤ ${SETTINGS.max_cost_usd:.2f}",
        group="policy",
    )
    return report


def render_doctor(report: DoctorReport) -> str:
    symbols = {OK: "✓", WARN: "!", FAIL: "✗"}
    lines = [f"The Weekly Dispatch {__version__} — environment report", ""]
    group = None
    for check in report.checks:
        if check.group != group:
            group = check.group
            lines.append(f"[{group}]")
        lines.append(f"  {symbols[check.status]} {check.name}: {check.detail}")
        if check.hint:
            lines.append(f"      → {check.hint}")
    counts = report.counts()
    lines.append("")
    lines.append(f"{counts['ok']} ok, {counts['warn']} warning(s), {counts['fail']} failure(s)")
    if not report.ok:
        lines.append("Fix failures before producing audio. Warnings are optional capabilities.")
    return "\n".join(lines)
