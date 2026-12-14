"""An OpenAI-style API, so chat front ends like Open WebUI can talk to her.

Two models:

  marina        her, with her personality, the memory she shares with every
                other way of talking to her, and her tools. Each chat in the
                front end is its own thread, separate from the personal
                conversation, but what she learns about you in one is kept.
  marina-voice  her, for a speaker in another room (see satellite): told
                she is talking out loud, and answers with only what is said,
                no *actions*. The speaker's own instructions are dropped,
                since they describe its tools, not hers.
  marina-plain  the same model with none of that, for the front end's own
                housekeeping, like naming chats.

Turned on by `api.key`. From the network the bridge then answers /v1/ to
requests that carry it (see the guard in marina_server).
"""
import json
import re
import time
import uuid

from fastapi import Body
from fastapi.responses import JSONResponse, StreamingResponse

from process.config import load_config
from process.llm_funcs import llm_scr
from process.memory import extract as memory_extract
from process.text_func.speech import split_reply

KEY = str((load_config().get("api") or {}).get("key") or "").strip()

WINDOW = 40

CHAT_WINDOW = """

Right now you are in a chat window on their screen, not speaking and not
texting on a phone. It renders markdown, so here code blocks, lists and
headings are fine when they help, and longer answers are fine when the
task needs them. You are still you: same voice, same opinions. No *actions*
in asterisks."""

SPEAKER = """

Right now you are talking out loud through a speaker in their room, not
texting and not in a chat window. They hear you; they can't see anything.
Keep it short, the way you'd answer someone across the room: no lists, no
markdown, no links, no code, and no *actions* in asterisks."""


def enabled():
    return bool(KEY)


# Her steps, shown in the chat as she works. Removed again from what she
# reads back, so she doesn't start writing them herself.
_STEP = "> \u2699\ufe0f "
_STEP_LINES = re.compile(r"^> \u2699\ufe0f .*\n*", re.M)


def _step(activity):
    where = "on her machine" if activity.where == "vm" else "on your Mac"
    return f"{_STEP}*{where}:* {activity.label}\n\n"


def _unstep(content):
    return _STEP_LINES.sub("", content).strip() if isinstance(content, str) else content


def _text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(p.get("text", "") for p in content if isinstance(p, dict))
    return ""


def _chunk(cid, model, delta, finish=None):
    return "data: " + json.dumps({
        "id": cid, "object": "chat.completion.chunk", "created": int(time.time()),
        "model": model,
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
    }, ensure_ascii=False) + "\n\n"


def _completion(cid, model, text):
    return {
        "id": cid, "object": "chat.completion", "created": int(time.time()),
        "model": model,
        "choices": [{"index": 0, "finish_reason": "stop",
                     "message": {"role": "assistant", "content": text}}],
    }


def _her(body, voice=False, use_tools=True):
    messages = [m for m in body.get("messages") or [] if isinstance(m, dict)]
    their_system = "\n\n".join(_text(m.get("content")) for m in messages
                               if m.get("role") == "system").strip()
    chat = [{"role": m["role"],
             "content": _unstep(m.get("content") or "") if m["role"] == "assistant"
             else m.get("content") or ""}
            for m in messages if m.get("role") in ("user", "assistant")]
    if not chat or chat[-1]["role"] != "user":
        return None, None, None
    *before, last = chat
    if voice:
        extra = SPEAKER
    else:
        extra = CHAT_WINDOW + (f"\n\nThey added this for the chat:\n{their_system}"
                               if their_system else "")
    stream = llm_scr.llm_stream(last["content"], extra_system=extra,
                                use_tools=use_tools, history=before[-WINDOW:])
    return stream, _text(last["content"]), before


def _remember(user_text, reply):
    if llm_scr._remember() and user_text:
        memory_extract.remember_async(*llm_scr._extract_backend(), user_text, reply)


def rehearse(messages):
    """Her reply to a conversation as she is when spoken to, for the replay
    test: nothing said is remembered, moves her mood or uses her tools.
    None unless the last message is theirs."""
    from process import state
    chat = [m for m in messages or []
            if isinstance(m, dict) and m.get("role") in ("user", "assistant")]
    if not chat or chat[-1]["role"] != "user":
        return None
    with state.rehearsal():
        return "".join(llm_scr.llm_stream(
            _text(chat[-1]["content"]), use_tools=False,
            history=[{"role": m["role"], "content": _text(m.get("content"))}
                     for m in chat[:-1]])).strip()


def _voice_reply(messages):
    """Her spoken answer to a conversation from a speaker, or None when the
    last message isn't theirs."""
    stream, user_text, _before = _her({"messages": messages}, voice=True)
    if stream is None:
        return None
    print(f"[speaker] you: {user_text[:120]}", flush=True)
    llm_scr.voice_mode(True)
    try:
        reply = "".join(stream).strip()
    finally:
        llm_scr.voice_mode(False)
    _remember(user_text, reply)
    spoken = split_reply(reply)["speech"].strip()
    if re.search(r"tool[ _]?call|call:\w|\{\s*\w+\s*:", spoken):
        # A tool call that came out as text: never read that aloud.
        print(f"[speaker] (garbled, not spoken) {spoken[:120]}", flush=True)
        spoken = "Sorry, I couldn't do that one."
    print(f"[speaker] marina: {spoken[:120]}", flush=True)
    return spoken


def mount_ollama(app):
    """The same voice as marina-voice, behind the routes Ollama answers, so
    Home Assistant's Ollama integration can use her as its voice assistant's
    brain. Its URL is http://<bridge>/ollama, with the API key."""
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    details = {"format": "gguf", "family": "marina", "families": ["marina"],
               "parameter_size": "", "quantization_level": ""}

    @app.get("/ollama/api/version")
    def ollama_version():
        return {"version": "0.9.0"}

    @app.get("/ollama/api/tags")
    def ollama_tags():
        return {"models": [{"name": "marina", "model": "marina", "modified_at": now,
                            "size": 0, "digest": "marina", "details": details}]}

    @app.post("/ollama/api/show")
    def ollama_show(body: dict = Body(default={})):
        return {"modelfile": "", "parameters": "", "template": "", "details": details,
                "model_info": {}, "capabilities": ["completion"], "modified_at": now}

    # Not async: her reply loop blocks, so this runs on the thread pool.
    @app.post("/ollama/api/chat")
    def ollama_chat(body: dict = Body(...)):
        messages = [{"role": m.get("role"), "content": _text(m.get("content"))}
                    for m in body.get("messages") or [] if isinstance(m, dict)]
        spoken = _voice_reply(messages)
        if spoken is None:
            return JSONResponse({"error": "The last message has to be from the user."},
                                status_code=400)
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        said = {"model": "marina", "created_at": stamp, "done": False,
                "message": {"role": "assistant", "content": spoken}}
        done = {"model": "marina", "created_at": stamp, "done": True, "done_reason": "stop",
                "message": {"role": "assistant", "content": ""},
                "total_duration": 0, "eval_count": len(spoken.split())}
        if body.get("stream", True):
            lines = [json.dumps(said) + "\n", json.dumps(done) + "\n"]
            return StreamingResponse(iter(lines), media_type="application/x-ndjson")
        return JSONResponse({**done, "message": said["message"]})


def mount(app):
    mount_ollama(app)

    @app.get("/v1/models")
    def models():
        now = int(time.time())
        return {"object": "list", "data": [
            {"id": "marina", "object": "model", "created": now, "owned_by": "marina"},
            {"id": "marina-voice", "object": "model", "created": now, "owned_by": "marina"},
            {"id": "marina-plain", "object": "model", "created": now, "owned_by": "marina"},
            {"id": "marina-glance", "object": "model", "created": now, "owned_by": "marina"},
        ]}

    # Not async: her reply loop blocks, so this runs on the thread pool.
    @app.post("/v1/chat/completions")
    def chat(body: dict = Body(...)):
        model = body.get("model") or "marina"
        streaming = bool(body.get("stream"))
        cid = f"chatcmpl-{uuid.uuid4().hex[:12]}"

        if model == "marina-plain":
            kw = {k: body[k] for k in ("temperature", "max_tokens", "top_p") if k in body}
            if streaming:
                def plain():
                    for ev in llm_scr.chat_completion(body.get("messages") or [],
                                                      stream=True, **kw):
                        yield "data: " + ev.model_dump_json(exclude_none=True) + "\n\n"
                    yield "data: [DONE]\n\n"
                return StreamingResponse(plain(), media_type="text/event-stream")
            out = llm_scr.chat_completion(body.get("messages") or [], **kw)
            return JSONResponse(out.model_dump(exclude_none=True))

        if model == "marina-test":
            reply = rehearse(body.get("messages"))
            if reply is None:
                return JSONResponse({"error": {"message": "The last message has to be "
                                               "from the user."}}, status_code=400)
            return JSONResponse(_completion(cid, "marina-test", reply))

        if model == "marina-glance":
            # The desktop app glancing at their screen while she's idle: her
            # reply to what she sees, as herself, but nothing about it is
            # remembered (a glance every few minutes would fill her memory
            # with which app they had open).
            stream, user_text, _before = _her(body, use_tools=False)
            if stream is None:
                return JSONResponse({"error": {"message": "The last message has to be from the user."}},
                                    status_code=400)
            print(f"[glance] {user_text[:120]}", flush=True)
            return JSONResponse(_completion(cid, "marina-glance", "".join(stream).strip()))

        voice = model == "marina-voice"
        stream, user_text, _before = _her(body, voice)
        if stream is None:
            return JSONResponse({"error": {"message": "The last message has to be from the user."}},
                                status_code=400)
        print(f"[{'speaker' if voice else 'chat ui'}] you: {user_text[:120]}", flush=True)

        if voice:
            # Always whole: what she says goes to text to speech in one go.
            reply = "".join(stream).strip()
            _remember(user_text, reply)
            spoken = split_reply(reply)["speech"].strip()
            print(f"[speaker] marina: {spoken[:120]}", flush=True)
            return JSONResponse(_completion(cid, "marina-voice", spoken))

        if not streaming:
            reply = "".join(stream).strip()
            _remember(user_text, reply)
            return JSONResponse(_completion(cid, "marina", reply))

        def events():
            said = []
            yield _chunk(cid, "marina", {"role": "assistant", "content": ""})
            try:
                for piece in stream:
                    if isinstance(piece, llm_scr.Activity) and piece.label:
                        yield _chunk(cid, "marina", {"content": _step(piece)})
                        continue
                    if not piece:
                        # Between tool calls. An SSE comment keeps the
                        # connection honest, so a closed tab stops her.
                        yield ": working\n\n"
                        continue
                    said.append(piece)
                    yield _chunk(cid, "marina", {"content": piece})
            except Exception as e:
                yield _chunk(cid, "marina", {"content": f"\n\n(my brain didn't answer: {type(e).__name__})"})
            yield _chunk(cid, "marina", {}, "stop")
            yield "data: [DONE]\n\n"
            reply = "".join(said).strip()
            print(f"[chat ui] marina: {reply[:120]}", flush=True)
            # (said holds only her words; the steps went straight out.)
            _remember(user_text, reply)

        return StreamingResponse(events(), media_type="text/event-stream")
