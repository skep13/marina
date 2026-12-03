"""Muting her (no starting conversations) outlasts a bridge restart."""
from process import idle


def test_mute_is_kept_across_a_restart(monkeypatch):
    monkeypatch.setattr(idle, "_muted", None)
    assert idle.muted() is False
    idle.set_muted(True)
    monkeypatch.setattr(idle, "_muted", None)      # as after a restart
    assert idle.muted() is True
    assert idle.status()["muted"] is True
    assert idle.due(roll=0.0) is False
    idle.set_muted(False)
    monkeypatch.setattr(idle, "_muted", None)
    assert idle.muted() is False
