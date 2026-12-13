#!/bin/bash
# Keep guest traffic on loopback at both ends. Uses the Mac's ssh config.
set -euo pipefail
if [[ $# != 1 || ! $1 =~ ^[a-zA-Z0-9_][a-zA-Z0-9._@-]*$ ]]; then
  echo "Usage: bash desktop/connect-vm.sh user@guest-host" >&2
  exit 2
fi
echo 'Keep this terminal open while using the VM. After SSH connects, open http://127.0.0.1:16080/vnc.html in Work mode → VM.'
exec /usr/bin/ssh -N -T -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 \
  -L 127.0.0.1:18642:127.0.0.1:8642 \
  -L 127.0.0.1:16080:127.0.0.1:6080 "$1"
