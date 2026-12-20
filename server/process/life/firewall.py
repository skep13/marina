"""Nothing of hers goes to Qwen4: the check every brief to Hermes passes.

Hermes (and Qwen4 behind it) gets task briefs only. Her model writes those
briefs with her memory in front of it, so it could copy something personal
in. This compares a brief with her personal memory (memory.json: facts about
them, notes about herself, jokes, episodes, growth) and her diary, and
refuses one that clearly repeats any of it. Words the owner used in their
own latest message don't count: passing on what they asked for is fine.

See docs/LIFE.md, section 5.
"""
import re

from process.memory import store

MIN_TOKENS = 4          # a memory shorter than this can't be told from ordinary words
OVERLAP = 0.75          # share of a memory's words that make a brief repeat it
RUN = 6                 # this many words in a row, word for word, is a repeat too

REFUSAL = ("That brief contains something from your personal memory, which Hermes "
           "and Qwen4 must never see. Write it again as a plain task: what to do, "
           "where and how to check it, with nothing about them or you beyond what "
           "they asked for in their own words.")


def _words(text):
    return re.findall(r"[a-z0-9]+", (text or "").lower().replace("'", ""))


def _runs(words, n=RUN):
    return {" ".join(words[i:i + n]) for i in range(len(words) - n + 1)}


def _personal():
    texts = [f.get("text", "") for f in store.all_facts()]
    try:
        from process.life import diary
        for e in diary.recent(20):
            texts += [e.get(k, "") for k in ("did", "why", "how_it_went", "next")]
            texts += list(e.get("notes") or [])
    except Exception:
        pass
    return [t for t in texts if t and t.strip()]


def _their_latest():
    try:
        from process.llm_funcs.llm_scr import load_history
        for m in reversed(load_history()[-12:]):
            if m.get("role") == "user" and isinstance(m.get("content"), str):
                return m["content"]
    except Exception:
        pass
    return ""


def leaks(brief, allowed=None, personal=None):
    """The memory texts this brief repeats ([] when it's clean)."""
    allowed = _their_latest() if allowed is None else allowed
    personal = _personal() if personal is None else personal
    ok_tokens = store._tokens(allowed or "")
    ok_runs = _runs(_words(allowed))
    brief_tokens = store._tokens(brief or "") - ok_tokens
    brief_runs = _runs(_words(brief)) - ok_runs
    found = []
    for text in personal:
        tokens = store._tokens(text) - ok_tokens
        if len(tokens) >= MIN_TOKENS and len(tokens & brief_tokens) / len(tokens) >= OVERLAP:
            found.append(text)
        elif brief_runs & _runs(_words(text)):
            found.append(text)
    return found


def check(brief, allowed=None, personal=None):
    """None when the brief may go, else the refusal for her to act on."""
    hits = leaks(brief, allowed, personal)
    if hits:
        print(f"[firewall] refused a brief to Hermes: it repeats {len(hits)} memory item(s)",
              flush=True)
        return REFUSAL
    return None
