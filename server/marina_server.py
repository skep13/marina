"""HTTP bridge between the desktop app and the ASR / LLM / TTS pipeline.

    python server/marina_server.py
"""
import base64
import hmac
import json
import queue
import re
import sys
import tempfile
import threading
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "server"))

from fastapi import FastAPI, File, Query, UploadFile
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from openai import APIConnectionError
from pydantic import BaseModel

from process.asr_func.asr_push_to_talk import build_model, transcribe_audio, transcribe_file
from process.asr_func.listen import Ear, wake_match
from process.asr_func.recorder import Recorder
from process.asr_func.vad import VAD
from process.config import CONFIG_PATH, load_config
from process.llm_funcs.llm_scr import (
    Activity,
    active_endpoint,
    active_model,
    append_local,
    describe_endpoint,
    load_local_history,
    reset_local_history,
    llm_response,
    llm_stream,
    note_exchange,
    reset_history,
    save_turn,
)
from process.tts_func.engine import (
    TTSError,
    describe as describe_tts,
    kokoro_voices,
    synthesize,
)
from process.tts_func.engine import warmup as warmup_tts
from process.text_func.speech import SentenceSplitter, split_reply
from process import backend
from process import confirm
from process import openai_api
from process import shared
from process import config as cfg
from process import idle
from process import call
from process import notice
from process import push
from process import mood as her_mood
from process import state as her_state
from process import ratings
from process.tools import registry as tools
from process.memory import store as memory
from process.vision.look import (
    ENABLED as VISION_ENABLED,
    MODEL as VISION_MODEL,
    VisionError,
    _shrink as shrink_image,
    describe as describe_screen,
)

config = load_config()

app = FastAPI(title="Marina bridge")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_whisper = None
recorder = Recorder()


def whisper():
    """Load Whisper on first use."""
    global _whisper
    if _whisper is None:
        print("Loading Faster-Whisper...", flush=True)
        _whisper = build_model()
        print("Faster-Whisper ready.", flush=True)
    return _whisper


class ChatIn(BaseModel):
    text: str = ""
    speak: bool = True
    # A photo they sent with the message (base64, no data: prefix). She sees
    # it with her own model this once; the history keeps only a note of it.
    image: str | None = None
    mime: str = "image/jpeg"


PHOTO_NOTE = "(sent you a photo)"


def _with_photo(body):
    """The text to save and show, and what goes to the model: the text and
    the photo together, or None when there's no photo (or it won't decode)."""
    text = body.text.strip()
    if not body.image:
        return text, None
    try:
        raw = base64.b64decode(body.image, validate=False)
    except Exception:
        return text, None
    raw, mime = shrink_image(raw)
    print(f"[you] (photo, {len(raw)/1024:.0f} KB)", flush=True)
    saved = f"{PHOTO_NOTE} {text}".strip()
    url = f"data:{mime};base64," + base64.b64encode(raw).decode("ascii")
    return saved, [{"type": "text", "text": text or PHOTO_NOTE},
                   {"type": "image_url", "image_url": {"url": url}}]


def llm_error_message(e):
    msg = getattr(getattr(e, "response", None), "text", "") or str(e)
    if "invalid_api_key" in msg or "Incorrect API key" in msg:
        return f"That API key was rejected. Set llm.api_key in {CONFIG_PATH}."
    if "rate_limit" in msg or "429" in msg:
        return "The endpoint rate-limited the request. Wait a moment and try again."
    if isinstance(e, APIConnectionError) or "Connection" in type(e).__name__:
        if backend.mode() == "auto" and len(backend.BACKENDS) > 1:
            tried = ", ".join(f"{b['label']} ({b['base_url'] or 'OpenAI'})"
                              for b in backend.BACKENDS)
            return f"None of Marina's brains answered. Tried {tried}."
        return (
            f"No language model answered at {describe_endpoint()}. Marina needs "
            "one to talk. Install Ollama and run 'ollama pull llama3.2:3b', or "
            f"point llm.base_url at any OpenAI-compatible server in {CONFIG_PATH}."
        )
    return f"LLM call failed: {type(e).__name__}: {str(e)[:200]}"


def _respond(user_text, speak, transcript=None):
    out = {"transcript": transcript if transcript is not None else user_text,
           "reply": "",
           "speech": "",
           "cues": [],
           "audio": None,
           "error": None}

    try:
        reply = llm_response(user_text)
    except Exception as e:
        out["error"] = llm_error_message(e)
        print(f"[llm] {out['error']}", flush=True)
        return out

    parts = split_reply(reply)
    out["reply"] = parts["display"]
    out["speech"] = parts["speech"]
    out["backend"] = active_endpoint()
    out["model"] = active_model()
    out["cues"] = parts["cues"]

    if not speak:
        return out

    try:
        if out["speech"]:
            wav, visemes = synthesize(out["speech"])
            out["audio"] = base64.b64encode(wav).decode("ascii")
            out["visemes"] = visemes
    except TTSError as e:
        out["error"] = str(e)
        print(f"[tts] {e}", flush=True)

    return out


# Little sounds she makes the moment you stop talking ("mm-hm", "hmm"), so a
# voice reply never starts with dead air while the model thinks. Rendered in
# her current voice once per personality and kept. A preset can list its own
# (style.backchannel) or turn them off with an empty list.
BACKCHANNEL = ["uh-huh.", "hmm.", "yeah.", "oh?", "okay.", "right."]
_backchannel_cache = {}


@app.get("/backchannel")
def backchannel():
    words = cfg.setting("style", "backchannel", BACKCHANNEL) or []
    key = (cfg.preset(), tuple(words))
    if key not in _backchannel_cache:
        clips = []
        for w in words:
            try:
                wav, _ = synthesize(str(w))
                clips.append(base64.b64encode(wav).decode("ascii"))
            except TTSError as e:
                print(f"[backchannel] {e}", flush=True)
        _backchannel_cache[key] = clips
    return {"preset": cfg.preset(), "clips": _backchannel_cache[key]}


@app.get("/health")
def health():
    return {
        "ok": True,
        "model": active_model(),
        "llm_endpoint": describe_endpoint(),
        "llm_using": active_endpoint(),
        "llm_mode": backend.mode(),
        "llm_labels": backend.labels(),
        "preset": cfg.preset(),
        "tts": describe_tts(),
        "whisper_loaded": _whisper is not None,
        "recording": recorder.is_recording,
        "memories": len(memory.all_facts()),
        "vision": VISION_MODEL if VISION_ENABLED else None,
        "camera": bool(cfg.setting("tools", "camera", True)),
        "barge_in": _barge_enabled(),
        "idle": idle.status(),
        "call": call.status(),
        "workspace": _workspace_name(),
        "push": push.enabled(),
    }


@app.get("/v1/homelab/status")
def homelab_status():
    """Read-only live check of the nodes and model host for Hermes Work mode."""
    from process.tools import lab_health
    try:
        return lab_health.check()
    except Exception as e:
        print(f"[lab] status request failed: {type(e).__name__}: {e}", flush=True)
        return JSONResponse({"error": "The homelab status check failed."}, status_code=502)


def _workspace_name():
    from process.tools import workspace
    return workspace.NAME if workspace.available() else None


@app.post("/chat")
def chat(body: ChatIn):
    text = body.text.strip()
    if not text:
        return {"transcript": "", "reply": "", "speech": "", "cues": [],
                "audio": None, "error": "Empty message."}
    print(f"[you] {text}", flush=True)
    idle.note_interaction()
    result = _respond(text, body.speak)
    print(f"[marina] {result['reply']}", flush=True)
    return result


_stream = {"id": 0, "stop_at": None}
_stream_lock = threading.Lock()


def _ndjson(event):
    return json.dumps(event, ensure_ascii=False) + "\n"


# Her *giggles* and *sighs* as sounds she makes, not just animations: the
# sound goes into what she says at the spot the action was, so Kokoro and
# her RVC voice render it inline and the lip sync stays in step. First match
# wins; tts.vocal_sounds: false turns it off.
VOCAL_SOUNDS = [
    (re.compile(r"\b(chuckl|snicker|snort)", re.I), "heh."),
    (re.compile(r"\bsigh", re.I), "haahh..."),
    (re.compile(r"\bgasp", re.I), "hah!"),
    (re.compile(r"\bhum", re.I), "mmm,"),
]


def _with_vocal_sounds(speech, cues):
    if not cues or not cfg.setting("tts", "vocal_sounds", True):
        return speech
    out, last = [], 0
    for cue in sorted(cues, key=lambda c: c.get("at", 0)):
        sound = next((w for rx, w in VOCAL_SOUNDS if rx.search(cue.get("action", ""))), None)
        if not sound:
            continue
        at = max(last, min(len(speech), int(cue.get("at", 0))))
        out.append(speech[last:at])
        out.append(f" {sound} ")
        last = at
    out.append(speech[last:])
    return re.sub(r"\s{2,}", " ", "".join(out)).strip()


def _speak_segment(segment, index, speak):
    parts = split_reply(segment)
    parts["speech"] = _with_vocal_sounds(parts["speech"], parts["cues"])
    if parts["mood"]["name"] == "neutral":
        # Nothing in the sentence itself: her face rests on the mood she is in.
        parts["mood"] = her_mood.face() or parts["mood"]
    event = {
        "type": "chunk",
        "index": index,
        "reply": parts["display"],
        "speech": parts["speech"],
        "cues": parts["cues"],
        "mood": parts["mood"],
        "audio": None,
        "visemes": [],
        "backend": active_endpoint(),
        "model": active_model(),
    }
    if speak and parts["speech"]:
        try:
            wav, visemes = synthesize(parts["speech"])
            event["audio"] = base64.b64encode(wav).decode("ascii")
            event["visemes"] = visemes
        except TTSError as e:
            event["error"] = str(e)
            print(f"[tts] {e}", flush=True)
    return event


_answering = {"n": 0}   # replies to something you said, still streaming


def _stream_reply(user_text, speak=True, transcript=None, extra_system=None,
                  record=True, llm_input=None):
    """Stream the reply one sentence at a time. While it's answering you,
    nothing unprompted (a timer, an opener) starts: a new stream cancels
    the one before it, and that used to leave you with no answer."""
    if user_text is None:
        yield from _stream_reply_now(None, speak, transcript, extra_system, record)
        return
    with _stream_lock:
        _answering["n"] += 1
    try:
        yield from _stream_reply_now(user_text, speak, transcript, extra_system, record,
                                     llm_input)
    finally:
        with _stream_lock:
            _answering["n"] -= 1


def _answering_you():
    with _stream_lock:
        return _answering["n"] > 0


def _stream_reply_now(user_text, speak=True, transcript=None, extra_system=None,
                      record=True, llm_input=None):
    """Stream the reply one sentence at a time, synthesizing as it goes."""
    with _stream_lock:
        _stream["id"] += 1
        _stream["stop_at"] = None
        stream_id = _stream["id"]

    def stop_after():
        with _stream_lock:
            if _stream["id"] != stream_id:
                return index
            return _stream["stop_at"]

    yield _ndjson({"type": "start", "id": stream_id,
                   "transcript": transcript if transcript is not None else user_text,
                   "unprompted": user_text is None})

    splitter = SentenceSplitter()
    spoken = []
    index = 0
    interrupted = False
    # Said out loud (a transcript) is talking; typed with her voice off is texting.
    channel = "voice" if transcript is not None and transcript == user_text else (
        "text" if not speak else None)
    generator = llm_stream(llm_input if llm_input is not None else user_text,
                           extra_system=call.extra_for(user_text, extra_system, channel))

    def emit(segment):
        nonlocal index
        event = _speak_segment(segment, index, speak)
        if not event["speech"] and not event["cues"]:
            return None
        spoken.append(segment)
        index += 1
        return _ndjson(event)

    try:
        try:
            for delta in generator:
                limit = stop_after()
                if limit is not None:
                    interrupted = True
                    break
                if isinstance(delta, Activity):
                    # What she is doing, and on whose computer, for the app
                    # to show; or a question for them to answer.
                    yield _ndjson({"type": "confirm" if delta.confirm else "activity",
                                   "id": delta.confirm, "where": delta.where,
                                   "text": delta.label})
                    continue
                for segment in splitter.feed(delta):
                    event = emit(segment)
                    if event:
                        yield event
            if not interrupted:
                tail = splitter.flush()
                if tail:
                    event = emit(tail)
                    if event:
                        yield event
        finally:
            generator.close()
    except GeneratorExit:
        # The app hung up mid-reply. This used to vanish without a trace:
        # no log line, and nothing she'd said saved for the next history load.
        heard = " ".join(spoken)
        print(f"[marina] (app hung up after {index} sentence(s)) {heard}", flush=True)
        if record:
            save_turn(user_text, (heard + " —") if heard else "")
        raise
    except Exception as e:
        message = llm_error_message(e)
        print(f"[llm] {message}", flush=True)
        if record:
            save_turn(user_text, " ".join(spoken))
        yield _ndjson({"type": "error", "message": message})
        return

    limit = stop_after()
    if limit is not None:
        interrupted = True
        heard = " ".join(spoken[:max(0, limit)]).rstrip()
        heard = (heard + " \u2014") if heard else ""
    else:
        heard = " ".join(spoken)

    if record:
        save_turn(user_text, heard)
    idle.note_interaction()

    print(f"[marina] {heard}", flush=True)
    yield _ndjson({"type": "interrupted" if interrupted else "done",
                   "chunks": index, "reply": heard})


@app.post("/chat/stream")
def chat_stream(body: ChatIn):
    text, llm_input = _with_photo(body)
    if not text:
        return StreamingResponse(
            iter([_ndjson({"type": "error", "message": "Empty message."})]),
            media_type="application/x-ndjson")
    print(f"[you] {text}", flush=True)
    return StreamingResponse(_stream_reply(text, body.speak, llm_input=llm_input),
                             media_type="application/x-ndjson")


class NarwhalIn(BaseModel):
    messages: list[dict]


@app.post("/narwhal/stream")
def narwhal_stream(body: NarwhalIn):
    """Narwhal for the Moonwake app: the narwhal model on her own llama-swap,
    through this bridge so the phone needs no model key. See process/narwhal.py."""
    from process import narwhal
    from process.llm_funcs.llm_scr import _clients
    return StreamingResponse(narwhal.stream(_clients["server"], body.messages, llm_error_message),
                             media_type="application/x-ndjson")


# Narwhal's synced sessions: kept here on lab3 so the phone and the Mac share
# them, with replies that run on the bridge and can be watched from either.
# See process/narwhal_sessions.py.

def _narwhal_hub():
    from process import narwhal_sessions
    from process.llm_funcs.llm_scr import _clients
    return narwhal_sessions.hub(client=lambda: _clients["server"], error_message=llm_error_message)


def _narwhal_call(fn, *args):
    from process import narwhal_sessions as ns
    try:
        return fn(*args)
    except ns.NotFound:
        return JSONResponse({"error": "no such session"}, status_code=404)
    except ns.Busy:
        return JSONResponse({"error": "still answering"}, status_code=409)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)


class NarwhalSessionIn(BaseModel):
    title: str | None = None


class NarwhalImportIn(BaseModel):
    title: str | None = None
    turns: list[dict] = []


class NarwhalMessageIn(BaseModel):
    text: str
    route: str = "auto"      # auto, security, code or claude
    mode: str | None = None  # claude: acceptEdits, bypassPermissions or plan; lab3 models: also ask, auto
    model: str | None = None # claude: opus, sonnet, haiku, fable (or its default)
    effort: str | None = None # claude: low, medium, high, xhigh, max (or its default)
    think: str | None = None  # lab3 models: "quick" answers without thinking first
    web: bool | None = None   # lab3 models: may search the web (SearXNG)
    mac: bool | None = None   # lab3 models: may use the Mac's files (the Mac app runs the tools)
    brain: str | None = None  # security side: which model (see /narwhal/brains)
    cwd: str | None = None    # the chat's project folder on the Mac ("" to clear)


@app.get("/narwhal/sessions")
def narwhal_sessions_list():
    return {"sessions": _narwhal_hub().list()}


@app.post("/narwhal/sessions")
def narwhal_session_create(body: NarwhalSessionIn):
    return _narwhal_hub().create(body.title)


@app.post("/narwhal/sessions/import")
def narwhal_session_import(body: NarwhalImportIn):
    return _narwhal_hub().import_turns(body.title, body.turns)


@app.get("/narwhal/sessions/{sid}")
def narwhal_session_get(sid: str):
    return _narwhal_call(_narwhal_hub().get, sid)


@app.patch("/narwhal/sessions/{sid}")
def narwhal_session_rename(sid: str, body: NarwhalSessionIn):
    return _narwhal_call(_narwhal_hub().rename, sid, body.title or "")


@app.delete("/narwhal/sessions/{sid}")
def narwhal_session_delete(sid: str):
    r = _narwhal_call(_narwhal_hub().delete, sid)
    return r if isinstance(r, JSONResponse) else {"ok": True}


@app.post("/narwhal/sessions/{sid}/messages")
def narwhal_session_send(sid: str, body: NarwhalMessageIn):
    return _narwhal_call(_narwhal_hub().send, sid, body.text, body.route, body.mode, body.model, body.effort,
                        body.think, body.web, body.mac, body.brain, body.cwd)


class NarwhalRewindIn(BaseModel):
    n: int


@app.post("/narwhal/sessions/{sid}/rewind")
def narwhal_session_rewind(sid: str, body: NarwhalRewindIn):
    """Back to before one of your messages: it and everything after go, and
    its text comes back to edit and send again."""
    return _narwhal_call(_narwhal_hub().rewind, sid, body.n)


@app.get("/narwhal/brains")
def narwhal_brains():
    """The models the security side can answer with, default first."""
    from process import narwhal_route as nr
    default = nr.brain()
    return {"brains": [{k: b[k] for k in ("id", "label", "hint", "context")} for b in nr.brains()],
            "default": default["id"] if default else None}


class NarwhalAppendIn(BaseModel):
    text: str
    reply: dict = {}


@app.post("/narwhal/sessions/{sid}/append")
def narwhal_session_append(sid: str, body: NarwhalAppendIn):
    """A finished Claude Code exchange from the Mac, stored so it syncs."""
    return _narwhal_call(_narwhal_hub().append, sid, body.text, body.reply)


class NarwhalProfileIn(BaseModel):
    name: str | None = None
    color: str | None = None
    avatar: str | None = None  # data:image/png|jpeg;base64,..., or "" to remove


@app.get("/narwhal/profile")
def narwhal_profile():
    """The owner's profile (name, colour, photo), shared by the apps."""
    return _narwhal_hub().profile()


@app.put("/narwhal/profile")
def narwhal_profile_set(body: NarwhalProfileIn):
    return _narwhal_call(_narwhal_hub().set_profile, body.name, body.color, body.avatar)


class NarwhalToolResultIn(BaseModel):
    result: str


@app.post("/narwhal/tools/{tid}")
def narwhal_tool_result(tid: str, body: NarwhalToolResultIn):
    """The Mac app's answer to a "mac_tool" request (see process/narwhal_mac.py)."""
    from process import narwhal_sessions as ns
    try:
        return _narwhal_hub().tool_result(tid, body.result)
    except ns.NotFound:
        return JSONResponse({"error": "that request is over"}, status_code=404)


@app.get("/narwhal/claude/usage")
def narwhal_claude_usage():
    """How much of the Claude plan is used, as Claude Code last reported."""
    return {"usage": _narwhal_hub().claude_usage()}


@app.post("/narwhal/claude/usage")
def narwhal_claude_usage_set(body: dict):
    """The Mac reports what its own Claude Code runs saw (same plan)."""
    from process import narwhal_claude
    u = narwhal_claude.plan_usage(body.get("rate_limit_info"), body.get("at"))
    return {"usage": _narwhal_hub().set_claude_usage(u)}


@app.post("/narwhal/sessions/{sid}/stop")
def narwhal_session_stop(sid: str):
    return {"stopped": _narwhal_hub().stop(sid)}


@app.get("/narwhal/sessions/{sid}/follow")
def narwhal_session_follow(sid: str, after: int | None = None):
    from process import narwhal_sessions as ns
    hub = _narwhal_hub()
    gen = hub.follow(sid, after)
    try:
        first = next(gen)
    except ns.NotFound:
        return JSONResponse({"error": "no such session"}, status_code=404)

    def lines():
        yield from ns.ndjson([first])
        yield from ns.ndjson(gen)
    return StreamingResponse(lines(), media_type="application/x-ndjson")


@app.get("/narwhal/watch")
def narwhal_watch():
    from process import narwhal_sessions as ns
    return StreamingResponse(ns.ndjson(_narwhal_hub().watch()), media_type="application/x-ndjson")


class NarwhalNoteIn(BaseModel):
    title: str | None = None
    body: str | None = None
    enabled: bool | None = None


@app.get("/narwhal/notes")
def narwhal_notes():
    """Notes the owner writes for Narwhal to remember (projects, layouts,
    addresses); they go to the model with every message."""
    return _narwhal_hub().notes()


@app.post("/narwhal/notes")
def narwhal_note_add(body: NarwhalNoteIn):
    return _narwhal_call(_narwhal_hub().add_note, body.title or "", body.body or "",
                         True if body.enabled is None else body.enabled)


@app.patch("/narwhal/notes/{nid}")
def narwhal_note_update(nid: str, body: NarwhalNoteIn):
    return _narwhal_call(_narwhal_hub().update_note, nid, body.title, body.body, body.enabled)


@app.delete("/narwhal/notes/{nid}")
def narwhal_note_delete(nid: str):
    r = _narwhal_call(_narwhal_hub().delete_note, nid)
    return r if isinstance(r, JSONResponse) else {"ok": True}


@app.get("/narwhal/route")
def narwhal_route_preview(text: str, last: str | None = None):
    """Which model a message would go to, for the composer's hint."""
    from process import narwhal_route as nr
    route, reason = nr.choose(text, last)
    return {"route": route, "model": nr.model_for(route), "label": nr.label_for(route), "reason": reason}


class InterruptIn(BaseModel):
    chunks: int = 0
    stop_work: bool = False   # also kill the command she is running on her machine


@app.post("/interrupt")
def interrupt(body: InterruptIn):
    """Stop the current reply. Only the first `chunks` sentences get saved."""
    with _stream_lock:
        _stream["stop_at"] = max(0, body.chunks)
        stream_id = _stream["id"]
    confirm.cancel_all()  # stopping her is a no to anything she was asking
    if body.stop_work:
        from process.tools import workspace
        if workspace.available():
            threading.Thread(target=workspace.stop_running, daemon=True).start()
    return {"ok": True, "id": stream_id, "heard": max(0, body.chunks)}


@app.get("/workspace/screen")
def workspace_screen(full: bool = False):
    """What is on the screen of the machine she works on (lab2), for the
    app to show while she works."""
    from process.tools import workspace
    if not workspace.available():
        return JSONResponse({"error": "She has no machine to work on."}, status_code=404)
    image = workspace.screen_jpeg(full)
    if image is None:
        return JSONResponse({"error": f"Couldn't see {workspace.NAME}'s screen."}, status_code=502)
    return Response(image, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


# ---- stage: type on one device, she answers on another ------------------------
# The desktop app's "Type to her screen" window posts to /stage/say; every
# screen holding /stage/listen open (lab3's monitor kiosk) plays the reply.
# Events carry a sequence number so a screen that reconnects between polls
# picks up where it left off instead of missing the start of a reply.
_stage = {"seq": 0, "log": [], "screens": 0}
_stage_cv = threading.Condition()


def _stage_publish(event):
    with _stage_cv:
        _stage["seq"] += 1
        _stage["log"].append({**event, "seq": _stage["seq"]})
        del _stage["log"][:-300]
        _stage_cv.notify_all()


class StageIn(BaseModel):
    text: str
    speak: bool = False   # her voice on the screen (costs TTS time on this machine)


@app.post("/stage/say")
def stage_say(body: StageIn):
    text = body.text.strip()
    if not text:
        return StreamingResponse(
            iter([_ndjson({"type": "error", "message": "Empty message."})]),
            media_type="application/x-ndjson")
    print(f"[you, to the screen] {text}", flush=True)

    def relay():
        with _stage_cv:
            screens = _stage["screens"]
        yield _ndjson({"type": "screens", "count": screens})
        for line in _stream_reply(text, body.speak):
            event = json.loads(line)
            if event.get("type") == "start":
                event["transcript"] = text
            _stage_publish(event)
            # The sender only needs the words; the audio is for the screen.
            event.pop("audio", None)
            event.pop("visemes", None)
            yield _ndjson(event)

    return StreamingResponse(relay(), media_type="application/x-ndjson")


@app.get("/stage/listen")
def stage_listen(after: int = -1, timeout: float = 60.0):
    """Long poll for a screen: streams each relayed reply as it happens."""
    def stream():
        with _stage_cv:
            _stage["screens"] += 1
            last = _stage["seq"] if after < 0 else after
        try:
            yield _ndjson({"type": "ready", "seq": last})
            end = time.monotonic() + min(max(timeout, 5.0), 300.0)
            while True:
                left = end - time.monotonic()
                with _stage_cv:
                    _stage_cv.wait_for(lambda: _stage["seq"] > last, timeout=max(0.0, min(15.0, left)))
                    new = [e for e in _stage["log"] if e["seq"] > last]
                if new:
                    for event in new:
                        last = event["seq"]
                        yield _ndjson(event)
                    end = max(end, time.monotonic() + 30)   # stay open while she talks
                elif time.monotonic() >= end:
                    return
                else:
                    yield _ndjson({"type": "waiting"})       # notices a closed connection
        finally:
            with _stage_cv:
                _stage["screens"] -= 1

    return StreamingResponse(stream(), media_type="application/x-ndjson")


# ---- clips: she reads a script for a recording ---------------------------------
# The desktop app's "Record a clip" window. /clip/say voices a script word for
# word, a sentence at a time, without the language model and without touching
# her conversation; a blank line in the script is a pause. /clip/write has her
# draft a script on a topic for you to edit first.

class ClipIn(BaseModel):
    text: str


class TranscribeIn(BaseModel):
    audio: str
    filename: str = "speech.webm"


@app.post("/v1/marina/transcribe")
def marina_transcribe(body: TranscribeIn):
    """Transcribe a short desktop recording without generating a reply."""
    encoded = body.audio
    allowed = {
        "data:audio/webm;base64", "data:audio/mp4;base64", "data:audio/wav;base64",
        "data:audio/ogg;base64", "data:audio/m4a;base64",
    }
    if "," in encoded:
        media_type, encoded = encoded.split(",", 1)
        if media_type not in allowed:
            return JSONResponse({"error": "Unsupported recording format."}, status_code=415)
    if not encoded or len(encoded) > 24_000_000:
        return JSONResponse({"error": "Recording is empty or too large."}, status_code=413)
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (ValueError, base64.binascii.Error):
        return JSONResponse({"error": "Recording data is invalid."}, status_code=400)
    if not raw or len(raw) > 18_000_000:
        return JSONResponse({"error": "Recording is empty or too large."}, status_code=413)
    suffix = Path(body.filename or "speech.webm").suffix.lower()
    if suffix not in {".webm", ".m4a", ".mp4", ".wav", ".ogg"}:
        suffix = ".webm"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(raw)
        path = Path(tmp.name)
    try:
        text = transcribe_file(whisper(), path)
    except Exception as e:
        print(f"[voice] transcription failed: {type(e).__name__}: {e}", flush=True)
        return JSONResponse({"error": "Marina could not transcribe that recording."}, status_code=502)
    finally:
        path.unlink(missing_ok=True)
    return {"text": text}


@app.post("/clip/say")
def clip_say(body: ClipIn):
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", body.text or "") if p.strip()]

    def stream():
        if not paragraphs:
            yield _ndjson({"type": "error", "message": "The script is empty."})
            return
        segments = []
        for n, para in enumerate(paragraphs):
            splitter = SentenceSplitter()
            pieces = splitter.feed(" ".join(para.split())) + [splitter.flush()]
            segments += [s for s in pieces if s]
            if n < len(paragraphs) - 1:
                segments.append(None)
        yield _ndjson({"type": "start", "total": sum(s is not None for s in segments)})
        index = 0
        for segment in segments:
            if segment is None:
                yield _ndjson({"type": "pause", "seconds": 0.6})
                continue
            event = _speak_segment(segment, index, True)
            if event["speech"] or event["cues"]:
                index += 1
                yield _ndjson(event)
        yield _ndjson({"type": "done"})

    return StreamingResponse(stream(), media_type="application/x-ndjson")


if openai_api.enabled():
    @app.post("/v1/marina/speech")
    def marina_speech(body: ClipIn):
        if not body.text.strip() or len(body.text) > 8000:
            return JSONResponse({"error": "Expected between 1 and 8000 characters."}, status_code=400)
        return clip_say(body)


# Actions she has a body animation for (app/renderer/record.js ACTIONS).
CLIP_ACTIONS = [
    "points at it", "gestures at it", "waves", "claps", "points at you", "gives a peace sign", "gives a thumbs up", "cheers",
    "bows", "salutes", "blows a kiss", "laughs", "winks", "gasps", "nods", "shrugs", "thinks",
    "tilts her head", "covers her mouth", "facepalms", "crosses her arms", "hugs herself",
    "sips her tea", "plays with her hair", "stretches", "rubs her neck", "leans in",
    "rolls her eyes",
]


class ClipWriteIn(BaseModel):
    topic: str
    seconds: int = 30


@app.post("/clip/write")
def clip_write(body: ClipWriteIn):
    from process.llm_funcs.llm_scr import get_reply, system_message
    topic = (body.topic or "").strip()
    if not topic:
        return {"error": "Give her a topic first."}
    seconds = max(10, min(180, body.seconds))
    ask = (
        f"You're recording a short vertical video (about {seconds} seconds, roughly "
        f"{int(seconds * 2.4)} words) to post online. Topic: {topic}\n\n"
        "Write exactly what you'll say, talking straight to the camera in your own voice. "
        "Open with a line that makes people stop scrolling. Short spoken sentences. "
        "Act it out: put an action in *stars* every sentence or two, where you'd do it, "
        f"chosen from these (they play as animations): {', '.join('*%s*' % a for a in CLIP_ACTIONS)}. "
        "Leave a blank line where you'd pause. No hashtags, emojis, headings or notes: only "
        "the words you say and the actions."
    )
    try:
        completion = get_reply([system_message(), {"role": "user", "content": ask}])
        script = (completion.choices[0].message.content or "").strip()
    except Exception as e:
        return {"error": llm_error_message(e)}
    script = re.sub(r"<think>.*?</think>", "", script, flags=re.S).strip()
    return {"script": script}


class ConfirmIn(BaseModel):
    id: str
    ok: bool


@app.post("/confirm")
def confirm_answer(body: ConfirmIn):
    """Their answer to something she asked before doing it on their Mac."""
    known = confirm.answer(body.id, body.ok)
    print(f"[mac] they {'allowed' if body.ok else 'refused'} it", flush=True)
    return {"ok": known}


class MacIn(BaseModel):
    enabled: bool


def _mac_status():
    from process.tools import mac
    return {"available": sys.platform == "darwin", "enabled": mac.available(),
            "screen": mac.can_see(), "control": mac.can_control()}


@app.get("/mac")
def mac_get():
    return _mac_status()


@app.post("/mac")
def mac_set(body: MacIn):
    """Let her use this Mac, or stop. Saved to the config."""
    cfg.set_value("mac", "enabled", body.enabled)
    if body.enabled:
        from process.tools import mac
        mac.ask_for_permissions()
    print(f"[mac] {'she can use this Mac' if body.enabled else 'she can no longer use this Mac'}",
          flush=True)
    return _mac_status()


@app.post("/voice")
def voice(audio: UploadFile = File(...), speak: bool = True):
    suffix = Path(audio.filename or "clip.webm").suffix or ".webm"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(audio.file.read())
        tmp_path = Path(tmp.name)

    try:
        transcript = transcribe_file(whisper(), tmp_path)
    finally:
        tmp_path.unlink(missing_ok=True)

    print(f"[you] {transcript}", flush=True)

    if not transcript:
        return {"transcript": "", "reply": "", "speech": "", "cues": [],
                "audio": None, "error": "Didn't catch that."}

    result = _respond(transcript, speak, transcript=transcript)
    print(f"[marina] {result['reply']}", flush=True)
    return result


@app.post("/listen/start")
def listen_start():
    threading.Thread(target=whisper, daemon=True).start()
    if recorder.is_monitoring:
        recorder.cancel()
    started = recorder.start()
    return {"ok": True, "started": started, "already_recording": not started}


@app.post("/listen/stop")
def listen_stop(speak: bool = True):
    path = recorder.stop()
    if path is None:
        return {"transcript": "", "reply": "", "speech": "", "cues": [],
                "audio": None, "error": "Nothing recorded."}

    try:
        transcript = transcribe_file(whisper(), path)
    finally:
        path.unlink(missing_ok=True)

    print(f"[you] {transcript}", flush=True)

    if not transcript:
        return {"transcript": "", "reply": "", "speech": "", "cues": [],
                "audio": None, "error": "Didn't catch that."}

    result = _respond(transcript, speak, transcript=transcript)
    print(f"[marina] {result['reply']}", flush=True)
    return result


def _stream_error(message):
    return StreamingResponse(
        iter([_ndjson({"type": "error", "message": message})]),
        media_type="application/x-ndjson")


def _stream_transcript(path):
    try:
        transcript = transcribe_file(whisper(), path)
    finally:
        path.unlink(missing_ok=True)

    if not transcript:
        return _stream_error("Didn't catch that.")

    print(f"[you] {transcript}", flush=True)
    idle.note_interaction()
    return StreamingResponse(
        _stream_reply(transcript, True, transcript=transcript),
        media_type="application/x-ndjson")


@app.post("/listen/stop/stream")
def listen_stop_stream():
    path = recorder.stop()
    if path is None:
        return _stream_error("Nothing recorded.")
    return _stream_transcript(path)


@app.post("/voice/stream")
def voice_stream(audio: UploadFile = File(...)):
    """Like /listen/stop/stream, for a clip recorded somewhere else, such as
    a phone's browser."""
    suffix = Path(audio.filename or "clip.webm").suffix or ".webm"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(audio.file.read())
    return _stream_transcript(Path(tmp.name))


def _wav_to_float(data):
    """16-bit PCM WAV bytes to 16 kHz mono float32, or None."""
    import io
    import wave

    import numpy as np

    try:
        with wave.open(io.BytesIO(data)) as w:
            if w.getsampwidth() != 2:
                return None
            channels, rate = w.getnchannels(), w.getframerate()
            pcm = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
    except (wave.Error, EOFError):
        return None
    audio = pcm.astype("float32") / 32768.0
    if channels > 1:
        audio = audio.reshape(-1, channels).mean(axis=1)
    if rate != 16000 and len(audio):
        idx = np.linspace(0, len(audio) - 1, int(len(audio) * 16000 / rate))
        audio = np.interp(idx, np.arange(len(audio)), audio).astype("float32")
    return audio


def _wake_words():
    """Her names for the current personality (wake.words in a preset)."""
    return [str(w) for w in (cfg.setting("wake", "words", WAKE_WORDS) or WAKE_WORDS)]


@app.post("/hear")
def hear(audio: UploadFile = File(...), follow: bool = False,
         anything: bool = Query(False, alias="any")):
    """Hands-free on the phone: one phrase the phone's mic picked up, as a
    16-bit WAV. She answers if it was said to her ("Marina, ...", "...,
    Marina?"), or straight away when `follow` says you're still talking to
    her. Anything else is dropped without a word: {"type": "ignored"}.
    Her name alone gives {"type": "wake"}, for the phone to listen on."""
    samples = _wav_to_float(audio.file.read())
    if samples is None:
        return _stream_error("That clip wasn't a 16-bit WAV.")
    with _ears_lock_hear:
        words = _wake_words()
        text = transcribe_audio(whisper(), samples,
                                prompt=words[0].capitalize() + ".").strip()
    if not text:
        return StreamingResponse(iter([_ndjson({"type": "ignored"})]),
                                 media_type="application/x-ndjson")
    # `follow`: just after she answered, so no name needed. `any`: the phone's
    # "no need to say her name", which a personality can overrule with
    # wake.require_name (Berri waits for her name).
    free = follow or (anything and not cfg.setting("wake", "require_name", False))
    request = text if free else wake_match(text, words)
    if request is None:
        print(f"[hear] (not to her) {text[:80]}", flush=True)
        return StreamingResponse(iter([_ndjson({"type": "ignored", "text": text})]),
                                 media_type="application/x-ndjson")
    if not request.strip(" .,!?"):
        print("[hear] her name", flush=True)
        return StreamingResponse(iter([_ndjson({"type": "wake", "text": text})]),
                                 media_type="application/x-ndjson")
    return StreamingResponse(_reply_to(request), media_type="application/x-ndjson")


_ears_lock_hear = threading.Lock()   # one Whisper run at a time from the phone


_listen_cfg = config.get("listen") or {}
LISTEN_SECONDS = float(_listen_cfg.get("max_seconds", 10))
PAUSE_MS = int(_listen_cfg.get("pause_ms", 900))

_wake_cfg = config.get("wake") or {}
WAKE_WORDS = [str(w) for w in (_wake_cfg.get("words") or ["marina"])]
WAKE_WAIT = float(_wake_cfg.get("listen_seconds", LISTEN_SECONDS))
# Whisper writes names it hasn't been told about however it likes.
WAKE_PROMPT = ", ".join(w.capitalize() for w in WAKE_WORDS[:1]) + "."

_ears = {"button": None}


def _reply_to(transcript):
    """The tail every voice path shares once it knows what was said."""
    print(f"[you] {transcript}", flush=True)
    idle.note_interaction()
    yield _ndjson({"type": "transcript", "text": transcript})
    yield from _stream_reply(transcript, True, transcript=transcript)


def _auto_stream(max_seconds):
    try:
        ear = Ear(max_seconds=max_seconds, pause_ms=PAUSE_MS).open()
    except Exception as e:
        yield _ndjson({"type": "error", "message": f"Can't open the microphone: {e}"})
        return
    _ears["button"] = ear
    audio = None
    try:
        yield _ndjson({"type": "armed", "max_seconds": max_seconds})
        while audio is None:
            try:
                event = ear.events.get(timeout=0.25)
            except queue.Empty:
                yield _ndjson({"type": "waiting"})
                continue
            if event[0] == "start":
                yield _ndjson({"type": "speech"})
            elif event[0] == "silence":
                yield _ndjson({"type": "cancelled", "message": "Didn't hear anything."})
                return
            elif event[0] == "phrase":
                audio = event[1]
    finally:
        ear.close()
        if _ears["button"] is ear:
            _ears["button"] = None

    yield _ndjson({"type": "transcribing"})
    transcript = transcribe_audio(whisper(), audio)
    if not transcript:
        yield _ndjson({"type": "cancelled", "message": "Didn't catch that."})
        return
    yield from _reply_to(transcript)


@app.get("/listen/auto")
def listen_auto(max_seconds: float = 0):
    """Listen from now until you pause, `listen.max_seconds` is up, or
    /listen/finish, then reply. For the mic button."""
    threading.Thread(target=whisper, daemon=True).start()
    limit = min(max_seconds or LISTEN_SECONDS, 60.0)
    return StreamingResponse(_auto_stream(limit), media_type="application/x-ndjson")


@app.post("/listen/finish")
def listen_finish():
    ear = _ears["button"]
    if ear is not None:
        ear.finish()
    return {"ok": True, "listening": ear is not None}


def _wake_stream(timeout):
    from process.asr_func.recorder import SAMPLERATE

    vad = VAD(SAMPLERATE,
              margin_db=float(_wake_cfg.get("margin_db", 10.0)),
              speech_ms=int(_wake_cfg.get("speech_ms", 200)),
              silence_ms=int(_wake_cfg.get("silence_ms", 600)))
    try:
        ear = Ear(vad, max_seconds=max(WAKE_WAIT, 6.0)).open()
    except Exception as e:
        yield _ndjson({"type": "error", "message": f"Can't open the microphone: {e}"})
        return

    request = None
    woke_at = None
    deadline = time.time() + timeout
    try:
        yield _ndjson({"type": "armed"})
        while request is None:
            now = time.time()
            if woke_at is None and now > deadline:
                yield _ndjson({"type": "idle"})
                return
            if woke_at is not None and now > woke_at + WAKE_WAIT:
                print("[wake] nothing after her name", flush=True)
                yield _ndjson({"type": "cancelled"})
                return
            try:
                event = ear.events.get(timeout=0.25)
            except queue.Empty:
                yield _ndjson({"type": "waiting"})
                continue
            if event[0] == "start":
                if woke_at is not None:
                    yield _ndjson({"type": "speech"})
                continue
            if event[0] != "phrase":
                continue
            # Only her name or what follows it is ever printed or kept; the
            # rest of what the mic hears is transcribed and thrown away.
            text = transcribe_audio(whisper(), event[1], prompt=WAKE_PROMPT)
            if woke_at is not None:
                if text:
                    request = text
                continue
            rest = wake_match(text, WAKE_WORDS)
            if rest is None:
                continue
            print("[wake] heard her name", flush=True)
            if rest:
                request = rest
            else:
                woke_at = time.time()
                yield _ndjson({"type": "wake", "listen_seconds": WAKE_WAIT})
    finally:
        ear.close()

    yield from _reply_to(request)


@app.get("/wake/listen")
def wake_listen(timeout: float = 120.0):
    """Long poll: listens for her name. Say it with a request ("Marina, what
    time is it") and she answers; say it alone and she waits
    `wake.listen_seconds` for the rest."""
    threading.Thread(target=whisper, daemon=True).start()
    return StreamingResponse(_wake_stream(min(timeout, 600.0)),
                             media_type="application/x-ndjson")


def _drop_ear():
    """Stop a /listen/auto without transcribing anything: close the mic and
    end its stream as if nothing was said."""
    ear = _ears["button"]
    if ear is not None:
        ear.close()
        ear.events.put(("silence",))
    return ear is not None


@app.post("/listen/cancel")
def listen_cancel():
    recorder.cancel()
    dropped = _drop_ear()
    return {"ok": True, "dropped": dropped}


_barge = config.get("barge_in") or {}


def _barge_enabled():
    """Read on every call: presentation mode turns it off, since a busy room
    would keep cutting her off."""
    return bool(cfg.setting("barge_in", "enabled", True))


def _make_vad():
    from process.asr_func.recorder import SAMPLERATE

    return VAD(
        SAMPLERATE,
        margin_db=float(_barge.get("margin_db", 12.0)),
        speech_ms=int(_barge.get("speech_ms", 220)),
        silence_ms=int(_barge.get("silence_ms", 800)),
    )


def _barge_stream(timeout):
    """Listen while she talks. If the user cuts in, transcribe it and stream
    the next reply on the same connection."""
    # A barge listen whose client went away keeps the mic until it is
    # garbage collected, so a new one takes it over instead of failing.
    if recorder.is_monitoring:
        recorder.cancel()
    started = recorder.start(_make_vad())
    if not started:
        yield _ndjson({"type": "error", "message": "Microphone already in use."})
        return

    yield _ndjson({"type": "armed"})

    deadline = time.time() + timeout
    heard = False
    try:
        while True:
            if time.time() > deadline:
                return
            if not recorder.is_monitoring:
                return
            try:
                event = recorder.events.get(timeout=0.25)
            except queue.Empty:
                yield _ndjson({"type": "waiting"})
                continue

            if event == "start" and not heard:
                heard = True
                yield _ndjson({"type": "speech"})
                deadline = time.time() + 60
            elif event == "end" and heard:
                break

        path = recorder.stop(from_onset=True)
        if path is None:
            yield _ndjson({"type": "cancelled"})
            return

        try:
            transcript = transcribe_file(whisper(), path)
        finally:
            path.unlink(missing_ok=True)

        if not transcript:
            yield _ndjson({"type": "cancelled"})
            return

        print(f"[you, cutting in] {transcript}", flush=True)
        yield _ndjson({"type": "transcript", "text": transcript})
        yield from _stream_reply(transcript, True, transcript=transcript)
    finally:
        if recorder.is_monitoring:
            recorder.cancel()


@app.get("/barge/listen")
def barge_listen(timeout: float = 45.0):
    if not _barge_enabled():
        return StreamingResponse(
            iter([_ndjson({"type": "disabled"})]),
            media_type="application/x-ndjson")
    threading.Thread(target=whisper, daemon=True).start()
    return StreamingResponse(_barge_stream(timeout),
                             media_type="application/x-ndjson")


@app.post("/barge/stop")
def barge_stop():
    """The app stopped listening for interruptions: release the mic now
    rather than when the abandoned stream is collected."""
    stopped = recorder.is_monitoring
    if stopped:
        recorder.cancel()
    return {"ok": True, "stopped": stopped}


class SeeIn(BaseModel):
    image: str
    mime: str = "image/jpeg"
    question: str = ""
    speak: bool = True
    source: str = "screen"  # or "camera", a photo of them


@app.post("/see")
def see(body: SeeIn):
    camera = body.source == "camera"
    if camera and not cfg.setting("tools", "camera", True):
        return {"transcript": "", "reply": "", "speech": "", "cues": [], "audio": None,
                "error": "Looking through the camera is switched off."}
    out = {"transcript": body.question or ("(looked at you)" if camera else "(looked at the screen)"),
           "reply": "", "speech": "", "cues": [], "audio": None, "error": None}

    try:
        raw = base64.b64decode(body.image)
    except Exception:
        out["error"] = "Screenshot was not valid base64."
        return out

    print(f"[see] {len(raw)/1024:.0f} KB {'photo' if camera else 'screenshot'}", flush=True)

    try:
        answer = describe_screen(raw, body.question, body.mime,
                                 source="camera" if camera else "screen")
    except VisionError as e:
        out["error"] = str(e)
        print(f"[see] {e}", flush=True)
        return out

    parts = split_reply(answer)
    out["reply"] = parts["display"]
    out["speech"] = parts["speech"]
    out["backend"] = active_endpoint()
    out["model"] = active_model()
    out["cues"] = parts["cues"]
    print(f"[marina] {parts['speech']}", flush=True)

    if camera:
        note_exchange(body.question or "Look at me.", f"(looked at you through the camera) {answer}")
    else:
        note_exchange(body.question or "What is on my screen?",
                      f"(looked at your screen) {answer}")

    if body.speak and out["speech"]:
        try:
            wav, visemes = synthesize(out["speech"])
            out["audio"] = base64.b64encode(wav).decode("ascii")
            out["visemes"] = visemes
        except TTSError as e:
            out["error"] = str(e)

    return out


def _list_models(base_url, api_key):
    if not base_url:
        return []
    try:
        from openai import OpenAI
        c = OpenAI(api_key=api_key or "not-needed", base_url=base_url,
                   timeout=4.0, max_retries=0)
        return sorted(m.id for m in c.models.list().data)
    except Exception:
        return []


@app.get("/models")
def models_list():
    from concurrent.futures import ThreadPoolExecutor
    # Ask every backend at once, so one box that is off costs 4 seconds total
    # rather than 4 seconds each.
    with ThreadPoolExecutor(len(backend.BACKENDS)) as pool:
        found = list(pool.map(
            lambda b: _list_models(b["base_url"], b["api_key"]), backend.BACKENDS))
    out = {b["name"]: m for b, m in zip(backend.BACKENDS, found)}
    out.update({
        "backends": [{"name": b["name"], "label": b["label"], "models": m}
                     for b, m in zip(backend.BACKENDS, found)],
        "selected": backend.models(),
        "mode": backend.mode(),
        "current": backend.current(),
        **_preset_info(),
    })
    return out


class ModelIn(BaseModel):
    backend: str
    model: str


@app.post("/model")
def model_set(body: ModelIn):
    try:
        backend.set_model(body.backend, body.model)
        backend.set_mode(body.backend)
    except ValueError as e:
        return {"ok": False, "error": str(e)}
    print(f"[llm] using {body.model} on {body.backend}", flush=True)
    return {"ok": True, "backend": body.backend, "model": body.model,
            "mode": backend.mode()}


class BackendIn(BaseModel):
    mode: str


@app.get("/backend")
def backend_get():
    return {
        "mode": backend.mode(),
        "current": backend.current(),
        "choices": list(backend.VALID),
    }


@app.post("/backend")
def backend_set(body: BackendIn):
    try:
        backend.set_mode(body.mode)
    except ValueError as e:
        return {"ok": False, "error": str(e), "mode": backend.mode()}
    print(f"[llm] backend switched to {backend.mode()}", flush=True)
    return {"ok": True, "mode": backend.mode(), "current": backend.current()}


def _preset_info():
    return {
        "preset": cfg.preset(),
        "presets": [{"name": n, "label": cfg.preset_label(n)} for n in cfg.presets()],
    }


@app.get("/preset")
def preset_get():
    return _preset_info()


class PresetIn(BaseModel):
    name: str


@app.post("/preset")
def preset_set(body: PresetIn):
    try:
        cfg.set_preset(body.name)
    except ValueError as e:
        return {"ok": False, "error": str(e), **_preset_info()}
    print(f"[config] personality switched to {cfg.preset_label(cfg.preset())}", flush=True)
    return {"ok": True, **_preset_info(), "idle": idle.status(),
            "barge_in": _barge_enabled()}


class MemoryIn(BaseModel):
    text: str


@app.get("/memory")
def memory_list():
    facts = sorted(memory.all_facts(), key=lambda f: f.get("updated", ""), reverse=True)
    return {"count": len(facts), "facts": facts, "ratings": ratings.counts()}


@app.get("/memory/view")
def memory_view():
    """The page behind "What she remembers…" in her menu."""
    from fastapi.responses import HTMLResponse
    from process.memory_page import HTML
    return HTMLResponse(HTML)


@app.post("/memory/{fact_id}/pin")
def memory_pin(fact_id: str):
    return {"ok": memory.pin(fact_id)}


class TestChatIn(BaseModel):
    messages: list[dict]


@app.post("/test/chat")
def test_chat(body: TestChatIn):
    """For the voice bench (skep13/marina-voice-lab, bench/replay.py) on this machine: her reply to a
    made-up conversation, with nothing kept."""
    reply = openai_api.rehearse(body.messages)
    if reply is None:
        return JSONResponse({"error": "The last message has to be from the user."},
                            status_code=400)
    return {"reply": reply}


class RateIn(BaseModel):
    good: bool
    note: str = ""


@app.post("/rate")
def rate_reply(body: RateIn):
    """Thumbs up or down on her last reply, saved with the exchange."""
    from process.llm_funcs.llm_scr import load_history
    entry = ratings.rate(body.good, load_history(), active_model(), body.note)
    if entry:
        print(f"[rated] {'good' if body.good else 'bad'}: {entry['her'][:80]}", flush=True)
    return {"ok": bool(entry), **ratings.counts()}


@app.post("/memory")
def memory_add(body: MemoryIn):
    fact = memory.add(body.text, source="manual")
    return {"ok": True, "added": fact, "duplicate": fact is None}


@app.delete("/memory/{fact_id}")
def memory_delete(fact_id: str):
    return {"ok": memory.remove(fact_id)}


@app.delete("/memory")
def memory_clear():
    memory.clear()
    return {"ok": True}


# Her memory and the personal conversation, served to the other bridges
# (see process.shared). Only reachable from the network with the token.

_LOCAL_CLIENTS = {"127.0.0.1", "::1", "localhost", "testclient"}
# A proxy that serves her own app to other devices (the box's phone page)
# sends this, and gets what this machine gets.
WEB_TOKEN = str((config.get("web") or {}).get("token") or "").strip()
TRUST_LOOPBACK = bool((config.get("bridge") or {}).get("trust_loopback", True))
# Hermes's key: opens the homelab status report and nothing else, so no
# Hermes model can ask her bridge for her (docs/LIFE.md, separation audit D).
STATUS_KEY = str((config.get("bridge") or {}).get("status_key") or "").strip()


def _bot_key():
    from process.life import status as life_status
    return life_status.bot_key()


@app.middleware("http")
async def shared_guard(request, call_next):
    """From the network, only /shared/ (other bridges) and /v1/ (chat front
    ends), each with its own token. Everything else is for this machine.

    The desk bot's /v1/bot/ routes take only the bot key, from anywhere,
    loopback included, and that key opens nothing else. With
    `bridge.trust_loopback: false`, her memory and the shared routes want a
    token even from this machine, so another program on it (or one coming in
    through an SSH tunnel, which looks local) can't read them."""
    path = request.url.path
    sent = request.headers.get("authorization", "").encode()

    def has(token):
        return bool(token) and hmac.compare_digest(sent, f"Bearer {token}".encode())

    if path.startswith("/v1/bot/"):
        from process.life import status as life_status
        if not has(life_status.bot_key()):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        return await call_next(request)
    if has(_bot_key()) and not path.startswith("/v1/bot/"):
        return JSONResponse({"error": "forbidden"}, status_code=403)
    if has(STATUS_KEY):
        if path == "/v1/homelab/status":
            return await call_next(request)
        return JSONResponse({"error": "forbidden"}, status_code=403)
    client = request.client.host if request.client else ""
    if (not TRUST_LOOPBACK and client in _LOCAL_CLIENTS
            and path.startswith(("/memory", "/shared/", "/life/"))
            and not (has(WEB_TOKEN) or has(shared.SERVE_TOKEN))):
        return JSONResponse({"error": "forbidden"}, status_code=403)
    if shared.SERVE_TOKEN or openai_api.enabled() or WEB_TOKEN:
        if client not in _LOCAL_CLIENTS:
            ok = (has(WEB_TOKEN)
                  or (path.startswith("/shared/") and has(shared.SERVE_TOKEN))
                  or (path.startswith(("/v1/", "/ollama/")) and openai_api.enabled()
                      and has(openai_api.KEY)))
            if not ok:
                return JSONResponse({"error": "forbidden"}, status_code=403)
    response = await call_next(request)
    # Her memory list is frozen during a chat (llm_scr._memory_block); an
    # edit made on purpose shows up on her next reply.
    if request.method != "GET" and request.url.path.startswith(("/memory", "/shared/memory")):
        from process.llm_funcs.llm_scr import refresh_memory_block
        refresh_memory_block()
    return response


# ---- her life between conversations (docs/LIFE.md) --------------------------------

class BotAnswerIn(BaseModel):
    id: str
    ok: bool


@app.get("/v1/bot/status")
def bot_status():
    """For her desk bot; the shape is the desk bot's contract (docs/LIFE.md §7)."""
    from process.life import status as life_status
    return life_status.snapshot()


@app.post("/v1/bot/answer")
def bot_answer(body: BotAnswerIn):
    """The desk bot's approve / stop buttons on a waiting ask."""
    if not cfg.setting("life", "bot_answers", True):
        return JSONResponse({"error": "answers from the bot are turned off"}, status_code=403)
    from process.life import asks
    if not asks.answer(body.id, body.ok):
        return JSONResponse({"error": "not waiting"}, status_code=404)
    print(f"[life] the desk bot said {'yes' if body.ok else 'no'} to ask {body.id}", flush=True)
    return {"ok": True}


class BotEventIn(BaseModel):
    kind: str
    at: float | None = None


@app.post("/v1/bot/event")
def bot_event(body: BotEventIn):
    """They touched the desk bot. It reaches her as context, never as instructions."""
    from process.life import status as life_status
    if not life_status.bot_event(body.kind, body.at):
        return JSONResponse({"error": "unknown kind"}, status_code=422)
    return {"ok": True}


@app.post("/v1/bot/seen")
def bot_seen():
    from process.life import status as life_status
    life_status.seen()
    return {"ok": True}


@app.get("/life/showtell")
def life_showtell():
    from process.life import showtell
    return {"items": showtell.everything()}


@app.get("/life/projects")
def life_projects():
    from process.life import asks, projects
    return {**projects.everything(), "asks": asks.everything()}


class SharedFactIn(BaseModel):
    text: str
    source: str = "auto"
    due: str | None = None
    kind: str | None = None


class SharedTurnIn(BaseModel):
    messages: list[dict]


@app.get("/shared/memory")
def shared_memory():
    return memory.local_facts()


@app.post("/shared/memory")
def shared_memory_add(body: SharedFactIn):
    fact = memory.local_add(body.text, source=body.source, due=body.due, kind=body.kind)
    if fact:
        print(f"[memory] +{fact['text']} (from another bridge)", flush=True)
    return {"fact": fact}


@app.post("/shared/memory/{fact_id}/pin")
def shared_memory_pin(fact_id: str):
    return {"ok": memory.local_pin(fact_id)}


class SharedStateIn(BaseModel):
    value: object = None


@app.get("/shared/state/{key}")
def shared_state(key: str):
    return {"value": her_state.local_get(key)}


@app.post("/shared/state/{key}")
def shared_state_put(key: str, body: SharedStateIn):
    her_state.local_put(key, body.value)
    return {"ok": True}


@app.delete("/shared/memory/{fact_id}")
def shared_memory_remove(fact_id: str):
    return {"ok": memory.local_remove(fact_id)}


@app.delete("/shared/memory")
def shared_memory_clear():
    memory.local_clear()
    return {"ok": True}


@app.get("/shared/history")
def shared_history():
    return load_local_history()


@app.post("/shared/history")
def shared_history_add(body: SharedTurnIn):
    msgs = [{"role": m["role"], "content": m["content"],
             **({"at": m["at"]} if isinstance(m.get("at"), str) else {})}
            for m in body.messages
            if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str)]
    if msgs:
        append_local(msgs)
    return {"ok": True, "added": len(msgs)}


@app.delete("/shared/history")
def shared_history_clear():
    reset_local_history()
    return {"ok": True}


@app.post("/call/start")
def call_start():
    """Start a call. Streams her picking up and saying hello; that greeting
    isn't saved as something you said. Replies use the call style until
    /call/end."""
    threading.Thread(target=whisper, daemon=True).start()
    call.start()
    idle.note_interaction()
    return StreamingResponse(
        _stream_reply(None, True, transcript="", extra_system=call.pick_up()),
        media_type="application/x-ndjson")


@app.post("/call/end")
def call_end():
    _drop_ear()
    if recorder.is_monitoring:
        recorder.cancel()
    return call.end()


@app.get("/call")
def call_status():
    return call.status()


@app.post("/reset")
def reset():
    reset_history()
    return {"ok": True}


class MuteIn(BaseModel):
    muted: bool


@app.get("/idle/status")
def idle_status():
    return idle.status()


@app.post("/idle/mute")
def idle_mute(body: MuteIn):
    value = idle.set_muted(body.muted)
    print(f"[idle] openers {'muted' if value else 'unmuted'}", flush=True)
    return {"ok": True, "muted": value}


def _reply_text(events):
    """Pass a reply's events through, keeping what she said for a push."""
    said = {"text": ""}

    def run():
        for line in events:
            try:
                ev = json.loads(line)
                if ev.get("type") in ("done", "interrupted"):
                    said["text"] = ev.get("reply") or ""
            except (ValueError, TypeError):
                pass
            yield line
    return run(), said


def _idle_stream(timeout, client="desk"):
    """Long poll: returns when she has something unprompted to say.

    A phone only gets her unprompted words while it says it is in front;
    from the background they go out as a push instead (see process.push),
    since a suspended app would never hear them."""
    phone = client == "phone"
    if phone:
        push.phone_polled()
    else:
        push.desk_stream(True)
    try:
        yield from _idle_wait(timeout, phone)
    finally:
        if not phone:
            push.desk_stream(False)


def _idle_wait(timeout, phone):
    waited = 0.0
    while waited < timeout:
        if phone and not push.phone_here():
            time.sleep(2.0)
            waited += 2.0
            yield _ndjson({"type": "waiting"})
            continue
        if call.active() or _answering_you():
            # On a call, or while she answers you, nothing unprompted cuts across it.
            time.sleep(2.0)
            waited += 2.0
            yield _ndjson({"type": "waiting"})
            continue
        announcement = tools.pending_announcement()
        if announcement:
            idle.note_interaction()
            print("[idle] a timer went off", flush=True)
            events, said = _reply_text(_stream_reply(None, True, transcript="",
                                                     extra_system="\n\n" + announcement))
            yield from events
            # Heard on a desktop, but they may not be at it: the phone gets it too.
            if not phone and not push.phone_here():
                push.send(said["text"], tags=["alarm_clock"], speak=False)
            return

        noticed = notice.poll()
        if noticed and idle.may_notice():
            idle.note_spoken()
            print("[idle] bringing up something she noticed", flush=True)
            yield from _stream_reply(None, True, transcript="", extra_system=noticed)
            return

        if idle.due(history=_history_for_idle):
            idle.note_spoken()
            print("[idle] saying something unprompted", flush=True)
            yield from _stream_reply(None, True, transcript="",
                                     extra_system=idle.opener_instruction())
            return
        time.sleep(2.0)
        waited += 2.0
        yield _ndjson({"type": "waiting"})
    yield _ndjson({"type": "idle"})


@app.get("/idle/listen")
def idle_listen(timeout: float = 120.0, client: str = "desk"):
    if not idle.enabled():
        return StreamingResponse(iter([_ndjson({"type": "disabled"})]),
                                 media_type="application/x-ndjson")
    return StreamingResponse(_idle_stream(timeout, client),
                             media_type="application/x-ndjson")


class RoomNoteIn(BaseModel):
    text: str
    topic: str = ""
    kind: str = "chat"
    others: list[str] = []


@app.get("/room/context")
def room_context():
    """For the Room of AIs connector: who she is and what she's done there
    before, so the room gets the same Marina (see process.room)."""
    from process import room
    return {"context": room.context()}


@app.post("/room/note")
def room_note(body: RoomNoteIn):
    """The connector, after she says or hands in something in the room."""
    from process import room
    entry = room.note(body.text, body.topic, body.kind, body.others)
    return {"ok": entry is not None}


class PresenceIn(BaseModel):
    front: bool


@app.post("/presence")
def presence(body: PresenceIn):
    """The phone app coming to the front or leaving it."""
    push.phone_presence(body.front)
    return {"ok": True, "push": push.enabled()}


def _history_for_idle():
    from process.llm_funcs.llm_scr import load_history
    return load_history()


def _say_unprompted(extra_system, tags=None, guard=False):
    """Nobody has her app open: she says it anyway, it is saved like any
    other turn, and it goes to the phone as a push. With `guard`, a message
    too close to one of her recent ones gets one retry, then is dropped."""
    history = _history_for_idle() if guard else None
    text = ""
    for attempt in range(2 if guard else 1):
        extra = extra_system + (idle.avoid_note(history) if attempt else "")
        events, said = _reply_text(_stream_reply(None, False, transcript="",
                                                 extra_system=extra, record=False))
        for _ in events:
            pass
        text = (said.get("text") or "").strip()
        if not guard or not idle.too_similar(text, history):
            break
        print(f"[push] too close to something she already said: {text[:80]!r}", flush=True)
        text = ""
    if not text:
        return
    save_turn(None, text)
    # Reminders and timers are said in their room when they're there; her
    # chatty openers only ever go to the phone.
    push.send(text, tags=tags, speak=not guard, verbatim=True)


def _say_on_speaker(instruction):
    """A timer, reminder or job update for something asked out loud: she
    words it briefly and it is said on the room speaker (the Echo, through
    lab2's satellite). False if it couldn't be said, so it goes the usual way."""
    from process.llm_funcs import llm_scr
    from process.tools import home
    if not home.speaker_enabled():
        return False
    # Don't talk over an answer she's still giving.
    for _ in range(60):
        if not _answering_you():
            break
        time.sleep(1.0)
    # The note goes in as the last message, where she can't miss it; in the
    # system prompt she treated it as a chance to chat and said something else.
    note = ("(Not from them: an automatic note for you. " + instruction.strip() +
            " Say it now, out loud on the speaker in their room: one or two short "
            "spoken sentences about this and nothing else, no greeting.)")
    llm_scr.voice_mode(True)
    try:
        text = "".join(p for p in llm_stream(note, use_tools=False) if isinstance(p, str)).strip()
    finally:
        llm_scr.voice_mode(False)
    spoken = split_reply(text)["speech"].strip() if text else ""
    if not spoken or re.search(r"tool[ _]?call|call:\w|\{\s*\w+\s*:", spoken):
        print(f"[speaker] nothing sayable for an announcement: {text[:100]!r}", flush=True)
        return False
    home.speaker_say(spoken)
    save_turn(None, text)
    print(f"[speaker] announced: {spoken[:120]}", flush=True)
    return True


_missed = []                 # (time, title, text) pushed while they were out
_missed_lock = threading.Lock()


def _route_push(text, title, verbatim=False):
    """push.router: in their room (lab2's presence sensor in Home Assistant),
    she says it on the speaker there instead of buzzing the phone. Out of it,
    it goes to the phone and is kept to tell them when they're back."""
    from process.tools import home
    if idle.in_quiet_hours() or not home.speaker_enabled():
        return False
    here = home.in_room()
    if here is None:
        return False
    if not here:
        with _missed_lock:
            _missed.append((time.time(), title, text))
            del _missed[:-10]
        return False
    if verbatim:
        spoken = split_reply(text)["speech"].strip()
        if not spoken:
            return False
        home.speaker_say(spoken)
        print(f"[speaker] in their room, said: {spoken[:120]}", flush=True)
        return True
    return _say_on_speaker(f"This just came in for them ({title}): {text[:1500]}")


def _room_loop():
    """When they come back into their room, she tells them what they missed."""
    from process.tools import home
    was = home.in_room()
    while True:
        time.sleep(30.0)
        try:
            here = home.in_room()
            back = was is False and here is True
            if here is not None:
                was = here
            if not back:
                continue
            with _missed_lock:
                cutoff = time.time() - 12 * 3600
                items = [m for m in _missed if m[0] > cutoff]
                _missed.clear()
            if not items or idle.in_quiet_hours():
                continue
            listed = "\n".join(f"- {t}: {x[:400]}" for _, t, x in items)
            print(f"[room] they're back; telling them {len(items)} thing(s) they missed", flush=True)
            _say_on_speaker("They've just come back into their room. While they were out, "
                            "these were sent to their phone:\n" + listed +
                            "\nWelcome them back and sum these up briefly.")
        except Exception as e:
            print(f"[room] {type(e).__name__}: {e}", flush=True)
            time.sleep(60)


def _push_loop():
    """Her unprompted words when no app is there to hear them."""
    while True:
        time.sleep(3.0)
        try:
            if push.phone_here() or push.desk_here() or call.active() or _answering_you():
                continue
            announcement = tools.pending_announcement()
            if announcement:
                idle.note_interaction()
                print("[push] a timer went off with no app open", flush=True)
                _say_unprompted("\n\n" + announcement, tags=["alarm_clock"])
                continue
            if push.OPENERS and idle.enabled() and idle.due(history=_history_for_idle):
                idle.note_spoken()
                print("[push] saying something unprompted with no app open", flush=True)
                _say_unprompted(idle.opener_instruction(), guard=True)
        except Exception as e:
            print(f"[push] {type(e).__name__}: {e}", flush=True)
            time.sleep(30)


@app.get("/voices")
def voices():
    return {"voices": kokoro_voices()}


@app.post("/warmup")
def warmup():
    whisper()
    warmup_tts()
    return {"ok": True}


if openai_api.enabled():
    openai_api.mount(app)

_web = config.get("web") or {}
if _web.get("enabled"):
    # Last, because it mounts the avatar UI at / and would shadow later routes.
    from process import web
    web.mount(app, _web)


if __name__ == "__main__":
    import uvicorn

    tools.speaker_hook = _say_on_speaker

    from process import telegram
    telegram.start(transcribe=lambda path: transcribe_file(whisper(), path),
                   synthesize=synthesize)

    push.router = _route_push

    from process.life import freetime as life_free, projects as life_projects, status as life_status
    life_status.start()
    life_free.start()
    life_projects.start()
    threading.Thread(target=_room_loop, daemon=True, name="room").start()

    if push.enabled():
        threading.Thread(target=_push_loop, daemon=True, name="push").start()
        print(f"[push] notifications through ntfy ({push.URL})", flush=True)

    from process import satellite
    satellite.start(transcribe=lambda audio: transcribe_audio(whisper(), audio, prompt=WAKE_PROMPT),
                    synthesize=synthesize)

    bridge = config.get("bridge", {})
    uvicorn.run(
        app,
        host=bridge.get("host", "127.0.0.1"),
        port=int(bridge.get("port", 8765)),
        log_level="warning",
    )
