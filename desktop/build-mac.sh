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
codesign --force --sign - "$bundle/Contents/Helpers/marina-document-text"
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
codesign --force --sign - "$bundle"
codesign --verify --strict "$bundle"
ditto -c -k --norsrc --keepParent "$bundle" "$stage/Marina-macOS.zip"
mv -f "$stage/Marina-macOS.zip" dist/Marina-macOS.zip
printf 'Built %s\n' 'dist/Marina-macOS.zip'
