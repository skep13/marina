#!/usr/bin/env python3
"""Merge Marina's files into the Hermes home of the current account."""

import argparse
import getpass
import json
import os
import re
import secrets
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load_yaml():
    if (HERE / "vendor").is_dir():
        sys.path.insert(0, str(HERE / "vendor"))
    import yaml
    return yaml


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        if path.read_text() == content:
            return
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        shutil.copy2(path, path.with_name(path.name + ".before-marina-" + stamp))
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as temp:
        temp.write(content)
    os.replace(temp.name, path)


def merge(destination, update):
    for key, value in update.items():
        if isinstance(value, dict) and isinstance(destination.get(key), dict):
            merge(destination[key], value)
        else:
            destination[key] = value


def dotenv(path):
    text = path.read_text() if path.exists() else ""
    return text, dict(re.findall(r"^(?:export\s+)?([A-Z_][A-Z0-9_]*)=(.*)$", text, re.M))


def env_key(values, name):
    return values.get(name, "").strip().strip("'\"")


def setup(home, generate_api_key=False):
    yaml = load_yaml()
    config_file = home / "config.yaml"
    env_file = home / ".env"
    existing, definitions = dotenv(env_file)
    api_key = env_key(definitions, "API_SERVER_KEY")
    if not api_key:
        api_key = (secrets.token_urlsafe(32) if generate_api_key
                   else getpass.getpass("New Hermes API key (save it for Marina Settings): ").strip())
        if not re.fullmatch(r"[A-Za-z0-9_-]{32,}", api_key):
            raise SystemExit("Use a random key with at least 32 letters, digits, dashes or underscores.")
    replacements = {"API_SERVER_HOST": "127.0.0.1", "API_SERVER_PORT": "8642",
                    "API_SERVER_ENABLED": "true"}
    if not env_key(definitions, "API_SERVER_KEY"):
        replacements["API_SERVER_KEY"] = api_key

    lab3 = Path.home() / ".annex/lab3-key"
    # Hermes no longer gets Marina's bridge key: none of its models may talk to
    # her or read her memory (docs/LIFE.md). Its marina-bridge-key file now
    # holds a status-only key that opens /v1/homelab/status and nothing else.
    for key, file in {
        "LAB3_KEY": lab3,
    }.items():
        if env_key(definitions, key):
            continue
        if file.is_file():
            value = file.read_text().strip()
            if not re.fullmatch(r"[A-Za-z0-9._~-]+", value):
                raise SystemExit(f"Unexpected characters in {file.name}. Add {key} to .env manually.")
            replacements[key] = value
        else:
            raise SystemExit(f"Add {key} to the Hermes .env or provide {file} before configuring Marina.")

    current = yaml.safe_load(config_file.read_text()) if config_file.exists() else {}
    current = current or {}
    providers = yaml.safe_load((HERE / "providers.yaml").read_text())
    if isinstance(current.get("model"), str):
        current["model"] = {"default": current["model"]}
    # Named providers resolve their own base URL. A stale default custom
    # endpoint should not override the selected provider.
    if isinstance(current.get("model"), dict):
        current["model"].pop("base_url", None)
    merge(current, providers)
    for retired in ("marina",):
        (current.get("providers") or {}).pop(retired, None)
    if (current.get("model") or {}).get("provider") in ("marina", "custom:marina"):
        current["model"] = dict(providers.get("model") or {})
    gone = ["MARINA_BRIDGE_KEY"]
    pattern = re.compile(r"^(?:export\s+)?(" + "|".join([*replacements, *gone]) + r")=.*\n?", re.M)
    preserved = pattern.sub("", existing).rstrip()
    env = "\n".join(f"{key}={value}" for key, value in replacements.items())
    write(env_file, (preserved + "\n" if preserved else "") + env + "\n")
    write(config_file, yaml.safe_dump(current, sort_keys=False, allow_unicode=True))
    skill = home / "skills/smart-home/marina-home"
    helper = HERE / "home_assistant.py"
    if not helper.exists():
        helper = HERE.parents[1] / "server/process/home_assistant.py"
    write(skill / "SKILL.md", (HERE / "SKILL.md").read_text())
    write(skill / "home_assistant.py", helper.read_text())
    write(skill / "lab_status.py", (HERE / "lab_status.py").read_text())
    write(skill / "desk.py", (HERE / "desk.py").read_text())

    soul = home / "SOUL.md"
    old_soul = soul.read_text() if soul.exists() else ""
    start, end = "<!-- marina-persona:start -->", "<!-- marina-persona:end -->"
    persona = (HERE / "SOUL.md").read_text().strip()
    managed = f"{start}\n{persona}\n{end}"
    if start in old_soul and end in old_soul:
        old_soul = re.sub(re.escape(start) + r".*?" + re.escape(end), lambda _: managed, old_soul, flags=re.S)
    else:
        old_soul = (old_soul.rstrip() + "\n\n" if old_soul.strip() else "") + managed
    write(soul, old_soul.rstrip() + "\n")

    seeds = {"memories/MEMORY.md": "MEMORY.md", "memories/USER.md": "USER.md",
             "marina-home.json": "marina-home.example.json"}
    for destination, source in seeds.items():
        path = home / destination
        if not path.exists():
            write(path, (HERE / source).read_text())
    print("Marina configured. Restart the Hermes gateway and connect from Marina Settings.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("HERMES_HOME", "~/.hermes")))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Verify configuration dependencies are available.")
    mode.add_argument("--generate-api-key", action="store_true")
    mode.add_argument("--export-desktop-keys", action="store_true",
                      help="Write credentials to a pipe connected to Marina's Keychain installer.")
    args = parser.parse_args()
    if args.check:
        load_yaml()
        sys.exit(0)
    if args.export_desktop_keys:
        if sys.stdout.isatty():
            parser.error("Credential export requires a pipe to Marina's Keychain installer.")
        _, values = dotenv(args.home.expanduser() / ".env")
        # The voice (bridge) key comes from the installing account's own
        # ~/.annex/marina-api-key; Hermes doesn't hold it any more.
        print(json.dumps({"hermes": env_key(values, "API_SERVER_KEY"),
                          "voice": env_key(values, "MARINA_BRIDGE_KEY")}))
    else:
        setup(args.home.expanduser(), generate_api_key=args.generate_api_key)
