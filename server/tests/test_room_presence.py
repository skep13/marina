import importlib.util
from pathlib import Path

from process import push
from process.tools import home


def _capture(monkeypatch):
    sent = []
    monkeypatch.setattr(push, "_publish", lambda text, title, priority, tags:
                        sent.append((text, title, priority)) or True)
    return sent


def test_said_in_the_room_leaves_only_a_silent_copy(monkeypatch):
    sent = _capture(monkeypatch)
    calls = []
    monkeypatch.setattr(push, "router", lambda text, title, verbatim:
                        calls.append((text, verbatim)) or True)
    assert push.send("Backup done", title="Done: backup", verbatim=True)
    assert calls == [("Backup done", True)]
    assert sent == [("Backup done", "Done: backup", 1)]


def test_out_of_the_room_it_is_a_normal_push(monkeypatch):
    sent = _capture(monkeypatch)
    monkeypatch.setattr(push, "router", lambda *a: False)
    assert push.send("hi", priority=4)
    assert sent == [("hi", "Marina", 4)]


def test_speak_false_and_a_broken_router_still_push(monkeypatch):
    sent = _capture(monkeypatch)
    called = []
    monkeypatch.setattr(push, "router", lambda *a: called.append(1) or True)
    push.send("opener", speak=False)
    assert not called and sent[-1][2] is None

    def broken(*a):
        raise OSError("HA down")
    monkeypatch.setattr(push, "router", broken)
    push.send("reminder")
    assert sent[-1] == ("reminder", "Marina", None)


def test_in_room_reads_the_sensor_and_tolerates_failure(monkeypatch):
    monkeypatch.setattr(home, "URL", "http://ha")
    monkeypatch.setattr(home, "PRESENCE", "binary_sensor.in_my_room")
    for st, want in (("on", True), ("off", False), ("unavailable", None)):
        monkeypatch.setattr(home, "_call", lambda *a, _st=st, **k: {"state": _st})
        assert home.in_room(max_age=0) is want

    def down(*a, **k):
        raise OSError("no route")
    monkeypatch.setattr(home, "_call", down)
    assert home.in_room(max_age=0) is None
    monkeypatch.setattr(home, "PRESENCE", "")
    assert home.in_room(max_age=0) is None


def _presence_module():
    path = Path(__file__).resolve().parents[2] / "satellite" / "room_presence.py"
    spec = importlib.util.spec_from_file_location("room_presence", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_lab2_decides_with_a_hold_that_lights_stretch():
    rp = _presence_module()
    now = 100_000.0
    assert not rp.decide(now, 0, [])                               # never seen
    assert rp.decide(now, now - 60, [])                            # just seen
    assert not rp.decide(now, now - rp.HOLD - 1, [])               # gone a while
    assert rp.decide(now, now - rp.HOLD - 1, ["light.lamp"])       # light on: still in
    assert not rp.decide(now, now - rp.LIGHT_HOLD - 1, ["light.lamp"])
