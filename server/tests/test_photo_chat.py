"""A photo sent with a message reaches her model with the text, and the
saved history keeps a one-line description of it, never the picture."""
import base64
import io
import json
from types import SimpleNamespace

import pytest


def png(w=1600, h=900):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (120, 130, 240)).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


@pytest.fixture
def server(monkeypatch):
    fastapi = pytest.importorskip("fastapi.testclient")
    import marina_server as ms
    from process import photo
    seen = {"llm": [], "saved": [], "caption": "A grey cat asleep on a laptop keyboard."}

    def fake_completion(messages, **kw):
        seen.setdefault("asked", []).append(messages)
        if isinstance(seen["caption"], Exception):
            raise seen["caption"]
        msg = SimpleNamespace(content=seen["caption"])
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)])

    def fake_stream(user_input, extra_system=None):
        seen["llm"].append(user_input)
        yield "Cute."

    monkeypatch.setattr(ms, "llm_stream", fake_stream)
    monkeypatch.setattr(ms, "save_turn", lambda u, a: seen["saved"].append((u, a)))
    monkeypatch.setattr(ms, "synthesize", lambda text: (b"", []))
    monkeypatch.setattr(photo, "chat_completion", fake_completion)
    return fastapi.TestClient(ms.app), seen


def events(r):
    return [json.loads(line) for line in r.text.splitlines() if line.strip()]


def test_photo_goes_to_the_model_and_a_description_is_saved(server):
    c, seen = server
    r = c.post("/chat/stream", json={"text": "look at my cat", "image": png(), "speak": False})
    ev = events(r)
    assert ev[0]["transcript"] == "(sent you a photo) look at my cat"
    assert ev[-1]["type"] == "done"
    sent = seen["llm"][0]
    assert sent[0] == {"type": "text", "text": "look at my cat"}
    url = sent[1]["image_url"]["url"]
    assert url.startswith("data:image/jpeg;base64,")
    from PIL import Image
    img = Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1])))
    assert max(img.size) <= 1024          # shrunk before it goes anywhere
    assert seen["saved"] == [
        ("(sent you a photo: A grey cat asleep on a laptop keyboard) look at my cat", "Cute.")]
    assert "base64" not in json.dumps(seen["saved"])
    # The description is asked for on the side, with the same shrunk photo.
    asked = seen["asked"][0][0]["content"]
    assert asked[1]["image_url"]["url"] == url


def test_no_description_still_saves_the_note(server):
    c, seen = server
    seen["caption"] = RuntimeError("model has no vision")
    events(c.post("/chat/stream", json={"text": "look", "image": png(), "speak": False}))
    assert seen["saved"] == [("(sent you a photo) look", "Cute.")]


def test_description_is_one_clean_line():
    from process import photo
    assert photo.clean('"The photo shows a dog (a pug)\non a sofa."') == "a dog a pug on a sofa"
    long = photo.clean("word " * 100)
    assert len(long) <= photo.MAX_CHARS + 1 and long.endswith("…")
    assert photo.saved_text("hi", "") == "(sent you a photo) hi"
    assert photo.saved_text("", "a dog") == "(sent you a photo: a dog)"


def test_photo_alone_is_enough(server):
    c, seen = server
    ev = events(c.post("/chat/stream", json={"image": png(), "speak": False}))
    assert ev[0]["transcript"] == "(sent you a photo)"
    assert seen["llm"][0][0]["text"] == "(sent you a photo)"


def test_text_only_is_unchanged(server):
    c, seen = server
    events(c.post("/chat/stream", json={"text": "hi", "speak": False}))
    assert seen["llm"] == ["hi"]
    ev = events(c.post("/chat/stream", json={"text": "  ", "speak": False}))
    assert ev[0]["type"] == "error"
