#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
dist=desktop/dist
mkdir -p "$dist"
# Remove the generated avatar from releases made before the desktop redesign.
rm -rf "$dist/avatar"
cp desktop/ui/{index.html,style.css,chat.js,attachments.js,stars.jpg} "$dist"
rm -f "$dist/icon.png" "$dist/eyes.png"
