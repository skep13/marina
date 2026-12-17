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
from process.home_assistant import Home, SPOTIFY_TYPES, spotify_media, spotify_search

_cfg = load_config().get("home_assistant") or {}
URL = str(_cfg.get("url") or "").rstrip("/")


def enabled():
    return bool(URL)


# The room speaker: lab2's Assist satellite, which plays on the Echo. Timers,
# reminders and jobs asked for by voice are said here, not on the phone.
SPEAKER = str(_cfg.get("speaker_entity") or "assist_satellite.lab2").strip()


def speaker_enabled():
    return enabled() and bool(SPEAKER) and _cfg.get("speaker", True) is not False


def speaker_say(message):
    """Say these words on the room speaker. Raises if Home Assistant refuses."""
    _call("POST", "/api/services/assist_satellite/announce",
          {"entity_id": SPEAKER, "message": message, "preannounce": False}, timeout=60)


# Whether they're in their room: lab2's room-presence service (satellite/
# room_presence.py) keeps this sensor up to date from their phone's Bluetooth
# and the room's lights. Set `presence_entity: ""` to stop using it.
PRESENCE = str(_cfg.get("presence_entity", "binary_sensor.in_my_room") or "").strip()
_presence = {"at": 0.0, "here": None}


def in_room(max_age=15.0):
    """True or False from the sensor; None when there's no sensor or Home
    Assistant can't be asked (then callers do what they did before)."""
    import time
    if not enabled() or not PRESENCE:
        return None
    now = time.time()
    if now - _presence["at"] < max_age:
        return _presence["here"]
    try:
        st = (_call("GET", f"/api/states/{PRESENCE}", timeout=5) or {}).get("state")
        here = True if st == "on" else False if st == "off" else None
    except Exception:
        here = None
    _presence.update(at=now, here=here)
    return here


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


_LIGHT_WORDS = [  # what was said -> which lights
    (r"\b(?:lamp|bulb|wiz)\b", ["light.lamp"]),
    (r"\b(?:rgb|led|leds|strip|govee)\b", ["light.led_strip"]),
    (r"\b(?:lights|both)\b", ["light.lamp", "light.led_strip"]),
]
_DIMMER = r"\b(?:dim|dimmer|darker|lower|down|less bright)\b"
_BRIGHTER = r"\b(?:brighter|brighten|lighter|up|more bright)\b"


def _relative_brightness(command):
    """'dim the lamp', 'make the strip brighter': HA's own sentences only take
    exact levels, so step it by 25% here. None when it isn't that."""
    import re
    t = command.lower()
    if re.search(r"\b\d+\s*(?:%|percent)", t):
        return None
    step = -25 if re.search(_DIMMER, t) else 25 if re.search(_BRIGHTER, t) else 0
    if not step or "volume" in t or "tv" in t:
        return None
    lights = next((ids for rx, ids in _LIGHT_WORDS if re.search(rx, t)), None)
    if not lights:
        return None
    _call("POST", "/api/services/light/turn_on",
          {"entity_id": lights, "brightness_step_pct": step})
    return f"Done: {'dimmed' if step < 0 else 'brightened'} by a quarter."


def home_control(command):
    command = str(command or "").strip()
    if not command:
        return "Say what to do."
    try:
        stepped = _relative_brightness(command)
        if stepped:
            return stepped
    except Exception as e:
        return f"Home Assistant isn't answering ({type(e).__name__})."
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


def music_enabled():
    return enabled() and bool(_cfg.get("spotify_entity"))


def spotify_music(action, media=None, query=None, kind="track"):
    if action not in ("status", "search", "play", "pause", "resume", "next", "previous"):
        return "Choose a supported Spotify action."
    try:
        if action == "search":
            if not query or kind not in SPOTIFY_TYPES:
                return "Give a Spotify search query and media type."
            return json.dumps(spotify_search(_cfg, query, kind), ensure_ascii=False)
        target = spotify_media(media or "") if action == "play" else None
        result = Home(_cfg).control(action, target)
        return result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
    except urllib.error.HTTPError as error:
        return f"Spotify request failed with HTTP {error.code}."
    except (OSError, ValueError, KeyError) as error:
        return f"Spotify request failed: {error}."


MUSIC_SPEC = ("spotify_music", spotify_music, {
    "description": "Search Spotify, play a Spotify URI or link, or control playback on "
                   "Jacob's Echo Dot. For a song name, search first, then play a matching URI. "
                   "Playback is restricted to the configured room Echo.",
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "enum": ["status", "search", "play", "pause", "resume", "next", "previous"]},
        "media": {"type": "string", "description": "Spotify URI or link for play."},
        "query": {"type": "string", "description": "Song, artist or playlist to find."},
        "kind": {"type": "string", "enum": list(SPOTIFY_TYPES), "description": "Type to search, track by default."}
    }, "required": ["action"]},
})


SPECS = [
    ("home_control", home_control, {
        "description": "Control things in the house: lights ('the lamp', 'the RGB strip', "
                       "'the lights' for both), the LG TV, speakers. Write the command plainly, like "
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
