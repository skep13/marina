#!/usr/bin/env python3
"""Marina's hands on the shared Fedora desktop (VM 103 "marina-desk" on lab2).

Every command goes over SSH to marina@marina-desk and acts on the desktop
Jacob sees (display :0), so he can watch or take over at any time through
Screen Sharing or the Marina app's Work mode → VM.

Which computer she works on is one switch, shared with the Marina app's
"Works on" button: /Users/Shared/agent-work/.marina/works-on holds "mac" or
"fedora".

  desk.py where                 which computer to use, and whether it is up
  desk.py use mac|fedora        flip the switch (what the app button does)
  desk.py look [--out FILE]     screenshot → PNG on this Mac; prints the path
  desk.py windows               open windows (id, title)
  desk.py click X Y [--right] [--double]
  desk.py move X Y
  desk.py drag X1 Y1 X2 Y2
  desk.py scroll up|down [N]
  desk.py type 'text'           types into the focused window (\\n = Enter)
  desk.py key ctrl+l [Return …] presses keys (xdotool names)
  desk.py focus 'window title'
  desk.py open firefox|URL|PATH|APP
  desk.py note 'message'        a desktop notification Jacob will see
  desk.py run 'shell command'   runs in the VM (not on its screen); prints output
  desk.py put LOCAL [REMOTE_DIR]   copy a file from this Mac into the VM
  desk.py get REMOTE [LOCAL_DIR]   copy a file from the VM to this Mac
"""
import argparse
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path

HOST = os.environ.get("MARINA_DESK_HOST", "marina@marina-desk.local")
FALLBACK = os.environ.get("MARINA_DESK_FALLBACK", "marina@192.168.1.77")
KEY = os.environ.get("MARINA_DESK_KEY", str(Path("~/.ssh/id_ed25519_lab").expanduser()))
SWITCH = Path(os.environ.get("MARINA_WORKS_ON", "/Users/Shared/agent-work/.marina/works-on"))
OUT_DIR = Path(os.environ.get("MARINA_DESK_SHOTS", "/Users/Shared/agent-work/desk-shots"))
X = "export DISPLAY=:0 XAUTHORITY=$HOME/.Xauthority; "
_host = None


def ssh_base():
    opts = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=6",
            "-o", "StrictHostKeyChecking=accept-new", "-o", "ServerAliveInterval=15"]
    if KEY and Path(KEY).is_file():
        opts += ["-i", KEY, "-o", "IdentitiesOnly=yes"]
    return opts


def host():
    """marina-desk.local, or its last known address if mDNS is slow."""
    global _host
    if _host:
        return _host
    for candidate in (HOST, FALLBACK):
        r = subprocess.run(["ssh", *ssh_base(), candidate, "true"],
                           capture_output=True, timeout=20)
        if r.returncode == 0:
            _host = candidate
            return candidate
    raise SystemExit("The Fedora desktop (marina-desk on lab2) is not answering over SSH. "
                     "Is VM 103 running? `ssh lab2 qm status 103`")


def remote(script, *, binary=False, timeout=60, check=True):
    r = subprocess.run(["ssh", *ssh_base(), host(), script],
                       capture_output=True, timeout=timeout)
    if check and r.returncode != 0:
        err = r.stderr.decode(errors="replace").strip()
        raise SystemExit(f"Desktop command failed ({r.returncode}): {err[-600:]}")
    return r.stdout if binary else r.stdout.decode(errors="replace")


def q(*parts):
    return " ".join(shlex.quote(str(p)) for p in parts)


def works_on():
    try:
        value = SWITCH.read_text().strip().lower()
    except OSError:
        return "mac"
    return value if value in ("mac", "fedora") else "mac"


def cmd_where(_):
    choice = works_on()
    print(f"Works on: {'Fedora desktop (marina-desk)' if choice == 'fedora' else 'this Mac'}"
          f"  [switch: {SWITCH}]")
    try:
        info = remote(X + "xdotool getactivewindow getwindowname 2>/dev/null || true; "
                      "ss -tnH state established '( sport = :5900 or sport = :5901 )' | wc -l",
                      timeout=25)
        lines = info.strip().splitlines()
        viewers = lines[-1] if lines else "0"
        active = lines[0] if len(lines) > 1 else "(no window focused)"
        print(f"Fedora desktop: up at {host()}. Focused window: {active}. "
              f"People watching it now: {viewers}.")
    except SystemExit as e:
        print(f"Fedora desktop: unavailable. {e}")
    if choice == "fedora":
        print("Do computer work on the Fedora desktop with desk.py, not on the Mac.")
    else:
        print("Do computer work on this Mac as usual. Use desk.py only when asked.")


def cmd_use(a):
    SWITCH.parent.mkdir(parents=True, exist_ok=True)
    tmp = SWITCH.with_suffix(".tmp")
    tmp.write_text(a.target + "\n")
    os.chmod(tmp, 0o664)
    tmp.replace(SWITCH)
    print(f"Marina now works on {'the Fedora desktop' if a.target == 'fedora' else 'this Mac'}.")


def cmd_look(a):
    png = remote(X + "maim -u /dev/stdout", binary=True, timeout=40)
    if not png.startswith(b"\x89PNG"):
        raise SystemExit("The screenshot did not come back as a PNG.")
    if a.out:
        out = Path(a.out).expanduser()
    else:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        out = OUT_DIR / f"desk-{time.strftime('%Y%m%d-%H%M%S')}.png"
        for old in sorted(OUT_DIR.glob("desk-*.png"))[:-30]:
            old.unlink(missing_ok=True)
    out.write_bytes(png)
    meta = remote(X + "xdotool getmouselocation --shell | head -2; "
                  "echo SIZE=$(xrandr | awk '/\\*/{print $1; exit}'); "
                  "echo TITLE=$(xdotool getactivewindow getwindowname 2>/dev/null)", timeout=20)
    m = dict(line.split("=", 1) for line in meta.splitlines() if "=" in line)
    print(f"{out}\nScreen {m.get('SIZE') or '?'}. Mouse at {m.get('X')},{m.get('Y')}. "
          f"Focused: {m.get('TITLE') or '(none)'}\n"
          "Coordinates in this image are the ones click/move use.")


def cmd_windows(_):
    print(remote(X + "wmctrl -l | awk '{id=$1; $1=$2=$3=\"\"; sub(/^ +/, \"\"); print id\"  \"$0}'") or "(no windows)")


def cmd_click(a):
    button = 3 if a.right else 1
    repeat = "--repeat 2 --delay 120 " if a.double else ""
    remote(X + f"xdotool mousemove --sync {a.x} {a.y} click {repeat}{button}")
    print(f"Clicked {'right ' if a.right else ''}{'twice ' if a.double else ''}at {a.x},{a.y}.")


def cmd_move(a):
    remote(X + f"xdotool mousemove --sync {a.x} {a.y}")
    print(f"Mouse at {a.x},{a.y}.")


def cmd_drag(a):
    remote(X + f"xdotool mousemove --sync {a.x1} {a.y1} mousedown 1 "
           f"mousemove --sync {a.x2} {a.y2} mouseup 1")
    print(f"Dragged {a.x1},{a.y1} → {a.x2},{a.y2}.")


def cmd_scroll(a):
    button = 4 if a.direction == "up" else 5
    remote(X + f"xdotool click --repeat {a.n} --delay 40 {button}")
    print(f"Scrolled {a.direction} {a.n}.")


def cmd_type(a):
    # Agents write new lines as \n inside one quoted argument: type them as
    # real Enter/Tab presses unless --raw asks for the backslashes.
    text = a.text if a.raw else a.text.replace("\\n", "\n").replace("\\t", "\t")
    remote(X + f"printf %s {shlex.quote(text)} | xdotool type --delay 12 --file -")
    print(f"Typed {len(text)} characters.")


def cmd_key(a):
    for k in a.keys:
        if not all(c.isalnum() or c in "+_-" for c in k):
            raise SystemExit(f"Not a key name: {k!r}")
    remote(X + "xdotool key --delay 60 " + q(*a.keys))
    print("Pressed " + " ".join(a.keys) + ".")


def cmd_focus(a):
    out = remote(X + f"wmctrl -a {shlex.quote(a.title)} && echo ok || echo missing")
    print("Focused." if "ok" in out else f"No window titled like {a.title!r}.")


def cmd_open(a):
    t = a.target
    if t.lower() in ("firefox", "browser"):
        launch = "firefox"
    elif t.lower() in ("terminal", "xfce4-terminal"):
        launch = "xfce4-terminal"
    elif t.lower() in ("files", "file manager", "thunar"):
        launch = "thunar"
    elif t.lower() == "localsend":
        launch = "flatpak run org.localsend.localsend_app"
    elif "://" in t or t.startswith("/") or t.startswith("~"):
        launch = "xdg-open " + shlex.quote(t)
    else:
        launch = shlex.quote(t)
    remote(X + f"setsid -f {launch} >/dev/null 2>&1 < /dev/null")
    print(f"Opened {t} on the Fedora desktop. Take a look to see it.")


def cmd_note(a):
    remote(X + "notify-send -a Marina Marina " + shlex.quote(a.message))
    print("Shown on the Fedora desktop.")


def cmd_run(a):
    r = subprocess.run(["ssh", *ssh_base(), host(), a.command],
                       capture_output=True, timeout=a.timeout)
    sys.stdout.write(r.stdout.decode(errors="replace")[-20000:])
    if r.stderr:
        sys.stderr.write(r.stderr.decode(errors="replace")[-4000:])
    sys.exit(r.returncode)


def scp(src, dst):
    r = subprocess.run(["scp", "-q", *ssh_base(), src, dst], capture_output=True, timeout=600)
    if r.returncode:
        raise SystemExit("Copy failed: " + r.stderr.decode(errors="replace").strip()[-400:])


def cmd_put(a):
    src = Path(a.local).expanduser()
    if not src.is_file():
        raise SystemExit(f"No such file on this Mac: {src}")
    dest = a.remote_dir or "~/Desktop"
    remote("mkdir -p " + (dest if dest.startswith("~") else shlex.quote(dest)))
    scp(str(src), f"{host()}:{dest}/")
    print(f"Copied {src.name} to {dest} on the Fedora desktop.")


def cmd_get(a):
    dest = Path(a.local_dir or "/Users/Shared/agent-work/from-desk").expanduser()
    dest.mkdir(parents=True, exist_ok=True)
    scp(f"{host()}:{a.remote}", str(dest) + "/")
    print(f"Copied to {dest / Path(a.remote).name}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    s.add_parser("where").set_defaults(f=cmd_where)
    u = s.add_parser("use"); u.add_argument("target", choices=["mac", "fedora"]); u.set_defaults(f=cmd_use)
    l = s.add_parser("look"); l.add_argument("--out"); l.set_defaults(f=cmd_look)
    s.add_parser("windows").set_defaults(f=cmd_windows)
    c = s.add_parser("click"); c.add_argument("x", type=int); c.add_argument("y", type=int)
    c.add_argument("--right", action="store_true"); c.add_argument("--double", action="store_true")
    c.set_defaults(f=cmd_click)
    m = s.add_parser("move"); m.add_argument("x", type=int); m.add_argument("y", type=int); m.set_defaults(f=cmd_move)
    d = s.add_parser("drag")
    for n in ("x1", "y1", "x2", "y2"):
        d.add_argument(n, type=int)
    d.set_defaults(f=cmd_drag)
    sc = s.add_parser("scroll"); sc.add_argument("direction", choices=["up", "down"])
    sc.add_argument("n", type=int, nargs="?", default=3); sc.set_defaults(f=cmd_scroll)
    t = s.add_parser("type"); t.add_argument("text"); t.add_argument("--raw", action="store_true")
    t.set_defaults(f=cmd_type)
    k = s.add_parser("key"); k.add_argument("keys", nargs="+"); k.set_defaults(f=cmd_key)
    fo = s.add_parser("focus"); fo.add_argument("title"); fo.set_defaults(f=cmd_focus)
    o = s.add_parser("open"); o.add_argument("target"); o.set_defaults(f=cmd_open)
    n = s.add_parser("note"); n.add_argument("message"); n.set_defaults(f=cmd_note)
    r = s.add_parser("run"); r.add_argument("command"); r.add_argument("--timeout", type=int, default=300)
    r.set_defaults(f=cmd_run)
    pu = s.add_parser("put"); pu.add_argument("local"); pu.add_argument("remote_dir", nargs="?"); pu.set_defaults(f=cmd_put)
    g = s.add_parser("get"); g.add_argument("remote"); g.add_argument("local_dir", nargs="?"); g.set_defaults(f=cmd_get)
    a = p.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
