# Marina on the Mac and in the room

The macOS app now lives in `desktop/` in the Marina repository. It uses the
Marina voice bridge and the Hermes gateway for chats,
history and model selection. The package uses the same `com.skep13.marina`
bundle ID as the current Dock app. The Electron companion, Linux build and
iPhone voice bridge still have their existing entry points.

## macOS

Run `npm ci --prefix app` if the existing frontend dependencies are missing.
Run `desktop/build-mac.sh` to create a new desktop build.
It produces `dist/Marina-macOS.zip`, a signed-for-local-use Apple Silicon app.
From your macOS Terminal, run `desktop/install-mac.sh` and approve the
administrator prompt. It uses the credentials already on this Mac to
configure Hermes, stores the desktop keys in your Keychain and backs up the
previous app before replacing it. The Dock entry should resolve to the
replacement at the same path. Use `desktop/install-mac.sh --app-only` for
updates after Hermes is connected. When an Apple Development (or Developer
ID) certificate is in your Keychain, `build-mac.sh` signs with it, so every
rebuild is the same app to the Keychain and the saved keys carry over. Set
`MARINA_SIGN_IDENTITY` to pick a certificate. Without one the build is
ad-hoc signed and each build gets its own Keychain entries, filled again by
the installer from the Hermes configuration. If the login
Keychain is locked, unlock it and rerun the update. The `--home-token /path/to/token` option can
also install a fresh Home Assistant token for Hermes.

Open Marina's Settings and enter the Hermes API key. A separate voice key is
optional. With the lab3 bridge's `api.key` in the voice field, Marina streams
speech from lab3. Without a voice key, the app tries the Mac's local voice
bridge on port 8765. The Voice button controls whether the Mac plays replies.
The room's existing wake-word voice path still plays on the Echo.

## Hermes gateway and subscriptions

Use a Hermes release providing `/api/sessions`, `/api/model/options`,
per-request model selection and `/api/jobs`. The desktop gateway is bound to
`127.0.0.1:8642`. Keep the dashboard and existing Tailscale configuration for
phone sign-in.

Run `scripts/hermes/configure.py` with the Hermes environment's Python as
the macOS `agent` account. If that account cannot read this repo, stage a
readable temporary directory containing `scripts/hermes/` and
`server/process/home_assistant.py` together. The installer takes the existing
lab3 key from `/Users/agent/.annex/lab3-key`, or uses an existing entry in the
Hermes `.env`. Hermes doesn't get Marina's bridge key and has no `marina`
provider: `/Users/agent/.hermes/marina-bridge-key` holds a status-only key
(copied from `~/.annex/marina-status-key`) that opens `/v1/homelab/status` and
nothing else (docs/LIFE.md, audit D). It backs up changed files, adds the home skill and merges
Marina's persona into SOUL.md. Existing memory files are kept. Merge any
private notes into those files on the host.

In Marina → Settings, use **Sign in to ChatGPT** or **Sign in to Claude**.
Finish one at a time. Terminal asks for local administrator approval because
the Hermes user is separate. Finish the provider login in the browser. If
the browser does not appear, use the provider link printed by the CLI.
The Terminal window reports the outcome and restarts the Mac gateway
after a successful login. This does not sign the VM into any account.

For manual setup under the agent account, sign into ChatGPT with
`hermes auth add openai-codex`. For Claude, install the official Claude Code
CLI, run `hermes plugins install claude-subscription-directsdk` and sign in
with `claude auth login`. On this Mac, `desktop/install-mac.sh --subscriptions`
runs those sign-in steps as the agent user and restarts the gateway.
Check that the subscription providers appear in `hermes model` and in the
desktop picker. Claude's plugin is experimental and uses the subscription's
Agent SDK allowance. See the [Hermes Claude plugin](https://hermesagent.com/marketplace/claude-subscription-directsdk)
and [Hermes provider setup](https://hermesagent.com/docs/integrations/providers).

## Changing the models in the picker

The picker has five fixed slots: Gemma (Marina), Claude, ChatGPT, Qwen4 and
Qwen4 Heretic. Which provider and model each slot uses can be changed
without a rebuild in
`~/Library/Application Support/com.skep13.marina/models.json`, for example
to move to lab3's new names:

```json
{"qwen4": {"provider": "custom:lab3", "model": "qwen4"},
 "qwen4_abliterated": {"provider": "custom:lab3", "model": "qwen4-heretic"}}
```

The keys are `gemma`, `claude`, `chat_gpt`, `qwen4` and `qwen4_abliterated`.
Restart Marina after editing. The model must also be listed under that
provider in Hermes (`scripts/hermes/providers.yaml`, applied by
`configure.py`).

Gemma is the exception: talking to her skips Hermes. The app sends the chat
straight to her bridge (the voice URL, with the voice key) as model `marina`,
and the bridge keeps her persona and memory and hands real work to Forge. The
app saves those chats itself (`marina.herChats` in its local storage), so they
still list in the sidebar; `models.json` doesn't change where Gemma goes.

## Retry, edit and reply details

Every reply has **Retry**, and your messages have **Edit** on hover (Enter
sends, Esc cancels). The turn and everything after it are replaced. Her
chats just continue without them. Hermes can't drop turns from a saved
session, so in a Claude, ChatGPT or Qwen chat Retry and Edit start a branch:
a new session, titled "… · branch", whose first message carries the earlier
turns (hidden in the app, shown as turns when you reopen it). The original
chat stays in the sidebar.

Under each reply is the model, how long it took (and when the first word
came, if that was much sooner), the tokens it read, how much came from cache
and the tokens it wrote. For an agent turn the counts cover every step, so a
long tool loop shows up as a large "in" figure.

Hermes summarises a Qwen4 chat's older turns once its prompt reaches about
37k tokens (3/4 of the 49k `context_length` set in `providers.yaml`).

## Shared desktop memory

Open **Memory** in the sidebar. Shared memory is on by default. Notes,
open tasks and short excerpts from the last five eligible text exchanges
are appended as reference material to each outgoing desktop chat request.
Every selected provider can see that context across chats and folders.
Mac and VM have distinct local records. The desktop stores this data in
WebKit local storage. Hermes and the model provider can retain previously
sent context in their histories. Turning this off or clearing it and saving
affects future desktop requests only. Hermes has its own server memories.

The Mac starts with a dated project handoff drawn from Claude's repository
commits, the handoff documents and ChatGPT's desktop work. Review or edit
it under **Memory → Project handoff and model history**. The app retains
the two latest eligible text exchanges for Claude and two for ChatGPT
separately from the five most recent overall. These are short excerpts,
not a full archive. It does not read unrelated chats in other apps or
automatically refresh the dated guide from git. Preserve lasting decisions
in Project notes. Clearing and saving removes the guide and excerpts too.

Use **Remember that …** and **Todo: …** as individual chat messages to
save durable lines after a successful reply. Edit or remove completed tasks
in Memory. The automatic log skips turns with attachments and some obvious
credential patterns, but cannot reliably detect secrets. Keep sensitive data
out of chats. Old chat history is not automatically imported.

## Avatar mode

Choose **Avatar** in the chat header to show Marina's VRM beside the current
conversation. It uses the same chat, selected model and conversation history.
Use the microphone button to record a phrase; click it again to transcribe and
send it to the selected model. Turn on **Voice** to have replies spoken through
her existing voice service; the renderer receives the audio and action cues so
her mouth and gestures stay in sync. With Voice off, explicit `*actions*` in a
reply can still animate.
Avatar mode and Work mode share the right side of the window, so opening one
temporarily hides the other.

The build reuses `app/renderer/` and the ignored local asset
`app/models/model.vrm`. Keep that VRM on the Mac before rebuilding. The
renderer bundle is generated by `./setup-mac.sh` or by
`desktop/build-frontend.sh` when the app dependencies are installed.
macOS asks for microphone access the first time you use push-to-talk. The
recording is transcribed by the Marina bridge, then sent through the normal
Hermes chat flow so the selected model writes the reply.

Run `desktop/build-frontend.sh && node desktop/tests/chat.cjs` from the repo
root for local simulated chat, memory, sign-in and viewer tests.

## Browsing YouTube from the sofa

1. Deploy `satellite/atv_cast.py` and `satellite/atv_ui.html` together to
   the existing atv-cast service on lab1 ct118, then restart the service.
2. Launch Web Browser from the LG Home menu and bookmark
   `http://192.168.1.65:8790/tv`. Enter the existing atv-cast key on the
   TV once. Keep that browser on the home network.
3. Use the LG remote to pick a category, search, or select a video. The
   selected video is sent to Apple TV by AirPlay. Configure the service
   with `--ha-token-file /etc/atv-cast/ha-token` and a current Home
   Assistant token to switch the LG to HDMI 3 automatically. Without the
   input switch, choose HDMI 3 using the LG remote. Return to the browser
   bookmark to pick another video.

The Apple TV 3 can play the video through AirPlay. Its built-in Home Screen
does not accept custom apps. The LG remote controls the picker and the
Apple TV remote controls Apple TV playback.

## Work mode on the TV

From Mac Control Centre, open Screen Mirroring and select the Apple TV. In
Marina, select **Work mode** to show current Hermes tool activity and
scheduled jobs beside the conversation. Your window keeps its current size. Using the TV as an extended
display lets you move Marina to the TV while continuing to use the Mac
screen. To display the standalone ChatGPT or Claude app, move that window
onto the extended display or mirror its window or screen from macOS.
Marina tracks the runs started in its own chat and the Hermes jobs it
queries. Subscription sign-in does not give it a feed of the other apps'
private conversations.

### Resizing Work mode

Drag the vertical divider between the chat and the right panel. Double-click
to reset the current tab. The focused divider also accepts arrow keys,
Shift + arrow for larger steps, Home or End for the limits, and Enter to
reset. Activity, Browser and VM remember their widths separately. On small
windows the panel temporarily narrows to leave room for chat. The native
web page is hidden during the drag and returns on release.

### Live browser and VM

Open **Work mode** and select **Browser** or **VM**. Both run in embedded
WebKit views. Use the corner icon to expand a view within the window and
press it again to return to split view. Switching tabs preserves the session.
The × button closes the view. Sites that require popups may need a separate
browser. Search terms in the Browser address field go to DuckDuckGo.

An ordinary web page is interactive for you. To watch an agent browser, open
the live viewer URL from the browser service attached to Hermes. A separate
copy of the destination URL will not mirror the agent's clicks. Only open
trusted viewers. The app does not save URLs between launches. WebKit may
retain website cookies and site data.

To watch and direct a VM, first create a dedicated guest with a desktop,
SSH access, a noVNC console on guest loopback port 6080, and a Hermes
gateway on guest loopback port 8642 with its own key. Configure the same
model routes as the Mac on that gateway. Enable the guest's approved
computer-use tools in the same graphical login shown by noVNC. For browser
work visible on the console use a headed browser on that display. A headless
browser needs its own live viewer. A hypervisor console alone provides
viewing and manual input only.

1. Run `bash "$HOME/marina/desktop/connect-vm.sh" user@guest-host` with
   your SSH destination. Verify the host and leave the terminal open.
2. In **VM**, enter `http://127.0.0.1:16080/vnc.html` and sign in.
3. In **Settings**, enter the VM Hermes key, choose **VM via local tunnel**,
   and save. Confirm the **VM agent** indicator before sending a task. Chat
   history, requests and jobs now target the guest on local port 18642.
   The Mac voice bridge still handles spoken replies. Select **This Mac**
   to switch back. Closing the tunnel does not switch hosts.
4. Optionally enable **Show open viewers during matching tool activity**.
   This brings forward a previously opened view when a matching tool name
   arrives in the stream. It cannot verify the viewer belongs to that run.
   To test, ask the guest to open a blank text document and type a short
   phrase. Confirm it appears in the console. Stop the tunnel with Ctrl+C.

The installer provisions the Mac keys only. After an ad-hoc signed update,
re-enter the guest key in Settings if needed. The guest key is separate
from the Mac key and is never sent to a viewer URL.

### Shared Fedora desktop and the Works on button

Marina has her own computer to work on while you use the Mac: VM 103
`marina-desk` on lab2 (Fedora 45, Xfce, 1920×1080, http://marina-desk.local).
The **Works on Mac / Fedora** button in the top bar decides where she does
computer work. It writes `/Users/Shared/agent-work/.marina/works-on`, which
Hermes reads through `desk.py` in her home skill, and she can flip it herself
when you ask by phone, Telegram or voice ("work on Fedora", "use the Mac").
Every route to her (app, phone, Telegram, the lab2 mic) reaches the same
Marina, so a job asked for anywhere runs on whichever computer the button says.

- Watch or take over in **Work mode → VM**: opening the tab connects to the
  desktop by itself. The app reads the Screen Sharing password from
  `~/.marina-desk/screen-sharing-password` on the Mac and passes it in the URL
  fragment (never sent over the network, never shown in the address bar). Or
  use the Mac's Screen Sharing: `vnc://marina-desk.local`.
- `desk.py` (scripts/hermes) gives her look / click / type / key / open / run /
  put / get / note on that screen over SSH with Hermes's lab key. Screenshots go
  to /Users/Shared/agent-work/desk-shots.
- LocalSend runs on it as **Marina Desk** (files land in ~/Downloads there).
- `configure.py` installs desk.py with the rest of the skill.

### Scheduled jobs

Jobs are Hermes's own cron jobs. **Work mode → Activity → Scheduled jobs**
lists them with when they run next and how the last run went, and has
**+ New job** (name, when, what to do), **Run now**, **Pause/Resume**,
**Delete** (press twice) and **Result**, which opens the latest run as a chat.

- Times: `in 30m` / `in 2h` run once; `every 2h`, `every day 9am`,
  `every weekday 8am`, `every monday 9am` or a cron line repeat; a date like
  `2026-12-24 09:00` runs once then. Hermes explains anything it can't read.
- Asking works everywhere: in a Hermes chat she uses her cron tool (the
  marina-home skill says how); through her bridge (Telegram, the phone, the
  lab2 mic, the app's Gemma chat) she has `schedule_job`, `scheduled_jobs`,
  `cancel_job` and `set_works_on`, which call the same Hermes API. A timer
  only rings; work goes to a job.
- When a job runs, her bridge pushes it to your phone through ntfy ("Done: …"
  or "Failed: …", with the end of what Hermes said and the next run), checking
  once a minute. The full result stays in Work mode under Result.
- Jobs run on Hermes's default model (Qwen4 on lab3), so a screen job takes a
  few minutes. Each job's prompt tells it to check `desk.py where` first, so
  it works on whichever computer "Works on" says when it runs.

### Reaching lab3 from the Mac

The Mac (Wi-Fi) can't reach lab3's addresses directly. A login item,
`com.skep13.marina.lab3-tunnel`, keeps an SSH tunnel to lab3 over Tailscale:
`127.0.0.1:18080` is lab3's model server, `18765` her bridge and `18766`
Miku's. The app, Marina's character config and Hermes's providers all use
those. Tailscale has to be on.

### Attachments and folders

The desktop composer supports PNG, JPEG, WebP and GIF images, UTF-8 files,
PDFs with selectable text, DOCX and RTF. It extracts document text locally
and sends text and images to Hermes with the message. Use **+** in the composer to choose
**Files or images** or **Folder**. Use the folder icon
next to Chats to create a chat folder, then use the conversation's folder
selector to move it. Chat folders are stored on this Mac.

On iPhone, set the HTTPS Tailscale dashboard address in Settings and open
**Hermes workspace** from Marina's menu. This opens the dashboard sign-in
within the app. The current bridge still handles iPhone avatar chat, voice
and Watch features.

## Spotify on the room Echo

Link Spotify to the Echo in Alexa, then add the Spotify integration in Home
Assistant with the Spotify developer app and the redirect URI
`https://my.home-assistant.io/redirect/oauth`. Start Spotify on the Echo once
so Home Assistant can see it in the Spotify media player's `source_list`.

In `/Users/agent/.hermes/marina-home.json`, set `spotify_entity` to the
Spotify media player's entity ID and `spotify_source` to the Echo name
as Home Assistant reports it. Put the rotated Home Assistant token in the
configured token file, readable only by `agent`. Spotify search needs the
client ID and a separate mode-600 Spotify client secret file. Spotify links
work with the Home Assistant integration even without search credentials.

To support room voice commands, deploy `server/marina_server.py`,
`server/process/home_assistant.py` and the changed `home.py` and
`registry.py` under `server/process/tools/` to the bridge. Set the Spotify
fields under its existing `home_assistant:` block, then restart Marina
there. Spotify uses the same physical Echo via Spotify Connect. Marina's
voice uses the existing lab2 Bluetooth connection. Test whether your Echo
switches cleanly between those audio sources.

## Timers, reminders and jobs on the Echo

Anything asked for out loud (through lab2's wake word or the Home Assistant
pipeline) reports back on the room speaker: the bridge words it and calls
`assist_satellite.announce` on `assist_satellite.lab2`, which plays on the
Echo. This covers timers, reminders, and background jobs and Forge coding
tasks. Ask to be kept posted ("…and update me every ten minutes") and she
gives a short progress update at that interval (5 to 120 minutes, none in
quiet hours) until the job finishes. Things asked for in the app, on the
phone or by Telegram still go there. If the speaker can't be reached, the
announcement falls back to the usual queue.

Set `speaker_entity` under the bridge's `home_assistant:` block to use a
different satellite, or `speaker: false` to turn this off.

### Bigger jobs go to Hermes on the Mac

Coding and other long tasks go to Hermes on this Mac as background runs
(`POST /v1/runs`), through the bridge's `hermes_task` tool
(`server/process/tools/hermes.py`). She can pick Claude, ChatGPT or Qwen4
for a run if you ask, check on it (`hermes_status`) or stop it
(`hermes_stop`). Progress updates and the result come back the same way as
timers, so on the Echo when you asked out loud. If Hermes stops to ask for
approval, she tells you to approve it on the Mac.

Hermes' API stays on the Mac's loopback. The Mac keeps a reverse SSH tunnel
into Marina's container (ct110), where it appears as `127.0.0.1:18642`.
Set it up once from your own Terminal (it asks for your administrator
password to copy Hermes' key to lab3):

```bash
bash desktop/link-hermes.sh
```

The tunnel is a login item (`com.skep13.marina.hermes-tunnel`, log in
`~/Library/Logs/marina-hermes-tunnel.log`), so the Mac must be on the home
network and logged in for jobs to start or report. Its key can only open
that one forward.

The old Linux workspace (`workspace:` in the bridge config, 192.168.1.131)
is switched off; that PC is gone.

## Notifications follow you into your room

lab2 sits in your room and runs `room-presence` (`satellite/room_presence.py`,
unit `satellite/room-presence.service`). Every 20 seconds it asks your iPhone
for its name over Bluetooth. That is a page, not a pairing, so it needs only
Bluetooth on the phone. It also reads the room's lights from Home Assistant.
It keeps `binary_sensor.in_my_room` ("In my room") up to date in Home
Assistant:

- **In:** the phone was seen in the last 10 minutes, or in the last 30 with
  the lamp or LED strip on.
- **Out:** otherwise.

The bridge reads that sensor before pushing:

- **In your room:** job results, reminders and timers are said on the Echo.
  The phone gets only a silent copy (ntfy priority 1: no sound or buzz).
- **Out of it:** they arrive as normal pushes and are remembered. When you
  come back in, she welcomes you back on the Echo and sums up what you missed
  (from the last 12 hours).
- **Quiet hours (23:00–09:00), sensor unavailable, or Home Assistant down:**
  always the phone, as before.
- Her chatty unprompted openers never go to the speaker, only the phone.

Settings on lab2 are in `/etc/room-presence/env` (`PHONE_BT`, `HA_URL`,
`LIGHTS`, `HOLD_SECONDS`, `LIGHT_HOLD_SECONDS`); the Home Assistant token is
the bridge's, in `/etc/room-presence/ha-token`. The phone's Bluetooth address
is under Settings → General → About → Bluetooth. Watch it with
`journalctl -u room-presence -f`. To stop using it, set
`presence_entity: ""` under the bridge's `home_assistant:` block.

The Bluetooth range goes a little through walls, so just outside your door
may still count as in.

## Checking the homelab

The Hermes `marina-home` skill includes a read-only live check for lab1, lab2,
lab3, lab4, the model server and internet connectivity. Run it when asked about
service health; it does not start, stop or modify guests. `scripts/hermes/configure.py`
installs the helper under the agent user's Hermes skills. Deploy the
`/v1/homelab/status` route in `server/marina_server.py` to the lab3 Marina
bridge before using the helper. It authenticates with the existing bridge key.

## Deployment checks

- Send a real Hermes chat, reopen the conversation, then switch from Qwen4
  to a signed-in subscription model.
- Select a video with the LG remote and verify Apple TV playback on HDMI 3.
- Ask Marina to turn on the lamp. Try both wake-word patterns from the
  original handoff and play and pause a Spotify track on the Echo.
- Confirm desktop and phone access before retiring the old Annex wrapper
  or changing the existing services. Router reservations, GitHub identity
  and account sign-ins remain owner-side actions. Keep the VM snapshots
  until the live checks pass.

## Marina on the desktop

In Avatar mode, drag her out of the panel and let go anywhere: she falls
and sits cross-legged on the top edge of the window under her (any app),
moving with it, or on top of the Dock. If that window closes she falls;
if another window comes up in front of where she sits, she glitches out
and reappears on the nearest edge still showing. Drop her back on the
Avatar panel (or right-click her → Back in the app) to bring her home.
Scroll over her, or right-click for S/M/L/XL, to change her size; the
size is remembered. Click her once so her voice plays from her; until
then it plays from the chat window.

How it works: `desktop/ui/mascot.js` (in her own transparent window, made
by `src-tauri/src/mascot.rs`), with `desktop/window-list.swift` listing
the other windows front to back (bounds only, no Screen Recording
permission). Her log is `~/Library/Logs/marina-mascot.log`.

## Letting her see and use the screen

**Screen** (beside Voice in the composer) is off until you turn it on.

- **Seeing.** With Screen on, a silent screenshot of the main display
  (`screencapture -x`, no shutter sound, at most 1280 px) goes with each
  message as "Your screen". Hermes sends it to Gemma as an image, because her
  provider says `supports_vision: true` (`scripts/hermes/providers.yaml`).
  lab3's llama-server has her vision part (`--mmproj`) loaded.
- **Glances.** While she sits on the desktop and nothing else is going on,
  she looks every 5 to 9 minutes. She skips the look if the screen has
  barely changed. If something's worth a word, she says one short line in a
  bubble over her head, out loud too when Voice is on. Glances go straight
  to her bridge's `marina-glance` model. That model answers as her, without
  her home tools, and remembers nothing.
- **Doing.** If you ask her to do something on the screen, she answers with
  steps like `[[click 412 230]]` (a 0 to 1000 grid over the screenshot),
  `[[type "…"]]`, `[[key cmd+s]]` or `[[scroll down 5]]`. The steps are
  hidden from her reply and shown as a card: the screenshot with each click
  numbered, and **Do it**, **Do them all** and **Stop** buttons. Nothing
  happens until you press one. After the steps run she looks again and can
  carry on, at most 8 times for one request.
- **Permissions.** The first time, macOS asks for **Screen Recording**
  (reopen the app after allowing it) and, for doing, **Accessibility**.
  Both are under System Settings › Privacy & Security.
- **Code.** `desktop/src-tauri/src/screen.rs` (capture, permissions,
  input events) and `desktop/ui/screen.js` (steps, card, glance helpers).
