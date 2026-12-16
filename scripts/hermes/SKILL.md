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
every chat turn. The report checks lab1, lab2, lab3, lab4, the model server and
internet connectivity. It cannot restart services or change Proxmox guests.

For anything deeper, you have root SSH to the four Proxmox nodes from the
terminal tool: `ssh lab1`, `ssh lab2`, `ssh lab3`, `ssh lab4` (192.168.1.10, .11,
.13, .66).

- lab1: ct102 tailscale. Mostly free since 2026-12-16 (i3-6100, 7.6 GB RAM).
- lab4: ct115 agent-room, ct116 searxng, ct117 bench, ct119 pi-boot,
  ct200 lab-panel. Small: 3.8 GB RAM, slow hard drive.
- lab2: VM 101 Home Assistant; the host runs `miku-rvc`.
- lab3: Radeon 780M. ct100 marina-chat-lab3, ct110 marina-brain (llama-swap
  on :8080, Marina's bridge `marina` on :8765), ct130 n3-studio.
- Inside a container: `ssh lab3 'pct exec 110 -- systemctl status marina'`.
  Lists: `pct list`, `qm list`. Health: `free -h`, `df -h`, `uptime`,
  `journalctl -u <service> -n 50 --no-pager`.

Look before you change anything, and say what you found. Restarting a service
or container is fine when the user asks or it is clearly stuck. Before deleting,
reinstalling, editing config, stopping Home Assistant, or rebooting a node, say
exactly what you will run and wait for the user's yes. Never print keys,
passwords or tokens you come across.

Spotify selection uses the exact source name in Home Assistant. If it cannot see the Echo, ask the user to start Spotify on that Echo once and check again. Never send playback or change a different output on the user's behalf without their instruction.
