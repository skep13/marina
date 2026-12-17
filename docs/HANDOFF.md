# Handoff: Marina, the one app, voice and the house (updated 2026-12-13)

## Where things stand (2026-12-13)

**Done**
- **Marina.app** lives in this repo (`desktop/`), built on Hermes: chats, history,
  model picker, Work mode, attachments, memory, voice in and out, and **Avatar
  mode** with her VRM (from Codex's `marina-restore-features`, merged into main).
  Build and install: [DESKTOP.md](DESKTOP.md).
- Eyes-only icon (`app/build/icon.png`).
- Her stance in the avatar panel: angled to the camera, settled on one leg,
  feet turned out, head tilted (`app/renderer/stance.js`, `app.js`, `FACING`).
- Builds are signed with the Apple Development certificate, so Keychain keys
  survive rebuilds.
- Picker models can be changed in `models.json` without a rebuild.
- **Voice to the Echo:** timers, reminders and background jobs asked for by
  voice are said on the Echo; jobs can give progress updates every N minutes.
  Deployed to lab3 on 2026-12-13 (backups `*.bak-before-speaker-20261213`).
- lab3's bridge also has `/v1/marina/speech`, `/v1/marina/transcribe` and
  `/v1/homelab/status` now, so the app's voice can come from lab3.

**Broken or missing**
- **Bigger jobs go to Hermes on the Mac** (2026-12-13): the bridge's
  `hermes_task` tool starts Hermes runs over a reverse SSH tunnel into ct110.
  **Needs Jacob once:** run `bash desktop/link-hermes.sh` (see DESKTOP.md).
  The old workspace (192.168.1.131, the Linux Mint PC) is switched off on lab3.
- **The media container ct118 was destroyed** on lab1 on 2026-12-13 at 11:17 GMT
  from the Proxmox console. It held atv-cast (the TV picker) and Plex, and
  there's no backup. The empty media folders are still at
  `/mnt/storage/Media`. atv-cast's code is in `satellite/atv_cast.py`.
- lab3's `marina_server.py` is still an older branch; only the pieces above
  were patched in. Don't copy the repo's whole file over it.
- Decided 2026-12-13: only Gemma has a persona. Marina lives in her lab3
  bridge, which only the Gemma option reaches; Hermes' `SOUL.md`
  (`scripts/hermes/SOUL.md`) is plain working rules, so Claude, ChatGPT,
  Qwen4 and Qwen4 Heretic answer without one. Applied by a full
  `desktop/install-mac.sh` run (not `--app-only`). Hermes' shared memory
  still goes to every model.

The sections below are the earlier plan and reference; where they disagree
with this status, this status wins.

---

## 1. What to build next: Marina.app

### What Jacob asked for
- **Icon:** dark background with **just her eyes**. Her right eye (on the left as you look at it) is **orange**, the other **blue**.
- **Window:** looks like a **normal ChatGPT or Claude desktop app**: chat list on the left,
  conversation with a message box at the bottom, and **her animated VRM in the middle** of the
  window, able to **walk around**, idle and react. "The chats just work like normal": streaming
  replies, history and new chats, all running on **Hermes**.
- One Marina icon in the Dock, replacing every other app.

### Where it stands now
- `/Applications/Marina.app` (in the Dock) is a Tauri wrapper built from
  `~/agent-platform/apps/desktop` (name Marina, bundle id `com.skep13.marina`). It currently
  opens **Hermes' dashboard at `http://127.0.0.1:9119`**, which shows the Hermes sign-in page.
  Change made in `src-tauri/src/main.rs`: `DEFAULT_CORE = http://127.0.0.1:9119`; the Annex
  sign-in key is no longer passed.
- The app's current icon is her portrait with one eye recoloured orange: `docs/icon/marina-eyes.png`.
- First attempt at the eyes-only icon: `docs/icon/marina-eyes-icon.png`. **Not good enough:**
  a hard rectangular band and cut-off hair. Redo it as in step 1 below.

### How to build it (plan)
1. **Icon.**
   - From `docs/icon/marina-eyes.png`, cut each eye out on its own with a soft oval mask, with no hair or skin.
   - Place both eyes on a near-black rounded square (`#0b0d14`), with a faint orange glow behind one and a blue glow behind the other.
   - Tools: Python + Pillow. A draft script is at `/private/tmp/claude-501/s/457948686664/scratchpad/eyes-icon.py`; it is scratch and may be gone.
   - In `apps/desktop`, run `npx @tauri-apps/cli@2 icon <png> -o src-tauri/icons`, then rebuild.
   - Also put the `.icns` in this repo's `app/build/icon.icns`.
2. **Chat back end: Hermes.** Hermes runs as the macOS user `agent` (see section 3).
   - Confirmed so far: the dashboard has REST routes (`/api/status`, `/api/sessions`, `/api/config`, and `/api/model/options` and `/api/model/set` for models), all behind its username/password sign-in.
   - **Still to check:** which route to use for streaming chat. Two candidates:
     - (a) the dashboard's own session and chat API. Watch its network calls in a browser to find it.
     - (b) an OpenAI-compatible API server in Hermes, if this version has one. It would be a gateway platform; look in `cli-config.yaml.example` past line 1000 and in the docs for "api_server".
   - If (b) exists, use it. The chat UI then only needs `/v1/chat/completions` with streaming, plus Hermes sessions for history.
   - Keep the sign-in: the app stores the Hermes username/password (or a session cookie) in the macOS Keychain, never in a file in the repo.
3. **Chat UI with the VRM.**
   - Reuse Marina's existing renderer in this repo, from her old desktop-pet app. It already does idle, stances, actions and lip-sync:
     - code: `app/renderer/app.js`, `stance.js`, `actions.js`, `collide.js`, `tracking.js`;
     - model: `app/models/model.vrm`;
     - libraries: `three` 0.185 and `@pixiv/three-vrm` 3.5.
   - Layout:
     - left sidebar: the chats and "New chat";
     - centre: a three.js canvas with her VRM on a simple floor or room. She walks between points when idle, turns to the camera when she replies, and lip-syncs to the TTS audio;
     - messages: either over the lower part of the canvas or in a column beside it (try both);
     - message box at the bottom;
     - top bar: the model picker, which uses Hermes' `/model` or `/api/model/set`.
   - Build it as a plain Vite page, served by the Tauri wrapper from `apps/desktop/dist`, or move the wrapper into this repo. Pick one place and delete the other.
   - Style it in Marina's look (dark navy, her blue), not Annex's or Hermes' look.
4. **Models in the picker.** These go in Hermes' `providers:` in `/Users/agent/.hermes/config.yaml`.
   - **Marina** (persona): her bridge on lab3, `http://192.168.1.15:8765/v1`, with the key in `~/.annex/marina-api-key`. Or give Hermes her persona in `~/.hermes/SOUL.md` and run it on Qwen4.
   - **Qwen4** and **Qwen4 Heretic:** lab3's llama server at `http://192.168.1.15:8080/v1`, with the key in `/Users/agent/.annex/lab3-key`. Hermes already uses Qwen4 (`narwhal-qwen4`).
   - **Claude:** Hermes needs either an `ANTHROPIC_API_KEY` or its "Claude subscription" plugin. The docs give no setup steps for the plugin, so find out how it works before promising it.
   - Provider YAML shape, from the Hermes docs:
     ```yaml
     providers:
       lab3:
         api: http://192.168.1.15:8080/v1
         key_env: LAB3_KEY        # the value goes in /Users/agent/.hermes/.env
         models:
           narwhal-qwen4: { context_length: 49152 }   # Hermes summarises older turns at 3/4 of this
     ```
   - To switch model in a chat: `/model <name> --provider <p>`.
5. **Home controls.**
   - Give Hermes a skill or tool that calls Home Assistant's conversation API, the same way Marina's `home_control` tool does: POST `http://192.168.1.234/api/conversation/process` with `agent_id: conversation.home_assistant`.
   - The token file is `~/.annex/homeassistant-token`. Copy it to the agent user with mode 600.
   - Optional: port Annex's Home panel (`apps/web/src/home-panel.tsx`, `packages/core/src/home.ts`) into the new UI as a side panel.
6. **Package and test.**
   - Build the Tauri app, `ditto` it to `/Applications/Marina.app`, and restart the Dock.
   - Test a real chat, a model switch, and a home command ("turn on my lamp").

---

## 2. Everything left to do (checklist)

**Needs Jacob**
- [ ] Rotate the Home Assistant token (it was pasted in chat once). Make a new one in HA under Profile → Security, then put it in:
  - `~/.annex/homeassistant-token` on the Mac;
  - `/var/lib/marina/homeassistant-token` on lab3;
  - `/etc/marina-wake/ha-token` on lab2;
  - the agent user's copy.
- [ ] Router: give fixed addresses to .234 (HA), .65 (media container), .76 (Apple TV) and .151 (lamp).
- [ ] Spotify (optional): needs Premium, a developer app at developer.spotify.com with redirect
  `https://my.home-assistant.io/redirect/oauth`, then HA → Add integration → Spotify. After that, build Marina a music tool.
- [ ] Retest the voice:
  - "Marina, turn on the lights" in one breath;
  - "Marina", a pause, then a question.
- [ ] Marina's GitHub account `marina-agent`: create it, put its noreply email in the `identity:`
  block of the config, and push `docs/github-profile/`.
- [ ] YouTube sign-in for the Apple TV picker (optional): export your own YouTube cookies to lab1 ct118
  `/etc/atv-cast/youtube-cookies.txt`.
- [ ] Plex (deferred): it is installed in ct118 but not signed in or set up.

**To build or finish**
- [ ] Marina.app on Hermes: section 1, steps 1–6.
- [ ] Hermes setup:
  - add the providers;
  - put her persona in `SOUL.md`;
  - add the home skill;
  - add her notes in `~/.hermes/memories/MEMORY.md` and `USER.md` (limits about 2,200 and 1,375 characters). Copy over the important parts of `~/.annex/skills/home/SKILL.md` and `~/.annex/memory.md`.
- [ ] Decide what happens to Annex (`~/agent-platform`). Its core still runs as the LaunchDaemon
  `com.annex.core` on port 4400; stop it once nothing uses it. The Home panel code on branch
  `one-app` can be ported or dropped.
- [x] Commit the work (done 2026-12-13). Old note, for reference:
  - this repo: `server/process/openai_api.py`, `server/marina_server.py`, `server/process/tools/{apple_tv,home,registry}.py`, `satellite/`, `docs/`, and the earlier app changes;
  - `~/agent-platform`, branch `one-app`.
  - Marina eval results stay uncommitted (house rule).
- [ ] Remove the lab3 LVM snapshots once happy:
  `ssh lab3 'lvremove -y pve/pre-join-100 pve/pre-join-110 pve/pre-join-130'`
- [ ] Empty the Bin once the new app is good. It holds the old Marina.app, Narwhal.app and modelctl.app.
- [ ] Later stages from ONE-APP.md:
  - the iPhone app (re-signed weekly);
  - remove Narwhal's models (`narwhal-cybertiel`) from lab3;
  - jobs that run on their own.
- [ ] Optional: add the Samsung TV; finish the Apple TV pairing in HA (not needed for AirPlay).

---

## 3. How everything works

### Machines
| Machine | Address | Role |
|---|---|---|
| Mac (this one) | Tailscale | project machine; runs Hermes (user `agent`) and Marina.app |
| lab1 | 192.168.1.10 | Proxmox; ct102 tailscale only since 2026-12-16 (new i3-6100 box). ct118 media is gone (see above) and the 750 GB disk is now lab4's |
| lab4 | 192.168.1.66 | Proxmox (old lab1 box, i5-6500, 3.8 GB); ct115 hub, ct116 searxng, ct117 bench, ct119 pi-boot, ct200 lab-panel |
| lab2 ThinkPad | 192.168.1.11 | Proxmox, VMs only: VM 103 marina-desk (Fedora, Marina's shared desktop), VM 104 Kali; voice satellite; screen off, lid ignored, powers on with AC. Home Assistant VM 101 moved to lab1 on 2026-12-17 |
| lab3 | 192.168.1.15 | models: llama server on :8080 (Qwen4, Heretic) and **Marina's bridge ct110** on :8765 |

All four are in the Proxmox cluster "Homelab", joined over Tailscale. The Mac reaches lab3 directly,
or through an SSH tunnel at 127.0.0.1:18080/18765.

### Hermes (on the Mac)
- Installed for the macOS user `agent` at `/Users/agent/.hermes` by
  `~/agent-platform/scripts/setup-hermes-for-agent.sh` (on Annex's `main` branch).
- Two LaunchDaemons, both run under `caffeinate` so the Mac stays awake:
  - `com.hermes.agent.dashboard` runs `hermes dashboard --port 9119`, on 127.0.0.1 only;
  - `com.hermes.agent.gateway` runs `hermes gateway run`, for scheduled jobs and chat platforms.
  - Logs: `/Users/agent/.hermes/{dashboard,gateway}-service.log`.
- The dashboard needs a sign-in. The username and password are in `/Users/agent/.hermes/.env`, which only `agent` can read.
- The dashboard is shared to the phone (Hermex app) by Tailscale Serve on https 443.
- Current model: provider `custom`, `http://192.168.1.15:8080/v1`, `narwhal-qwen4`, 131k context.
- Working folder: `/Users/Shared/agent-work`.
- Helper scripts in `~/agent-platform/scripts/`:
  - `hermes-approvals.sh`: turns command approvals off or back on;
  - `hermes-long-goals.sh`;
  - `hermes-notes.sh`: memory, profile and starter skills.
- Changing anything under `/Users/agent` needs `sudo -u agent -H env HERMES_HOME=/Users/agent/.hermes …`, which Jacob runs.

### Marina's bridge (lab3 ct110, `/opt/marina/server`, port 8765)
- Holds her persona, memory and tools, and serves OpenAI-style `/v1/*` routes.
- New `/ollama/api/{version,tags,show,chat}` routes let Home Assistant use her as an "Ollama" model named `marina`.
- New tools:
  - `home_control` and `home_status` pass device requests to HA's own intent engine, so device commands report real results;
  - `play_on_tv` and `stop_tv` switch the LG to HDMI 3 and play YouTube on the Apple TV through atv-cast.
- Config: `/var/lib/marina/character_config.yaml` (blocks `apple_tv:` and `home_assistant:`).
- Keys: `/var/lib/marina/*-token`.
- lab3 runs an older branch. To deploy, copy **only the changed files**, then run `systemctl restart marina`. Backups are named `*.bak-before-*`.

### Home Assistant (lab1 VM 101, http://192.168.1.234)
- Integrations:
  - **Ollama → Marina:** `conversation.marina`, which can control the house through the Assist API.
  - **LG webOS TV:** `media_player.lg_webos_tv_uk6300plb`, aliases TV and telly.
  - **Govee local:** `light.led_strip`, named "RGB strip", aliases RGB, LED, strip and Govee.
  - **WiZ:** `light.lamp`, named "lamp" or "my lamp", at 192.168.1.151.
  - **Sonos.**
  - **Wyoming satellite:** `assist_satellite.lab2`.
- The area "My room" holds the lamp, the strip and the satellite, so **"the lights" means both lights**.
- The pipeline "Marina" tries HA's own intents first (fast and exact) and sends anything else to Marina. Her voice comes out of the Echo.

### Voice (lab2)
1. **Wake.** The BOYA mic feeds `marina-wake.service` (`satellite/marina_wake.py`).
   - It uses local faster-whisper (base.en) and webrtcvad.
   - It wakes on "Marina" and on the ways Whisper mishears it (Marana, Mariner…).
   - If a command follows in the same breath, it sends that straight to HA (`conversation.home_assistant`, then Marina as the fallback) and speaks the answer with `assist_satellite.announce`.
2. **Otherwise,** `wyoming-satellite.service` hands the request to the HA pipeline "Marina".
3. **Speech out** goes through `/usr/local/bin/marina-speaker`.
   - It buffers the whole reply, pads it with silence, and plays it over Bluetooth to the **Echo Dot (CC:9E:A2:FD:BC:A4)** through BlueALSA (source-only).
   - The ALSA pcm `echo` in `/etc/asound.conf` is pinned to **stereo 48 kHz**; mono made her deep and slow.
   - If the Echo is not connected, it falls back to the laptop speaker.
- Logging of what she hears is off. Turn it on with `--show-heard`, for tests only.
- To re-pair the Echo, put it in pairing mode, then run `ssh lab2 /root/pair-echo.sh`.
  A permanent auto-accept agent was refused on security grounds; don't add one.

### Apple TV 3 (192.168.1.76, on the LG's HDMI 3)
- It has no app store left, so `atv-cast` on lab1 ct118 does the work:
  - code `/opt/atv/atv_cast.py`, systemd unit `atv-cast`, port 8790;
  - it finds YouTube videos with yt-dlp and plays the best H.264 stream up to 1080p by AirPlay (pyatv; no pairing needed).
- Phone picker page: the link with its key is in `~/Desktop/marina-tv-link.txt`. It works without the Mac.
- API: `/search`, `/play`, `/stop` and `/status`, with a Bearer token.
  - Token: `/etc/atv-cast/token` in ct118; Mac copy at `~/.annex/atv-cast-token`.
- Netflix: use the LG's own app.
- Your own media: put files in `/mnt/storage/Media/{Films,TV,Anime}` for Plex later. Legal sources only.

### Keys and secrets (paths only; never paste values)
- **Mac:** `~/.annex/` holds `homeassistant-token`, `atv-cast-token`, `marina-api-key` and `marina-bridge-token`.
- **Agent user on the Mac:** `/Users/agent/.annex/lab3-key` and `/Users/agent/.hermes/.env`.
- **lab3:** `/var/lib/marina/{homeassistant-token,atv-cast-token}`.
- **lab2:** `/etc/marina-wake/ha-token`.
- **lab1 ct118:** `/etc/atv-cast/token`.

## 4. Quick checks
- Hermes is up: `curl -s http://127.0.0.1:9119/api/status`
- Voice logs: `ssh lab2 journalctl -u marina-wake -u wyoming-satellite -f`
- Echo link (should show 2 channels, 48000):
  `ssh lab2 bluealsa-cli info /org/bluealsa/hci0/dev_CC_9E_A2_FD_BC_A4/a2dpsrc/sink`
- Apple TV service:
  `curl -s -H "Authorization: Bearer $(cat ~/.annex/atv-cast-token)" http://192.168.1.65:8790/status`
- Her voice: in HA, Developer tools → `assist_satellite.announce` on `assist_satellite.lab2`.
