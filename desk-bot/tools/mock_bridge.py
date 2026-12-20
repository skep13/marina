#!/usr/bin/env python3
"""A stand-in for Marina's bridge, for testing the desk bot.

Serves the bot's routes (the contract the bridge follows):

    GET  /v1/bot/status   the face's state, mood, line, job, approval, labs
    POST /v1/bot/answer   {"id": "...", "ok": true|false}
    POST /v1/bot/seen     {}
    POST /v1/bot/event    {"kind": "tap"|"pickup"|"hi"|"labs", "at": unix}   (v1.1)

and Marina's own face (contract v1.1): `face` in the status. Set it by
typing   face <look|-> [act|-] [line...]   e.g.  face shy look_away Oh. Hi.
or  face off  to clear it.  reply <text>  sets her latest reply; a "hi" event
gets one back after 2.5 s.  --tour walks every state, then every look and
act, so each can be checked on the board.

Every request needs "Authorization: Bearer <key>" (--key, default "test-key").

    tools/mock_bridge.py                       # cycles through every state, 15 s each
    tools/mock_bridge.py --state approval      # holds one state
    tools/mock_bridge.py --every 6

Then point the bot at it over serial:  bridge http://<this Mac's IP>:8766
and back to the real one with:         bridge
(The bot's saved key must match: --key-file with the real key keeps the bot's.)

Typing a state name (idle, chatting, free_time, working, show, approval,
done, night, labdown) and Enter while it runs switches to it.
"""
import argparse
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

STATES = ["idle", "chatting", "free_time", "working", "show", "approval", "done", "night", "labdown"]

LINES = {
    "chatting": "Mm, I'd go with the second one. It reads warmer.",
    "free_time": "coding on her own thing",
    "show": "I made something. Come and look?",
    "done": "Done. 2,140 photos sorted into 31 albums.",
}

state = {"name": "idle", "since": time.time(), "answered": None, "pinned": False}
face = {"value": None, "n": 0}
reply = {"value": None}

LOOKS = ["plain", "fond", "soft", "curious", "focused", "eager", "happy", "sleepy", "worried",
         "surprised", "shy", "sad", "sceptical", "cool"]
ACTS = ["look_around", "scan", "check_labs", "think", "follow", "dart", "sigh", "notice_you",
        "look_away", "stretch", "doze", "hop"]


def set_face(look=None, act=None, line=None, secs=120):
    with lock:
        if look is None and act is None and line is None:
            face["value"] = None
            print("face: off", flush=True)
            return
        face["n"] += 1
        face["value"] = {"id": f"f-{int(time.time())}-{face['n']}", "look": look, "act": act,
                         "line": line, "until": int(time.time() + secs)}
    print(f"face: look={look} act={act} line={line!r}", flush=True)
lock = threading.Lock()


def labs(down=False):
    return [
        {"name": "lab1", "up": True, "temp": 46, "load": 0.2},
        {"name": "lab2", "up": True, "temp": 52, "load": 0.8},
        {"name": "lab3", "up": True, "temp": 71, "load": 3.1},
        {"name": "lab4", "up": not down, "temp": None if down else 44, "load": None if down else 0.4},
    ]


def status():
    with lock:
        name = state["name"]
        since = state["since"]
    bot = "idle" if name == "labdown" else name
    if bot == "approval" and state["answered"]:
        bot = "idle"
    t = time.time()
    body = {
        "v": 1, "at": int(t), "state": bot,
        "mood": {"warmth": 0.7, "energy": 0.5} if name == "idle" else {"warmth": 0.3, "energy": 0.1},
        "part": "night" if name == "night" else "day",
        "line": LINES.get(bot), "line_at": int(since),
        "job": None, "show": bot == "show", "approval": None,
        "labs": labs(down=name == "labdown"), "model": "qwen4-14b", "poll": 2,
        "face": None,
        "reply": reply["value"],
    }
    f = face["value"]
    if f and f["until"] > t:
        body["face"] = f
    if bot == "working":
        body["job"] = {"title": "Sorting the photo library", "progress": None}
        body["line"] = "Sorting the photo library"
    if bot == "approval":
        body["approval"] = {"id": "ask-1", "text": "Delete the old snapshots on lab4? Frees 38 GB."}
        body["line"] = body["approval"]["text"]
    return body


class Handler(BaseHTTPRequestHandler):
    def _auth(self):
        if self.headers.get("Authorization") != f"Bearer {ARGS.key}":
            self._send(401, {"error": "unauthorized"})
            return False
        return True

    def _send(self, code, obj):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path != "/v1/bot/status":
            return self._send(404, {"error": "not found"})
        if self._auth():
            self._send(200, status())

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return self._send(400, {"error": "bad json"})
        if not self._auth():
            return
        if self.path == "/v1/bot/answer":
            if ARGS.no_answers:
                return self._send(403, {"error": "answers disabled"})
            if body.get("id") != "ask-1" or state["name"] != "approval":
                return self._send(404, {"error": "not waiting"})
            print(f"  -> owner {'APPROVED' if body.get('ok') else 'STOPPED'} ask-1", flush=True)
            state["answered"] = body.get("ok")
            return self._send(200, {"ok": True})
        if self.path == "/v1/bot/event":
            print(f"  -> event from the bot: {body.get('kind')} at {body.get('at')}", flush=True)
            if body.get("kind") == "hi":
                threading.Timer(2.5, lambda: set_reply("Hi you. I was just tidying the lab notes. How's your evening going?")).start()
            return self._send(200, {"ok": True})
        if self.path == "/v1/bot/seen":
            print("  -> owner looked at the bot", flush=True)
            return self._send(200, {"ok": True})
        self._send(404, {"error": "not found"})

    def log_message(self, fmt, *args):
        if ARGS.verbose:
            sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))


def set_state(name):
    with lock:
        state.update(name=name, since=time.time(), answered=None)
    print(f"state: {name}", flush=True)


def set_reply(text, look=None, act=None):
    # "reply [look] text": a first word that is a look name tags it.
    first, _, rest = text.partition(" ")
    if look is None and first in LOOKS and rest:
        look, text = first, rest
    reply["value"] = {"text": text[:180], "at": int(time.time()), "look": look, "act": act}
    print(f"reply: {text!r}", flush=True)


def tour():
    """Every state, then every look (with a line naming it), then every act."""
    state["pinned"] = True
    for name in STATES:
        set_state(name)
        time.sleep(ARGS.every)
    set_state("idle")
    for look in LOOKS:
        set_face(look, None, f"look: {look}", secs=ARGS.every + 5)
        time.sleep(ARGS.every)
    for act in ACTS:
        set_face(None, act, f"act: {act}", secs=ARGS.every + 5)
        time.sleep(ARGS.every)
    set_face()
    print("tour done", flush=True)


def cycle():
    i = 0
    while True:
        time.sleep(ARGS.every)
        if state["pinned"]:
            continue
        i = (i + 1) % len(STATES)
        set_state(STATES[i])


def read_stdin():
    for line in sys.stdin:
        name = line.strip()
        if name in STATES:
            state["pinned"] = True
            set_state(name)
        elif name.startswith("reply "):
            set_reply(name[6:])
        elif name.startswith("face"):
            parts = name.split(maxsplit=3)
            if len(parts) >= 2 and parts[1] == "off":
                set_face()
            else:
                look = parts[1] if len(parts) > 1 and parts[1] != "-" else None
                act = parts[2] if len(parts) > 2 and parts[2] != "-" else None
                set_face(look, act, parts[3] if len(parts) > 3 else None)
        elif name == "cycle":
            state["pinned"] = False
            print("cycling again", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--port", type=int, default=8766)
    p.add_argument("--key", default="test-key")
    p.add_argument("--key-file", help="read the key from a file (e.g. the bot's real key), never printed")
    p.add_argument("--state", choices=STATES)
    p.add_argument("--every", type=float, default=15)
    p.add_argument("--no-answers", action="store_true", help="answer 403, as a bridge that refuses them")
    p.add_argument("--verbose", action="store_true")
    p.add_argument("--tour", action="store_true", help="every state, look and act once, --every s each")
    ARGS = p.parse_args()
    if ARGS.key_file:
        ARGS.key = open(ARGS.key_file).read().strip()
    if ARGS.state:
        state["pinned"] = True
        set_state(ARGS.state)
    threading.Thread(target=tour if ARGS.tour else cycle, daemon=True).start()
    threading.Thread(target=read_stdin, daemon=True).start()
    print(f"mock bridge on :{ARGS.port} (key {'from file' if ARGS.key_file else repr(ARGS.key)})", flush=True)
    ThreadingHTTPServer(("0.0.0.0", ARGS.port), Handler).serve_forever()
