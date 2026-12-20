"""Small JSON files under life/ in the bridge's data folder."""
import json
import threading
import time
import uuid
from datetime import datetime, timezone

from process.config import resolve_data

_lock = threading.RLock()


def folder():
    return resolve_data("life/x").parent


def _path(name):
    return folder() / name


def now_iso(ts=None):
    return datetime.fromtimestamp(ts or time.time(), timezone.utc).isoformat(timespec="seconds")


def parse_iso(text):
    try:
        return datetime.fromisoformat(str(text)).timestamp()
    except (TypeError, ValueError):
        return None


def new_id():
    return uuid.uuid4().hex[:8]


def read(name, default):
    with _lock:
        try:
            data = json.loads(_path(name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return default
        return data if isinstance(data, type(default)) else default


def write(name, data):
    with _lock:
        p = _path(name)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(p)
    return data


def update(name, default, change):
    """Read, change and write back under one lock. `change` edits in place or
    returns a new value."""
    with _lock:
        data = read(name, default)
        out = change(data)
        return write(name, data if out is None else out)


def append_line(name, record):
    with _lock:
        p = _path(name)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def read_lines(name, last=None):
    with _lock:
        try:
            lines = _path(name).read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
    out = []
    for line in lines[-last:] if last else lines:
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict):
            out.append(item)
    return out
