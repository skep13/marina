#!/bin/sh
# Gives Hermes (the Mac's `agent` account) its own SSH key for the homelab.
# Run with sudo. It makes the key if there is none, names lab1-lab4 in the
# agent's SSH config, trusts their host keys, and leaves the PUBLIC key at
# /tmp/marina-lab.pub for adding to the nodes. The private key never leaves
# /Users/agent/.ssh.
set -eu
AGENT=agent
HOME_DIR=/Users/$AGENT
SSH_DIR=$HOME_DIR/.ssh
KEY=$SSH_DIR/id_ed25519_lab

[ "$(id -u)" -eq 0 ] || { echo "Run with sudo." >&2; exit 1; }
id "$AGENT" >/dev/null

mkdir -p "$SSH_DIR"
chown "$AGENT" "$SSH_DIR"
chmod 700 "$SSH_DIR"
if [ ! -f "$KEY" ]; then
  sudo -u "$AGENT" ssh-keygen -q -t ed25519 -N "" -C "marina-hermes@mac" -f "$KEY"
fi

CONFIG=$SSH_DIR/config
touch "$CONFIG"
if ! grep -q "^Host lab4" "$CONFIG"; then
  # Older config without lab4: drop the old block so the new one replaces it.
  sed -i '' '/^# marina-lab/,/^  ConnectTimeout 8$/d' "$CONFIG"
fi
if ! grep -q "^# marina-lab" "$CONFIG"; then
  cat >> "$CONFIG" <<'EOF'
# marina-lab: Hermes's homelab access (scripts/hermes/lab_ssh.sh)
Host lab1
  HostName 192.168.1.10
Host lab2
  HostName 192.168.1.11
Host lab3
  HostName 192.168.1.13
Host lab4
  HostName 192.168.1.66
Host lab1 lab2 lab3 lab4
  User root
  IdentityFile ~/.ssh/id_ed25519_lab
  IdentitiesOnly yes
  BatchMode yes
  ConnectTimeout 8
EOF
fi

KNOWN=$SSH_DIR/known_hosts
touch "$KNOWN"
for ip in 192.168.1.10 192.168.1.11 192.168.1.13 192.168.1.66; do
  ssh-keygen -F "$ip" -f "$KNOWN" >/dev/null 2>&1 || ssh-keyscan -T 5 -t ed25519 "$ip" 2>/dev/null >> "$KNOWN"
done

chown -R "$AGENT" "$SSH_DIR"
chmod 600 "$KEY" "$CONFIG" "$KNOWN"
cp "$KEY.pub" /tmp/marina-lab.pub
chmod 644 /tmp/marina-lab.pub
echo "Hermes's lab key is ready. Public key: /tmp/marina-lab.pub"
