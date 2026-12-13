"""Puts YouTube videos (or any video URL) on the Apple TV over AirPlay.

Runs on lab1 (ct118, "media") next to the Apple TV's network. The Apple TV 3
has no YouTube app any more, but it still plays whatever AirPlay hands it, and
AirPlay on it needs no pairing. yt-dlp finds the video and YouTube's own HLS
playlist (video and sound together), and pyatv tells the Apple TV to play it.

    POST /play   {"query": "lofi hip hop"}  or  {"url": "https://..."}
    POST /stop
    GET  /status
    GET  /search?q=...      YouTube results for the picker page
    GET  /                  the picker page (open /?key=<token> once per device)
    GET  /tv                large picker with directional remote navigation
    GET  /hls/<name>.m3u8   (no token: the Apple TV fetches it)

Signed in to YouTube when /etc/atv-cast/youtube-cookies.txt (a browser's
cookies.txt export) is there; yt-dlp writes refreshed cookies back to it.

Every request carries `Authorization: Bearer <token>`, the token in
/etc/atv-cast/token. Marina's play_on_tv tool calls it from lab3.
"""
import argparse
import asyncio
import json
import os
import re
import secrets
import threading
import time
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pyatv
import yt_dlp

ATV_HOST = "192.168.1.76"
ATV_ID = "B8:78:2E:57:EE:2A"

loop = asyncio.new_event_loop()
state = {"title": None, "since": None, "task": None, "atv": None}
# Playlists made for the Apple TV, by a random name it fetches without a token.
playlists = {}
HA_URL = "http://192.168.1.234"
TV_ENTITY = "media_player.lg_webos_tv_uk6300plb"
SELF = ""   # http://<this host>:<port>, set in main
MAX_HEIGHT = 1080
COOKIES = "/etc/atv-cast/youtube-cookies.txt"
UI = (Path(__file__).with_name("atv_ui.html")).read_text()


def best_only(master_url):
    """YouTube's master playlist cut down to its best H.264 picture the Apple
    TV can show, with its sound. Left with the whole ladder it starts at
    144p and is slow to climb, so this leaves it nothing lower to pick."""
    with urllib.request.urlopen(master_url, timeout=15) as r:
        lines = r.read().decode().splitlines()
    picks, keep = [], []
    for i, line in enumerate(lines):
        if line.startswith("#EXT-X-STREAM-INF") and i + 1 < len(lines):
            codecs = re.search(r'CODECS="([^"]+)"', line)
            res = re.search(r"RESOLUTION=\d+x(\d+)", line)
            bw = re.search(r"BANDWIDTH=(\d+)", line)
            height = int(res.group(1)) if res else 0
            if codecs and "avc1" in codecs.group(1) and height <= MAX_HEIGHT:
                picks.append((height, int(bw.group(1)) if bw else 0, line, lines[i + 1]))
    if not picks:
        return master_url
    top = max(picks)[:2]
    best = [p for p in picks if p[:2] == top][:1]
    for line in lines:
        if line.startswith("#EXT-X-STREAM-INF"):
            break
        keep.append(line)
    for _h, _b, inf, uri in best:
        keep += [inf, uri]
    name = secrets.token_hex(8)
    playlists.clear()
    playlists[name] = "\n".join(keep) + "\n"
    print(f"best stream: {best[0][0]}p", flush=True)
    return f"{SELF}/hls/{name}.m3u8"


def find(query=None, url=None):
    """(title, HLS playlist url) for a search or a YouTube link; a direct
    video link is passed through."""
    target = url or f"ytsearch1:{query}"
    if url and not any(h in url for h in ("youtube.com", "youtu.be")):
        return url, url
    opts = {"quiet": True, "no_warnings": True, "noplaylist": True}
    if os.path.exists(COOKIES):
        # Their YouTube login, exported from a browser: lets "my watch later"
        # and subscriptions work. Written by them, never by this service.
        opts["cookiefile"] = COOKIES
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(target, download=False)
    if "entries" in info:
        entries = [e for e in info["entries"] if e]
        if not entries:
            raise LookupError(f"nothing on YouTube for {query!r}")
        info = entries[0]
    # The Apple TV 3 does H.264 up to 1080p. Each HLS format's manifest_url is
    # YouTube's master playlist, which carries the sound alongside.
    hls = [f for f in info.get("formats") or []
           if f.get("protocol", "").startswith("m3u8") and f.get("manifest_url")
           and str(f.get("vcodec", "")).startswith("avc1") and (f.get("height") or 0) <= 1080]
    if not hls:
        raise LookupError(f"no stream the Apple TV can play for {info.get('title')!r}")
    return info.get("title") or "video", hls[-1]["manifest_url"]


def search(q, n=24):
    """YouTube results for the picker page: quick, without opening each one."""
    opts = {"quiet": True, "no_warnings": True, "extract_flat": "in_playlist"}
    if os.path.exists(COOKIES):
        opts["cookiefile"] = COOKIES
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"ytsearch{n}:{q}", download=False)
    out = []
    for e in info.get("entries") or []:
        if not e or not e.get("id") or e.get("ie_key") not in (None, "Youtube"):
            continue
        thumbs = e.get("thumbnails") or []
        out.append({"id": e["id"], "title": e.get("title") or "",
                    "channel": e.get("channel") or e.get("uploader") or "",
                    "duration": e.get("duration"), "views": e.get("view_count"),
                    "live": e.get("live_status") == "is_live",
                    "thumbnail": (thumbs[-1]["url"] if thumbs else
                                  f"https://i.ytimg.com/vi/{e['id']}/hqdefault.jpg")})
    return out


async def _connect():
    confs = await pyatv.scan(loop, hosts=[ATV_HOST], timeout=5)
    if not confs:
        raise ConnectionError("the Apple TV isn't answering")
    return await pyatv.connect(confs[0], loop)


async def _stop():
    task, atv = state["task"], state["atv"]
    state.update(task=None, atv=None, title=None, since=None)
    if task and not task.done():
        task.cancel()
    if atv:
        atv.close()


async def _play(title, stream):
    await _stop()
    atv = await _connect()
    state.update(atv=atv, title=title, since=time.time())

    async def run():
        try:
            await atv.stream.play_url(stream)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            print(f"playback ended: {type(e).__name__}: {e}", flush=True)
        finally:
            if state["atv"] is atv:
                state.update(task=None, atv=None, title=None, since=None)
                atv.close()

    state["task"] = loop.create_task(run())


def call(coro, timeout=30):
    return asyncio.run_coroutine_threadsafe(coro, loop).result(timeout)


class Handler(BaseHTTPRequestHandler):
    token = ""
    ha_token_file = None

    def _switch_input(self):
        if self.ha_token_file is None:
            return False
        try:
            token = self.ha_token_file.read_text().strip()
            if not token:
                return False
            request = urllib.request.Request(
                HA_URL + "/api/services/media_player/select_source",
                data=json.dumps({"entity_id": TV_ENTITY, "source": "HDMI 3"}).encode(),
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            )
            with urllib.request.urlopen(request, timeout=8):
                return True
        except OSError as error:
            print(f"TV input not changed: {type(error).__name__}", flush=True)
            return False

    def _send(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _authed(self, quiet=False):
        if self.headers.get("authorization") == f"Bearer {self.token}":
            return True
        cookies = dict(c.strip().split("=", 1) for c in
                       (self.headers.get("cookie") or "").split(";") if "=" in c)
        if cookies.get("atv") == self.token:
            return True
        if not quiet:
            self._send(401, {"error": "unauthorized"})
        return False

    def _page(self):
        """The picker page. Opening it once as /?key=<token> remembers the
        key in a cookie, so a phone bookmark of / keeps working."""
        url = urlparse(self.path)
        key = (parse_qs(url.query).get("key") or [""])[0]
        if secrets.compare_digest(key.encode(), self.token.encode()):
            self.send_response(303)
            self.send_header("set-cookie", f"atv={self.token}; Max-Age=31536000; Path=/; HttpOnly; SameSite=Lax")
            self.send_header("location", url.path)
            self.end_headers()
            return
        if not self._authed(quiet=True):
            data = ("""<!doctype html><meta name="viewport" content="width=device-width">
                <title>Marina TV access</title>
                <body style="font:24px system-ui;background:#0b0d14;color:#eef2f8;padding:5vw">
                <h1>Marina TV</h1><form method="post" action="/tv/access">
                <label>TV access key <input type="password" name="key" required
                maxlength="256" style="font:inherit"></label>
                <button style="font:inherit">Connect</button></form></body>""").encode()
            self.send_response(401)
        else:
            data = UI.encode()
            self.send_response(200)
        self.send_header("content-type", "text/html; charset=utf-8")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        m = re.fullmatch(r"/hls/([0-9a-f]+)\.m3u8", self.path)
        if m and m.group(1) in playlists:
            data = playlists[m.group(1)].encode()
            self.send_response(200)
            self.send_header("content-type", "application/vnd.apple.mpegurl")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            return self.wfile.write(data)
        path = urlparse(self.path).path
        if path in ("/", "/tv"):
            return self._page()
        if not self._authed():
            return
        if path == "/search":
            q = (parse_qs(urlparse(self.path).query).get("q") or [""])[0].strip()
            if not q:
                return self._send(400, {"error": "search for something"})
            try:
                return self._send(200, {"results": search(q)})
            except Exception as e:
                return self._send(502, {"error": f"{type(e).__name__}: {e}"})
        if self.path == "/status":
            return self._send(200, {"playing": state["title"], "since": state["since"]})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path == "/tv/access":
            try:
                size = int(self.headers.get("content-length") or 0)
                if not 0 < size <= 1024:
                    return self._send(400, {"error": "invalid key"})
                key = parse_qs(self.rfile.read(size).decode()).get("key", [""])[0]
            except (UnicodeError, ValueError):
                return self._send(400, {"error": "invalid key"})
            if not secrets.compare_digest(key.encode(), self.token.encode()):
                return self._send(401, {"error": "incorrect key"})
            self.send_response(303)
            self.send_header("set-cookie", f"atv={self.token}; Max-Age=31536000; Path=/; HttpOnly; SameSite=Lax")
            self.send_header("location", "/tv")
            self.end_headers()
            return
        if not self._authed():
            return
        try:
            n = int(self.headers.get("content-length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
            if self.path == "/play":
                query, url = body.get("query"), body.get("url")
                if not (query or url):
                    return self._send(400, {"error": "give a query or a url"})
                title, stream = find(query, url)
                if "manifest" in stream or stream.endswith(".m3u8"):
                    stream = best_only(stream)
                call(_play(title, stream))
                switched = body.get("switch_input") is True and self._switch_input()
                print(f"playing: {title}", flush=True)
                return self._send(200, {"playing": title, "switched_input": switched})
            if self.path == "/stop":
                call(_stop())
                return self._send(200, {"stopped": True})
            self._send(404, {"error": "not found"})
        except Exception as e:
            self._send(502, {"error": f"{type(e).__name__}: {e}"})

    def log_message(self, *a):
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8790)
    ap.add_argument("--token-file", default="/etc/atv-cast/token")
    ap.add_argument("--self-url", default="http://192.168.1.65:8790",
                    help="how the Apple TV reaches this service")
    ap.add_argument("--ha-token-file", type=Path,
                    help="Home Assistant token file for changing the LG to HDMI 3 from the TV picker")
    args = ap.parse_args()
    global SELF
    SELF = args.self_url.rstrip("/")
    Handler.token = Path(args.token_file).read_text().strip()
    if not Handler.token:
        ap.error("the TV access key is empty")
    Handler.ha_token_file = args.ha_token_file
    threading.Thread(target=loop.run_forever, daemon=True).start()
    print(f"atv-cast on :{args.port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
