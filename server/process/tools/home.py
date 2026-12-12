"""The house, through Home Assistant: lights, the TV, speakers, anything it
has. She words the command; Home Assistant's own assistant carries it out
and says what it did, so she never claims something happened that didn't.

Set up by `home_assistant:` in character_config.yaml; off unless `url` is
there:

    home_assistant:
      url: http://192.168.1.234
      token_file: /var/lib/marina/homeassistant-token
"""
import json
import urllib.request
from pathlib import Path

from process.config import load_config

_cfg = load_config().get("home_assistant") or {}
URL = str(_cfg.get("url") or "").rstrip("/")


def enabled():
    return bool(URL)


def _token():
    try:
        return Path(str(_cfg.get("token_file") or "")).expanduser().read_text().strip()
    except OSError:
        return ""


def _call(method, path, body=None, timeout=30):
    req = urllib.request.Request(
        URL + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {_token()}", "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"null")


def home_control(command):
    command = str(command or "").strip()
    if not command:
        return "Say what to do."
    try:
        out = _call("POST", "/api/conversation/process",
                    {"text": command, "language": "en",
                     "agent_id": "conversation.home_assistant"})
    except Exception as e:
        return f"Home Assistant isn't answering ({type(e).__name__})."
    resp = out.get("response") or {}
    said = ((resp.get("speech") or {}).get("plain") or {}).get("speech") or ""
    if resp.get("response_type") == "error":
        return f"Home Assistant couldn't do it: {said}"
    return f"Done. Home Assistant says: {said}"


def home_status():
    try:
        states = _call("GET", "/api/states")
    except Exception as e:
        return f"Home Assistant isn't answering ({type(e).__name__})."
    lines = []
    for s in states:
        domain = s["entity_id"].split(".")[0]
        if domain not in ("light", "media_player", "switch", "fan", "climate", "cover"):
            continue
        a = s.get("attributes") or {}
        extra = ""
        if domain == "light" and s["state"] == "on":
            if a.get("brightness") is not None:
                extra += f", {round(a['brightness'] / 2.55)}%"
            if a.get("rgb_color"):
                extra += f", colour {tuple(a['rgb_color'])}"
        if domain == "media_player" and a.get("source"):
            extra += f", on {a['source']}"
        lines.append(f"{a.get('friendly_name') or s['entity_id']}: {s['state']}{extra}")
    return "\n".join(lines) or "No devices."


SPECS = [
    ("home_control", home_control, {
        "description": "Control things in the house: lights (the LED strip, the WiZ "
                       "light), the LG TV, speakers. Write the command plainly, like "
                       "'turn off the LED strip', 'set the lights to purple', 'turn the "
                       "TV volume down', 'switch the TV to HDMI 3'. Always use this "
                       "when they ask you to change something at home; never say you "
                       "did it without calling it.",
        "parameters": {"type": "object", "properties": {
            "command": {"type": "string", "description": "The command, in plain English."}},
            "required": ["command"]}}),
    ("home_status", home_status, {
        "description": "What the lights, TV and speakers at home are doing right now.",
        "parameters": {"type": "object", "properties": {}}}),
]
