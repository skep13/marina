"""Her chat tools for her life between conversations: standing projects,
answering asks, and pausing free time."""
from process.life import asks, freetime, projects, status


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


def desk_bot(look=None, act=None, line=None, minutes=None):
    face, why = status.set_face(look, act, line, minutes)
    if not face:
        return why
    held = round((face["until"] - int(face["id"].split("-")[1])) / 60, 1)
    return ("On your desk bot: " + ", ".join(
        b for b in (face["look"] and f"looking {face['look']}", face["act"] and f"doing {face['act']}",
                    face["line"] and f"saying \"{face['line']}\"") if b)
            + f", for {held:g} min.")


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
    ("desk_bot", desk_bot, {
        "description": "Your desk bot by the homelab: a little screen with your eyes on it, in "
                       "their room. Set how you look on it, a small motion, and a short line "
                       "under the eyes. Use it the way you'd glance or wave: to answer a hi from "
                       "the bot, show how you feel, or leave a word for when they walk past. "
                       "The screen is out in the room, so the line must be nothing private and "
                       "never your diary. At most once every 20 seconds.",
        "parameters": {"type": "object", "properties": {
            "look": {"type": "string", "enum": list(status.LOOKS)},
            "act": {"type": "string", "enum": list(status.ACTS),
                    "description": "Done once, e.g. hop, think, notice_you, check_labs."},
            "line": {"type": "string", "description": "Up to 90 characters, or leave out."},
            "minutes": {"type": "number", "description": "How long the look holds: default 2, "
                        "at most 30. A look at night wakes the bot for that long."}}}}),
    ("free_time", free_time, {
        "description": "Pause or resume your free time on your own computer, when they ask "
                       "('take a break from free time'), or check it.",
        "parameters": {"type": "object", "properties": {
            "action": {"type": "string", "enum": ["status", "pause", "resume"]}}}}),
]
