"""Her chat tools for her life between conversations: standing projects,
answering asks, and pausing free time."""
from process.life import asks, freetime, projects


def my_projects(action="list", title="", brief="", project=""):
    action = (action or "list").strip().lower()
    if action == "list":
        return projects.listing()
    if action in ("add", "propose"):
        made, why = projects.add(title, brief, origin="yours" if action == "add" else "hers")
        if not made:
            return why
        if made["status"] == "proposed":
            return (f"Proposed '{made['title']}' [{made['id']}]. It starts once they say yes "
                    "(then call this again with action approve).")
        return (f"Added '{made['title']}' [{made['id']}]. Qwen4 works on it at night, in "
                f"{made['folder']}, and you'll hear when there's something to show.")
    new = {"approve": "active", "resume": "active", "pause": "paused", "done": "done"}.get(action)
    if not new:
        return "Use list, add, propose, approve, pause, resume or done."
    changed = projects.set_status(project or title, new)
    if not changed:
        return "No single project matches that (or too many are active). " + projects.listing()
    return f"'{changed['title']}' is now {changed['status']}."


def answer_ask(id, ok):
    got = asks.answer(str(id or "").strip(), bool(ok))
    if not got:
        waiting = asks.waiting()
        return "Nothing with that id is waiting. Waiting: " + (
            ", ".join(f"[{a['id']}] {a['what']}" for a in waiting) or "nothing")
    return (f"Noted their {'yes' if ok else 'no'} to: {got['what']}. "
            + ("Do it now with your normal tools if you can, or next time it comes up."
               if ok else "Leave it."))


def free_time(action="status"):
    action = (action or "status").strip().lower()
    if action == "pause":
        freetime.set_paused(True)
        return "Free time is paused until they say otherwise."
    if action == "resume":
        freetime.set_paused(False)
        return "Free time is back on."
    if not freetime.enabled():
        return "Free time isn't switched on on this bridge."
    return ("Free time is " + ("paused" if freetime.paused() else "on")
            + (", and you're in a session now." if freetime.running() else "."))


SPECS = [
    ("my_projects", my_projects, {
        "description": "Standing projects that Qwen4, your project helper, works on at night "
                       "in a sandbox on the Mac. 'add' when THEY give you a project; 'propose' "
                       "for one of your own ideas (it waits for their yes, then 'approve'); "
                       "'list', 'pause', 'resume', 'done'. The brief goes to Qwen4, so write "
                       "only what to make, never anything personal.",
        "parameters": {"type": "object", "properties": {
            "action": {"type": "string", "enum": ["list", "add", "propose", "approve",
                                                   "pause", "resume", "done"]},
            "title": {"type": "string", "description": "A few words, for add/propose."},
            "brief": {"type": "string", "description": "What to make and how to check it."},
            "project": {"type": "string", "description": "Id or title, for the other actions."}},
            "required": ["action"]}}),
    ("answer_ask", answer_ask, {
        "description": "Record their answer to something you asked their OK for (an id from "
                       "your notes). Only when they've clearly said yes or no.",
        "parameters": {"type": "object", "properties": {
            "id": {"type": "string"}, "ok": {"type": "boolean"}}, "required": ["id", "ok"]}}),
    ("free_time", free_time, {
        "description": "Pause or resume your free time on your own computer, when they ask "
                       "('take a break from free time'), or check it.",
        "parameters": {"type": "object", "properties": {
            "action": {"type": "string", "enum": ["status", "pause", "resume"]}}}}),
]
