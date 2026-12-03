#!/usr/bin/env bash
# Put the bridge from this repo onto lab3 (ct110, /opt/marina) and restart it.
#
#   scripts/deploy-lab3.sh            deploy the committed HEAD
#   scripts/deploy-lab3.sh --dry-run  show what would change, touch nothing
#   scripts/deploy-lab3.sh --rollback put the previous release back
#
# It ships server/ and config/ from `git archive HEAD`, so only committed work
# goes out and no macOS ._ files come with it. The old server/ is kept as
# /opt/marina/releases/server-<time>.tgz (the last 5). After the restart it
# waits for /health; if the bridge doesn't come back, the old one goes back.
# /health then reports the commit as "version".
#
# Her config, memory and history are in /var/lib/marina and are never touched.
#
# LAB3_HOST is the Proxmox host to ssh to as root. Default: lab3 at home,
# else lab3 over Tailscale.
set -euo pipefail

CTID=${CTID:-110}
DEST=/opt/marina
KEEP=5
MODE=deploy
case "${1:-}" in
  --dry-run) MODE=dry ;;
  --rollback) MODE=rollback ;;
  "") ;;
  *) echo "usage: $0 [--dry-run|--rollback]"; exit 2 ;;
esac

cd "$(git rev-parse --show-toplevel)"

SSH_OPTS=(-o BatchMode=yes -o ConnectTimeout=5)
pick_host() {
  if [ -n "${LAB3_HOST:-}" ]; then echo "$LAB3_HOST"; return; fi
  if ssh "${SSH_OPTS[@]}" lab3 true 2>/dev/null; then echo lab3; return; fi
  # Away from home: the same box over Tailscale, whose WireGuard keys already
  # vouch for it, so its ssh key is learnt on first use.
  if ssh "${SSH_OPTS[@]}" -o StrictHostKeyChecking=accept-new root@lab3.tail35b6c6.ts.net true 2>/dev/null; then
    echo root@lab3.tail35b6c6.ts.net; return
  fi
  echo "Can't reach lab3 (tried lab3 and lab3 over Tailscale). Set LAB3_HOST." >&2
  exit 1
}
HOST=$(pick_host)
on_host() { ssh "${SSH_OPTS[@]}" "$HOST" "$@"; }
in_ct() { on_host "pct exec $CTID -- sh -c $(printf '%q' "$1")"; }

health_wait() {
  in_ct 'for i in $(seq 1 60); do
           out=$(curl -fsS -m 3 http://127.0.0.1:8765/health 2>/dev/null) && { echo "$out"; exit 0; }
           sleep 2
         done; exit 1'
}

if [ "$MODE" = rollback ]; then
  last=$(in_ct "ls -1t $DEST/releases/server-*.tgz 2>/dev/null | head -1")
  [ -n "$last" ] || { echo "No earlier release in $DEST/releases."; exit 1; }
  echo "Rolling back to $last"
  in_ct "set -e; cd $DEST; rm -rf server.rollback; mkdir server.rollback
         tar -xzf '$last' -C server.rollback --strip-components=1
         chown -R marina:marina server.rollback
         rm -rf server.failed; mv server server.failed; mv server.rollback server
         rm -f '$last'
         echo \"rolled back to $(basename "$last")\" > VERSION
         systemctl restart marina"
  health_wait >/dev/null && echo "Bridge is back up on the earlier release." \
    || { echo "Bridge didn't answer after the rollback; check: journalctl -u marina"; exit 1; }
  exit 0
fi

SHA=$(git rev-parse --short HEAD)
BRANCH=$(git rev-parse --abbrev-ref HEAD)
STAMP=$(date -u +%Y%m%d-%H%M%S)
if ! git diff --quiet HEAD -- server config; then
  echo "Note: uncommitted changes in server/ or config/ are NOT deployed (HEAD $SHA only)."
fi

live=$(in_ct "cat $DEST/VERSION 2>/dev/null || echo unknown")
echo "lab3 ct$CTID via $HOST"
echo "  live:   $live"
echo "  deploy: $SHA ($BRANCH) $(git log -1 --format=%s)"

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
git archive --format=tar.gz --prefix=marina/ -o "$tmp/release.tgz" HEAD server config

if [ "$MODE" = dry ]; then
  # Which files would change, by checksum, against what's running.
  in_ct "cd $DEST && find server config -type f -not -path '*/__pycache__/*' -not -name '._*' -not -name '*.bak*' 2>/dev/null | sort | xargs md5sum" \
    > "$tmp/live.md5" || true
  mkdir "$tmp/new" && tar -xzf "$tmp/release.tgz" -C "$tmp/new"
  (cd "$tmp/new/marina" && find server config -type f | sort | while read -r f; do
     printf '%s  %s\n' "$(md5 -q "$f" 2>/dev/null || md5sum "$f" | cut -d' ' -f1)" "$f"; done) > "$tmp/new.md5"
  python3 - "$tmp/live.md5" "$tmp/new.md5" <<'EOF'
import sys
def load(p):
    out = {}
    for line in open(p):
        if line.strip():
            h, f = line.split(None, 1)
            out[f.strip()] = h
    return out
live, new = load(sys.argv[1]), load(sys.argv[2])
changed = sorted(f for f in new if f in live and live[f] != new[f])
added = sorted(set(new) - set(live))
gone = sorted(f for f in set(live) - set(new) if f.startswith("server/"))
for label, files in (("changed", changed), ("new", added), ("removed", gone)):
    print(f"{label} ({len(files)}):")
    for f in files:
        print("   ", f)
EOF
  echo "Dry run: nothing was changed."
  exit 0
fi

echo "Uploading…"
scp -q "${SSH_OPTS[@]}" "$tmp/release.tgz" "$HOST:/tmp/marina-release-$STAMP.tgz"
on_host "pct push $CTID /tmp/marina-release-$STAMP.tgz /tmp/marina-release.tgz && rm -f /tmp/marina-release-$STAMP.tgz"

echo "Installing…"
in_ct "set -e
  cd $DEST
  rm -rf /tmp/marina-release && mkdir /tmp/marina-release
  tar -xzf /tmp/marina-release.tgz -C /tmp/marina-release
  new=/tmp/marina-release/marina
  # Refuse anything that doesn't even compile, before touching the live one.
  .venv/bin/python -m compileall -q \$new/server >/dev/null
  mkdir -p releases
  tar -czf releases/server-$STAMP.tgz --exclude=__pycache__ --exclude='._*' server
  ls -1t releases/server-*.tgz | tail -n +$((KEEP + 1)) | xargs -r rm -f
  rm -rf server.new && cp -a \$new/server server.new
  find server.new -name __pycache__ -prune -exec rm -rf {} +
  chown -R marina:marina server.new
  mkdir -p config && cp -a \$new/config/. config/
  rm -rf server.prev && mv server server.prev && mv server.new server
  echo '$SHA $BRANCH $STAMP' > VERSION
  rm -rf /tmp/marina-release /tmp/marina-release.tgz
  systemctl restart marina"

echo "Waiting for the bridge…"
if out=$(health_wait); then
  in_ct "rm -rf $DEST/server.prev"
  echo "Up: $(printf '%s' "$out" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("version"), "·", d.get("model"), "·", d.get("memories"), "memories")')"
else
  echo "The bridge didn't answer /health in 2 minutes. Putting the old one back." >&2
  in_ct "cd $DEST && rm -rf server.failed && mv server server.failed && mv server.prev server \
         && echo '$live' > VERSION && systemctl restart marina"
  health_wait >/dev/null && echo "Old bridge is back up. The failed one is in $DEST/server.failed; see journalctl -u marina." >&2
  exit 1
fi
