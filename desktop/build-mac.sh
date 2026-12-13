#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
desktop/build-frontend.sh
cargo build --locked --release --features custom-protocol --manifest-path desktop/src-tauri/Cargo.toml
mkdir -p dist
stage="$(mktemp -d /tmp/marina-macos.XXXXXX)"
trap 'rm -rf "$stage"' EXIT
bundle="$stage/Marina.app"
mkdir -p "$bundle/Contents/MacOS" "$bundle/Contents/Resources" "$bundle/Contents/Helpers"
cp desktop/src-tauri/target/release/marina-desktop "$bundle/Contents/MacOS/"
cp app/build/icon.icns "$bundle/Contents/Resources/Marina.icns"
cp desktop/{sign-in.sh,open-login.py} "$bundle/Contents/Resources/"
for provider in claude chatgpt github; do
  launcher="$bundle/Contents/Resources/$provider.command"
  printf '%s\n' '#!/bin/bash' 'exec /bin/bash "$(dirname "$0")/sign-in.sh" '"$provider" >"$launcher"
  chmod 755 "$launcher"
done
xcrun swiftc -O -module-cache-path "$stage/swift-cache" desktop/document-text.swift -o "$bundle/Contents/Helpers/marina-document-text"
xcrun swiftc -O -module-cache-path "$stage/swift-cache" desktop/window-list.swift -o "$bundle/Contents/Helpers/marina-windows"
# Sign with a real certificate when there is one, so the app keeps the same
# identity across rebuilds and its Keychain items stay readable. Otherwise
# fall back to an ad-hoc signature (keys then need re-entering per build).
identity="${MARINA_SIGN_IDENTITY:-$(security find-identity -v -p codesigning 2>/dev/null | awk -F'"' '/Apple Development|Developer ID Application/ {print $2; exit}')}"
if [[ -n "$identity" ]]; then
  echo "Signing with $identity"
  touch "$bundle/Contents/Resources/stable-signing"
else
  identity=-
fi
codesign --force --sign "$identity" "$bundle/Contents/Helpers/marina-document-text"
codesign --force --sign "$identity" "$bundle/Contents/Helpers/marina-windows"
cat > "$bundle/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleDevelopmentRegion</key><string>en</string>
  <key>CFBundleDisplayName</key><string>Marina</string>
  <key>CFBundleExecutable</key><string>marina-desktop</string>
  <key>CFBundleIconFile</key><string>Marina.icns</string>
  <key>CFBundleIdentifier</key><string>com.skep13.marina</string>
  <key>CFBundleInfoDictionaryVersion</key><string>6.0</string>
  <key>CFBundleName</key><string>Marina</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.9.0</string>
  <key>CFBundleVersion</key><string>1.9.0</string>
  <key>LSApplicationCategoryType</key><string>public.app-category.productivity</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSMicrophoneUsageDescription</key><string>Marina uses the microphone when you choose Push to talk.</string>
  <key>NSLocalNetworkUsageDescription</key><string>Marina connects to your home voice server and workspace consoles.</string>
</dict></plist>
PLIST
codesign --force --sign "$identity" "$bundle"
codesign --verify --strict "$bundle"
ditto -c -k --norsrc --keepParent "$bundle" "$stage/Marina-macOS.zip"
mv -f "$stage/Marina-macOS.zip" dist/Marina-macOS.zip
printf 'Built %s\n' 'dist/Marina-macOS.zip'
