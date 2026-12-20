"""Bigger work handed to Hermes, the agent on the Mac.

Hermes runs as the macOS user `agent` and works in /Users/Shared/agent-work.
Its API server listens on the Mac's own loopback only. The bridge reaches it
through a reverse SSH tunnel the Mac opens into this container
(desktop/hermes-tunnel.sh), so here it is http://127.0.0.1:18642 and nothing
else on the network can see it.

A task becomes a Hermes run (POST /v1/runs): it starts at once and keeps
going after she replies. One watcher thread polls the runs; when one ends
she is told, like a timer going off, and if they asked to be kept posted
she gets the run's latest activity every so many minutes to pass on. Asked
for out loud, all of that is said on the room speaker.

Set up by `hermes:` in character_config.yaml:
  hermes:
    url: http://127.0.0.1:18642        # the tunnel's end
    key_file: hermes-api-key           # in the data folder, mode 600
"""
import json
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from process.config import load_config, resolve_data

_cfg = load_config().get("hermes") or {}
URL = str(_cfg.get("url") or "http://127.0.0.1:18642").rstrip("/")
POLL_SECONDS = 30
TERMINAL = {"completed", "failed", "cancelled", "interrupted"}
_KEY = "hermes_runs"

# Which model Hermes uses for a task. Unset: Hermes' own default (Qwen4).
MODELS = {
    "claude": ("claude-subscription-directsdk-experimental", "sonnet"),
    "chatgpt": ("openai-codex", "gpt-6-luna"),
    "qwen4": ("custom:lab3", "narwhal-qwen4"),
}

on_news = None      # set by the tool registry: announce(text, speaker=...)
# Told when a run or a scheduled job ends: listener(name, ok, said). The desk
# bot's status and the nightly projects listen (process.life); they are
# handed what Hermes said, and nothing goes the other way.
job_listeners = []


def _ended(name, ok, said=""):
    for listener in list(job_listeners):
        try:
            listener(name, ok, said)
        except Exception as e:
            print(f"[hermes] listener: {type(e).__name__}: {e}", flush=True)


def _key_path():
    raw = str(_cfg.get("key_file") or "hermes-api-key")
    p = Path(raw).expanduser()
    return p if p.is_absolute() else resolve_data(raw)


def _key():
    try:
        return _key_path().read_text().strip()
    except OSError:
        return ""


def available():
    return _cfg.get("enabled", True) is not False and bool(_key())


def _call(method, path, body=None, headers=None, timeout=30):
    req = urllib.request.Request(
        URL + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {_key()}", "Content-Type": "application/json",
                 **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    return json.loads(raw) if raw else {}


def _fail(e):
    if isinstance(e, urllib.error.HTTPError):
        if e.code in (401, 403):
            return "Hermes refused the key."
        if e.code == 429:
            return "Hermes is busy with too many runs; try again in a bit."
        return f"Hermes answered with an error ({e.code})."
    return ("Hermes on the Mac can't be reached. The Mac may be asleep or off, "
            "or its tunnel to me is down.")


# ---- the runs she has started --------------------------------------------

def _runs():
    from process import state
    return [r for r in (state.get(_KEY, []) or []) if isinstance(r, dict)]


def _save(runs):
    from process import state
    state.put(_KEY, runs[-30:])


def _every(minutes):
    try:
        minutes = float(minutes or 0)
    except (TypeError, ValueError):
        return 0
    return 0 if minutes <= 0 else max(5.0, min(120.0, minutes))


def _guard(text):
    """Her personal memory never goes to Hermes: None, or why it can't go.
    (process.life.firewall reads her memory to compare; this module never does.)"""
    from process.life import firewall
    return firewall.check(text)


BRIEF = ("\n\nWork in /Users/Shared/agent-work unless the task names another folder. "
         "Check your work runs (tests, or running it). Don't push or deploy anything "
         "unless the task says to. Finish with a few plain sentences: what you did, how "
         "you checked it, and anything left for them to decide.")


def hermes_task(task, name="", model="", update_every_minutes=0):
    """Start a Hermes run on the Mac and keep an eye on it."""
    task = (task or "").strip()
    if len(task) < 10:
        return "Give Hermes the whole task: what to do, where, and how to check it."
    if not available():
        return "Hermes isn't set up for me yet (no API key on this side)."
    refused = _guard(task)
    if refused:
        return refused
    from process.llm_funcs import llm_scr
    body = {"input": task + BRIEF}
    choice = (model or "").strip().lower()
    if choice and choice not in MODELS:
        return f"Pick one of {', '.join(MODELS)} for the model, or leave it empty."
    if choice:
        body["provider"], body["model"] = MODELS[choice]
    try:
        out = _call("POST", "/v1/runs", body, headers={"Idempotency-Key": uuid.uuid4().hex})
    except (urllib.error.URLError, OSError, ValueError) as e:
        return _fail(e)
    run_id = out.get("run_id")
    if not run_id:
        return "Hermes didn't start the task."
    every = _every(update_every_minutes)
    run = {"id": run_id, "name": (name or task.splitlines()[0])[:120],
           "model": choice or "default", "started": time.time(), "done": False,
           "speaker": llm_scr._voice(), "every": every,
           "next_update": time.time() + every * 60 if every else None,
           "session": out.get("session_id"), "asked": False}
    _save(_runs() + [run])
    _watch()
    print(f"[hermes] started run {run_id}: {run['name']}", flush=True)
    updates = f" You'll get a progress update every {every:g} minutes to pass on." if every else ""
    return (f"Hermes is on it on the Mac (run {run_id}, {run['name']}). It keeps going "
            "after you reply and you'll be told when it's done." + updates)


def _status(run_id):
    return _call("GET", f"/v1/runs/{run_id}", timeout=20)


def _latest(run, limit=6):
    """The last few things Hermes did in this run, as plain text."""
    session = run.get("session")
    if not session:
        return ""
    try:
        out = _call("GET", f"/api/sessions/{session}/messages?inline_images=false", timeout=20)
    except (urllib.error.URLError, OSError, ValueError):
        return ""
    items = out.get("messages") if isinstance(out, dict) else out
    lines = []
    for m in (items or [])[-limit:]:
        if not isinstance(m, dict):
            continue
        content = m.get("content")
        if isinstance(content, list):
            content = " ".join(str(p.get("text", "")) for p in content if isinstance(p, dict))
        for call in m.get("tool_calls") or []:
            fn = (call or {}).get("function") or {}
            lines.append(f"[{m.get('role')}] used {fn.get('name', 'a tool')}")
        if content:
            lines.append(f"[{m.get('role')}] {str(content)[:300]}")
    return "\n".join(lines)[-1500:]


def hermes_status(run_id=""):
    runs = _runs()
    if run_id:
        runs = [r for r in runs if r["id"] == run_id]
        if not runs:
            return f"No Hermes run {run_id}."
    else:
        runs = runs[-5:]
    if not runs:
        return "No Hermes tasks started yet."
    lines = []
    for r in runs:
        try:
            st = _status(r["id"])
        except (urllib.error.URLError, OSError, ValueError) as e:
            lines.append(f"{r['id']} {r['name']}: {_fail(e)}")
            continue
        line = f"{r['id']} {r['name']}: {st.get('status', 'unknown')}"
        if st.get("output"):
            line += f"\n{str(st['output'])[-800:]}"
        elif st.get("status") not in TERMINAL:
            latest = _latest(r, 3)
            line += f"\n{latest}" if latest else ""
        lines.append(line)
    return "\n\n".join(lines)


def hermes_stop(run_id):
    if not any(r["id"] == run_id for r in _runs()):
        return f"No Hermes run {run_id}."
    try:
        _call("POST", f"/v1/runs/{run_id}/stop", {})
    except (urllib.error.URLError, OSError, ValueError) as e:
        return _fail(e)
    return f"Asked Hermes to stop run {run_id}."


# ---- watching -------------------------------------------------------------

def _tell(run, text):
    if on_news:
        on_news(text, speaker=bool(run.get("speaker")))


def check_runs():
    """Look at unfinished runs once. Returns how many are still going."""
    from process import idle
    runs = _runs()
    going = [r for r in runs if not r.get("done")]
    changed = False
    now = time.time()
    for r in going:
        try:
            st = _status(r["id"])
        except urllib.error.HTTPError as e:
            if e.code == 404:
                r["done"] = True
                changed = True
            continue
        except (urllib.error.URLError, OSError, ValueError):
            continue        # the Mac asleep or the tunnel down: try again later
        status = st.get("status", "unknown")
        took = max(1, round((now - r.get("started", now)) / 60))
        if status in TERMINAL:
            r["done"] = True
            changed = True
            print(f"[hermes] run {r['id']} {status}", flush=True)
            _ended(r["name"], status == "completed", str(st.get("output") or ""))
            _tell(r, f"The task you gave Hermes on the Mac has {status}: {r['name']}. It "
                     f"took about {took} minute{'s' if took != 1 else ''}. What Hermes "
                     f"said at the end:\n{str(st.get('output') or '(nothing)')[-1500:]}\n"
                     "Tell them how it went in a sentence or two, in your own words: "
                     "what got done, and if it failed, what failed.")
        elif status == "waiting_for_approval" and not r.get("asked"):
            r["asked"] = True
            changed = True
            _tell(r, f"Hermes is waiting for their approval before going on with: "
                     f"{r['name']}. Tell them in one sentence to approve it in Hermes on the Mac.")
        elif r.get("every") and now >= (r.get("next_update") or 0):
            r["next_update"] = now + r["every"] * 60
            changed = True
            if not idle.in_quiet_hours():
                _tell(r, f"The task you gave Hermes on the Mac is still going: {r['name']}, "
                         f"about {took} minute{'s' if took != 1 else ''} in. What it has been doing lately:\n"
                         f"{_latest(r) or '(nothing to show yet)'}\n"
                         "Give them a short progress update, in one or two sentences, in "
                         "your own words. Don't read out code, paths or tool names.")
    if changed:
        _save(runs)
    return sum(1 for r in runs if not r.get("done"))


_watching = False
_lock = threading.Lock()


def _watch():
    global _watching
    with _lock:
        if _watching:
            return
        _watching = True

    def loop():
        global _watching
        while True:
            time.sleep(POLL_SECONDS)
            try:
                if not check_runs():
                    with _lock:
                        _watching = False
                    return
            except Exception as e:
                print(f"[hermes] watch: {type(e).__name__}: {e}", flush=True)

    threading.Thread(target=loop, daemon=True, name="hermes-runs").start()


def start(announce):
    """Deliver news through `announce(text, speaker=...)`; resume watching
    runs that were still going before a restart."""
    global on_news
    on_news = announce
    if any(not r.get("done") for r in _runs()):
        _watch()
    if available():
        threading.Thread(target=_watch_jobs, daemon=True, name="hermes-jobs").start()


# ---- scheduled jobs and where she works ------------------------------------
# Jobs are Hermes's own cron jobs, so they show up in the Marina app's Work
# mode ("Scheduled jobs") next to ones made there or by asking Hermes.

JOB_BRIEF = ("\n\n(Scheduled by Marina for Jacob. This runs on its own with no chat "
             "history. If it needs a screen, apps or files, first check "
             "`python3 ~/.hermes/skills/smart-home/marina-home/desk.py where` and work on "
             "that computer. Finish with a few plain sentences on what you did.)")


def _said(e):
    """Hermes's own reason for a rejected request ("Invalid duration ..."), if any."""
    if isinstance(e, urllib.error.HTTPError) and e.code == 400:
        try:
            return str(json.loads(e.read() or b"{}").get("error") or "")[:300]
        except (ValueError, OSError):
            return ""
    return ""


def _when(iso):
    if not iso:
        return ""
    try:
        from datetime import datetime
        moment = datetime.fromisoformat(str(iso)).astimezone()
    except ValueError:
        return str(iso)
    return moment.strftime("%a %d %b at %H:%M").replace(" 0", " ")


def schedule_job(name, when, task):
    """Make a Hermes cron job: once ("in 30m", "2026-12-24 09:00") or repeating."""
    name, when, task = (name or "").strip(), (when or "").strip(), (task or "").strip()
    if not name or not when or len(task) < 10:
        return "A job needs a short name, when to run, and the whole task."
    if not available():
        return "Hermes isn't set up for me yet (no API key on this side)."
    refused = _guard(f"{name}\n{task}")
    if refused:
        return refused
    try:
        out = _call("POST", "/api/jobs", {"name": name[:200], "schedule": when[:120],
                                          "prompt": (task + JOB_BRIEF)[:5000], "deliver": "local"})
    except (urllib.error.URLError, OSError, ValueError) as e:
        why = _said(e)
        if why:
            return (f"Hermes didn't take that time: {why} Use 'in 30m', 'every 2h', "
                    "'every day 9am', 'every weekday 8am', 'every monday 9am', or a date "
                    "like '2026-12-24 09:00'.")
        return _fail(e)
    job = out.get("job") or {}
    if not job.get("id"):
        return "Hermes didn't make the job."
    nxt = _when(job.get("next_run_at"))
    return (f"Scheduled '{job.get('name', name)}' ({job.get('schedule_display', when)})"
            + (f", next run {nxt}" if nxt else "") + ". It's in the app's Work mode under "
            "Scheduled jobs, where its results show up too.")


def scheduled_jobs():
    if not available():
        return "Hermes isn't set up for me yet (no API key on this side)."
    try:
        jobs = _call("GET", "/api/jobs?include_disabled=true").get("jobs") or []
    except (urllib.error.URLError, OSError, ValueError) as e:
        return _fail(e)
    if not jobs:
        return "No scheduled jobs."
    lines = []
    for j in jobs:
        state = "paused" if j.get("enabled") is False and j.get("state") != "completed" else j.get("state") or ""
        nxt = _when(j.get("next_run_at")) if state not in ("paused", "completed") else ""
        last = f", last run {j.get('last_status')}" if j.get("last_status") else ""
        lines.append(f"- {j.get('name')} [{j.get('id')}]: {j.get('schedule_display', '')}, {state}"
                     + (f", next {nxt}" if nxt else "") + last)
    return "\n".join(lines)


def cancel_job(job):
    """Delete a job by its id or (part of) its name."""
    want = (job or "").strip()
    if not want:
        return "Which job? Give its name or id."
    try:
        jobs = _call("GET", "/api/jobs?include_disabled=true").get("jobs") or []
    except (urllib.error.URLError, OSError, ValueError) as e:
        return _fail(e)
    hits = [j for j in jobs if j.get("id") == want] or \
           [j for j in jobs if want.lower() in str(j.get("name", "")).lower()]
    if not hits:
        return "No job matches that. " + scheduled_jobs()
    if len(hits) > 1:
        return "More than one job matches; say which: " + ", ".join(
            f"{j.get('name')} [{j.get('id')}]" for j in hits)
    try:
        _call("DELETE", f"/api/jobs/{hits[0]['id']}")
    except (urllib.error.URLError, OSError, ValueError) as e:
        return _fail(e)
    return f"Deleted the job '{hits[0].get('name')}'."


DESK = "python3 ~/.hermes/skills/smart-home/marina-home/desk.py"


def set_works_on(target):
    """Flip the Works on switch (a file on the Mac) through a quick Hermes run."""
    target = (target or "").strip().lower()
    target = {"vm": "fedora", "linux": "fedora", "desk": "fedora", "macbook": "mac"}.get(target, target)
    if target not in ("mac", "fedora"):
        return "Say 'mac' or 'fedora'."
    if not available():
        return "Hermes isn't set up for me yet (no API key on this side)."
    provider, model = MODELS["chatgpt"]
    try:
        run = _call("POST", "/v1/runs", {
            "provider": provider, "model": model,
            "input": f"Run exactly this one terminal command and nothing else: {DESK} use {target}\n"
                     "Then reply with its output, word for word."},
            headers={"Idempotency-Key": uuid.uuid4().hex})
    except (urllib.error.URLError, OSError, ValueError) as e:
        return _fail(e)
    run_id = run.get("run_id")
    deadline = time.time() + 40
    while run_id and time.time() < deadline:
        time.sleep(3)
        try:
            out = _status(run_id)
        except (urllib.error.URLError, OSError, ValueError):
            continue
        if out.get("status") in TERMINAL:
            text = str(out.get("output") or "")
            expect = "the fedora desktop" if target == "fedora" else "this mac"
            if out.get("status") == "completed" and expect in text.lower():
                return ("Done: computer work now goes to the Fedora desktop."
                        if target == "fedora" else "Done: computer work now happens on the Mac.")
            return "Hermes couldn't flip the switch: " + text[:200]
    return f"Switching to {'Fedora' if target == 'fedora' else 'the Mac'}; Hermes is still on it."


# ---- telling their phone when a scheduled job has run -------------------------
# Every scheduled job's run is pushed through ntfy (process.push): its name,
# whether it worked, and the end of what Hermes said. Hermes keeps the full
# result, which the app's Work mode opens with "Result".

JOBS_SEEN = "hermes_jobs_seen"
JOB_POLL_SECONDS = 60


def _job_result(name):
    """The last thing Hermes said in the newest run of the job called `name`."""
    try:
        out = _call("GET", "/api/sessions?source=cron&limit=50", timeout=20)
    except (urllib.error.URLError, OSError, ValueError):
        return ""
    chats = (out.get("data") or out.get("sessions") or []) if isinstance(out, dict) else out
    mine = [c for c in chats if isinstance(c, dict) and str(c.get("title") or "").startswith(f"{name} · ")]
    if not mine:
        return ""
    newest = max(mine, key=lambda c: c.get("started_at") or 0)
    try:
        got = _call("GET", f"/api/sessions/{newest['id']}/messages?inline_images=false", timeout=20)
    except (urllib.error.URLError, OSError, ValueError):
        return ""
    items = (got.get("data") or got.get("messages") or []) if isinstance(got, dict) else got
    for m in reversed(items or []):
        if isinstance(m, dict) and m.get("role") == "assistant":
            content = m.get("content")
            if isinstance(content, list):
                content = " ".join(str(p.get("text", "")) for p in content if isinstance(p, dict))
            if str(content or "").strip():
                return str(content).strip()
    return ""


def job_tool_calls(name):
    """Every tool call (name and arguments, as text) in the newest run of the
    job called `name`, for checking what it really did."""
    try:
        out = _call("GET", "/api/sessions?source=cron&limit=50", timeout=20)
        chats = (out.get("data") or out.get("sessions") or []) if isinstance(out, dict) else out
        mine = [c for c in chats if isinstance(c, dict) and str(c.get("title") or "").startswith(f"{name} · ")]
        if not mine:
            return []
        newest = max(mine, key=lambda c: c.get("started_at") or 0)
        got = _call("GET", f"/api/sessions/{newest['id']}/messages?inline_images=false", timeout=20)
    except (urllib.error.URLError, OSError, ValueError):
        return []
    items = (got.get("data") or got.get("messages") or []) if isinstance(got, dict) else got
    calls = []
    for m in items or []:
        for call in (m.get("tool_calls") or []) if isinstance(m, dict) else []:
            fn = (call or {}).get("function") or {}
            calls.append(f"{fn.get('name', '')} {fn.get('arguments', '')}")
    return calls


def check_jobs(send=None):
    """Push each job run that finished since the last look. Returns how many."""
    from process import push, state
    send = send or push.send
    try:
        jobs = _call("GET", "/api/jobs?include_disabled=true").get("jobs") or []
    except (urllib.error.URLError, OSError, ValueError):
        return 0        # the Mac asleep or the tunnel down: look again later
    seen = state.get(JOBS_SEEN, None)
    first = seen is None
    seen = dict(seen or {})
    told = 0
    for job in jobs:
        jid, ran = job.get("id"), job.get("last_run_at")
        if not jid or not ran or seen.get(jid) == ran:
            continue
        seen[jid] = ran
        if first:
            continue    # don't replay old runs the first time the bridge looks
        name = str(job.get("name") or "Scheduled job")
        ok = (job.get("last_status") or "ok") == "ok" and not job.get("last_error")
        said = _job_result(name) if ok else str(job.get("last_error") or "")
        nxt = _when(job.get("next_run_at")) if job.get("state") not in ("completed", "paused") else ""
        text = (said or ("It ran." if ok else "It failed.")).strip()[-1500:]
        if nxt:
            text += f"\n\nNext run: {nxt}."
        _ended(name, ok, said)
        send(text, title=f"{'Done' if ok else 'Failed'}: {name}"[:120],
             tags=["white_check_mark"] if ok else ["warning"], priority=None if ok else 4)
        told += 1
        print(f"[hermes] job {jid} ran ({'ok' if ok else 'failed'}); pushed", flush=True)
    live = {j.get("id") for j in jobs}
    state.put(JOBS_SEEN, {k: v for k, v in seen.items() if k in live})
    return told


def _watch_jobs():
    while True:
        try:
            check_jobs()
        except Exception as e:
            print(f"[hermes] jobs watch: {type(e).__name__}: {e}", flush=True)
        time.sleep(JOB_POLL_SECONDS)


SPECS = [
    ("hermes_task", hermes_task, {
        "description": "Hand a bigger job to Hermes, the agent on their Mac: coding (fix, "
                       "build or finish something in a project), research, writing, sorting "
                       "files. It works on its own in the background and you're told when "
                       "it's done. Write the task in full; Hermes only knows what you tell "
                       "it. If they want to be kept posted, set update_every_minutes. Hermes is "
                       "not you and never gets your memories: put in only the task itself, "
                       "nothing personal about them or you beyond what they asked.",
        "parameters": {"type": "object", "properties": {
            "task": {"type": "string", "description": "What to do, where, and how to check it."},
            "name": {"type": "string", "description": "A few words for it, e.g. 'fix the login tests'."},
            "model": {"type": "string", "enum": list(MODELS),
                      "description": "Only if they asked for one; else leave it out."},
            "update_every_minutes": {"type": "number", "description":
                "How often (minutes) to give them a progress update, if they asked to be kept posted."}},
            "required": ["task"]}}),
    ("hermes_status", hermes_status, {
        "description": "How the tasks you gave Hermes are going: running or finished, and "
                       "what it said. Leave run_id empty for the recent ones.",
        "parameters": {"type": "object", "properties": {"run_id": {"type": "string"}}}}),
    ("hermes_stop", hermes_stop, {
        "description": "Stop a task you gave Hermes.",
        "parameters": {"type": "object", "properties": {"run_id": {"type": "string"}},
                       "required": ["run_id"]}}),
    ("schedule_job", schedule_job, {
        "description": "Schedule work for later or on a repeat: Hermes does it at that time "
                       "(on the computer, the web, files, the lab). Use for 'in 20 minutes do X', "
                       "'every weekday at 8 check Y', 'tonight at 11 back up Z'. A plain "
                       "reminder that only rings is set_timer instead. Only say it's scheduled "
                       "after this returns that it is.",
        "parameters": {"type": "object", "properties": {
            "name": {"type": "string", "description": "A few words, e.g. 'Morning lab check'."},
            "when": {"type": "string", "description":
                "'in 30m', 'in 2h' (once); 'every 2h', 'every day 9am', 'every weekday 8am', "
                "'every monday 9am', a cron line like '0 18 * * *' (repeat); or a date "
                "like '2026-12-24 09:00' (once, UK time)."},
            "task": {"type": "string", "description":
                "The whole task: what to do, where, and what to report. It runs later "
                "with no memory of this chat, and gets nothing personal from you."}},
            "required": ["name", "when", "task"]}}),
    ("scheduled_jobs", scheduled_jobs, {
        "description": "List the scheduled jobs: name, id, when, next and last run.",
        "parameters": {"type": "object", "properties": {}}}),
    ("cancel_job", cancel_job, {
        "description": "Delete a scheduled job, by its id or name.",
        "parameters": {"type": "object", "properties": {"job": {"type": "string"}},
                       "required": ["job"]}}),
    ("set_works_on", set_works_on, {
        "description": "Choose which computer Hermes does computer work on: 'fedora' (the "
                       "shared Fedora desktop VM, so Jacob keeps the Mac) or 'mac'. Same as "
                       "the 'Works on' button in the Marina app.",
        "parameters": {"type": "object", "properties": {
            "target": {"type": "string", "enum": ["mac", "fedora"]}}, "required": ["target"]}}),
]
