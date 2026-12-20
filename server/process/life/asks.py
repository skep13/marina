"""Outward things she or a project wants to do, waiting for their yes.

Unattended work never pushes, sends, posts, buys, signs in or deletes
outside its sandbox. When it wants to, it files an ask instead. Only the
owner answers: in chat (answer_ask) or with the desk bot's buttons.
"""
from process.life import files

NAME = "asks.json"


def add(what, why="", source="free_time"):
    what = " ".join(str(what or "").split())[:200]
    if not what:
        return None
    item = {"id": files.new_id(), "at": files.now_iso(), "from": source, "what": what,
            "why": " ".join(str(why or "").split())[:300], "status": "waiting",
            "answered_at": None}

    def change(items):
        if any(i["status"] == "waiting" and i["what"].lower() == what.lower() for i in items):
            return items
        items.append(item)
        return items[-40:]
    files.update(NAME, [], change)
    return item


def everything():
    return files.read(NAME, [])


def waiting():
    return [i for i in everything() if i.get("status") == "waiting"]


def answer(ask_id, ok):
    """Returns the answered ask, or None if no ask with that id is waiting."""
    found = None

    def change(items):
        nonlocal found
        for i in items:
            if i.get("id") == ask_id and i.get("status") == "waiting":
                i["status"] = "yes" if ok else "no"
                i["answered_at"] = files.now_iso()
                found = dict(i)
    files.update(NAME, [], change)
    return found


def approved():
    """Asks they said yes to that haven't been carried out yet."""
    return [i for i in everything() if i.get("status") == "yes"]


def mark_done(ask_id):
    def change(items):
        for i in items:
            if i.get("id") == ask_id and i.get("status") == "yes":
                i["status"] = "done"
    files.update(NAME, [], change)


def note():
    """For her next reply: asks waiting on them, and answers she got."""
    items = waiting()[:2]
    if not items:
        return ""
    lines = "\n".join(f"- [{i['id']}] {i['what']}" + (f" (because {i['why']})" if i['why'] else "")
                      for i in items)
    return ("\n\n(Note to you, not from them: you are waiting for their OK on:\n"
            f"{lines}\nIf it fits, ask them in a sentence. When they answer, call "
            "answer_ask with the id. Never do it without their yes.)")
