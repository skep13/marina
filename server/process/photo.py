"""Photos sent to her with a message.

She sees the photo itself with her own model, for that one reply. The saved
history can't keep the picture, so while she answers, her model also writes
one plain sentence about it on the side, and the turn is saved as
"(sent you a photo: a grey cat asleep on a keyboard) look at my cat". That way
she still knows what it was a few messages later.
"""
import base64
import re
import threading

from process.llm_funcs.llm_scr import chat_completion
from process.vision.look import _shrink as shrink_image

NOTE = "(sent you a photo)"

ASK = ("Describe this photo in one plain sentence of at most 25 words: what is "
       "in it, and anything notable like text, a place or what someone is doing. "
       "No opinions, no greeting, no lead-in like 'The photo shows'.")

# How long saving the turn waits for the description. Her reply is spoken
# sentence by sentence, so it is nearly always ready well before this.
WAIT = 20.0
MAX_CHARS = 200


def read(text, image):
    """(text to show, what goes to the model, data URL of the photo).
    The model input and URL are None with no photo, or one that won't decode."""
    text = (text or "").strip()
    if not image:
        return text, None, None
    try:
        raw = base64.b64decode(image, validate=False)
    except Exception:
        return text, None, None
    raw, mime = shrink_image(raw)
    print(f"[you] (photo, {len(raw)/1024:.0f} KB)", flush=True)
    url = f"data:{mime};base64," + base64.b64encode(raw).decode("ascii")
    shown = f"{NOTE} {text}".strip()
    return shown, [{"type": "text", "text": text or NOTE},
                   {"type": "image_url", "image_url": {"url": url}}], url


def clean(caption):
    """One line, no brackets (the note is closed with one), not too long."""
    caption = re.sub(r"\s+", " ", str(caption or "")).strip().strip("\"'“”")
    caption = re.sub(r"^(the|this) (photo|image|picture) (shows|is of)\s+", "",
                     caption, flags=re.I)
    caption = caption.replace("(", "").replace(")", "").rstrip(".").strip()
    if len(caption) > MAX_CHARS:
        caption = caption[:MAX_CHARS].rsplit(" ", 1)[0] + "…"
    return caption


def saved_text(text, caption):
    """What goes in the history for a turn with a photo."""
    text = (text or "").strip()
    note = f"(sent you a photo: {caption})" if caption else NOTE
    return f"{note} {text}".strip()


def describe_later(url, text):
    """Start describing the photo now, on the side. Returns a function that
    gives the text to save, waiting up to `WAIT` seconds for the description
    (or `wait` seconds, e.g. 0 when nobody is listening any more)."""
    box = {}
    done = threading.Event()

    def run():
        try:
            out = chat_completion(
                [{"role": "user", "content": [
                    {"type": "text", "text": ASK},
                    {"type": "image_url", "image_url": {"url": url}}]}],
                temperature=0.2, max_tokens=80)
            box["caption"] = clean(out.choices[0].message.content)
        except Exception as e:
            print(f"[photo] couldn't describe it: {type(e).__name__}: {str(e)[:150]}",
                  flush=True)
        finally:
            done.set()

    threading.Thread(target=run, daemon=True, name="photo-caption").start()

    def result(wait=WAIT):
        done.wait(wait)
        caption = box.get("caption", "")
        if caption:
            print(f"[photo] {caption}", flush=True)
        return saved_text(text, caption)

    return result
