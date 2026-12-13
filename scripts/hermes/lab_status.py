#!/usr/bin/env python3
"""Ask Marina's home bridge for a read-only live homelab health report."""

import os
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def main():
    base = os.environ.get("MARINA_BRIDGE_URL", "http://192.168.1.15:8765").rstrip("/")
    key_file = Path(os.environ.get(
        "MARINA_BRIDGE_KEY_FILE", "~/.hermes/marina-bridge-key"
    )).expanduser()
    try:
        key = key_file.read_text().strip()
    except OSError:
        print("The Marina bridge key file is unavailable to Hermes.", file=sys.stderr)
        return 2
    if not key:
        print("The Marina bridge key file is empty.", file=sys.stderr)
        return 2

    request = Request(
        base + "/v1/homelab/status",
        headers={"Authorization": f"Bearer {key}", "Accept": "application/json"},
    )
    try:
        with urlopen(request, timeout=35) as response:
            import json
            report = json.loads(response.read())
    except HTTPError as error:
        print(f"The Marina bridge returned HTTP {error.code}.", file=sys.stderr)
        return 1
    except (URLError, TimeoutError, ValueError) as error:
        print(f"Could not get a homelab report: {type(error).__name__}.", file=sys.stderr)
        return 1

    print("Homelab status:")
    for name, facts in report.get("machines", {}).items():
        print(f"- {name}: {', '.join(str(fact) for fact in facts)}")
    problems = report.get("problems", [])
    print("Problems: " + ("; ".join(map(str, problems)) if problems else "none reported"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
