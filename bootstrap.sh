#!/usr/bin/env bash
# Reproducible local setup for The Weekly Dispatch (Apple Silicon macOS).
# Does not download speech-model weights. Keeps caches inside the repository.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

echo "The Weekly Dispatch — bootstrap"
echo "Repository: $ROOT"

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "warning: this bootstrap is tuned for macOS. Linux may work with a system ffmpeg." >&2
fi

UV_BIN="$(command -v uv 2>/dev/null || true)"
if [[ -z "$UV_BIN" ]]; then
  # Non-login shells (and some automation) omit Homebrew from PATH even when uv
  # is installed. Look in the standard locations before giving up.
  for candidate in /opt/homebrew/bin/uv /usr/local/bin/uv "$HOME/.local/bin/uv"; do
    if [[ -x "$candidate" ]]; then
      UV_BIN="$candidate"
      break
    fi
  done
fi
if [[ -z "$UV_BIN" ]]; then
  echo "uv is required. Install it with: brew install uv" >&2
  exit 1
fi
echo "Using uv: $UV_BIN"

export UV_CACHE_DIR="$ROOT/.cache/uv"
export UV_PYTHON_INSTALL_DIR="$ROOT/.cache/python"
export HF_HOME="$ROOT/.cache/hf"
mkdir -p "$ROOT/.cache" "$ROOT/build"

if [[ ! -x "$ROOT/.venv/bin/python" ]]; then
  "$UV_BIN" python install 3.12
  "$UV_BIN" venv --python 3.12 .venv
fi

echo "Installing Python dependencies (this may take a few minutes)…"
"$UV_BIN" pip install --python .venv/bin/python -e ".[kokoro,compare,dev]"

# spaCy's auto-download shells out to uv and can be blocked by sandboxed caches.
# Install the small English model explicitly.
if ! .venv/bin/python -c "import spacy.util,sys; sys.exit(0 if spacy.util.is_package('en_core_web_sm') else 1)" 2>/dev/null; then
  "$UV_BIN" pip install --python .venv/bin/python \
    "https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl"
fi

# axe-core for accessibility tests (no npm install required).
if [[ ! -f tests/vendor/axe.min.js ]]; then
  mkdir -p tests/vendor
  curl -fsSL https://cdn.jsdelivr.net/npm/axe-core@4.10.3/axe.min.js -o tests/vendor/axe.min.js || {
    echo "warning: could not fetch axe-core; browser tests will skip accessibility checks." >&2
  }
fi

echo
echo "Checking the environment…"
./bin/dispatch doctor --no-network || true

cat <<'EOF'

Next steps:
  1. Review the Kokoro download size, then fetch the model:
       ./bin/dispatch providers install kokoro --allow-download
  2. Generate the first audition:
       ./bin/dispatch audition generate --script short --provider kokoro
  3. Open the listening lab:
       ./bin/dispatch audition serve
  4. Read README.md, AUDIO-QUALITY.md and AGENTS.md before producing media.

No model weights, API keys or generated media are committed by this script.
EOF
