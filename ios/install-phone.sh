#!/bin/zsh
# Signs Marina for your iPhone with your free Apple ID and installs it, over
# the cable or over Wi-Fi once "Show this iPhone when on Wi-Fi" is on in
# Finder. (A free Apple ID's signature only installs from a connected Mac,
# never from a link.) Free signatures last 7 days: run this again when the
# app stops opening. Needs Xcode signed in to that Apple ID.
set -euo pipefail
cd "$(dirname "$0")"

# Your Apple ID's team and your iPhone's UDID, from ios/phone.local (not in git):
#   TEAM=ABCDE12345
#   DEVICE=00008140-...      (xcrun devicectl list devices)
[[ -f phone.local ]] && source ./phone.local
: "${TEAM:?set TEAM in ios/phone.local (your Apple ID's team id)}"
: "${DEVICE:?set DEVICE in ios/phone.local (your iPhone's UDID)}"

xcodegen generate --quiet
rm -rf build/ota
xcodebuild -project Marina.xcodeproj -scheme Marina -configuration Release \
  -sdk iphoneos -destination 'generic/platform=iOS' \
  -derivedDataPath build/ota/derived -archivePath build/ota/Marina.xcarchive \
  DEVELOPMENT_TEAM="$TEAM" CODE_SIGN_STYLE=Automatic \
  -allowProvisioningUpdates archive | tail -2

cat > build/ota/export.plist <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>method</key><string>debugging</string>
  <key>teamID</key><string>$TEAM</string>
  <key>signingStyle</key><string>automatic</string>
  <key>compileBitcode</key><false/>
  <key>thinning</key><string>&lt;none&gt;</string>
</dict></plist>
EOF
xcodebuild -exportArchive -archivePath build/ota/Marina.xcarchive \
  -exportOptionsPlist build/ota/export.plist -exportPath build/ota/out \
  -allowProvisioningUpdates | tail -2

ipa=build/ota/out/Marina.ipa
[[ -f "$ipa" ]] || { echo "No IPA came out of the export." >&2; exit 1; }
# Over Wi-Fi the connection sometimes drops mid-install; try again before giving up.
for try in 1 2 3; do
  if out=$(xcrun devicectl device install app --device "$DEVICE" "$ipa" 2>&1) \
      && grep -q installationURL <<<"$out"; then
    echo "Installed. The signature lasts 7 days."; exit 0
  fi
  echo "Install attempt $try failed: $(grep -m1 -E 'rror|reset' <<<"$out")" >&2
  sleep 3
done
echo "Couldn't install on the iPhone. Is it unlocked and on the same Wi-Fi (or plugged in)?" >&2
exit 1
