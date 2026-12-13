#!/bin/bash
# Let Marina's bridge on lab3 (ct110) hand jobs to Hermes on this Mac.
#
# Hermes' API listens on this Mac's loopback only (127.0.0.1:8642). Rather
# than open it to the network, this Mac keeps a reverse SSH tunnel into
# Marina's container, so there, and only there, it is 127.0.0.1:18642.
#
# What it does, each step safe to run again:
#   1. makes an SSH key just for the tunnel (~/.ssh/marina_hermes_tunnel);
#   2. in ct110, makes a locked account `hermestunnel` that this key can use
#      for nothing but that one forward (no shell, no other ports);
#   3. copies Hermes' API key into ct110 as /var/lib/marina/hermes-api-key
#      (owner marina, mode 600), straight from the agent account's .env to
#      lab3 without printing it (needs your administrator password);
#   4. installs a login item that keeps the tunnel up and restarts Marina's
#      bridge so it picks the key up;
#   5. checks the bridge can reach Hermes.
#
# Run it from your own Terminal:  bash desktop/link-hermes.sh
# Undo:  launchctl bootout gui/$(id -u)/com.skep13.marina.hermes-tunnel
#        and delete the hermestunnel account and the key file in ct110.
set -euo pipefail

LAB3=lab3                 # ssh alias for the lab3 Proxmox host (root)
CT=110                    # Marina's container
BRIDGE=192.168.1.15       # its address on the home network
LOCAL_PORT=8642           # Hermes' API on this Mac
REMOTE_PORT=18642         # where it appears inside ct110
KEY="$HOME/.ssh/marina_hermes_tunnel"
LABEL=com.skep13.marina.hermes-tunnel
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
HERMES_ENV=/Users/agent/.hermes/.env

say() { printf '\n== %s\n' "$*"; }
in_ct() { ssh -o BatchMode=yes "$LAB3" "pct exec $CT -- $*"; }

say "Checking Hermes answers on this Mac"
code=$(curl -s -o /dev/null -w '%{http_code}' -m 5 "http://127.0.0.1:$LOCAL_PORT/health" || true)
[[ "$code" == 200 ]] || { echo "Hermes isn't answering on 127.0.0.1:$LOCAL_PORT (got $code). Start its gateway first." >&2; exit 1; }

say "1. Tunnel key"
if [[ ! -f "$KEY" ]]; then
  ssh-keygen -q -t ed25519 -N "" -C "marina-hermes-tunnel@$(hostname -s)" -f "$KEY"
  echo "Made $KEY"
else
  echo "Already there: $KEY"
fi
pub=$(cat "$KEY.pub")

say "2. Locked tunnel account in ct$CT"
# The key may only ask ct110's sshd to listen on 127.0.0.1:$REMOTE_PORT and
# forward it back here; restrict turns off shells, agent and X11 forwarding.
line="restrict,port-forwarding,permitlisten=\"127.0.0.1:$REMOTE_PORT\",command=\"/bin/false\" $pub"
printf '%s\n' "$line" | ssh -o BatchMode=yes "$LAB3" "cat > /tmp/hermestunnel.pub && pct push $CT /tmp/hermestunnel.pub /tmp/hermestunnel.pub && rm /tmp/hermestunnel.pub"
in_ct sh -ec "'
id hermestunnel >/dev/null 2>&1 || useradd --system --create-home --home-dir /var/lib/hermestunnel --shell /usr/sbin/nologin hermestunnel
passwd -l hermestunnel >/dev/null
install -d -m 700 -o hermestunnel -g hermestunnel /var/lib/hermestunnel/.ssh
install -m 600 -o hermestunnel -g hermestunnel /tmp/hermestunnel.pub /var/lib/hermestunnel/.ssh/authorized_keys
rm /tmp/hermestunnel.pub
echo ok'"

say "3. Hermes API key to lab3 (your administrator password)"
# Read by the agent account, piped straight to lab3; never shown or saved here.
sudo -u agent /bin/sh -c "sed -n 's/^API_SERVER_KEY=//p' '$HERMES_ENV' | tr -d \"\\\"'\" | head -n1" \
  | ssh -o BatchMode=yes "$LAB3" "umask 077; cat > /tmp/hermes-api-key && test -s /tmp/hermes-api-key && pct push $CT /tmp/hermes-api-key /var/lib/marina/hermes-api-key --perms 600 && rm /tmp/hermes-api-key && pct exec $CT -- chown marina:marina /var/lib/marina/hermes-api-key && echo ok" \
  || { echo "Couldn't copy the Hermes key (is API_SERVER_KEY set in $HERMES_ENV?)." >&2; exit 1; }

say "4. Login item that keeps the tunnel up"
mkdir -p "$(dirname "$PLIST")"
cat > "$PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array>
    <string>/usr/bin/ssh</string><string>-N</string>
    <string>-i</string><string>$KEY</string>
    <string>-o</string><string>IdentitiesOnly=yes</string>
    <string>-o</string><string>BatchMode=yes</string>
    <string>-o</string><string>ExitOnForwardFailure=yes</string>
    <string>-o</string><string>ServerAliveInterval=30</string>
    <string>-o</string><string>ServerAliveCountMax=3</string>
    <string>-o</string><string>StrictHostKeyChecking=accept-new</string>
    <string>-R</string><string>127.0.0.1:$REMOTE_PORT:127.0.0.1:$LOCAL_PORT</string>
    <string>hermestunnel@$BRIDGE</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>15</integer>
  <key>StandardErrorPath</key><string>$HOME/Library/Logs/marina-hermes-tunnel.log</string>
</dict></plist>
PLIST
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
in_ct systemctl restart marina
echo "Tunnel started; restarting Marina's bridge."

say "5. Checking the bridge can reach Hermes"
for i in $(seq 1 20); do
  sleep 3
  code=$(in_ct sh -c "'curl -s -o /dev/null -w %{http_code} -m 5 -H \"Authorization: Bearer \$(cat /var/lib/marina/hermes-api-key)\" http://127.0.0.1:$REMOTE_PORT/v1/models'" 2>/dev/null || true)
  if [[ "$code" == 200 ]]; then
    echo "Marina's bridge reaches Hermes with the key. Done."
    exit 0
  fi
done
echo "The bridge couldn't reach Hermes yet (last answer: ${code:-none}). See ~/Library/Logs/marina-hermes-tunnel.log" >&2
exit 1
