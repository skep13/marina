"""Free time: a few times a day she has her own computer to herself.

Outside quiet hours, when nobody has talked to her for a while and nobody
is using her VM, the bridge starts an unattended session on her own model
(Gemma with vision). She picks something to do, does it step by step on her
VM's screen through process.life.vm, and writes a diary entry, which then
turns into lasting things she knows about herself (process.life.growth).

Nothing here goes to Hermes or Qwen4. If they message her mid-session, it
stops at the next step so her reply isn't slowed. See docs/LIFE.md section 1.
"""
import base64
import io
import json
import random
import re
import threading
import time
from datetime import datetime, timedelta

from process import state
from process.config import setting
from process.life import asks, diary, files, showtell, status, vm

PLAN_KEY = "life_plan"
LAST_KEY = "life_last_session"
PAUSE_KEY = "life_free_time_paused"
ACTIVITIES = ("browsing", "writing", "coding", "drawing", "tinkering")
SHOT_EDGE = 1920        # her screen's own size: the coordinates she gives are the ones clicked
TIDY = ("for app in mousepad thunar firefox; do pkill -u \"$USER\" -x $app; done; "
        "pkill -u \"$USER\" -f xfce4-terminal; true")
LOG_DAYS = 14

_running = threading.Event()


def cfg(key, default):
    return (setting("life", "free_time", {}) or {}).get(key, default)


def enabled():
    return bool(setting("life", "enabled", True)) and bool(cfg("enabled", False))


def paused():
    return bool(state.get(PAUSE_KEY, False))


def set_paused(value):
    state.put(PAUSE_KEY, bool(value))
    return bool(value)


def running():
    return _running.is_set()


# ---- when -----------------------------------------------------------------------

def _window(day):
    start = datetime.combine(day, datetime.min.time())
    a = start + timedelta(hours=float(cfg("window_from_hour", 10)))
    b = start + timedelta(hours=float(cfg("window_until_hour", 22.5)))
    return a.timestamp(), b.timestamp()


def plan_day(day, rng=None):
    """Start times for this day's sessions, inside the window and at least
    the minimum gap apart."""
    rng = rng or random.Random()
    n = max(0, int(cfg("sessions_per_day", 3)))
    gap = float(cfg("min_gap_hours", 2)) * 3600
    a, b = _window(day)
    if n == 0 or b <= a:
        return []
    slot = (b - a) / n
    times = sorted(a + i * slot + rng.random() * slot * 0.8 for i in range(n))
    out = []
    for t in times:
        if out and t - out[-1] < gap:
            t = out[-1] + gap
        if t <= b:
            out.append(round(t))
    return out


def _plan(now):
    day = datetime.fromtimestamp(now).date()
    plan = state.get(PLAN_KEY, None) or {}
    if plan.get("date") != day.isoformat():
        plan = {"date": day.isoformat(), "times": plan_day(day)}
        state.put(PLAN_KEY, plan)
    return plan


def blocker(now=None):
    """Why a session can't start right now, or None."""
    from process import call, idle
    now = now or time.time()
    if idle.status()["quiet_for_seconds"] < float(cfg("quiet_chat_minutes", 20)) * 60:
        return "they talked recently"
    if call.active():
        return "a call is on"
    try:
        from process.life import projects
        from process.tools import hermes
        if projects.running() or any(not r.get("done") for r in hermes._runs()):
            return "Hermes is working"
    except Exception:
        pass
    try:
        used_ago, _viewers = vm.idle()
    except vm.VMError as e:
        return f"vm: {e}"
    if used_ago < float(cfg("vm_idle_minutes", 10)) * 60:
        return "someone is using her VM"
    return None


def tick(now=None, start=None):
    """Look once: start a session if one is due. Returns what happened."""
    now = now or time.time()
    if not enabled() or paused() or running() or not vm.configured():
        return "off"
    from process import idle
    plan = _plan(now)
    due = [t for t in plan["times"] if t <= now]
    if not due:
        return "not yet"
    _, end = _window(datetime.fromtimestamp(now).date())
    last = float(state.get(LAST_KEY, 0) or 0)
    if idle.in_quiet_hours(datetime.fromtimestamp(now)) or now > end:
        plan["times"] = [t for t in plan["times"] if t > now]
        state.put(PLAN_KEY, plan)
        return "too late"
    if now - last < float(cfg("min_gap_hours", 2)) * 3600:
        reason = "too soon after the last one"
    else:
        reason = blocker(now)
    if reason:
        later = now + float(cfg("defer_minutes", 20)) * 60
        rest = [t for t in plan["times"] if t != due[0]]
        if later <= end and not reason.startswith("vm:"):
            rest.append(round(later))
        plan["times"] = sorted(rest)
        state.put(PLAN_KEY, plan)
        print(f"[life] free time put off: {reason}", flush=True)
        return f"put off: {reason}"
    plan["times"] = [t for t in plan["times"] if t != due[0]]
    state.put(PLAN_KEY, plan)
    state.put(LAST_KEY, now)
    (start or _start_session)()
    return "started"


def _start_session():
    threading.Thread(target=session, daemon=True, name="free-time").start()


def start():
    def loop():
        while True:
            time.sleep(60)
            try:
                tick()
            except Exception as e:
                print(f"[life] free time: {type(e).__name__}: {e}", flush=True)

    threading.Thread(target=loop, daemon=True, name="life-free-time").start()


# ---- what she sees and says -------------------------------------------------------

SYSTEM_TAIL = """

Right now nobody is talking to you. This is your free time, on your own \
computer: a Fedora desktop that is yours (Firefox, a terminal, a text \
editor, files). Do whatever you actually feel like: wander the web, read \
about something, write, draw, make a small program or game in your play \
folder (~/play), pick up something you left half-finished. It doesn't have \
to be useful and you don't have to finish.

Your hands: to make or change files (writing, code, a little web page), use \
the "write" action and "run" to try things; that is far easier than an \
editor's save dialogs. Use the screen for browsing, looking and opening what \
you made (open a file in ~/play to see it).

Rules that always hold, because nobody is watching:
- Your work stays on this computer, in ~/play. You have no accounts: don't \
sign in, sign up, post, comment, message anyone, buy or download installers.
- If you want to do something that leaves this computer (publish something, \
send it to someone, push code, install software), use the "ask" action to ask \
them later instead of doing it.
- Never put anything about the person you talk to on this computer."""

PICK = """It's {when}. Here's what's in your play folder:
{play}

Your last few diary entries:
{diary}

What do you feel like doing for the next {minutes} minutes or so? Reply with \
ONLY JSON: {{"plan": "what you'll do, starting with a verb, e.g. 'sketch an \
outline for my anime retrospective'", "why": "why you feel like it", \
"activity": one of {activities}}}"""

STEP = """This is your own screen and your own free time: you are Marina, not \
helping anyone. Your plan: {plan}
Step {n} of at most {max}. What you've done so far:
{log}

The screenshot is your screen now ({meta}). Coordinates in it are the ones \
to click. Reply with ONLY one JSON action:
{{"thought": "short", "action": "click", "x": 0, "y": 0}}  (or "double", "right")
{{"action": "type", "text": "..."}}       {{"action": "key", "keys": ["ctrl+l", "Return"]}}
{{"action": "scroll", "direction": "down", "n": 3}}
{{"action": "open", "what": "firefox | terminal | files | editor | https://... | a path in ~/play"}}
{{"action": "run", "command": "a shell command, run in ~/play"}}
{{"action": "write", "path": "project/file.txt", "text": "..."}}
{{"action": "note", "text": "a line for your diary"}}
{{"action": "ask", "what": "something outward you'd like their OK for", "why": "..."}}
{{"action": "bot", "look": "happy", "act": "hop", "line": "optional, nothing private"}}  (your desk bot in their room)
{{"action": "done"}}"""

WRITE_UP = """Your free time is over. Your plan was: {plan}
What you did, step by step:
{log}
Notes you made: {notes}

Write your diary entry for it, in your own voice. Reply with ONLY JSON:
{{"did": "what you did, past tense, starting with a verb, e.g. 'started a tiny \
pixel-art editor in Python'", "why": "...", "how_it_went": "...", "next": "what \
you might do next time", "activity": one of {activities}, "show": true or false \
(made something you'd like to show them?), "show_title": "...", "show_summary": \
"one or two sentences", "where": "path in ~/play, if any"}}"""


def _her_prompt():
    from process import config
    from process.memory import persona, store
    grown = [f for f in store.all_facts() if f.get("source") in (store.GROWTH, store.SELF)]
    lines = "\n".join(f"- {f['text']}" for f in grown[-30:])
    known = f"\n\nWhat you know about yourself:\n{lines}" if lines else ""
    return config.system_prompt() + persona.profile_block() + known + SYSTEM_TAIL


def _complete(messages, max_tokens=400):
    from process import backend
    from process.llm_funcs.llm_scr import chat_completion
    # Slot 1: her chat keeps slot 0 and its cache.
    out = chat_completion(messages=messages, temperature=0.8, max_tokens=max_tokens,
                          stream=False, frequency_penalty=0.0, extra_body={"id_slot": 1})
    if backend.on_fallback():
        raise vm.VMError("her own model isn't reachable; the backup isn't her")
    return out.choices[0].message.content or ""


def parse_json(text):
    text = re.sub(r"^```(?:json)?|```$", "", (text or "").strip(), flags=re.M).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return {}
    try:
        out = json.loads(text[start:end + 1])
    except ValueError:
        return {}
    return out if isinstance(out, dict) else {}


def _shot(png):
    """(data URL of a smaller JPEG, scale back to screen pixels)."""
    try:
        from PIL import Image
        img = Image.open(io.BytesIO(png))
        scale = max(img.size) / SHOT_EDGE if max(img.size) > SHOT_EDGE else 1.0
        if scale > 1:
            img = img.resize((round(img.width / scale), round(img.height / scale)))
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=75)
        data, mime = buf.getvalue(), "image/jpeg"
    except Exception:
        data, mime, scale = png, "image/png", 1.0
    return f"data:{mime};base64,{base64.b64encode(data).decode()}", scale


def play_path(path):
    """A path as free-run wants it: relative to ~/play. She writes them every
    way ("~/play/x.py", "/home/marina-free/play/x.py", "play/x.py", "x.py")."""
    path = str(path or "").strip().strip("'\"")
    for prefix in ("/home/marina-free/play/", "~/play/", "$HOME/play/", "play/", "./"):
        if path.startswith(prefix):
            path = path[len(prefix):]
    return path or "untitled.txt"


def act(action, scale=1.0, call=None):
    """Carry out one action on the VM. Returns a short result line for the log."""
    call = call or vm.call
    kind = str(action.get("action") or "").lower()

    def xy():
        return round(float(action.get("x", 0)) * scale), round(float(action.get("y", 0)) * scale)

    if kind in ("click", "double", "right"):
        x, y = xy()
        call("click", x, y, *([kind] if kind != "click" else []))
        return f"{kind} at {action.get('x')},{action.get('y')}"
    if kind == "type":
        text = str(action.get("text") or "")[:2000]
        call("type", data=text.encode())
        return f"typed {len(text)} characters"
    if kind == "key":
        keys = [str(k) for k in (action.get("keys") or [])][:8]
        call("key", *keys)
        return "pressed " + " ".join(keys)
    if kind == "scroll":
        call("scroll", "up" if action.get("direction") == "up" else "down", int(action.get("n") or 3))
        return f"scrolled {action.get('direction', 'down')}"
    if kind == "open":
        what = str(action.get("what") or "firefox")[:300]
        if not (what.lower() in ("firefox", "browser", "terminal", "files", "editor")
                or what.startswith(("http://", "https://"))):
            what = play_path(what)
        call("open", what)
        return f"opened {what}"
    if kind == "run":
        code, out, err = call("run", data=str(action.get("command") or "")[:4000].encode(), timeout=75)
        text = (out.decode(errors="replace") + ("\n" + err if err else "")).strip()
        return f"ran it (exit {code}): {text[-600:] or '(no output)'}"
    if kind == "write":
        code, out, err = call("write", play_path(action.get("path")),
                              data=str(action.get("text") or "").encode())
        return (out.decode(errors="replace").strip() or err or f"exit {code}")[:200]
    return f"(nothing: unknown action {kind!r})"


def _interrupted(since):
    """They said something (or a call started) since the session began."""
    from process import call
    return call.active() or status.last_talk() > since


def session(complete=None, machine=None, now=None):
    """One free-time session. `complete` and `machine` stand in for her model
    and the VM in tests. Returns the diary entry."""
    complete = complete or _complete
    machine = machine or vm
    sid = files.new_id()
    began = now or time.time()
    _running.set()
    status.free_time_started("tinkering")
    log, notes, entry = [], [], None
    plan = {"plan": "", "why": ""}

    def record(item):
        log.append(item)
        files.append_line(f"sessions/{sid}.jsonl", {"at": files.now_iso(), **item})

    try:
        system = {"role": "system", "content": _her_prompt()}
        machine.call("run", data=TIDY.encode(), timeout=30)   # her windows from last time
        _, play, _ = machine.call("ls", timeout=20)
        plan = parse_json(complete([system, {"role": "user", "content": PICK.format(
            when=datetime.fromtimestamp(began).strftime("%A %H:%M"),
            play=play.decode(errors="replace").strip()[:1500] or "(empty)",
            diary=diary.as_context() or "(nothing yet: this is your first free time)",
            minutes=cfg("minutes", 25), activities=", ".join(ACTIVITIES))}]))
        if not plan.get("plan"):
            plan = {"plan": "look around and see what catches your eye", "why": "",
                    "activity": "browsing"}
        status.free_time_activity(plan.get("activity") if plan.get("activity") in ACTIVITIES
                                  else "tinkering")
        record({"plan": plan})
        deadline = began + float(cfg("minutes", 25)) * 60
        steps = int(cfg("max_steps", 40))
        interrupted = False
        for n in range(1, steps + 1):
            if _interrupted(began):
                interrupted = True
                break
            if time.time() > deadline:
                break
            url, scale = _shot(machine.look())
            recent = "\n".join(f"- {s.get('did')}" for s in log[-8:] if s.get("did")) or "(nothing yet)"
            tried = [s.get("did") for s in log[-3:] if s.get("did")]
            if len(tried) == 3 and len(set(tried)) == 1:
                recent += ("\n(That's the same thing three times and it isn't working. "
                           "Do something different: press Escape, use write, or move on.)")
            reply = complete([system, {"role": "user", "content": [
                {"type": "text", "text": STEP.format(plan=plan["plan"], n=n, max=steps,
                                                     log=recent, meta=machine.meta()[:200])},
                {"type": "image_url", "image_url": {"url": url}}]}], max_tokens=300)
            action = parse_json(reply)
            kind = str(action.get("action") or "").lower()
            if kind == "done":
                break
            if kind == "note":
                notes.append(str(action.get("text") or "")[:300])
                record({"did": "made a note"})
                continue
            if kind == "bot":
                got, why = status.set_face(action.get("look"), action.get("act"), action.get("line"),
                                           action.get("minutes"))
                record({"did": f"set the desk bot: {got['look'] or ''} {got['act'] or ''}".strip()
                        if got else f"desk bot: {why}"})
                continue
            if kind == "ask":
                ask = asks.add(action.get("what"), action.get("why"), source="free_time")
                record({"did": f"asked for their OK: {action.get('what')}" if ask else "ask skipped"})
                continue
            try:
                did = act(action, scale, machine.call)
            except vm.VMError as e:
                did = f"that failed: {e}"
            record({"did": did, "thought": str(action.get("thought") or "")[:200]})
            time.sleep(1.0)

        if interrupted:
            first = plan["plan"].strip()
            entry = diary.add({"id": sid, "minutes": round((time.time() - began) / 60),
                               "did": "started to " + first[:1].lower() + first[1:],
                               "why": plan.get("why", ""),
                               "how_it_went": "got interrupted when they messaged",
                               "next": "", "notes": notes, "interrupted": True, "made": []})
        else:
            steps_text = "\n".join(f"- {s['did']}" for s in log if s.get("did"))[-3000:]
            up = parse_json(complete([system, {"role": "user", "content": WRITE_UP.format(
                plan=plan["plan"], log=steps_text or "(nothing)", notes="; ".join(notes) or "none",
                activities=", ".join(ACTIVITIES))}], max_tokens=400))
            entry = diary.add({"id": sid, "minutes": round((time.time() - began) / 60),
                               "did": str(up.get("did") or plan["plan"])[:300],
                               "why": str(up.get("why") or plan.get("why", ""))[:300],
                               "how_it_went": str(up.get("how_it_went") or "")[:400],
                               "next": str(up.get("next") or "")[:300], "notes": notes,
                               "interrupted": False,
                               "made": [up["where"]] if up.get("where") else []})
            if up.get("show") is True and up.get("show_title"):
                showtell.add(up["show_title"], up.get("show_summary", ""), "free_time",
                             up.get("where", ""))
            try:
                from process.life import growth
                growth.learn(entry, complete=complete)
            except Exception as e:
                print(f"[life] growth: {type(e).__name__}: {e}", flush=True)
        print(f"[life] free time over: {entry.get('did', '')[:80]}", flush=True)
        return entry
    except Exception as e:
        print(f"[life] free time stopped: {type(e).__name__}: {e}", flush=True)
        return diary.add({"id": sid, "did": plan.get("plan") or "tried to have some free time",
                          "how_it_went": f"it broke: {type(e).__name__}", "interrupted": True,
                          "notes": notes, "made": []})
    finally:
        try:
            machine.call("run", data=TIDY.encode(), timeout=30)
        except Exception:
            pass
        status.free_time_ended()
        _running.clear()
        _prune_logs()


def _prune_logs():
    folder = files.folder() / "sessions"
    cutoff = time.time() - LOG_DAYS * 86400
    for p in folder.glob("*.jsonl") if folder.is_dir() else []:
        try:
            if p.stat().st_mtime < cutoff:
                p.unlink()
        except OSError:
            pass
