"""Her long-term memory (the app's memory screens), ratings, the voice
bench's rehearsal, and what she shares with other bridges (/shared/, which
the token guard in marina_server.py lets through with the shared token)."""
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from process import openai_api
from process import ratings
from process import state as her_state
from process.llm_funcs.llm_scr import (
    active_model,
    append_local,
    load_local_history,
    reset_local_history,
)
from process.memory import store as memory

router = APIRouter()


class MemoryIn(BaseModel):
    text: str


@router.get("/memory")
def memory_list():
    facts = sorted(memory.all_facts(), key=lambda f: f.get("updated", ""), reverse=True)
    return {"count": len(facts), "facts": facts, "ratings": ratings.counts()}


@router.get("/memory/view")
def memory_view():
    """The page behind "What she remembers…" in her menu."""
    from fastapi.responses import HTMLResponse
    from process.memory_page import HTML
    return HTMLResponse(HTML)


@router.post("/memory/{fact_id}/pin")
def memory_pin(fact_id: str):
    return {"ok": memory.pin(fact_id)}


class TestChatIn(BaseModel):
    messages: list[dict]


@router.post("/test/chat")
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


@router.post("/rate")
def rate_reply(body: RateIn):
    """Thumbs up or down on her last reply, saved with the exchange."""
    from process.llm_funcs.llm_scr import load_history
    entry = ratings.rate(body.good, load_history(), active_model(), body.note)
    if entry:
        print(f"[rated] {'good' if body.good else 'bad'}: {entry['her'][:80]}", flush=True)
    return {"ok": bool(entry), **ratings.counts()}


@router.post("/memory")
def memory_add(body: MemoryIn):
    fact = memory.add(body.text, source="manual")
    return {"ok": True, "added": fact, "duplicate": fact is None}


@router.delete("/memory/{fact_id}")
def memory_delete(fact_id: str):
    return {"ok": memory.remove(fact_id)}


@router.delete("/memory")
def memory_clear():
    memory.clear()
    return {"ok": True}


class SharedFactIn(BaseModel):
    text: str
    source: str = "auto"
    due: str | None = None


class SharedTurnIn(BaseModel):
    messages: list[dict]


@router.get("/shared/memory")
def shared_memory():
    return memory.local_facts()


@router.post("/shared/memory")
def shared_memory_add(body: SharedFactIn):
    fact = memory.local_add(body.text, source=body.source, due=body.due)
    if fact:
        print(f"[memory] +{fact['text']} (from another bridge)", flush=True)
    return {"fact": fact}


@router.post("/shared/memory/{fact_id}/pin")
def shared_memory_pin(fact_id: str):
    return {"ok": memory.local_pin(fact_id)}


class SharedStateIn(BaseModel):
    value: object = None


@router.get("/shared/state/{key}")
def shared_state(key: str):
    return {"value": her_state.local_get(key)}


@router.post("/shared/state/{key}")
def shared_state_put(key: str, body: SharedStateIn):
    her_state.local_put(key, body.value)
    return {"ok": True}


@router.delete("/shared/memory/{fact_id}")
def shared_memory_remove(fact_id: str):
    return {"ok": memory.local_remove(fact_id)}


@router.delete("/shared/memory")
def shared_memory_clear():
    memory.local_clear()
    return {"ok": True}


@router.get("/shared/history")
def shared_history():
    return load_local_history()


@router.post("/shared/history")
def shared_history_add(body: SharedTurnIn):
    msgs = [{"role": m["role"], "content": m["content"],
             **({"at": m["at"]} if isinstance(m.get("at"), str) else {})}
            for m in body.messages
            if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str)]
    if msgs:
        append_local(msgs)
    return {"ok": True, "added": len(msgs)}


@router.delete("/shared/history")
def shared_history_clear():
    reset_local_history()
    return {"ok": True}
