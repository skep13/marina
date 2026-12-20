import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest


@pytest.fixture(autouse=True)
def _her_state_stays_out_of_the_repo(tmp_path, monkeypatch):
    """Her mood and the like are saved after every exchange; tests keep theirs
    in a temporary folder and start from her usual self."""
    from process import state
    monkeypatch.setattr(state, "_path", lambda: tmp_path / "state.json")
    monkeypatch.setattr(state.shared, "enabled", lambda: False)
    state.forget()
    yield
    state.forget()


@pytest.fixture(autouse=True)
def _her_life_stays_out_of_the_repo(tmp_path, monkeypatch):
    """Her diary, queues and projects (process.life) and her memory file go
    to a temporary folder, so a test never reads or writes the real ones
    (the brief checker reads her memory on every Hermes call)."""
    from process.life import files, firewall, showtell, status
    from process.memory import store
    monkeypatch.setattr(files, "folder", lambda: tmp_path / "life")
    monkeypatch.setattr(store, "MEMORY_FILE", tmp_path / "memory.json")
    monkeypatch.setattr(firewall, "_their_latest", lambda: "")
    showtell.forget_offers()
    status.free_time_ended()
    status.talked(0.0)
    status._face.update(face=None, set_at=float("-inf"))
    status._events.clear()
    status._reply.update(text=None, at=None, look=None, act=None)
    monkeypatch.setattr(status, "tag", lambda n, text, at, wait=0: status._publish(n, text, at))
    status._hello.update(at=0.0, busy=False)
    yield

