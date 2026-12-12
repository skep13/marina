"""The living-room TV: YouTube (or any video link) on the Apple TV.

The Apple TV 3 has no YouTube app, so a small service on lab1 (atv-cast,
marina/satellite/atv_cast.py) finds the video and hands it over AirPlay.
Before playing, Home Assistant switches the LG TV to the Apple TV's input.

Set up by `apple_tv:` in character_config.yaml; off unless `url` is there:

    apple_tv:
      url: http://192.168.1.65:8790
      token_file: /var/lib/marina/atv-cast-token
      ha_url: http://192.168.1.234          # optional: switch the TV's input
      ha_token_file: /var/lib/marina/homeassistant-token
      tv_entity: media_player.lg_webos_tv_uk6300plb
      tv_source: HDMI 3
"""
import json
import urllib.request
from pathlib import Path

from process.config import load_config

_cfg = load_config().get("apple_tv") or {}
URL = str(_cfg.get("url") or "").rstrip("/")


def _read(path):
    try:
        return Path(path).expanduser().read_text().strip() if path else ""
    except OSError:
        return ""


def enabled():
    return bool(URL)


def _post(base, path, token, body, timeout=90):
    req = urllib.request.Request(
        base + path, data=json.dumps(body).encode(), method="POST",
        headers={"Authorization": f"Bearer {token}", "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def _tv_to_apple_tv():
    ha = str(_cfg.get("ha_url") or "").rstrip("/")
    token = _read(_cfg.get("ha_token_file"))
    if not (ha and token):
        return
    try:
        _post(ha, "/api/services/media_player/select_source", token,
              {"entity_id": _cfg.get("tv_entity") or "media_player.lg_webos_tv_uk6300plb",
               "source": _cfg.get("tv_source") or "HDMI 3"}, timeout=15)
    except Exception:
        pass   # the TV may be off or already there; playing still goes ahead


def play_on_tv(what):
    what = str(what or "").strip()
    if not what:
        return "Say what to play."
    body = {"url": what} if what.startswith(("http://", "https://")) else {"query": what}
    _tv_to_apple_tv()
    try:
        out = _post(URL, "/play", _read(_cfg.get("token_file")), body)
    except urllib.error.HTTPError as e:
        try:
            return f"Couldn't play it: {json.loads(e.read()).get('error')}"
        except Exception:
            return f"Couldn't play it (HTTP {e.code})."
    except Exception as e:
        return f"The Apple TV service isn't answering ({type(e).__name__})."
    return f"Now playing on the Apple TV: {out.get('playing')}"


def stop_tv():
    try:
        _post(URL, "/stop", _read(_cfg.get("token_file")), {}, timeout=20)
        return "Stopped."
    except Exception as e:
        return f"Couldn't stop it ({type(e).__name__})."


SPECS = [
    ("play_on_tv", play_on_tv, {
        "description": "Play a YouTube video on the TV (the Apple TV in the living room). "
                       "Give a search like 'lofi hip hop radio' or 'Muse Asia Frieren "
                       "episode 1', or a YouTube link. Use whenever they ask to put "
                       "something on the TV or watch something from YouTube. Netflix "
                       "can't be played this way.",
        "parameters": {"type": "object", "properties": {
            "what": {"type": "string",
                     "description": "What to search YouTube for, or a video link."}},
            "required": ["what"]}}),
    ("stop_tv", stop_tv, {
        "description": "Stop whatever is playing on the Apple TV.",
        "parameters": {"type": "object", "properties": {}}}),
]
