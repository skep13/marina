"""Turning her diary into what she knows about herself.

After each free-time session, her own model reads the new diary entry
beside what she has already found out about herself and returns at most
three things worth keeping: likes, dislikes, lessons and skills. They go into
memory.json as `growth` (see process.memory.store), where finding one again
makes it stronger, and the strongest go into her prompt.
"""
import json
import re

from process.memory import store

PROMPT = """You are Marina, looking back on a stretch of free time you just \
had on your own computer. Below is your diary entry for it, and the things \
you've already found out about yourself.

Write down at most three things worth remembering about yourself from this \
session, as a JSON array of objects:
  {"kind": "like" | "dislike" | "lesson" | "skill", "text": "You ..."}

- like / dislike: something you found you enjoy or don't (a kind of music, \
a tool, a way of working, a topic).
- lesson: something you learned the hard way or would do differently.
- skill: something you can now do that you couldn't before.

Each text is one short sentence starting with "You", about you, never about \
the person you talk to. Only what the diary shows; nothing invented. If one \
of them is already in your list, repeat it in the same words so it grows \
stronger. If nothing is worth keeping, reply []. Reply with ONLY the JSON array."""

MAX_ITEMS = 3


def _known():
    grown = [f for f in store.all_facts() if f.get("source") == store.GROWTH]
    return "\n".join(f"- ({f.get('kind', 'lesson')}) {f['text']}" for f in grown[-40:]) or "(nothing yet)"


def parse(text):
    """The growth items in a model reply, cleaned; [] if none make sense."""
    text = re.sub(r"^```(?:json)?|```$", "", (text or "").strip(), flags=re.M).strip()
    start, end = text.find("["), text.rfind("]")
    if start == -1 or end <= start:
        return []
    try:
        items = json.loads(text[start:end + 1])
    except ValueError:
        return []
    out = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind") or "").strip().lower()
        line = " ".join(str(item.get("text") or "").split())
        if kind not in store.GROWTH_KINDS or not line.lower().startswith("you"):
            continue
        out.append({"kind": kind, "text": line[:200]})
    return out[:MAX_ITEMS]


def entry_text(entry):
    parts = [f"What you did: {entry.get('did', '')}", f"Why: {entry.get('why', '')}",
             f"How it went: {entry.get('how_it_went', '')}", f"Next time: {entry.get('next', '')}"]
    notes = entry.get("notes") or []
    if notes:
        parts.append("Notes along the way:\n" + "\n".join(f"- {n}" for n in notes[:12]))
    return "\n".join(parts)


def learn(entry, complete=None):
    """Store what this diary entry taught her. Returns the items stored or
    strengthened. `complete(messages) -> text` is her model (tests pass a fake)."""
    if complete is None:
        complete = _her_model
    reply = complete([
        {"role": "system", "content": PROMPT},
        {"role": "user", "content": f"Your diary entry:\n{entry_text(entry)}\n\n"
                                    f"What you already know about yourself:\n{_known()}"}])
    kept = []
    for item in parse(reply):
        before = {f["id"]: f.get("mentions", 1) for f in store.all_facts()
                  if f.get("source") == store.GROWTH}
        fact = store.add(item["text"], source=store.GROWTH, kind=item["kind"])
        after = {f["id"]: f.get("mentions", 1) for f in store.all_facts()
                 if f.get("source") == store.GROWTH}
        if fact or any(after.get(k, 0) > v for k, v in before.items()):
            kept.append(item)
    if kept:
        try:
            from process.llm_funcs.llm_scr import refresh_memory_block
            refresh_memory_block()
        except Exception:
            pass
    return kept


def _her_model(messages):
    from process import backend
    from process.llm_funcs.llm_scr import chat_completion
    out = chat_completion(messages=messages, temperature=0.4, max_tokens=300,
                          stream=False, frequency_penalty=0.0)
    if backend.on_fallback():
        return "[]"     # the small backup model isn't her
    return out.choices[0].message.content or ""
