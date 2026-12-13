"""Open only the requested provider's login URL from its CLI output."""
import os
import re
import subprocess
import sys
from urllib.parse import urlsplit

ROUTES = {
    "chatgpt": {
        "auth.openai.com": {"/oauth/authorize", "/codex/device", "/activate"},
        "chatgpt.com": {"/codex/device"},
    },
    "claude": {
        "claude.ai": {"/oauth/authorize"},
        "console.anthropic.com": {"/oauth/authorize"},
        "platform.claude.com": {"/oauth/authorize"},
    },
}


def login_url(provider, output):
    plain = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", output)
    for url in re.findall(r'https://[^\s<>"\x00-\x1f]+(?=\s)', plain):
        try:
            parsed = urlsplit(url)
        except ValueError:
            continue
        if parsed.path not in ROUTES[provider].get(parsed.netloc, set()):
            continue
        if parsed.path == "/oauth/authorize" and "client_id=" not in parsed.query:
            continue
        return url


def main(provider):
    pending = b""
    opened = False
    while True:
        block = os.read(0, 8192)
        if not block:
            break
        sys.stdout.buffer.write(block)
        sys.stdout.buffer.flush()
        if opened:
            continue
        pending = (pending + block)[-32768:]
        url = login_url(provider, pending.decode("utf-8", "replace"))
        if url:
            opened = subprocess.run(["/usr/bin/open", url]).returncode == 0


if __name__ == "__main__":
    main(sys.argv[1])
