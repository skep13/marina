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


# X's own idle counter, through libXss, for a VM without xprintidle. It runs
# through free-run's `run`, so it needs nothing installed as root.
IDLE_SCRIPT = r"""python3 - <<'PY'
import ctypes, ctypes.util
class Info(ctypes.Structure):
    _fields_ = [("window", ctypes.c_ulong), ("state", ctypes.c_int), ("kind", ctypes.c_int),
                ("til_or_since", ctypes.c_ulong), ("idle", ctypes.c_ulong), ("mask", ctypes.c_ulong)]
x = ctypes.cdll.LoadLibrary(ctypes.util.find_library("X11"))
xss = ctypes.cdll.LoadLibrary(ctypes.util.find_library("Xss"))
x.XOpenDisplay.restype = ctypes.c_void_p
xss.XScreenSaverAllocInfo.restype = ctypes.POINTER(Info)
d = x.XOpenDisplay(b":0")
x.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
info = xss.XScreenSaverAllocInfo()
xss.XScreenSaverQueryInfo(ctypes.c_void_p(d), x.XDefaultRootWindow(ctypes.c_void_p(d)), info)
print(info.contents.idle)
PY
ss -tnH state established '( sport = :5900 or sport = :5901 )' | wc -l"""


def _numbers(out):
    return [int(w) for w in out.decode(errors="replace").split() if w.isdigit()]


def idle():
    """(seconds since the desktop was last used, VNC viewers). Raises VMError
    when it can't tell, so a session is never started on a guess."""
    code, out, _ = call("idle", timeout=20)
    got = _numbers(out) if code == 0 else []
    if len(got) < 2:
        code, out, _ = call("run", data=IDLE_SCRIPT.encode(), timeout=30)
        got = _numbers(out)
    if len(got) < 2:
        raise VMError("couldn't tell how long her VM has been idle")
    return got[0] / 1000.0, got[1]


def look():
    code, png, err = call("look", timeout=45)
    if not png.startswith(b"\x89PNG"):
        raise VMError(f"the screenshot didn't come back ({err or code})")
    return png


def meta():
    code, out, _ = call("meta", timeout=20)
    return out.decode(errors="replace").strip()
