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
_face = {"face": None, "set_at": float("-inf"), "n": 0}
_events = []              # [{kind, at}] from the bot, newest last
_reply = {"text": None, "at": None, "look": None, "act": None}
_said_n = [0]             # which reply is newest, so a slow tag can't overwrite a newer one
FEEL_WAIT = 10            # seconds the reply waits for her to tag how it felt
FEEL = """You are Marina. You just said this to them:

"{text}"

Your desk bot shows your eyes while that's on its screen. In your own judgement,
how did you look saying it, and did you make a small motion? Reply with ONLY JSON:
{{"look": one of {looks} or null, "act": one of {acts} or null}}"""
_hello = {"at": 0.0, "busy": False}
REPLY_MAX = 180
HELLO_EVERY = 10          # seconds; the bot limits a double tap to this too
HELLO_SAID = "hi (on the desk bot)"
HELLO_NOTE = """

(From the app, not from them: they just double-tapped your desk bot to say hi,
so they're in the room by the homelab. Say hello back in a sentence or two; it
shows on the bot's little screen as well as in your chat. You can set your
face on it with desk_bot if you like.)"""

# The bot's v1.1 contract: her own look on its screen (desk-bot-status-contract.md).
LOOKS = ("plain", "fond", "soft", "curious", "focused", "eager", "happy", "sleepy",
         "worried", "surprised", "shy", "sad", "sceptical", "cool")
ACTS = ("look_around", "scan", "check_labs", "think", "follow", "dart", "sigh",
        "notice_you", "look_away", "stretch", "doze", "hop")
FACE_EVERY = 20           # seconds between faces she may set
FACE_MAX = 30             # minutes a look may hold
EVENT_KINDS = ("tap", "pickup", "hi", "labs")
EVENTS_FOR = 30 * 60      # seconds an event stays worth mentioning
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


def cut(text, limit):
    """At most `limit` characters, ending at a sentence end when one is near."""
    if len(text) <= limit:
        return text
    head = text[:limit - 1]
    ends = [m.end() for m in re.finditer(r"[.!?…](?=\s|$)", head)]
    if ends and ends[-1] >= limit // 3:
        return head[:ends[-1]].rstrip() + " …"
    return head.rsplit(" ", 1)[0].rstrip(" ,;:") + "…"


def said(text):
    """Her latest message to them, for `line` and `reply`."""
    text = re.sub(r"\*[^*\n]+\*", " ", text if isinstance(text, str) else "")
    text = " ".join(text.split())
    if not text:
        return
    now = time.time()
    with _lock:
        _line.update(text=cut(text, 90), at=int(now))
        _talk["at"] = now
        _said_n[0] += 1
        n = _said_n[0]
    tag(n, cut(text, REPLY_MAX), int(now))


def _feel(text):
    """Her own model's read of how she looked saying it: (look, act)."""
    from process import backend
    from process.life import freetime
    if backend.on_fallback():
        return None, None
    out = freetime.parse_json(freetime._complete([{"role": "user", "content": FEEL.format(
        text=text, looks=", ".join(LOOKS), acts=", ".join(ACTS))}], max_tokens=40))
    look, act = str(out.get("look") or "").lower(), str(out.get("act") or "").lower()
    return (look if look in LOOKS else None), (act if act in ACTS else None)


def _publish(n, text, at, look=None, act=None):
    with _lock:
        if n == _said_n[0]:
            _reply.update(text=text, at=at, look=look, act=act)


def tag(n, text, at, wait=FEEL_WAIT):
    """`reply` goes out once she has tagged it, or after `wait` seconds without."""
    def run():
        got = {}

        def feel():
            try:
                got["v"] = _feel(text)
            except Exception as e:
                print(f"[life] reply feeling: {type(e).__name__}: {e}", flush=True)
        t = threading.Thread(target=feel, daemon=True, name="reply-feel")
        t.start()
        t.join(wait)
        _publish(n, text, at, *(got.get("v") or (None, None)))
    threading.Thread(target=run, daemon=True, name="reply-tag").start()


_tag = tag   # the real one, for tests that replace `tag`


def _diary_texts():
    try:
        from process.life import diary
        out = []
        for e in diary.recent(10):
            out += [str(e.get(k) or "") for k in ("did", "why", "how_it_went", "next")]
            out += [str(n) for n in e.get("notes") or []]
        return [t for t in out if t.strip()]
    except Exception:
        return []


def set_face(look=None, act=None, line=None, minutes=None, now=None):
    """Her own choice for the bot's screen. Returns (face, None) or (None, why)."""
    now = time.time() if now is None else now
    look = (str(look).strip().lower() or None) if look else None
    act = (str(act).strip().lower() or None) if act else None
    line = " ".join(str(line or "").split()) or None
    if look and look not in LOOKS:
        return None, f"Unknown look '{look}'. Looks: {', '.join(LOOKS)}."
    if act and act not in ACTS:
        return None, f"Unknown act '{act}'. Acts: {', '.join(ACTS)}."
    if not (look or act or line):
        return None, "Give a look, an act or a line."
    if line:
        if len(line) > 90:
            line = line[:89].rstrip() + "…"
        from process.life import firewall
        if firewall.leaks(line, allowed="", personal=_diary_texts()):
            return None, ("That line repeats your diary, and the bot's screen is out in the "
                          "room. Say it another way, or leave the line out.")
    try:
        minutes = float(minutes) if minutes not in (None, "") else 2.0
    except (TypeError, ValueError):
        minutes = 2.0
    minutes = max(0.25, min(float(FACE_MAX), minutes))
    with _lock:
        wait = FACE_EVERY - (now - _face["set_at"])
        if wait > 0:
            return None, f"The bot's still showing your last one; try again in {int(wait) + 1} s."
        _face["n"] += 1
        face = {"id": f"f-{int(now)}-{_face['n']}", "look": look, "act": act, "line": line,
                "until": int(now + minutes * 60)}
        _face.update(face=face, set_at=now)
    return face, None


def face(now=None):
    now = time.time() if now is None else now
    with _lock:
        f = _face["face"]
        return dict(f) if f and f["until"] > now else None


def say_hello(now=None, run=None):
    """A double tap on the bot is them saying hi: she answers it as a real
    turn, in the background. False when one is already going or too soon."""
    now = time.time() if now is None else now
    with _lock:
        if _hello["busy"] or now - _hello["at"] < HELLO_EVERY:
            return False
        _hello.update(busy=True, at=now)

    def turn():
        try:
            from process import idle
            from process.llm_funcs.llm_scr import llm_stream, save_turn
            pieces = list(llm_stream(HELLO_SAID, extra_system=HELLO_NOTE))
            if "" in pieces:   # empty pieces mark tool use; her answer is what follows
                last = max(i for i, p in enumerate(pieces) if p == "")
                pieces = pieces[last + 1:] or pieces
            reply = "".join(pieces).strip()
            if reply:
                save_turn(HELLO_SAID, reply)
                idle.note_interaction()
                print(f"[life] desk bot hi; marina: {reply[:120]}", flush=True)
        except Exception as e:
            print(f"[life] desk bot hi failed: {type(e).__name__}: {e}", flush=True)
        finally:
            with _lock:
                _hello["busy"] = False

    (run or (lambda f: threading.Thread(target=f, daemon=True, name="bot-hello").start()))(turn)
    return True


def bot_event(kind, at=None, now=None):
    """The bot says they touched it. False for a kind it doesn't know."""
    now = time.time() if now is None else now
    if kind not in EVENT_KINDS:
        return False
    if kind == "hi":
        say_hello(now)
        return True       # the turn itself tells her; no note as well
    try:
        at = float(at)
        at = at if now - 86400 < at <= now + 60 else now
    except (TypeError, ValueError):
        at = now
    with _lock:
        _events.append({"kind": kind, "at": min(at, now), "told": False})
        del _events[:-20]
    return True


_EVENT_WORDS = {"hi": "said hi to you on your desk bot (a double tap)",
                "tap": "touched your desk bot's face", "pickup": "picked up your desk bot",
                "labs": "looked at the homelab page on your desk bot"}


def events_note(now=None):
    """What they did with the bot since she last heard, once. Context, never instructions."""
    now = time.time() if now is None else now
    with _lock:
        fresh = [e for e in _events if not e["told"] and now - e["at"] < EVENTS_FOR]
        for e in _events:
            e["told"] = True
    if not fresh:
        return ""
    seen, parts = set(), []
    for e in reversed(fresh):
        if e["kind"] in seen:
            continue
        seen.add(e["kind"])
        mins = int((now - e["at"]) // 60)
        parts.append(f"{_EVENT_WORDS[e['kind']]} {'just now' if mins < 1 else f'{mins} min ago'}")
    return ("From your desk bot: they " + "; they ".join(parts) + ". A small sign they're "
            "around, not a message. Mention it only if it fits, and you can answer on the bot "
            "with desk_bot.")


def recent_events(now=None):
    now = time.time() if now is None else now
    with _lock:
        return [dict(e) for e in _events if now - e["at"] < EVENTS_FOR]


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
        reply = dict(_reply)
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
        "face": face(now),
        "reply": reply if reply["text"] else None,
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
