"""Things she made or a project finished, waiting to be brought up.

On their first message after a gap, up to two unshown items ride on that
message as a turn note. They are marked shown once a reply after that note
has been saved, so a reply that fails leaves them waiting. The idle opener
uses them too (see idle.opener_instruction). Items over a week old drop off.
"""
import threading
import time

from process.config import setting
from process.life import files

NAME = "showtell.json"
MAX_AGE = 7 * 86400
GAP = 30 * 60
PER_NOTE = 2

_offered = set()
_lock = threading.Lock()


def _fresh(items, now):
    return [i for i in items if not i.get("shown_at")
            and now - (files.parse_iso(i.get("at")) or now) < MAX_AGE]


def add(title, summary, source="free_time", where=""):
    title, summary = " ".join(str(title or "").split())[:120], str(summary or "").strip()[:600]
    if not title:
        return None
    item = {"id": files.new_id(), "at": files.now_iso(), "from": source, "title": title,
            "summary": summary, "where": str(where or "")[:300], "shown_at": None}

    def change(items):
        items.append(item)
        return items[-50:]
    files.update(NAME, [], change)
    return item


def everything():
    return files.read(NAME, [])


def unshown(now=None):
    return _fresh(everything(), now or time.time())


def _line(item):
    who = ("your background project (worked on by Qwen4, your project helper)"
           if item.get("from") == "project" else "you, in your free time")
    text = f"- {item['title']} (made by {who})"
    if item.get("summary"):
        text += f": {item['summary']}"
    if item.get("where"):
        text += f" [{item['where']}]"
    return text


def note(history=None, now=None):
    """The turn note for their first message after a gap, or ""."""
    if not setting("life", "enabled", True):
        return ""
    now = now or time.time()
    if history:
        from process import gap
        last = gap.last_spoke(history)
        if last and now - last.timestamp() < GAP:
            return ""
    items = unshown(now)[:PER_NOTE]
    if not items:
        return ""
    with _lock:
        _offered.update(i["id"] for i in items)
    lines = "\n".join(_line(i) for i in items)
    return ("\n\n(Note to you, not from them: since you last talked, there is "
            f"something you've been wanting to show them:\n{lines}\nBring it up "
            "yourself, naturally and once, the way you'd mention something you "
            "made; don't recite it, and answer what they said too.)")


def offer_for_opener():
    """One unshown item for an unprompted message, or None."""
    items = unshown()
    if not items:
        return None
    with _lock:
        _offered.add(items[0]["id"])
    return items[0]


def delivered():
    """A reply went out after a note that carried items: mark them shown."""
    with _lock:
        ids, _offered_now = set(_offered), None
        _offered.clear()
    if not ids:
        return 0
    stamp = files.now_iso()
    count = 0

    def change(items):
        nonlocal count
        for i in items:
            if i.get("id") in ids and not i.get("shown_at"):
                i["shown_at"] = stamp
                count += 1
    files.update(NAME, [], change)
    return count


def forget_offers():
    with _lock:
        _offered.clear()
