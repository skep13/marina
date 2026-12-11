#!/usr/bin/env bash
# Builds Marina for Linux on ARM64 (Fedora Asahi Remix, Arch Linux ARM, Pi 5 ...).
#
# Runs on this Mac or on any arm64 Linux box: Python and its packages are
# fetched as linux-aarch64 builds, so nothing here has to run on the target.
# Output: app/dist/marina-<version>-arm64.tar.gz (unpack anywhere, run ./marina).
#
# On the Linux machine Marina also needs:
#   sudo dnf install portaudio        # Fedora: mic and speaker
#   sudo pacman -S --needed portaudio        # Arch
# and a compositor (KDE/GNOME have one; on i3 add picom) so her window can be
# see-through.
set -euo pipefail
cd "$(dirname "$0")"

PY_VERSION="3.12.14"
PY_RELEASE="20260901"
PY_ASSET="cpython-${PY_VERSION}+${PY_RELEASE}-aarch64-unknown-linux-gnu-install_only.tar.gz"
PY_URL="https://github.com/astral-sh/python-build-standalone/releases/download/${PY_RELEASE}/${PY_ASSET}"

WHISPER_MODEL="base.en"
CACHE="app/build/cache"
STAGE="app/build/backend"
SITE="$STAGE/python/lib/python3.12/site-packages"

command -v uv >/dev/null || { echo "Needs uv (https://docs.astral.sh/uv/)." >&2; exit 1; }
[ -s models/kokoro/kokoro-v1.0.onnx ] || { echo "No Kokoro voice model. Run scripts/download-kokoro.sh first." >&2; exit 1; }
[ -f app/models/model.vrm ] || { echo "No avatar at app/models/model.vrm. Add a .vrm there first." >&2; exit 1; }

echo "==> Rebuilding the renderer vendor bundle"
( cd app && npx esbuild src/vendor-entry.js --bundle --format=esm \
    --outfile=renderer/vendor/vrm-bundle.js --log-level=warning )
echo "==> Webcam tracking for Stream mode (MediaPipe)"
./scripts/fetch-tracking.sh

mkdir -p "$CACHE"
if [ ! -s "$CACHE/$PY_ASSET" ]; then
  echo "==> Downloading a relocatable Python $PY_VERSION for linux-aarch64"
  curl -# -fL --retry 3 -o "$CACHE/$PY_ASSET" "$PY_URL"
fi

# The Whisper model is the same on every OS: keep one copy in the cache, so the
# Mac build's stage being wiped here costs nothing.
if [ ! -d "$CACHE/whisper/$WHISPER_MODEL" ]; then
  if [ -d "$STAGE/models/whisper/$WHISPER_MODEL" ]; then
    mkdir -p "$CACHE/whisper" && cp -R "$STAGE/models/whisper/$WHISPER_MODEL" "$CACHE/whisper/"
  else
    echo "==> Fetching Whisper $WHISPER_MODEL"
    uv run --no-project --with huggingface_hub python - "$CACHE/whisper/$WHISPER_MODEL" <<'PYEOF'
import sys
from huggingface_hub import snapshot_download
snapshot_download(f"Systran/faster-whisper-{sys.argv[1].rsplit('/', 1)[-1]}",
                  local_dir=sys.argv[1], allow_patterns=["*.json", "*.txt", "*.bin"])
PYEOF
  fi
fi

echo "==> Staging the backend"
rm -rf "$STAGE"
mkdir -p "$STAGE/models/whisper"
tar -xzf "$CACHE/$PY_ASSET" -C "$STAGE"
cp -R "$CACHE/whisper/$WHISPER_MODEL" "$STAGE/models/whisper/"

echo "==> Installing backend dependencies (linux-aarch64 wheels)"
uv pip install --quiet --target "$SITE" --python-version 3.12 \
  --python-platform aarch64-manylinux_2_28 --only-binary :all: \
  -r server/requirements-mac.txt

echo "==> Trimming what the app will never run"
rm -rf "$STAGE/models/whisper/$WHISPER_MODEL/.cache"
rm -rf "$STAGE/python/include" "$STAGE/python/share"
rm -rf "$STAGE"/python/lib/tcl* "$STAGE"/python/lib/libtcl* "$STAGE"/python/lib/libtk*
rm -rf "$STAGE"/python/lib/python3.12/{test,idlelib,tkinter,turtledemo,lib2to3,ensurepip}
find "$STAGE/python" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true

echo "==> Copying the backend and its assets"
rsync -a --exclude '__pycache__' --exclude 'tests' server "$STAGE/"
rsync -a models/kokoro "$STAGE/models/"
mkdir -p "$STAGE/config" && cp config/character_config.example.yaml "$STAGE/config/"

echo "==> Building the tarball"
( cd app && npx electron-builder --linux --arm64 )

echo
echo "Done:"
ls -lh app/dist/*arm64*.tar.gz 2>/dev/null || true
echo
echo "The Mac build's backend stage was replaced; run ./build-app.sh before the next Mac build."
