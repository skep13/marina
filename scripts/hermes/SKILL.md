---
name: marina-home
description: Control Home Assistant and Spotify, and check the live health of Jacob's homelab.
---

Use the Home Assistant helper to carry out an explicit request for the lights, TV input or volume, or Spotify. A successful response describes what Home Assistant accepted. Report errors or unavailable devices as they are.

Run the script using the terminal tool. Resolve its path relative to this skill. Pass user phrases and Spotify URIs as individual, shell-quoted argument values. Do not render any phrase as shell code.

- `python3 ~/.hermes/skills/smart-home/marina-home/home_assistant.py home 'turn on my lamp'`
- `python3 ~/.hermes/skills/smart-home/marina-home/home_assistant.py status` lists Spotify devices and the active device.
- `python3 ~/.hermes/skills/smart-home/marina-home/home_assistant.py search 'artist and song' --type track` finds Spotify URIs. If the user's request is specific, pick a matching result. Clarify when the result is genuinely ambiguous.
- `python3 ~/.hermes/skills/smart-home/marina-home/home_assistant.py play 'spotify:track:…'` plays a URI or link on the configured Echo.
- Use `pause`, `resume`, `next` or `previous` for Spotify playback controls.

For a direct question about whether the lab is up, the Qwen model server is
reachable, or why a homelab service is slow, run the read-only live check:

- `python3 ~/.hermes/skills/smart-home/marina-home/lab_status.py`

Use it when the user asks about homelab health or service availability, not on
every chat turn. The report checks lab1, lab2, lab3, the model server and
internet connectivity. It cannot restart services or change Proxmox guests.

Spotify selection uses the exact source name in Home Assistant. If it cannot see the Echo, ask the user to start Spotify on that Echo once and check again. Never send playback or change a different output on the user's behalf without their instruction.
