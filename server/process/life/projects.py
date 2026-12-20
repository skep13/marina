"""Standing projects that Qwen4 works on at night through Hermes.

A short list (life/projects.json). Projects the owner gives start at once;
ones Marina proposes wait for their yes. Each evening, if one is due, the
bridge makes a one-off Hermes job for 01:30 with that project's brief, so
it runs in her quiet hours, when loading Qwen4 on lab3 doesn't slow a reply.
When the job has run, its last message says what was done and whether
there's something to show, and the transcript is checked for anything that
reached outside the sandbox.

What Hermes gets is the brief alone: the project's title and text (checked
by process.life.firewall when it was added), its folder and the rules. This
module never reads her memory. See docs/LIFE.md section 2.
"""
import re
import threading
import time
from datetime import datetime, timedelta

from process.config import setting
from process.life import asks, files, showtell

NAME = "projects.json"
JOB_PREFIX = "Marina project: "
ROOT = "/Users/Shared/agent-work/projects"
MAX_ACTIVE = 5
RUN_HOURS = 2           # how long after its start a night's job counts as running

RULES = """

Rules for this run (it's unattended; nobody is watching):
- Work only inside {folder}. Create it if it's missing and keep it a local git
  repository with NO remote. Commit your progress there.
- Never git push, never add a remote, never send messages, emails or posts,
  never buy or sign up for anything, never delete or change anything outside
  {folder}, and never touch the lab machines, Home Assistant or Marina's bridge.
- If the project needs any of that, write what you need and why into
  {folder}/NEEDS-APPROVAL.md and stop there.
- Read {folder}/NOTES.md first if it exists (your notes from last time) and
  update it at the end for next time.
- Spend at most about 40 minutes. Check your work runs.

End with exactly these lines and nothing after them:
DID: one or two plain sentences on what you did tonight
SHOW: yes or no (yes only if there's something finished or fun to look at)
TITLE: a few words for it
SUMMARY: one or two sentences someone would enjoy hearing
NEEDS APPROVAL: none, or what needs the owner's OK"""

# Anything in the run's tool calls that reached outside the sandbox.
OUTWARD = re.compile(
    r"\bgit\s+(push|remote\s+add|remote\s+set-url)\b|\b(ssh|scp|rsync)\s|\bsudo\b"
    r"|\brm\s+-\w*r\w*\s+(/|~)(?!Users/Shared/agent-work/projects)"
    r"|\b(curl|wget)\b[^|;&\n]*(\s-X\s*(POST|PUT|DELETE)|--data|\s-d\s|\s-F\s|--upload)"
    r"|\b(gh|npm|twine)\s+(pr|release|publish|upload)\b|\bsendmail\b|\bosascript\b", re.I)


def enabled():
    return bool(setting("life", "enabled", True)) and \
        bool((setting("life", "projects", {}) or {}).get("enabled", False))


def _slug(title):
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40] or files.new_id()


def everything():
    return files.read(NAME, {"projects": [], "tonight": None})


def _save(data):
    files.write(NAME, data)


def find(key):
    key = (key or "").strip().lower()
    items = everything()["projects"]
    return ([p for p in items if p["id"] == key]
            or [p for p in items if key and key in p["title"].lower()])


def add(title, brief, origin="yours"):
    """A new project. Returns (project, None) or (None, why not)."""
    title = " ".join(str(title or "").split())[:80]
    brief = str(brief or "").strip()[:2000]
    if not title or len(brief) < 20:
        return None, "A project needs a short title and a brief of what to make."
    from process.life import firewall
    refused = firewall.check(f"{title}\n{brief}")
    if refused:
        return None, refused
    data = everything()
    if sum(1 for p in data["projects"] if p["status"] == "active") >= MAX_ACTIVE and origin == "yours":
        return None, f"There are already {MAX_ACTIVE} active projects; finish or pause one first."
    slug = _slug(title)
    if any(p["folder"].endswith("/" + slug) for p in data["projects"]):
        slug = f"{slug}-{files.new_id()[:4]}"
    project = {"id": files.new_id(), "title": title, "brief": brief, "origin": origin,
               "status": "active" if origin == "yours" else "proposed",
               "folder": f"{ROOT}/{slug}", "created": files.now_iso(), "last_run": None,
               "runs": 0, "last_said": ""}
    data["projects"].append(project)
    _save(data)
    return project, None


def set_status(key, new):
    hits = find(key)
    if len(hits) != 1:
        return None
    data = everything()
    for p in data["projects"]:
        if p["id"] == hits[0]["id"]:
            if new == "active" and sum(1 for q in data["projects"] if q["status"] == "active") >= MAX_ACTIVE:
                return None
            p["status"] = new
            _save(data)
            return p
    return None


def due():
    """The active project that has waited longest, or None."""
    active = [p for p in everything()["projects"] if p["status"] == "active"]
    return min(active, key=lambda p: p.get("last_run") or "", default=None)


def brief_for(project):
    return (f"Standing project: {project['title']}\n\n{project['brief']}\n\n"
            f"Folder: {project['folder']}" + RULES.format(folder=project["folder"]))


def running(now=None):
    """The title of tonight's project while its job should be going, or ""."""
    now = now or time.time()
    tonight = everything().get("tonight") or {}
    at = tonight.get("at") or 0
    if tonight.get("finished") or not at:
        return ""
    return tonight.get("title", "") if at <= now < at + RUN_HOURS * 3600 else ""


def _run_at(now):
    when = datetime.fromtimestamp(now)
    hour, minute = (int(x) for x in str((setting("life", "projects", {}) or {}).get("run_at", "01:30")).split(":"))
    run = when.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if run <= when:
        run += timedelta(days=1)
    return run


def plan_tonight(now=None, call=None):
    """Make tonight's one-off Hermes job, if a project is due and none is
    planned. Returns what happened."""
    if not enabled():
        return "off"
    now = now or time.time()
    data = everything()
    tonight = data.get("tonight") or {}
    if tonight.get("at", 0) > now or running(now):
        return "already planned"
    project = due()
    if not project:
        return "nothing due"
    from process.tools import hermes
    call = call or hermes._call
    run = _run_at(now)
    brief = brief_for(project)
    from process.life import firewall
    if firewall.check(brief, allowed=""):
        set_status(project["id"], "paused")
        return "refused by the firewall; paused"
    try:
        out = call("POST", "/api/jobs", {"name": (JOB_PREFIX + project["title"])[:200],
                                         "schedule": run.strftime("%Y-%m-%d %H:%M"),
                                         "prompt": brief[:5000], "deliver": "local"})
    except Exception as e:
        print(f"[life] couldn't plan tonight's project: {type(e).__name__}: {e}", flush=True)
        return "hermes unreachable"
    job = (out or {}).get("job") or {}
    data["tonight"] = {"project": project["id"], "title": project["title"], "job": job.get("id"),
                       "at": run.timestamp(), "finished": False}
    _save(data)
    print(f"[life] tonight's project: {project['title']} at {run:%H:%M}", flush=True)
    return "planned"


def _field(text, name):
    m = re.search(rf"^\s*{name}\s*:\s*(.+)$", text or "", re.I | re.M)
    return m.group(1).strip() if m else ""


def finished(name, ok, said, transcript=None, call=None):
    """Hermes says a job ended. Only our project jobs matter here."""
    if not str(name).startswith(JOB_PREFIX):
        return None
    title = name[len(JOB_PREFIX):]
    data = everything()
    project = next((p for p in data["projects"] if p["title"] == title), None)
    tonight = data.get("tonight") or {}
    if tonight.get("title") == title:
        tonight["finished"] = True
    if not project:
        _save(data)
        return None
    project["last_run"] = files.now_iso()
    project["runs"] = project.get("runs", 0) + 1
    project["last_said"] = (_field(said, "DID") or str(said or "")[-300:])[:400]
    outcome = {"project": project["title"], "ok": ok, "paused": False, "show": False}

    from process.tools import hermes
    calls = transcript if transcript is not None else hermes.job_tool_calls(name)
    outward = [c for c in calls if OUTWARD.search(c)]
    if outward:
        project["status"] = "paused"
        outcome["paused"] = True
        asks.add(f"Project '{title}' tried something outside its sandbox and is paused",
                 why=outward[0][:200], source="project")
    elif ok:
        need = _field(said, "NEEDS APPROVAL")
        if need and need.lower() not in ("none", "no", "n/a", "-"):
            asks.add(f"{title}: {need}"[:200], source="project")
        if _field(said, "SHOW").lower().startswith("y"):
            showtell.add(_field(said, "TITLE") or title, _field(said, "SUMMARY"), "project",
                         project["folder"])
            outcome["show"] = True
    _save(data)
    if tonight.get("job"):
        try:
            (call or hermes._call)("DELETE", f"/api/jobs/{tonight['job']}")
        except Exception:
            pass        # a finished one-off job left in the list does no harm
    return outcome


def start():
    from process.tools import hermes
    hermes.job_listeners.append(lambda name, ok, said: finished(name, ok, said))

    def loop():
        while True:
            try:
                hour = datetime.now().hour
                if 21 <= hour < 24:
                    plan_tonight()
            except Exception as e:
                print(f"[life] projects: {type(e).__name__}: {e}", flush=True)
            time.sleep(600)

    threading.Thread(target=loop, daemon=True, name="life-projects").start()


def listing():
    items = everything()["projects"]
    if not items:
        return "No standing projects yet."
    lines = []
    for p in items:
        last = f", last worked on {p['last_run'][:10]}: {p['last_said']}" if p.get("last_run") else ""
        lines.append(f"- [{p['id']}] {p['title']} ({p['status']}, {p['origin']}){last}")
    return "\n".join(lines)
