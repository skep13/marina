#!/usr/bin/env python3
"""Is someone in the room? Runs on lab2, which sits in it.

Every CHECK seconds it asks the owner's iPhone for its name over classic
Bluetooth (a page, not a pairing: the phone answers when it is close and
Bluetooth is on). Seeing the phone counts as being here. The room's lights
being on stretches that: while a light is on, a phone missed for a while
(a flaky check, the phone in a drawer) still counts for LIGHT_HOLD.

The result goes to Home Assistant as binary_sensor.in_my_room (occupancy),
re-posted every check so it comes back after HA restarts. Marina's bridge
reads it to say things on the Echo when you're in, and push them to the
phone when you're not.

Settings, in /etc/room-presence/env:
    PHONE_BT=AA:BB:CC:DD:EE:FF   the phone's Bluetooth address
    HA_URL=http://192.168.1.234
    HA_TOKEN_FILE=/etc/room-presence/ha-token
    LIGHTS=light.lamp,light.led_strip
"""
import json
import os
import subprocess
import time
import urllib.request

PHONE = os.environ.get("PHONE_BT", "").strip()
HA = os.environ.get("HA_URL", "http://192.168.1.234").rstrip("/")
TOKEN_FILE = os.environ.get("HA_TOKEN_FILE", "/etc/room-presence/ha-token")
LIGHTS = [x.strip() for x in os.environ.get("LIGHTS", "light.lamp,light.led_strip").split(",") if x.strip()]
ENTITY = os.environ.get("ENTITY", "binary_sensor.in_my_room")
CHECK = float(os.environ.get("CHECK_SECONDS", 20))
HOLD = float(os.environ.get("HOLD_SECONDS", 600))          # gone after 10 min unseen
LIGHT_HOLD = float(os.environ.get("LIGHT_HOLD_SECONDS", 1800))  # 30 min with a light on


def phone_near():
    try:
        out = subprocess.run(["hcitool", "name", PHONE], capture_output=True,
                             text=True, timeout=12).stdout.strip()
    except (subprocess.TimeoutExpired, OSError):
        return False
    return bool(out)


def ha(method, path, body=None):
    token = open(TOKEN_FILE).read().strip()
    req = urllib.request.Request(HA + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {token}",
                                          "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read() or b"null")


def lights_on():
    on = []
    for entity in LIGHTS:
        try:
            if ha("GET", f"/api/states/{entity}").get("state") == "on":
                on.append(entity)
        except Exception:
            pass
    return on


def decide(now, last_seen, lit):
    """In the room: phone seen within HOLD, or within LIGHT_HOLD with a light on."""
    if not last_seen:
        return False
    away = now - last_seen
    return away < HOLD or (bool(lit) and away < LIGHT_HOLD)


def main():
    if not PHONE:
        raise SystemExit("PHONE_BT isn't set")
    last_seen = 0.0
    state = None
    while True:
        now = time.time()
        near = phone_near()
        if near:
            last_seen = now
        lit = lights_on()
        here = decide(now, last_seen, lit)
        if here != state:
            print(f"[room] {'in' if here else 'out'} (phone {'near' if near else 'not seen'}, "
                  f"lights {','.join(lit) or 'off'})", flush=True)
            state = here
        try:
            ha("POST", f"/api/states/{ENTITY}", {
                "state": "on" if here else "off",
                "attributes": {
                    "friendly_name": "In my room",
                    "device_class": "occupancy",
                    "phone_near": near,
                    "lights_on": lit,
                    "phone_last_seen": (time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(last_seen))
                                        if last_seen else None),
                },
            })
        except Exception as e:
            print(f"[room] couldn't update Home Assistant: {type(e).__name__}: {e}", flush=True)
        time.sleep(CHECK)


if __name__ == "__main__":
    main()
