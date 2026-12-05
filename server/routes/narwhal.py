"""Narwhal for the Moonwake app and the Mac: its chat stream, synced sessions,
profile, notes and routing preview. See process/narwhal*.py."""
from fastapi import APIRouter
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel

from process.errors import llm_error_message

router = APIRouter()


class NarwhalIn(BaseModel):
    messages: list[dict]


@router.post("/narwhal/stream")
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
    mode: str | None = None  # claude: acceptEdits, bypassPermissions or plan
    model: str | None = None # claude: opus, sonnet, haiku, fable (or its default)
    effort: str | None = None # claude: low, medium, high, xhigh, max (or its default)
    think: str | None = None  # lab3 models: "quick" answers without thinking first
    web: bool | None = None   # lab3 models: may search the web (SearXNG)
    mac: bool | None = None   # lab3 models: may use the Mac's files (the Mac app runs the tools)


@router.get("/narwhal/sessions")
def narwhal_sessions_list():
    return {"sessions": _narwhal_hub().list()}


@router.post("/narwhal/sessions")
def narwhal_session_create(body: NarwhalSessionIn):
    return _narwhal_hub().create(body.title)


@router.post("/narwhal/sessions/import")
def narwhal_session_import(body: NarwhalImportIn):
    return _narwhal_hub().import_turns(body.title, body.turns)


@router.get("/narwhal/sessions/{sid}")
def narwhal_session_get(sid: str):
    return _narwhal_call(_narwhal_hub().get, sid)


@router.patch("/narwhal/sessions/{sid}")
def narwhal_session_rename(sid: str, body: NarwhalSessionIn):
    return _narwhal_call(_narwhal_hub().rename, sid, body.title or "")


@router.delete("/narwhal/sessions/{sid}")
def narwhal_session_delete(sid: str):
    r = _narwhal_call(_narwhal_hub().delete, sid)
    return r if isinstance(r, JSONResponse) else {"ok": True}


@router.post("/narwhal/sessions/{sid}/messages")
def narwhal_session_send(sid: str, body: NarwhalMessageIn):
    return _narwhal_call(_narwhal_hub().send, sid, body.text, body.route, body.mode, body.model, body.effort,
                        body.think, body.web, body.mac)


class NarwhalAppendIn(BaseModel):
    text: str
    reply: dict = {}


@router.post("/narwhal/sessions/{sid}/append")
def narwhal_session_append(sid: str, body: NarwhalAppendIn):
    """A finished Claude Code exchange from the Mac, stored so it syncs."""
    return _narwhal_call(_narwhal_hub().append, sid, body.text, body.reply)


class NarwhalProfileIn(BaseModel):
    name: str | None = None
    color: str | None = None
    avatar: str | None = None  # data:image/png|jpeg;base64,..., or "" to remove


@router.get("/narwhal/profile")
def narwhal_profile():
    """The owner's profile (name, colour, photo), shared by the apps."""
    return _narwhal_hub().profile()


@router.put("/narwhal/profile")
def narwhal_profile_set(body: NarwhalProfileIn):
    return _narwhal_call(_narwhal_hub().set_profile, body.name, body.color, body.avatar)


class NarwhalToolResultIn(BaseModel):
    result: str


@router.post("/narwhal/tools/{tid}")
def narwhal_tool_result(tid: str, body: NarwhalToolResultIn):
    """The Mac app's answer to a "mac_tool" request (see process/narwhal_mac.py)."""
    from process import narwhal_sessions as ns
    try:
        return _narwhal_hub().tool_result(tid, body.result)
    except ns.NotFound:
        return JSONResponse({"error": "that request is over"}, status_code=404)


@router.get("/narwhal/claude/usage")
def narwhal_claude_usage():
    """How much of the Claude plan is used, as Claude Code last reported."""
    return {"usage": _narwhal_hub().claude_usage()}


@router.post("/narwhal/claude/usage")
def narwhal_claude_usage_set(body: dict):
    """The Mac reports what its own Claude Code runs saw (same plan)."""
    from process import narwhal_claude
    u = narwhal_claude.plan_usage(body.get("rate_limit_info"), body.get("at"))
    return {"usage": _narwhal_hub().set_claude_usage(u)}


@router.post("/narwhal/sessions/{sid}/stop")
def narwhal_session_stop(sid: str):
    return {"stopped": _narwhal_hub().stop(sid)}


@router.get("/narwhal/sessions/{sid}/follow")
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


@router.get("/narwhal/watch")
def narwhal_watch():
    from process import narwhal_sessions as ns
    return StreamingResponse(ns.ndjson(_narwhal_hub().watch()), media_type="application/x-ndjson")


class NarwhalNoteIn(BaseModel):
    title: str | None = None
    body: str | None = None
    enabled: bool | None = None


@router.get("/narwhal/notes")
def narwhal_notes():
    """Notes the owner writes for Narwhal to remember (projects, layouts,
    addresses); they go to the model with every message."""
    return _narwhal_hub().notes()


@router.post("/narwhal/notes")
def narwhal_note_add(body: NarwhalNoteIn):
    return _narwhal_call(_narwhal_hub().add_note, body.title or "", body.body or "",
                         True if body.enabled is None else body.enabled)


@router.patch("/narwhal/notes/{nid}")
def narwhal_note_update(nid: str, body: NarwhalNoteIn):
    return _narwhal_call(_narwhal_hub().update_note, nid, body.title, body.body, body.enabled)


@router.delete("/narwhal/notes/{nid}")
def narwhal_note_delete(nid: str):
    r = _narwhal_call(_narwhal_hub().delete_note, nid)
    return r if isinstance(r, JSONResponse) else {"ok": True}


@router.get("/narwhal/route")
def narwhal_route_preview(text: str, last: str | None = None):
    """Which model a message would go to, for the composer's hint."""
    from process import narwhal_route as nr
    route, reason = nr.choose(text, last)
    return {"route": route, "model": nr.model_for(route), "label": nr.label_for(route), "reason": reason}
