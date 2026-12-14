#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
dist=desktop/dist
mkdir -p "$dist"
rm -rf "$dist/avatar"
cp desktop/ui/{index.html,style.css,chat.js,attachments.js,screen.js,app-config.js,stars.jpg} "$dist"
rm -f "$dist/icon.png" "$dist/eyes.png"

# Reuse the same VRM renderer used by Marina's previous desktop app and the
# iPhone app. The avatar model is intentionally local/ignored by Git.
if [[ ! -f app/renderer/vendor/vrm-bundle.js ]]; then
  if [[ ! -x app/node_modules/.bin/esbuild ]]; then
    echo "Avatar renderer bundle missing. Run npm ci --prefix app and ./setup-mac.sh first." >&2
    exit 1
  fi
  mkdir -p app/renderer/vendor
  ( cd app && ./node_modules/.bin/esbuild src/vendor-entry.js --bundle --format=esm \
      --outfile=renderer/vendor/vrm-bundle.js --log-level=warning )
fi
mkdir -p "$dist/avatar"
cp -R app/renderer/. "$dist/avatar/"
cp desktop/ui/avatar-shim.js "$dist/avatar/avatar-shim.js"
cp desktop/ui/mascot.js "$dist/avatar/mascot.js"
cp desktop/ui/avatar-shim.css "$dist/avatar/avatar-shim.css"
python3 - "$dist/avatar/index.html" <<'PY'
from pathlib import Path
import sys

page = Path(sys.argv[1])
html = page.read_text()
needle = '<script type="module" src="app.js"></script>'
if needle not in html:
    raise SystemExit("Could not install the desktop avatar shim in its renderer page.")
html = html.replace(needle, '<script src="avatar-shim.js"></script>\n  ' + needle)
page.write_text(html)
PY
if [[ -f app/models/model.vrm ]]; then cp app/models/model.vrm "$dist/avatar/model.vrm"; fi

# Another character (APP_VARIANT: a folder outside Git with app.env,
# app-config.js and model.vrm): her name, chats and model in this build.
if [[ -n "${APP_VARIANT:-}" ]]; then
  source "$APP_VARIANT/app.env"
  cp "$APP_VARIANT/app-config.js" "$dist/app-config.js"
  cp "$APP_VARIANT/model.vrm" "$dist/avatar/model.vrm"
  python3 - "$dist/index.html" "$APP_NAME" <<'PY'
from pathlib import Path
import sys
page, name = Path(sys.argv[1]), sys.argv[2]
page.write_text(page.read_text().replace("Marina", name))
PY
fi
if [[ -f app/models/mocap.bin ]]; then cp app/models/mocap.bin "$dist/avatar/mocap.bin"; fi
