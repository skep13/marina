"""What she's doing right now, for her desk bot (GET /v1/bot/status).

The shape is the desk bot's contract, desk-bot-status-contract.md in the
shared side-session notes and docs/LIFE.md section 7. Fields are only ever
added while v is 1. It answers from what is already known: lab numbers and
the loaded model come from a background thread, never from a check made
while the bot waits.
"""
import re
import threading
import time
from datetime import datetime

from process.config import load_config

V = 1
CHATTING_FOR = 180       # seconds since the last message that count as chatting
DONE_FOR = 120           # seconds "done" shows after a job ends
REFRESH = 120            # seconds between lab / model looks

_lock = threading.Lock()
_free = {"since": None, "activity": ""}
_line = {"text": None, "at": None}
_done = {"at": 0.0, "title": ""}
_talk = {"at": 0.0}       # the last message either of them sent
_cache = {"labs": [], "model": None, "at": 0.0}
_started = False


def bot_key():
    return str((load_config().get("bot") or {}).get("key") or "").strip()


# ---- what the rest of the bridge tells it ------------------------------------

def free_time_started(activity=""):
    with _lock:
        _free.update(since=time.time(), activity=activity or "tinkering")


def free_time_activity(activity):
    with _lock:
        if _free["since"]:
            _free["activity"] = activity or _free["activity"]


def free_time_ended():
    with _lock:
        _free.update(since=None, activity="")


def free_time_running():
    with _lock:
        return _free["since"] is not None


def talked(at=None):
    """A message went either way: the bot shows them as chatting for a bit."""
    with _lock:
        _talk["at"] = time.time() if at is None else at


def last_talk():
    with _lock:
        return _talk["at"]


def said(text):
    """Her latest message to them, for `line`."""
    text = re.sub(r"\*[^*\n]+\*", " ", text if isinstance(text, str) else "")
    text = " ".join(text.split())
    if not text:
        return
    if len(text) > 90:
        text = text[:89].rstrip() + "…"
    with _lock:
        _line.update(text=text, at=int(time.time()))
        _talk["at"] = time.time()


def job_finished(title=""):
    with _lock:
        _done.update(at=time.time(), title=str(title or "")[:90])


# ---- cached lab numbers ---------------------------------------------------------

_TEMP = re.compile(r"(\d+(?:\.\d+)?)\s*°?C\b")
_LOAD = re.compile(r"load\s*(?:avg)?\s*(\d+(?:\.\d+)?)", re.I)


def _labs_from(report):
    out = []
    for name, facts in sorted(((report or {}).get("machines") or {}).items()):
        if not str(name).startswith("lab"):
            continue
        text = " ".join(str(f) for f in facts or [])
        temps = [float(t) for t in _TEMP.findall(text)]
        load = _LOAD.search(text)
        out.append({"name": name, "up": "DOWN" not in text and "off" not in text.lower().split(),
                    "temp": round(max(temps)) if temps else None,
                    "load": float(load.group(1)) if load else None})
    return out[:4]


def _loaded_model():
    try:
        import json
        import urllib.request
        from process import backend
        server = backend.get("server")
        base = (server or {}).get("base_url") or (load_config().get("llm") or {}).get("base_url") or ""
        key = (server or {}).get("api_key") or (load_config().get("llm") or {}).get("api_key") or ""
        root = re.sub(r"/v1/?$", "", str(base).rstrip("/"))
        if not root:
            return None
        req = urllib.request.Request(root + "/running", headers={"Authorization": f"Bearer {key}"})
        with urllib.request.urlopen(req, timeout=4) as r:
            data = json.loads(r.read() or b"{}")
        running = [m for m in data.get("running") or [] if m.get("state", "ready") == "ready"]
        return running[0].get("model") if running else None
    except Exception:
        return None


def refresh():
    labs, model = [], _loaded_model()
    try:
        from process.tools import lab_health
        if lab_health.enabled():
            labs = _labs_from(lab_health.check())
    except Exception as e:
        print(f"[life] lab numbers: {type(e).__name__}: {e}", flush=True)
    with _lock:
        _cache.update(labs=labs, model=model, at=time.time())


def start():
    global _started
    if _started:
        return
    _started = True
    from process.tools import hermes
    hermes.job_listeners.append(lambda name, ok, said: job_finished(name))

    def loop():
        while True:
            try:
                refresh()
            except Exception as e:
                print(f"[life] status refresh: {type(e).__name__}: {e}", flush=True)
            time.sleep(REFRESH)

    threading.Thread(target=loop, daemon=True, name="life-status").start()


# ---- the answer -------------------------------------------------------------------

def _working():
    """The Hermes run or job going now, as {title, progress}, or None."""
    try:
        from process.life import projects
        running = projects.running()
        if running:
            return {"title": running[:90], "progress": None}
        from process.tools import hermes
        going = [r for r in hermes._runs() if not r.get("done")]
        if going:
            return {"title": str(going[-1].get("name") or "")[:90], "progress": None}
    except Exception:
        pass
    return None


def snapshot(now=None):
    from process import call, idle, mood, rhythm
    from process.life import asks, showtell
    now = now or time.time()
    m = mood.current(now)
    waiting = asks.waiting()
    show = showtell.unshown(now)
    job = _working()
    with _lock:
        free = dict(_free)
        line = dict(_line)
        done = dict(_done)
        cache = dict(_cache)
        talk = _talk["at"]
    try:
        chatting = call.active() or now - talk < CHATTING_FOR
    except Exception:
        chatting = False
    night = idle.in_quiet_hours(datetime.fromtimestamp(now))

    if waiting:
        state = "approval"
    elif show:
        state = "show"
    elif done["at"] and now - done["at"] < DONE_FOR:
        state = "done"
    elif job:
        state = "working"
    elif chatting:
        state = "chatting"
    elif free["since"]:
        state = "free_time"
    elif night:
        state = "night"
    else:
        state = "idle"

    text, at = line["text"], line["at"]
    if state == "approval":
        text, at = waiting[0]["what"][:90], int(files_ts(waiting[0].get("at")) or now)
    elif state == "show":
        text, at = f"I made something: {show[0]['title']}"[:90], int(files_ts(show[0].get("at")) or now)
    elif state == "done" and done["title"]:
        text, at = f"Finished: {done['title']}"[:90], int(done["at"])
    elif state == "free_time":
        text, at = f"{free['activity'] or 'tinkering'} on her own thing", int(free["since"])

    poll = 2 if state in ("chatting", "approval") else 30 if state == "night" else 5
    return {
        "v": V,
        "at": int(now),
        "state": state,
        "mood": {"warmth": round(m["warmth"], 2), "energy": round(m["energy"], 2)},
        "part": rhythm.part_name(datetime.fromtimestamp(now).hour),
        "line": text,
        "line_at": at,
        "job": job,
        "show": bool(show),
        "approval": {"id": waiting[0]["id"], "text": waiting[0]["what"][:90]} if waiting else None,
        "labs": cache["labs"],
        "model": cache["model"],
        "poll": poll,
        # Extra fields (allowed by the contract): for later use.
        "activity": free["activity"] if free["since"] else "",
        "to_show": len(show),
    }


def files_ts(iso):
    from process.life import files
    return files.parse_iso(iso)


def seen():
    """They picked the bot up while something was waiting to be shown."""
    from process import state
    state.put("bot_seen_at", time.time())
