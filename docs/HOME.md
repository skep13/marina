---
name: home
description: How Jacob's house and homelab are wired: lights, TVs, Apple TV, Echo, voice, Home Assistant, the Proxmox nodes, and where every service and key lives.
---

# Home and homelab

Set up 2026-12-12. Keys are files; never print them, only use them.

## Machines (Proxmox cluster "Homelab", corosync over Tailscale)
- **lab1** 192.168.1.10 (Tailscale 100.99.101.124). New i3-6100 box since 2026-12-15. ct102 tailscale and, since 2026-12-17, VM 101 **Home Assistant** at http://192.168.1.234 (port 80, not 8123).
  - ct118 "media" (atv-cast, Plex) was destroyed on 2026-12-13, so the Apple TV picker below is down until it's rebuilt.
- **lab4** 192.168.1.66 (Tailscale 100.127.119.7). The old lab1 box (i5-6500, 3.8 GB, 700 GB HDD). ct115 agent-room (roomofais.xyz), ct116 searxng (192.168.1.138:8888), ct117 bench, ct119 pi-boot, ct200 lab-panel.
- **lab2** ThinkPad T470, 192.168.1.11 (Tailscale 100.66.213.42). Screen off, lid ignored, powers back on when on AC.
  - VM 103 **marina-desk** (Fedora 45 + Xfce, 192.168.1.77, marina-desk.local): Marina's shared desktop, see DESKTOP.md. VM 104 Kali (off unless started).
  - Home Assistant moved to lab1 on 2026-12-17 (still http://192.168.1.234).
  - Voice satellite: BOYA BY-V wireless mic (USB) → `marina-wake` (local Whisper, wakes on "Marina") → `wyoming-satellite` → HA pipeline "Marina".
  - Speaks through the **Echo Dot-8UU** over Bluetooth (`/usr/local/bin/marina-speaker`, falls back to the ThinkPad speaker).
- **lab3** 192.168.1.13 (Tailscale 100.82.175.98). ct110 192.168.1.15: llama-swap :8080 (qwen4, qwen4-heretic, marina models) and Marina's bridge :8765.
- **ai-cloud** 100.120.142.50, cluster member. Five nodes, one vote each: any three keep the cluster working.

## Devices in Home Assistant
| Say | Entity | Notes |
|---|---|---|
| "lamp" | light.lamp | WiZ RGBWW bulb, 192.168.1.151 |
| "RGB strip", "LED strip" | light.led_strip | Govee H615A, LAN control on |
| "the lights" | both | lamp + strip are in area "My room" with lab2 |
| "TV" | media_player.lg_webos_tv_uk6300plb | LG UK6300. Apple TV box is on **HDMI 3** (the "Apple TV" source is LG's own app) |
| — | media_player.dining_room_dining_room | Sonos |
| — | assist_satellite.lab2 | announce here to speak through the Echo |
| — | binary_sensor.in_my_room | "In my room": lab2's room-presence service (iPhone Bluetooth + room lights); the bridge speaks notifications on the Echo while it's on |

Not in HA: Apple TV 3 (192.168.1.76, software 8.4.4; DMAP pairing never finished, not needed), Samsung TV (UE55MU6400, found but not added).

## Marina
- Voice: say "Marina", pause, command; or "Marina, <command>" in one breath (the wake service sends that straight to HA, then to Marina if HA doesn't understand).
- HA conversation agent `conversation.marina` = HA's Ollama integration → Marina bridge `/ollama` (her speaker voice). Pipeline prefers HA's local intents for device commands.
- Her tools on lab3: `home_control` / `home_status` (HA), `play_on_tv` / `stop_tv` (YouTube on the Apple TV).

## YouTube on the Apple TV
- atv-cast (marina/satellite/atv_cast.py) on lab1 ct118: yt-dlp finds the video, serves a 1080p-only HLS playlist, pyatv AirPlays it. No pairing needed.
- Picker page: http://192.168.1.65:8790 (open the key link once per device; Jacob's copy is ~/Desktop/marina-tv-link.txt).
- API: POST /play {"query"|"url"}, POST /stop, GET /status, GET /search?q= — Bearer token.
- Optional YouTube login: /etc/atv-cast/youtube-cookies.txt (Jacob copies it there himself).
- Netflix can't play on the Apple TV 3: use the LG TV's Netflix app.

## Keys (files only)
- Mac: ~/.annex/homeassistant-token, ~/.annex/atv-cast-token, ~/.annex/marina-api-key, ~/.annex/marina-bridge-token
- ct110: /var/lib/marina/homeassistant-token, /var/lib/marina/atv-cast-token
- lab2: /etc/marina-wake/ha-token. ct118: /etc/atv-cast/token
- The HA token was pasted in chat once: rotate it.

## To do
- Fixed DHCP addresses for .234 (HA), .65 (media), .76 (Apple TV), .151 (lamp).
- Spotify: needs Jacob's Premium and a Spotify developer app; HA's Spotify integration, playing to the Echo or LG TV.
- Remove lab3 LVM snapshots pre-join-{100,110,130} once things are stable.
