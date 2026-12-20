"""Her hands on her own VM, for free time: SSH as `marina-free`.

On the VM every login of that user runs /usr/local/bin/free-run
(scripts/life/free-run), so only its verbs can happen whatever is sent.
This is a different user from the `marina` one Hermes's desk.py uses, and
its home is closed to it. Setup: scripts/life/setup-marina-free.sh.

  life.free_time.vm_host       marina-free@marina-desk.local
  life.free_time.vm_fallback   marina-free@192.168.1.77
  life.free_time.vm_key        life/desk-key  (in the data folder, mode 600)
"""
import shlex
import subprocess
from pathlib import Path

from process.config import resolve_data, setting


class VMError(RuntimeError):
    pass


def _cfg(key, default):
    return (setting("life", "free_time", {}) or {}).get(key, default)


def _key():
    raw = str(_cfg("vm_key", "life/desk-key"))
    p = Path(raw).expanduser()
    return p if p.is_absolute() else resolve_data(raw)


def configured():
    return _key().is_file()


_host = None


def _ssh(host, words, data=b"", timeout=60):
    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6",
           "-o", "StrictHostKeyChecking=accept-new", "-o", "IdentitiesOnly=yes",
           "-i", str(_key()), host, " ".join(shlex.quote(str(w)) for w in words)]
    return subprocess.run(cmd, input=data, capture_output=True, timeout=timeout)


def call(*words, data=b"", timeout=60):
    """Run one free-run verb. Returns (exit code, stdout bytes, stderr text)."""
    global _host
    hosts = [_host] if _host else [_cfg("vm_host", "marina-free@marina-desk.local"),
                                   _cfg("vm_fallback", "marina-free@192.168.1.77")]
    last = ""
    for host in hosts:
        try:
            r = _ssh(host, words, data if isinstance(data, bytes) else data.encode(), timeout)
        except subprocess.TimeoutExpired:
            last = "timed out"
            continue
        if r.returncode == 255:     # ssh itself failed: try the next address
            last = r.stderr.decode(errors="replace").strip()[-300:]
            _host = None
            continue
        _host = host
        return r.returncode, r.stdout, r.stderr.decode(errors="replace").strip()
    raise VMError(f"her VM isn't answering ({last or 'no address worked'})")


def idle():
    """(seconds since the desktop was last used, VNC viewers)."""
    code, out, _ = call("idle", timeout=20)
    try:
        ms, viewers = out.decode().split()[:2]
        return int(ms) / 1000.0, int(viewers)
    except ValueError:
        return 0.0, 0


def look():
    code, png, err = call("look", timeout=45)
    if not png.startswith(b"\x89PNG"):
        raise VMError(f"the screenshot didn't come back ({err or code})")
    return png


def meta():
    code, out, _ = call("meta", timeout=20)
    return out.decode(errors="replace").strip()
