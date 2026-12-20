"""Her diary: one entry per free-time session, in her own words.

Kept only on the bridge (life/diary.jsonl), never on her VM, where Hermes
could read it, and never sent to Hermes or Qwen4.
"""
from datetime import datetime

from process.life import files

NAME = "diary.jsonl"


def add(entry):
    record = {"id": entry.get("id") or files.new_id(), "at": files.now_iso(), **entry}
    return files.append_line(NAME, record)


def recent(n=3):
    return files.read_lines(NAME, last=n)


def today(now=None):
    day = (now or datetime.now()).date()
    out = []
    for e in files.read_lines(NAME, last=10):
        ts = files.parse_iso(e.get("at"))
        if ts and datetime.fromtimestamp(ts).date() == day:
            out.append(e)
    return out


def today_thread(now=None):
    """What she really did in her free time today, as a line for her own-life
    notes, or "" when she had none (then the storyline threads are used)."""
    entries = [e for e in today(now) if e.get("did")]
    if not entries:
        return ""
    e = entries[-1]
    text = f"Earlier today in your free time on your own computer you {e['did'].rstrip('.')}."
    if e.get("how_it_went"):
        text += f" How it went: {e['how_it_went'].rstrip('.')}."
    return text


def as_context(n=3):
    """Her last few entries, for the start of her next free time."""
    lines = []
    for e in recent(n):
        when = (e.get("at") or "")[:16].replace("T", " ")
        bits = [e.get("did", ""), e.get("how_it_went", ""), e.get("next", "")]
        lines.append(f"- {when}: " + " / ".join(b for b in bits if b))
    return "\n".join(lines)
