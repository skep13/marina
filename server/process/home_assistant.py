#!/usr/bin/env python3
"""Marina's Home Assistant and Spotify commands for Hermes."""

import argparse
import base64
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

HERMES = Path(os.environ.get("HERMES_HOME", "~/.hermes")).expanduser()
CONFIG = HERMES / "marina-home.json"
SPOTIFY_TYPES = ("track", "album", "artist", "playlist", "episode", "show")


def request(url, *, body=None, form=None, authorization=None):
    headers = {}
    data = None
    if authorization:
        headers["Authorization"] = authorization
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode()
    if form is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        data = urlencode(form).encode()
    with urlopen(Request(url, headers=headers, data=data), timeout=15) as response:
        raw = response.read()
    return json.loads(raw) if raw else None


def read_secret(path):
    key = Path(path).expanduser().read_text().strip()
    if not key:
        raise ValueError("A required credential file is empty.")
    return key


class Home:
    def __init__(self, config):
        self.config = config
        self.home_url = config.get("url", "http://192.168.1.234").rstrip("/")
        self.token = read_secret(config.get("token_file", HERMES / "homeassistant-token"))

    def call(self, path, body=None):
        return request(f"{self.home_url}/api/{path}", body=body, authorization=f"Bearer {self.token}")

    def conversation(self, text):
        result = self.call("conversation/process", {
            "text": text, "agent_id": "conversation.home_assistant", "language": "en"
        })
        result = result.get("response", {})
        speech = result.get("speech", {}).get("plain", {}).get("speech")
        if result.get("response_type") != "action_done":
            raise ValueError(speech or "Home Assistant did not confirm the action.")
        return speech or "Home Assistant confirmed the action."

    def player(self):
        entity = self.config.get("spotify_entity")
        if not entity or not re.fullmatch(r"media_player\.[a-z0-9_]+", entity):
            raise ValueError("Set spotify_entity in marina-home.json after linking Spotify in Home Assistant.")
        state = self.call("states/" + entity)
        return entity, state

    def control(self, action, media=None):
        entity, state = self.player()
        attributes = state.get("attributes", {})
        preferred = self.config.get("spotify_source", "Echo Dot")
        sources = attributes.get("source_list") or []
        source = next((item for item in sources if item.casefold() == preferred.casefold()), None)
        if action == "status":
            return {"state": state.get("state"), "title": attributes.get("media_title"),
                    "current_source": attributes.get("source"), "echo": preferred, "sources": sources}

        if action == "play":
            uri, kind = media
            if source is None:
                raise ValueError(f"{preferred} is unavailable in Spotify. Available sources: {', '.join(sources) or 'none'}.")
            self.call("services/media_player/select_source", {"entity_id": entity, "source": source})
            # The integration updates state asynchronously. Verify that the
            # source change landed before sending playback to this account.
            for attempt in range(5):
                if attempt:
                    time.sleep(0.75)
                _, state = self.player()
                active = state.get("attributes", {}).get("source") or ""
                if active.casefold() == preferred.casefold():
                    break
            else:
                raise ValueError(f"Spotify did not switch to {preferred}.")
            self.call("services/media_player/play_media", {
                "entity_id": entity, "media_content_id": uri, "media_content_type": kind,
            })
            return f"Spotify accepted playback on {preferred}."

        active = attributes.get("source") or ""
        if active.casefold() != preferred.casefold():
            raise ValueError(f"Spotify is not currently playing on {preferred}.")
        service = {"pause": "media_pause", "resume": "media_play", "next": "media_next_track",
                   "previous": "media_previous_track"}[action]
        self.call(f"services/media_player/{service}", {"entity_id": entity})
        return f"Spotify accepted {action} on {preferred}."


def spotify_media(value):
    if value.startswith("spotify:"):
        parts = value.split(":")[1:]
    else:
        url = urlparse(value)
        parts = url.path.strip("/").split("/") if url.scheme == "https" and url.netloc == "open.spotify.com" else []
        if parts and parts[0].startswith("intl-"):
            parts = parts[1:]
    if len(parts) != 2 or parts[0] not in SPOTIFY_TYPES or not re.fullmatch(r"[a-zA-Z0-9]{22}", parts[1]):
        raise ValueError("Give a Spotify track, album, artist, playlist, episode or show link or URI.")
    kind, track_id = parts
    return f"spotify:{kind}:{track_id}", kind


def spotify_search(config, query, kind):
    client_id = config.get("spotify_client_id")
    secret_path = config.get("spotify_client_secret_file")
    if not client_id or not secret_path:
        raise ValueError("Spotify search requires the developer app credentials. You can still play a Spotify link.")
    credentials = base64.b64encode(f"{client_id}:{read_secret(secret_path)}".encode()).decode()
    token = request("https://accounts.spotify.com/api/token",
                    form={"grant_type": "client_credentials"}, authorization=f"Basic {credentials}")
    params = {"q": query, "type": kind, "limit": 5, "market": config.get("spotify_market", "GB")}
    result = request("https://api.spotify.com/v1/search?" + urlencode(params),
                     authorization=f"Bearer {token['access_token']}")
    return [{"name": item["name"], "uri": item["uri"],
             "artists": [artist["name"] for artist in item.get("artists", [])]}
            for item in result.get(kind + "s", {}).get("items", []) if item and item.get("uri")]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("home").add_argument("text")
    search = actions.add_parser("search")
    search.add_argument("text")
    search.add_argument("--type", default="track", choices=SPOTIFY_TYPES)
    actions.add_parser("play").add_argument("media")
    for action in ("status", "pause", "resume", "next", "previous"):
        actions.add_parser(action)
    args = parser.parse_args()
    try:
        config = json.loads(CONFIG.read_text()) if CONFIG.exists() else {}
        if args.action == "search":
            result = spotify_search(config, args.text, args.type)
        else:
            home = Home(config)
            if args.action == "home":
                result = home.conversation(args.text)
            else:
                media = spotify_media(args.media) if args.action == "play" else None
                result = home.control(args.action, media)
        print(json.dumps({"ok": True, "result": result}, ensure_ascii=False))
    except HTTPError as error:
        print(json.dumps({"ok": False, "error": f"{urlparse(error.url).hostname} returned HTTP {error.code}."}))
        return 1
    except (OSError, URLError, ValueError, KeyError) as error:
        print(json.dumps({"ok": False, "error": str(error)}))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
