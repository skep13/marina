---
name: marina-home
description: Control the home using Home Assistant and play or control Spotify on the room's Echo Dot.
---

Use the Home Assistant helper to carry out an explicit request for the lights, TV input or volume, or Spotify. A successful response describes what Home Assistant accepted. Report errors or unavailable devices as they are.

Run the script using the terminal tool. Resolve its path relative to this skill. Pass user phrases and Spotify URIs as individual, shell-quoted argument values. Do not render any phrase as shell code.

- `python3 ~/.hermes/skills/smart-home/marina-home/home_assistant.py home 'turn on my lamp'`
- `python3 ~/.hermes/skills/smart-home/marina-home/home_assistant.py status` lists Spotify devices and the active device.
- `python3 ~/.hermes/skills/smart-home/marina-home/home_assistant.py search 'artist and song' --type track` finds Spotify URIs. If the user's request is specific, pick a matching result. Clarify when the result is genuinely ambiguous.
- `python3 ~/.hermes/skills/smart-home/marina-home/home_assistant.py play 'spotify:track:…'` plays a URI or link on the configured Echo.
- Use `pause`, `resume`, `next` or `previous` for Spotify playback controls.

Spotify selection uses the exact source name in Home Assistant. If it cannot see the Echo, ask the user to start Spotify on that Echo once and check again. Never send playback or change a different output on the user's behalf without their instruction.
