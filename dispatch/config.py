"""Paths, settings and environment handling.

Everything writable lives inside the repository by default. That keeps the
project portable, keeps multi-gigabyte model caches out of git, and avoids
surprising writes to ``~/.cache`` (which some sandboxes deny).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"
CONTENT_DIR = ROOT / "content"
SCHEMA_DIR = ROOT / "dispatch" / "schemas"
ASSET_DIR = ROOT / "assets"


def _path_from_env(name: str, default: Path) -> Path:
    raw = os.environ.get(name)
    return Path(raw).expanduser().resolve() if raw else default


CACHE_DIR = _path_from_env("DISPATCH_CACHE_DIR", ROOT / ".cache")
VAR_DIR = _path_from_env("DISPATCH_VAR_DIR", ROOT / "var")
AUDITIONS_DIR = _path_from_env("DISPATCH_AUDITIONS_DIR", ROOT / "auditions")
EPISODES_DIR = _path_from_env("DISPATCH_EPISODES_DIR", ROOT / "episodes")
DATA_DIR = _path_from_env("DISPATCH_DATA_DIR", ROOT / "data")
RECORDINGS_DIR = _path_from_env("DISPATCH_RECORDINGS_DIR", ROOT / "recordings")

DAP_BASE_URL = os.environ.get(
    "DISPATCH_DAP_BASE_URL", "https://mgifford.github.io/daily-dap/docs/reports"
).rstrip("/")
DAP_ARCHIVE_URL = os.environ.get(
    "DISPATCH_DAP_ARCHIVE_URL",
    "https://mgifford.github.io/daily-dap/docs/reports/archive",
).rstrip("/")


@dataclass(frozen=True)
class Settings:
    """Release requirements that can be overridden per production."""

    sample_rate: int = 48_000
    target_lufs: float = -16.0
    true_peak_dbtp: float = -1.5
    loudness_range: float = 11.0
    mp3_bitrate: str = "192k"
    music_enabled: bool = False
    max_model_download_mb: int = int(os.environ.get("DISPATCH_MAX_MODEL_DOWNLOAD_MB", "1024"))
    max_cost_usd: float = float(os.environ.get("DISPATCH_MAX_COST_USD", "0.50"))
    grid_intensity_g_per_kwh: float = float(
        os.environ.get("DISPATCH_GRID_INTENSITY_G_PER_KWH", "120")
    )
    energy_price_usd_per_kwh: float = float(
        os.environ.get("DISPATCH_ENERGY_PRICE_USD_PER_KWH", "0.18")
    )
    allow_model_download: bool = os.environ.get("DISPATCH_ALLOW_MODEL_DOWNLOAD", "0") == "1"
    local_only: bool = False


SETTINGS = Settings()


@dataclass
class Runtime:
    """Per-invocation flags shared through the CLI."""

    json_output: bool = False
    dry_run: bool = False
    offline: bool = False
    allow_download: bool = False
    allow_cost: bool = False
    verbose: bool = False
    log_file: Path | None = None
    extra: dict = field(default_factory=dict)


def ensure_dirs() -> None:
    for directory in (CACHE_DIR, VAR_DIR, AUDITIONS_DIR, EPISODES_DIR, DATA_DIR):
        directory.mkdir(parents=True, exist_ok=True)


def load_dotenv(path: Path | None = None) -> None:
    """Minimal .env loader. Existing environment variables always win."""
    env_path = path or (ROOT / ".env")
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value
