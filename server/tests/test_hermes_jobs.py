"""Her bridge tools for Hermes's scheduled jobs and the Works on switch."""
import io
import json
import urllib.error

import pytest

from process.tools import hermes


@pytest.fixture
def api(monkeypatch):
    calls = []
    replies = {}

    def call(method, path, body=None, headers=None, timeout=30):
        calls.append((method, path, body))
        reply = replies.get((method, path.split("?")[0]))
        if isinstance(reply, Exception):
            raise reply
        return reply(body) if callable(reply) else reply or {}

    monkeypatch.setattr(hermes, "_call", call)
    monkeypatch.setattr(hermes, "available", lambda: True)
    monkeypatch.setattr(hermes.time, "sleep", lambda s: None)
    return calls, replies


def test_schedule_job_sends_a_standalone_prompt(api):
    calls, replies = api
    replies[("POST", "/api/jobs")] = lambda body: {"job": {
        "id": "abc123", "name": body["name"], "schedule_display": "every weekday 8am",
        "next_run_at": "2026-12-18T08:00:00+00:00"}}
    out = hermes.schedule_job("Morning lab check", "every weekday 8am", "Check every lab node is up.")
    method, path, body = calls[-1]
    assert (method, path) == ("POST", "/api/jobs")
    assert body["schedule"] == "every weekday 8am" and body["deliver"] == "local"
    assert body["prompt"].startswith("Check every lab node is up.")
    assert "desk.py where" in body["prompt"]
    assert "Scheduled 'Morning lab check'" in out and "Work mode" in out and "next run" in out


def test_schedule_job_passes_on_hermess_reason(api):
    _, replies = api
    replies[("POST", "/api/jobs")] = urllib.error.HTTPError(
        "u", 400, "bad", {}, io.BytesIO(json.dumps({"error": "Invalid schedule 'tomorrowish'"}).encode()))
    out = hermes.schedule_job("X", "tomorrowish", "Do the thing properly.")
    assert "Invalid schedule 'tomorrowish'" in out and "every day 9am" in out


def test_schedule_job_needs_all_parts(api):
    calls, _ = api
    assert "needs" in hermes.schedule_job("", "in 5m", "Do the thing properly.")
    assert not calls


def test_list_and_cancel_by_name(api):
    calls, replies = api
    replies[("GET", "/api/jobs")] = {"jobs": [
        {"id": "a1", "name": "Morning lab check", "schedule_display": "every weekday 8am",
         "state": "scheduled", "next_run_at": "2026-12-18T08:00:00+00:00"},
        {"id": "b2", "name": "Backup notes", "schedule_display": "every day 11pm",
         "state": "paused", "enabled": False}]}
    listing = hermes.scheduled_jobs()
    assert "Morning lab check [a1]" in listing and "paused" in listing
    assert "Deleted the job 'Backup notes'" in hermes.cancel_job("backup")
    assert calls[-1][:2] == ("DELETE", "/api/jobs/b2")
    assert "No job matches" in hermes.cancel_job("nothing like it")


def test_cancel_asks_when_ambiguous(api):
    _, replies = api
    replies[("GET", "/api/jobs")] = {"jobs": [{"id": "a1", "name": "Lab check"}, {"id": "a2", "name": "Lab check 2"}]}
    assert "More than one" in hermes.cancel_job("lab")


def test_set_works_on_waits_for_the_switch(api, monkeypatch):
    calls, replies = api
    replies[("POST", "/v1/runs")] = {"run_id": "run_1"}
    monkeypatch.setattr(hermes, "_status", lambda run_id: {
        "status": "completed", "output": "Marina now works on the Fedora desktop."})
    out = hermes.set_works_on("fedora")
    assert out.startswith("Done") and "Fedora" in out
    assert "desk.py use fedora" in calls[-1][2]["input"]
    assert calls[-1][2]["model"] == "gpt-6-luna"
    assert hermes.set_works_on("windows") == "Say 'mac' or 'fedora'."


def test_set_works_on_reports_a_failed_switch(api, monkeypatch):
    _, replies = api
    replies[("POST", "/v1/runs")] = {"run_id": "run_2"}
    monkeypatch.setattr(hermes, "_status", lambda run_id: {"status": "failed", "output": "no such file"})
    assert hermes.set_works_on("mac").startswith("Hermes couldn't flip the switch")


def test_finished_jobs_are_pushed_once(api, monkeypatch):
    calls, replies = api
    store = {}
    from process import state
    monkeypatch.setattr(state, "get", lambda key, default=None: store.get(key, default))
    monkeypatch.setattr(state, "put", lambda key, value: store.__setitem__(key, value))
    jobs = [{"id": "a1", "name": "Lab check", "last_run_at": "t1", "last_status": "ok",
             "state": "scheduled", "next_run_at": "2026-12-18T08:00:00+00:00"}]
    replies[("GET", "/api/jobs")] = lambda body: {"jobs": jobs}
    replies[("GET", "/api/sessions")] = {"object": "list", "data": [
        {"id": "old", "title": "Lab check · Dec 16 08:00", "started_at": 1},
        {"id": "new", "title": "Lab check · Dec 17 08:00", "started_at": 2},
        {"id": "x", "title": "Other · Dec 17", "started_at": 3}]}
    replies[("GET", "/api/sessions/new/messages")] = {"data": [
        {"role": "user", "content": "check"}, {"role": "assistant", "content": "All 5 nodes are up."}]}
    sent = []
    send = lambda text, **kw: sent.append((text, kw))
    assert hermes.check_jobs(send) == 0          # first look only remembers
    assert hermes.check_jobs(send) == 0          # nothing new
    jobs[0]["last_run_at"] = "t2"
    assert hermes.check_jobs(send) == 1
    text, kw = sent[-1]
    assert text.startswith("All 5 nodes are up.") and "Next run" in text
    assert kw["title"] == "Done: Lab check"
    jobs[0].update(last_run_at="t3", last_status="error", last_error="Model unreachable")
    assert hermes.check_jobs(send) == 1
    assert sent[-1][0].startswith("Model unreachable") and sent[-1][1]["title"] == "Failed: Lab check"
    assert hermes.check_jobs(send) == 0
