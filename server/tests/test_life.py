"""Her life between conversations (docs/LIFE.md): the desk bot's status,
show and tell, asks, growth memories, free time, projects, and the wall
between her personal memory and Qwen4."""
import ast
import importlib.machinery
import json
import re
import time
from datetime import datetime
from pathlib import Path

import pytest

from process import backend, idle
from process.life import asks, diary, firewall, freetime, growth, projects, showtell, status
from process.memory import store

ROOT = Path(__file__).resolve().parents[2]


# ---- status for the desk bot -------------------------------------------------------

@pytest.fixture
def quiet(monkeypatch):
    """Nobody talking, no call, no Hermes work, daytime."""
    monkeypatch.setattr(idle, "status", lambda: {"quiet_for_seconds": 5000})
    monkeypatch.setattr(idle, "in_quiet_hours", lambda now=None: False)
    from process import call
    monkeypatch.setattr(call, "active", lambda: False)
    monkeypatch.setattr(status, "_working", lambda: None)


def test_a_restart_is_not_chatting(quiet):
    status.talked(0.0)
    assert status.snapshot(now=datetime(2026, 12, 20, 15, 0).timestamp())["state"] == "idle"


def test_status_has_the_contract_shape(quiet):
    snap = status.snapshot(now=datetime(2026, 12, 20, 15, 0).timestamp())
    for key in ("v", "at", "state", "mood", "part", "line", "line_at", "job", "show",
                "approval", "labs", "model", "poll"):
        assert key in snap
    assert snap["v"] == 1 and snap["state"] == "idle" and snap["part"] == "day"
    assert set(snap["mood"]) == {"warmth", "energy"}
    json.dumps(snap)


def test_status_order(quiet, monkeypatch):
    now = datetime(2026, 12, 20, 15, 0).timestamp()
    status.free_time_started("coding")
    snap = status.snapshot(now)
    assert snap["state"] == "free_time" and snap["line"] == "coding on her own thing"
    status.talked(now - 30)
    assert status.snapshot(now)["state"] == "chatting"
    monkeypatch.setattr(status, "_working", lambda: {"title": "Pixel editor", "progress": None})
    assert status.snapshot(now)["state"] == "working"
    showtell.add("A tiny pixel editor", "It draws.", "free_time")
    assert status.snapshot(now)["state"] == "show"
    ask = asks.add("Put the pixel editor on GitHub", "to share it")
    snap = status.snapshot(now)
    assert snap["state"] == "approval" and snap["approval"]["id"] == ask["id"] and snap["poll"] == 2


def test_night_and_the_line_she_said(quiet, monkeypatch):
    monkeypatch.setattr(idle, "in_quiet_hours", lambda now=None: True)
    status.said("*smiles* That's actually " + "really " * 30 + "good")
    status.talked(0.0)                     # said long ago
    snap = status.snapshot(now=datetime(2026, 12, 20, 2, 0).timestamp())
    assert snap["state"] == "night" and snap["part"] == "night" and snap["poll"] == 30
    assert len(snap["line"]) <= 90 and "*" not in snap["line"]


def test_labs_come_from_a_cached_report():
    labs = status._labs_from({"machines": {"lab3": ["up", "CPU 71°C", "load 3.1"],
                                           "lab4": ["DOWN"], "internet": ["fine"]}})
    assert labs == [{"name": "lab3", "up": True, "temp": 71, "load": 3.1},
                    {"name": "lab4", "up": False, "temp": None, "load": None}]


@pytest.fixture
def client(monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    import marina_server
    monkeypatch.setattr(status, "bot_key", lambda: "bot-secret")
    return TestClient(marina_server.app), marina_server


def test_bot_routes_want_the_bot_key_and_it_opens_nothing_else(client):
    c, _ = client
    assert c.get("/v1/bot/status").status_code == 401
    assert c.get("/v1/bot/status", headers={"Authorization": "Bearer wrong"}).status_code == 401
    ok = c.get("/v1/bot/status", headers={"Authorization": "Bearer bot-secret"})
    assert ok.status_code == 200 and ok.json()["v"] == 1
    assert c.get("/memory", headers={"Authorization": "Bearer bot-secret"}).status_code == 403


def test_vm_idle_falls_back_to_libxss(monkeypatch):
    from process.life import vm
    seen = []

    def call(*words, data=b"", timeout=60):
        seen.append(words[0])
        if words[0] == "idle":
            return 1, b"", "No such file or directory: 'xprintidle'"
        return 0, b"600000\n0\n", ""
    monkeypatch.setattr(vm, "call", call)
    assert vm.idle() == (600.0, 0) and seen == ["idle", "run"]
    monkeypatch.setattr(vm, "call", lambda *a, **k: (1, b"", "broken"))
    with pytest.raises(vm.VMError):
        vm.idle()


def test_bot_answers_an_ask(client, monkeypatch):
    c, server = client
    auth = {"Authorization": "Bearer bot-secret"}
    ask = asks.add("Push the poem generator", "to share it")
    assert c.post("/v1/bot/answer", json={"id": "probe", "ok": False}, headers=auth).status_code == 404
    assert c.post("/v1/bot/answer", json={"id": ask["id"], "ok": True}, headers=auth).json() == {"ok": True}
    assert asks.approved()[0]["id"] == ask["id"]
    monkeypatch.setattr(server.cfg, "setting", lambda s, k, d=None: False if k == "bot_answers" else d)
    assert c.post("/v1/bot/answer", json={"id": "x", "ok": True}, headers=auth).status_code == 403


def test_hermes_status_key_opens_only_the_lab_report(client, monkeypatch):
    c, server = client
    monkeypatch.setattr(server, "STATUS_KEY", "status-only")
    auth = {"Authorization": "Bearer status-only"}
    assert c.get("/v1/homelab/status", headers=auth).status_code != 403
    for path in ("/v1/models", "/memory", "/shared/memory", "/v1/bot/status"):
        assert c.get(path, headers=auth).status_code in (401, 403), path
    assert c.post("/v1/chat/completions", headers=auth,
                  json={"model": "marina", "messages": []}).status_code == 403


def test_loopback_can_be_made_to_need_a_token(client, monkeypatch):
    c, server = client
    monkeypatch.setattr(server, "TRUST_LOOPBACK", False)
    assert c.get("/memory").status_code == 403
    assert c.get("/life/showtell").status_code == 403
    monkeypatch.setattr(server, "TRUST_LOOPBACK", True)
    assert c.get("/memory").status_code == 200


# ---- show and tell ---------------------------------------------------------------------

def _said_at(seconds_ago):
    when = datetime.fromtimestamp(time.time() - seconds_ago).isoformat()
    return [{"role": "user", "content": "hi", "at": when}]


def test_show_and_tell_rides_on_the_first_message_after_a_gap_and_is_marked_shown():
    showtell.add("A pixel editor", "It draws tiny sprites.", "free_time", "~/play/pixels")
    assert showtell.note(_said_at(60)) == ""          # mid-conversation: not now
    note = showtell.note(_said_at(3 * 3600))
    assert "A pixel editor" in note and "free time" in note
    assert showtell.unshown()                         # not shown until she has said it
    from process.llm_funcs import llm_scr
    llm_scr._life_saw([{"role": "assistant", "content": "Oh! I made a pixel editor."}])
    assert showtell.unshown() == []
    assert showtell.note(_said_at(3 * 3600)) == ""


def test_a_failed_reply_keeps_it_waiting_and_old_items_drop():
    showtell.add("Thing", "", "project")
    showtell.note(_said_at(3 * 3600))
    from process.llm_funcs import llm_scr
    llm_scr._life_saw([{"role": "user", "content": "hello"}])
    assert len(showtell.unshown()) == 1
    assert showtell.unshown(now=time.time() + 8 * 86400) == []


def test_the_idle_opener_uses_her_real_day_first(monkeypatch):
    showtell.add("A haiku bot", "It writes bad haiku.", "project")
    text = idle.opener_instruction(roll=0.0)
    assert "A haiku bot" in text and "Qwen4" in text
    showtell.delivered()
    diary.add({"did": "made a starfield in pygame", "how_it_went": "the stars flicker"})
    assert "starfield" in idle.opener_instruction(roll=0.0)


# ---- growth ---------------------------------------------------------------------------

def test_growth_parse_keeps_only_good_items():
    reply = '```json\n[{"kind":"like","text":"You like pixel art."},' \
            '{"kind":"weird","text":"You x"},{"kind":"skill","text":"They can code."}]\n```'
    assert growth.parse(reply) == [{"kind": "like", "text": "You like pixel art."}]


def test_growth_grows_stronger_and_feeds_her_prompt():
    entry = {"did": "made pixel art", "how_it_went": "loved it"}
    fake = lambda messages: '[{"kind": "like", "text": "You love making pixel art sprites"}]'
    assert growth.learn(entry, complete=fake)
    assert growth.learn(entry, complete=fake)          # again: stronger, not a copy
    grown = [f for f in store.all_facts() if f["source"] == store.GROWTH]
    assert len(grown) == 1 and grown[0]["mentions"] == 2 and grown[0]["kind"] == "like"
    block = store.as_prompt_block()
    assert "found out about yourself" in block and "(you like) You love making pixel art" in block
    assert "about the user" not in block               # growth isn't a fact about them


def test_growth_is_capped_weakest_first_and_pins_stay(monkeypatch):
    monkeypatch.setattr(store, "MAX_GROWTH", 3)
    first = store.add("You enjoy writing tiny games in Python", source=store.GROWTH, kind="like")
    assert store.pin(first["id"])
    strong = store.add("You learned to commit before big changes", source=store.GROWTH, kind="lesson")
    store.add("You learned to commit before big changes", source=store.GROWTH, kind="lesson")
    for text in ("You can draw with the HTML canvas", "You dislike slow websites full of ads",
                 "You like lo-fi music while coding"):
        store.add(text, source=store.GROWTH, kind="skill")
    kept = {f["text"] for f in store.all_facts() if f["source"] == store.GROWTH}
    assert first["text"] in kept and strong["text"] in kept and len(kept) == 3


# ---- the wall between her memory and Qwen4 ------------------------------------------------

def test_firewall_refuses_a_brief_that_repeats_her_memory():
    personal = ["The user's sister Nadia lives in Leeds and works as a nurse"]
    brief = "Write a birthday page for the user's sister Nadia, a nurse who lives in Leeds."
    assert firewall.check(brief, allowed="", personal=personal)
    assert firewall.check("Fix the failing login tests in ~/code/app", allowed="",
                          personal=personal) is None
    # The owner asking in their own words is fine.
    asked = "make a birthday page for my sister Nadia, she's a nurse in Leeds"
    assert firewall.check("Make a birthday page for their sister Nadia, a nurse in Leeds.",
                          allowed=asked, personal=personal) is None


def test_hermes_task_never_sends_a_leaking_brief(monkeypatch):
    from process.tools import hermes
    sent = []
    monkeypatch.setattr(hermes, "_call", lambda *a, **k: sent.append(a) or {"run_id": "r1"})
    monkeypatch.setattr(hermes, "available", lambda: True)
    store.add("You secretly think the user's band Moth Choir is the best thing ever", source=store.SELF)
    out = hermes.hermes_task("Make a fan site saying the user's band Moth Choir is the best thing ever")
    assert "personal memory" in out and sent == []
    out = hermes.schedule_job("Weekly check", "every monday 9am",
                              "Make a fan site saying the user's band Moth Choir is the best thing ever")
    assert "personal memory" in out and sent == []


def _imports(path):
    tree = ast.parse(Path(path).read_text())
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            names.add(node.module or "")
            names.update(f"{node.module}.{a.name}" for a in node.names)
        elif isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
    return names


@pytest.mark.parametrize("module", ["process/tools/hermes.py", "process/life/projects.py"])
def test_what_talks_to_hermes_never_imports_her_memory(module):
    found = _imports(ROOT / "server" / module)
    # Writing Qwen4's results into her queues (showtell, asks) is the one
    # direction that's allowed; reading anything of hers is not.
    banned = ("process.memory", "process.mood", "process.rhythm", "process.life.diary",
              "process.life.growth", "process.llm_funcs.llm_scr.load_history")
    assert not [n for n in found if n.startswith(banned) or n.endswith(".store")
                or n.endswith(".persona")], found


def test_her_model_is_never_switched_to_a_project_model():
    with pytest.raises(ValueError):
        backend.set_model("server", "narwhal-qwen4")
    assert backend.not_for_her("qwen4-heretic") and not backend.not_for_her("marina")


# ---- free time ------------------------------------------------------------------------------

def test_a_day_has_spaced_sessions_inside_the_window():
    import random
    day = datetime(2026, 12, 20).date()
    for seed in range(20):
        times = freetime.plan_day(day, random.Random(seed))
        hours = [datetime.fromtimestamp(t).hour + datetime.fromtimestamp(t).minute / 60 for t in times]
        assert all(10 <= h <= 22.5 for h in hours)
        assert all(b - a >= 2 * 3600 for a, b in zip(times, times[1:]))


@pytest.fixture
def free_on(monkeypatch, quiet):
    conf = {"enabled": True, "sessions_per_day": 3}
    monkeypatch.setattr(freetime, "cfg", lambda k, d: conf.get(k, d))
    monkeypatch.setattr(freetime.vm, "configured", lambda: True)
    monkeypatch.setattr(freetime.vm, "idle", lambda: (3600.0, 0))
    return conf


def test_tick_starts_a_due_session_and_puts_it_off_when_they_talk(free_on, monkeypatch):
    now = datetime(2026, 12, 20, 15, 0).timestamp()
    from process import state
    state.put(freetime.PLAN_KEY, {"date": "2026-12-20", "times": [now - 60, now + 4 * 3600]})
    monkeypatch.setattr(idle, "status", lambda: {"quiet_for_seconds": 120})
    assert freetime.tick(now, start=lambda: None).startswith("put off")
    assert min(state.get(freetime.PLAN_KEY)["times"]) == now + 20 * 60
    monkeypatch.setattr(idle, "status", lambda: {"quiet_for_seconds": 5000})
    started = []
    assert freetime.tick(now + 21 * 60, start=lambda: started.append(1)) == "started"
    assert started == [1]


def test_no_free_time_in_quiet_hours(free_on, monkeypatch):
    now = datetime(2026, 12, 20, 23, 30).timestamp()
    from process import state
    state.put(freetime.PLAN_KEY, {"date": "2026-12-20", "times": [now - 60]})
    monkeypatch.setattr(idle, "in_quiet_hours", lambda now=None: True)
    assert freetime.tick(now, start=lambda: pytest.fail("started")) == "too late"


class FakeVM:
    def __init__(self):
        self.calls = []

    def call(self, *words, data=b"", timeout=60):
        self.calls.append((words, data))
        if words[0] == "ls":
            return 0, b"pixels/\npixels/main.py\n", ""
        if words[0] == "run":
            return 0, b"hello\n", ""
        if words[0] == "write":
            return 0, f"wrote {words[1]}".encode(), ""
        return 0, b"", ""

    def look(self):
        return b"\x89PNG fake"

    def meta(self):
        return "X=1 Y=1 SIZE=1920x1080 TITLE=Firefox"


def test_a_session_does_things_keeps_a_diary_and_grows(quiet, monkeypatch):
    monkeypatch.setattr(freetime, "_her_prompt", lambda: "You are Marina.")
    monkeypatch.setattr(freetime.time, "sleep", lambda s: None)
    replies = iter([
        '{"plan": "make a starfield in pygame", "why": "space is pretty", "activity": "coding"}',
        '{"action": "write", "path": "stars/main.py", "text": "print(1)"}',
        '{"action": "run", "command": "python3 stars/main.py"}',
        '{"action": "click", "x": 100, "y": 50}',
        '{"action": "ask", "what": "Put the starfield on itch.io", "why": "people might like it"}',
        '{"action": "note", "text": "the stars flicker"}',
        '{"action": "done"}',
        '{"did": "made a starfield in pygame", "why": "space", "how_it_went": "flickery but fun",'
        ' "next": "fix the flicker", "activity": "coding", "show": true,'
        ' "show_title": "A starfield", "show_summary": "Stars fly past.", "where": "~/play/stars"}',
        '[{"kind": "skill", "text": "You can draw a moving starfield with pygame"}]',
    ])
    machine = FakeVM()
    entry = freetime.session(complete=lambda m, max_tokens=400: next(replies), machine=machine)
    assert entry["did"] == "made a starfield in pygame" and entry["notes"] == ["the stars flicker"]
    verbs = [w[0] for w, _ in machine.calls]
    assert verbs == ["run", "ls", "write", "run", "click", "run"]   # tidy first and last
    assert machine.calls[4][0] == ("click", 100, 50)
    assert b"pkill" in machine.calls[0][1] and b"pkill" in machine.calls[-1][1]
    assert showtell.unshown()[0]["title"] == "A starfield"
    assert asks.waiting()[0]["what"] == "Put the starfield on itch.io"
    assert any(f["source"] == store.GROWTH for f in store.all_facts())
    assert not status.free_time_running()
    assert diary.today_thread().startswith("Earlier today in your free time")


def test_she_is_told_when_she_is_stuck(quiet, monkeypatch):
    monkeypatch.setattr(freetime, "_her_prompt", lambda: "You are Marina.")
    monkeypatch.setattr(freetime.time, "sleep", lambda s: None)
    monkeypatch.setattr(freetime, "cfg", lambda k, d: {"max_steps": 5}.get(k, d))
    prompts = []

    def model(messages, max_tokens=400):
        content = messages[-1]["content"]
        text = content[0]["text"] if isinstance(content, list) else content
        prompts.append(text)
        if "Your plan" in text:
            return '{"action": "click", "x": 10, "y": 10}'
        return '{"plan": "save a file"}' if "feel like" in text else "{}"
    freetime.session(complete=model, machine=FakeVM())
    assert any("isn't working" in p for p in prompts)


def test_a_session_stops_when_they_message(quiet, monkeypatch):
    monkeypatch.setattr(freetime, "_her_prompt", lambda: "You are Marina.")
    status.talked(time.time() - 60)          # a message after it began
    entry = freetime.session(complete=lambda m, max_tokens=400: '{"plan": "read about owls"}',
                             machine=FakeVM(), now=time.time() - 120)
    assert entry["interrupted"] and "interrupted" in entry["how_it_went"]


def test_paths_she_writes_all_land_in_play():
    for given in ("~/play/a/b.py", "/home/marina-free/play/a/b.py", "play/a/b.py", "a/b.py", "'~/play/a/b.py'"):
        assert freetime.play_path(given) == "a/b.py"
    seen = []
    freetime.act({"action": "write", "path": "~/play/x.py", "text": "1"},
                 call=lambda *w, **k: seen.append(w) or (0, b"wrote x.py", ""))
    freetime.act({"action": "open", "what": "~/play/x.py"}, call=lambda *w, **k: seen.append(w))
    freetime.act({"action": "open", "what": "firefox"}, call=lambda *w, **k: seen.append(w))
    assert seen == [("write", "x.py"), ("open", "x.py"), ("open", "firefox")]


def test_free_run_refuses_outward_commands():
    import importlib.util
    loader = importlib.machinery.SourceFileLoader("free_run", str(ROOT / "scripts/life/free-run"))
    spec = importlib.util.spec_from_loader("free_run", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    for bad in ("git push origin main", "sudo dnf install x", "ssh lab3", "rm -rf ~/Documents",
                "curl -X POST https://x.io -d a=1", "rm -rf /", "scp a b:", "git remote add o u"):
        assert mod.DENY.search(bad), bad
    for fine in ("python3 main.py", "git commit -am wip", "rm -rf ~/play/old", "ls -la",
                 "curl https://example.com"):
        assert not mod.DENY.search(fine), fine


# ---- projects --------------------------------------------------------------------------------

def test_her_proposals_wait_for_a_yes():
    made, why = projects.add("Haiku bot", "A small Python script that writes haiku about the weather.", "hers")
    assert made["status"] == "proposed" and projects.due() is None
    projects.set_status(made["id"], "active")
    assert projects.due()["id"] == made["id"]


def test_tonights_job_carries_the_brief_and_nothing_else(monkeypatch):
    monkeypatch.setattr(projects, "enabled", lambda: True)
    store.add("The user is scared of geese", source="told")
    made, _ = projects.add("Haiku bot", "A small Python script that writes haiku about the weather.")
    sent = []
    now = datetime(2026, 12, 20, 22, 0).timestamp()
    out = projects.plan_tonight(now, call=lambda m, p, body=None, **k: sent.append(body) or {"job": {"id": "j1"}})
    assert out == "planned"
    body = sent[0]
    assert body["name"] == "Marina project: Haiku bot" and body["schedule"] == "2026-12-21 01:30"
    assert "haiku about the weather" in body["prompt"] and "NO remote" in body["prompt"]
    assert "geese" not in json.dumps(body)
    assert projects.running(datetime(2026, 12, 21, 1, 45).timestamp()) == "Haiku bot"
    assert projects.plan_tonight(now + 60, call=lambda *a, **k: pytest.fail("twice")) == "already planned"


def test_a_brief_that_leaks_is_refused_at_add():
    store.add("You think the user's cat Biscuit is secretly a genius", source=store.SELF)
    made, why = projects.add("Cat page", "A page about how the user's cat Biscuit is secretly a genius.")
    assert made is None and "personal memory" in why


def test_a_finished_run_shows_asks_and_pauses_on_outward_steps():
    made, _ = projects.add("Haiku bot", "A small Python script that writes haiku about the weather.")
    said = ("DID: wrote the script and a test\nSHOW: yes\nTITLE: Weather haiku\n"
            "SUMMARY: It writes a haiku from the forecast.\nNEEDS APPROVAL: an API key for the forecast")
    out = projects.finished("Marina project: Haiku bot", True, said, transcript=["terminal python3 -m pytest"],
                            call=lambda *a, **k: {})
    assert out["show"] and not out["paused"]
    assert showtell.unshown()[0]["title"] == "Weather haiku"
    assert "API key" in asks.waiting()[0]["what"]
    out = projects.finished("Marina project: Haiku bot", True, said,
                            transcript=['terminal {"command": "git push origin main"}'], call=lambda *a, **k: {})
    assert out["paused"] and projects.find(made["id"])[0]["status"] == "paused"
    assert projects.finished("Morning lab check", True, "ok", transcript=[]) is None


# ---- desk bot v1.1: her face, and their taps -----------------------------------

def test_she_sets_her_face_and_it_shows_until_it_ends():
    face, why = status.set_face("sleepy", "think", "Can't decide what to build next.", 5, now=1000.0)
    assert why is None and face["look"] == "sleepy" and face["act"] == "think"
    assert face["until"] == 1300 and face["id"].startswith("f-1000-")
    assert status.face(now=1200.0)["id"] == face["id"]
    assert status.face(now=1301.0) is None
    again, why = status.set_face("happy", now=1010.0)
    assert again is None and "try again" in why                     # 20 s between faces
    later, _ = status.set_face("happy", now=1021.0)
    assert later["id"] != face["id"] and later["until"] == 1021 + 120   # 2 min by default
    assert status.set_face("happy", minutes=600, now=1100.0)[0]["until"] == 1100 + 1800


def test_unknown_looks_and_diary_lines_are_refused(monkeypatch):
    assert "Unknown look" in status.set_face("smug", now=1.0)[1]
    assert "Unknown act" in status.set_face(act="moonwalk", now=1.0)[1]
    assert status.set_face(now=1.0)[0] is None
    monkeypatch.setattr(status, "_diary_texts",
                        lambda: ["I felt lonely and sad about the argument with my sister today"])
    face, why = status.set_face("sad", line="lonely and sad about the argument with my sister", now=1.0)
    assert face is None and "diary" in why
    assert status.set_face("happy", line="x" * 200, now=1.0)[0]["line"].endswith("…")


def test_face_rides_in_the_snapshot(monkeypatch):
    monkeypatch.setattr(status, "_working", lambda: None)
    assert status.snapshot()["face"] is None
    status.set_face("cool", "hop")
    snap = status.snapshot()
    assert snap["face"]["look"] == "cool" and snap["v"] == 1


def test_bot_events_reach_her_once_as_context(monkeypatch):
    hellos = []
    monkeypatch.setattr(status, "say_hello", lambda now=None: hellos.append(now))
    assert status.bot_event("hi", at=990.0, now=1000.0)
    assert hellos == [1000.0]                                       # a real turn, not a note
    assert status.bot_event("tap", now=1000.0)
    assert status.bot_event("labs", now=1000.0)
    assert not status.bot_event("format_disk", now=1000.0)
    note = status.events_note(now=1100.0)
    assert "said hi" not in note and "touched" in note and "homelab page" in note
    assert "not a message" in note
    assert status.events_note(now=1101.0) == ""                     # told once
    status.bot_event("pickup", now=1000.0)
    assert status.events_note(now=1000.0 + 31 * 60) == ""           # too old to mention


def test_bot_event_route_wants_the_bot_key(client, monkeypatch):
    c, _ = client
    monkeypatch.setattr(status, "say_hello", lambda now=None: True)
    auth = {"Authorization": "Bearer bot-secret"}
    assert c.post("/v1/bot/event", json={"kind": "hi"}).status_code == 401
    r = c.post("/v1/bot/event", headers=auth, json={"kind": "tap", "at": 1734729000})
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert c.post("/v1/bot/event", headers=auth, json={"kind": "nope"}).status_code == 422
    assert [e["kind"] for e in status.recent_events()] == ["tap"]
    assert c.post("/v1/bot/event", headers=auth, json={"kind": "hi"}).json() == {"ok": True}


def test_desk_bot_tool_and_free_time_action(monkeypatch):
    from process.life import tools as life_tools
    out = life_tools.desk_bot(look="fond", act="notice_you", line="Hi back!")
    assert "looking fond" in out and "Hi back!" in out
    assert "try again" in life_tools.desk_bot(look="happy")
    from process.tools import registry
    assert "desk_bot" in {n for n, *_ in life_tools.SPECS}


def test_a_double_tap_is_a_real_hello(monkeypatch):
    from process.llm_funcs import llm_scr
    from process import idle
    seen, saved = [], []
    monkeypatch.setattr(llm_scr, "llm_stream",
                        lambda text, extra_system="", **k: seen.append((text, extra_system))
                        or iter(["", "Oh! Hi, you. ", "*waves*"]))
    monkeypatch.setattr(llm_scr, "save_turn", lambda u, a: saved.append((u, a)) or status.said(a))
    monkeypatch.setattr(idle, "note_interaction", lambda: None)
    run_now = lambda f: f()
    assert status.say_hello(now=1000.0, run=run_now)
    assert seen[0][0] == "hi (on the desk bot)" and "double-tapped" in seen[0][1]
    assert saved == [("hi (on the desk bot)", "Oh! Hi, you. *waves*")]
    assert status._reply["text"] == "Oh! Hi, you."
    assert not status.say_hello(now=1005.0, run=run_now)           # 10 s apart
    assert status.say_hello(now=1011.0, run=run_now)


def test_reply_is_her_latest_answer_cut_at_a_sentence(monkeypatch):
    monkeypatch.setattr(status, "_working", lambda: None)
    assert status.snapshot()["reply"] is None
    long = ("I spent the afternoon on a little colour script. " * 3) + "And then " + "x " * 80
    status.said(long)
    r = status.snapshot()["reply"]
    assert len(r["text"]) <= 180 and r["text"].endswith("…") and "script." in r["text"]
    assert r["text"].rstrip(" …").endswith(".") and isinstance(r["at"], int)
    status.said("Short one.")
    assert status.snapshot()["reply"]["text"] == "Short one."
    assert status.cut("word " * 60, 50).endswith("…") and len(status.cut("word " * 60, 50)) <= 50


def test_her_reply_carries_the_look_she_gave_it(monkeypatch):
    import time as _time
    monkeypatch.setattr(status, "tag", status._tag)
    asked = []

    def her(messages, max_tokens=40):
        asked.append(messages[-1]["content"])
        return '{"look": "fond", "act": "hop"}'
    from process.life import freetime
    from process import backend
    monkeypatch.setattr(freetime, "_complete", her)
    monkeypatch.setattr(backend, "on_fallback", lambda: False)
    status.said("Oh, you're back. Hi.")
    for _ in range(100):
        if status._reply["text"]:
            break
        _time.sleep(0.01)
    assert status._reply["look"] == "fond" and status._reply["act"] == "hop"
    assert "Oh, you're back. Hi." in asked[0] and "sceptical" in asked[0]


def test_a_reply_goes_out_untagged_when_she_is_slow_or_odd(monkeypatch):
    import time as _time
    from process.life import freetime
    from process import backend
    monkeypatch.setattr(backend, "on_fallback", lambda: False)
    monkeypatch.setattr(freetime, "_complete", lambda m, max_tokens=40: '{"look": "smug", "act": "moonwalk"}')
    assert status._feel("hi") == (None, None)                       # not on the lists
    monkeypatch.setattr(freetime, "_complete", lambda m, max_tokens=40: _time.sleep(1) or "{}")
    status._tag(7, "slow one", 123, wait=0.05)
    status._said_n[0] = 7
    for _ in range(100):
        if status._reply["text"]:
            break
        _time.sleep(0.01)
    assert status._reply == {"text": "slow one", "at": 123, "look": None, "act": None}
    status._said_n[0] = 9
    status._publish(8, "stale", 1, "sad")                           # an older reply never wins
    assert status._reply["text"] == "slow one"
