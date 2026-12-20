#!/bin/bash
# Set up the hand-off mailbox on this Mac (see handoff's header and AGENTS.md).
#   1. /Users/Shared/agent-work/bin/handoff, readable by Hermes's `agent` account;
#   2. the mailbox folder /Users/Shared/agent-work/handoffs;
#   3. a LaunchAgent that carries hand-offs out (`handoff serve`).
# Hermes's API key must be in ~/.marina/hermes-api-key (install-mac.sh puts it there).
# Run it as yourself, not root. Safe to run again.
# Undo: launchctl bootout gui/$(id -u)/com.skep13.agents.handoff
#       rm ~/Library/LaunchAgents/com.skep13.agents.handoff.plist
set -euo pipefail
cd "$(dirname "$0")"
shared=/Users/Shared/agent-work
label=com.skep13.agents.handoff
plist="$HOME/Library/LaunchAgents/$label.plist"

mkdir -p "$shared/bin" "$shared/handoffs/work"
install -m 755 handoff "$shared/bin/handoff"
mkdir -p "$HOME/.local/bin"
ln -sf "$shared/bin/handoff" "$HOME/.local/bin/handoff"
[[ -s "$HOME/.marina/hermes-api-key" ]] || echo "Note: no ~/.marina/hermes-api-key yet, so Qwen4 and ChatGPT hand-offs will fail until install-mac.sh has run."

cat > "$plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$label</string>
  <key>ProgramArguments</key><array>
    <string>/usr/bin/python3</string><string>$shared/bin/handoff</string><string>serve</string>
  </array>
  <key>EnvironmentVariables</key><dict>
    <key>PATH</key><string>$HOME/.local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$HOME/Library/Logs/handoff.log</string>
  <key>StandardErrorPath</key><string>$HOME/Library/Logs/handoff.log</string>
</dict></plist>
PLIST
launchctl bootout "gui/$(id -u)/$label" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$plist"
echo "Hand-off mailbox running. Try: handoff list"
