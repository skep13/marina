# Marina

Marina is an anime character who lives on your desktop. She sits in a
transparent window that stays on top of everything else, and you can either
talk to her out loud or type. She answers in her own voice, lip syncs while
she does it, and acts out the little stage directions she writes.

### [Download Marina 1.1.0 for macOS (.dmg)](https://github.com/skep13/marina/releases/download/v1.1.0/Marina-1.1.0-arm64.dmg)

A ready-to-run app. Open the dmg, drag Marina to Applications, done. No build
step, no Python, no setup script. Apple Silicon, macOS 13 or newer. See
[Getting past Gatekeeper](#getting-past-gatekeeper) the first time you open it.

![Marina on my desktop](docs/screenshot.jpg)

Looking for **Agent Room**, the app that puts your AI in a shared room with
other people's? It's a separate, small download for Windows, Mac and Linux:
[skep13/agent-room](https://github.com/skep13/agent-room).

It started as a fork of [rayenfeng/riko_project](https://github.com/rayenfeng/riko_project).
That project had the voice pipeline, but the avatar frontend was still an
unchecked TODO, so I built it and split things up so the language model can run
on a different machine.

Everything apart from the language model runs on the Mac. The voice model is
local and uses about 674 MB of RAM.

## Platforms

| Platform | Status |
| --- | --- |
| macOS 13 Ventura or newer, Apple Silicon | Supported. Download the `.dmg` below. |
| macOS, Intel | Not built. The code has nothing Apple-Silicon-specific in it, so [building from source](#building-from-source) should work, but I have no Intel Mac to check it on. |
| Windows, Linux | Not supported. The Python backend is portable but the window is written against macOS. |

## Install

Download **Marina-1.1.0-arm64.dmg** from
[Releases](https://github.com/skep13/marina/releases/latest), open it and drag
Marina to Applications. That is the whole install. The app carries its own
Python, the voice model and the speech recognition model, so there is nothing
else to set up and nothing to build.

It is a big download, around 1 GB, because those models are inside it.

### Getting past Gatekeeper

I don't pay Apple £99 a year, so the app isn't notarized.
macOS will refuse to open it the first time and say Marina "is damaged" or is
from an unidentified developer its not i just dont want to pay

Open a terminal and run this once:

```bash
xattr -dr com.apple.quarantine /Applications/Marina.app
```

Then open Marina normally. If you would rather not use a terminal, try to open
the app, then go to System Settings > Privacy & Security, scroll down, and click
**Open Anyway** next to the message about Marina.

### Giving her a brain

Marina's voice, avatar, animation and speech recognition all run on your Mac and
work the moment you open her. The language model is the one piece she can't
carry, because no model worth talking to fits in an app bundle.

By default she looks for [Ollama](https://ollama.com) on this Mac:

```bash
ollama pull llama3.2:3b
```

That is enough. If Ollama isn't running she will say so in the app rather than
failing silently.

To point her somewhere else, pick **Edit config…** from her menu bar icon and
change `llm.base_url` and `llm.api_key`. Anything OpenAI-compatible works:
llama.cpp, LM Studio, vLLM, a box on your network, or OpenAI itself. Leave
`base_url` empty to use OpenAI.

Her config, memory and chat history live in
`~/Library/Application Support/Marina/`.

## What she can do

- Sit on your desktop in a transparent, always-on-top window
- Call her hands-free from the window, the tray or a phone's browser
- Play Rainy Day Café with her, a coffee shop game where she works shifts
  and reacts to how the day is going
- Talk to her or type. The mic stops by itself when you finish talking,
  or after 10 seconds
- Say her name to talk to her hands-free: "Marina, what time is it?" Off
  by default; turn it on with "Listen for Marina" in the menu bar. What the
  mic hears is transcribed on the Mac and thrown away unless it is said to
  her
- Starts speaking before the whole reply has been generated
- You can cut her off by talking over her
- Sometimes says something without being asked, and notices when you're
  back after a while or have been in one app for hours (`idle.notice`)
- Has something going on in her own life, picked from the date and lasting
  a couple of days, plus fixed facts about herself (`persona.profile`) so
  she never gets her own age or your projects mixed up with hers
- Knows how long it has been: every message is timestamped, so she notices
  a few days' silence or the first message of the day
- Texts you on the day of something you told her about (Telegram)
- Asks how it went: mention something with a day attached ("my driving test
  is tomorrow") and she brings it up once the day comes
- Keeps a mood from one message to the next that fades over a couple of
  hours, and carries the conversation herself when she has only been reacting
- Drops the teasing when you sound low, and stays with you
- Her voice speeds up or slows a little with her mood
- "What she remembers…" in her menu opens a page of everything in her
  memory, to add to, keep for good or delete; "Rate her last reply" (or
  `/good` and `/bad` on Telegram) saves the exchange to `ratings.jsonl`
- Tracks the openers and phrases she's been leaning on lately and steers
  away from them, so she doesn't fall into the loops local models get into
- Timers, reminders that survive a restart, reading the clipboard, opening
  links, remembering things
- Searches the web, reads pages, checks the weather, and knows your
  calendar and what's playing
- Can use your Mac's mouse, keyboard, files and terminal, with Allow and
  Deny for anything risky (off by default)
- Has her own Linux machine where she runs commands and edits code, so you
  can build things with her instead of just talking about them
- You can text her on Telegram, voice notes included, and she texts you
  first now and then
- Knows what day and time of day it is
- Can look at your screen when you ask (off by default)
- Lip sync with five mouth shapes
- A presentation mode for showing her to people: a poised personality, no
  personal memories, and its own conversation. Switch from the menu on her
  status line
- Stage view (⌘⇧F): full screen with large subtitles, for turning the laptop
  round at an event
- Hair physics, blinking and eye movement
- `*actions*` in her replies play as animations instead of being read out
- Long-term memory: facts about you, and a few sentences on each stretch of
  conversation once it scrolls out of her window
- Local voice (Kokoro) and speech recognition (Faster-Whisper)
- Works with any OpenAI-compatible model: Ollama, llama.cpp, LM Studio, vLLM
  or OpenAI itself
- Has an OpenAI-style API of her own, so Open WebUI and other chat front ends
  can talk to her with the same memory and personality
- A desk pet that follows what the Mac is doing, and a plug-in AI box that
  runs her with no setup on the device

## Calling her

Press call in her window or the tray menu, or **V** in Rainy Day Café. She
picks up with a greeting that fits the conversation so far, and from then
on it's turns: you talk, she answers, the mic opens again. While a call is
on, she talks like someone on the phone: short spoken sentences, no lists,
no `*actions*`. Nothing she'd say unprompted interrupts a call. The call
screen has a timer, mute and hang-up.

On the Mac the bridge does the listening. In a browser, such as a phone on
the AI box's Wi-Fi, the page listens instead. The bridge side is
`/call/start`, `/call/end` and `/call` ([`server/process/call.py`](server/process/call.py)).

## Rainy Day Café

[Rainy Day Café](https://github.com/skep13/games/tree/main/cozy-cafe) (in
`skep13/games`) is an isometric coffee shop game, built as a native Mac app
(`cozy-cafe/build-app.sh` there installs it to /Applications).
You run the counter across 13 stations, hire staff, and decorate. Marina
works shifts there, and the game connects to her bridge, so it's really
her: she reacts to a perfect cup, a customer walking out, a new
decoration or outfit, and to how the day went, and she greets you with
what she remembers.

Call her with **V** and the café pauses while you talk. Press **K** to keep
playing during the call, and she talks about the game as it happens. The
game finds her bridge on the same Mac, on the AI box's Wi-Fi or on your home
network.

## Her hands on your Mac

With `mac.enabled: true` on a bridge running on the Mac, she can run
commands, read and edit files in your home folder, take a look at the
screen, and click, type and scroll. A few things keep that safe:

- Using the mouse and keyboard needs your OK once per reply, and risky
  commands (deleting, `sudo`, `git push`, piping a download into a shell)
  need it every time. The app shows Allow and Deny, and no answer means no.
- Secrets are off limits: `~/.ssh`, keychains, password managers and the
  apps that hold them can't be read, written, opened or typed into.
- macOS has to allow it as well: Screen Recording and Accessibility for
  Marina, under System Settings > Privacy & Security.

Only the desktop bridge has these tools. Telegram and chat front ends run
on the server and never get them.

## Hardware

**A desk pet.** [`pet/`](https://github.com/skep13/songbird/tree/main/pet) in `skep13/songbird` turns an ESP32-S3 with a
small OLED into a desk pet that follows what the Mac is doing. While music
plays, a spinning record replaces her eyes. She shows a terminal while you
code and a radar sweep while you browse. She looks around for you when you
step away and suggests a stretch after 90 minutes. `pet/host/pet_feed.py` there
publishes the Mac's state to the pet over MQTT, and the pet's button
plays and pauses music.

**A box you plug in.** [`appliance/`](appliance/) turns a mini PC into a
portable AI box. Plug a device into it, or join its Wi-Fi, and Marina is
at `http://ai.local`: her app over HTTPS for phones, Open WebUI and the
model API, all running on the box with no setup on the device. It can host
its own Wi-Fi and join another network at the same time, take an address
from whatever it's plugged into, and be reached from anywhere over
Tailscale.

## Texting her

Telegram is how she lives on your phone. It's a real chat: she shows as
typing, splits what she says into separate texts, answers a voice note with
a voice note in her own voice, and every so often messages you first.
Timers you set while texting go off as texts.

1. Message [@BotFather](https://t.me/BotFather), send `/newbot` and copy the
   token it gives you.
2. In the config of an always-on bridge, set `telegram.enabled: true` and
   paste the token into `telegram.token`. Restart the bridge.
3. Message your bot. It replies with your chat id. Put that in
   `telegram.owner_chat_id` and restart again.

Only that chat can talk to her; anyone else just gets told their chat id.
`/reset` clears the conversation and `/quiet` stops her texting first until
`/unquiet`. Run this on one bridge only, because two bridges polling the same
bot steal each other's messages. Mine runs on the server next to her model,
so she can text me when the Mac is asleep.

## A speaker in another room

An old Echo running [TECHO5](https://github.com/HuskerMinion/techo5) instead
of Alexa can be her ears and voice in another room: it listens for the wake
word itself, sends what you say to her Whisper, and plays her answer in her
own Kokoro voice. TECHO5 runs on the Echo Dot 2nd and 3rd gen (D9N29T only,
not the one with a clock), the Echo 2nd gen and some Echo Shows; see
[TECHO5 Dot](https://github.com/HuskerMinion/techo5-dot) for unlocking and
installing it.

1. On the bridge, set `bridge.host: "0.0.0.0"`, a long random `api.key`, and
   under `satellite` set `enabled: true` and `allow` to the Echo's address.
   Restart the bridge.
2. On the Echo's setup page, **Sound & Voice**, **Voice assistant**: answered
   by *Speech and a chat model, directly*. Speech to text and text to speech
   are both `<bridge address>:10300`; leave the voice empty. The chat model
   endpoint is `http://<bridge address>:8765/v1`, the model `marina-voice` and
   the key your `api.key`.

She keeps her memory and personality there, and talks the way she would out
loud, without `*actions*`. The Echo needs the bridge awake, so this suits a
bridge on an always-on server more than a laptop.

## Her own machine

Give her a Linux box (mine is a Debian VM) and she can actually do things on
it: run commands, read and edit files, build and test code. Ask her to make
you something and she will write it, run it, fix what breaks and tell you how
it went. You can SSH into the same machine and pick up where she left off.

She can see it too: `look_at_desktop` screenshots the machine and shows
it to her model, so after changing a theme she looks at the result instead
of guessing. That needs a model that takes images; for llama.cpp, start it
with the model's `--mmproj` file.

Mine has a desktop as well (XFCE, reached over RustDesk), and logging in
opens the terminal we share: `marina-tmux`, a tmux session where her
commands scroll past in the top pane as she runs them and the bottom pane is
mine. If I tell her to look at an error, she reads my pane. Over SSH it is
`ssh -t marina@<host> marina-tmux`. The script is in
[`server/workspace/marina-tmux`](server/workspace/marina-tmux); copy it to
`/usr/local/bin` on the machine.

She gets in with an SSH key of her own, so she can do exactly what that
account can do, and taking it away is deleting one line from its
`authorized_keys`. See `workspace:` in the config. Give her a machine you
don't mind her breaking. The presentation preset turns it off so guests
can't talk her into running things.

## Running her brain on a server

The bridge runs fine headless on Linux, which is how the Telegram side stays
up. Mine is a Proxmox container with llama.cpp built for Vulkan, serving
Qwen3.6 35B-A3B on a Ryzen 7 255's Radeon 780M iGPU. That model is a
mixture of experts with only 3B parameters active per token, so it holds a
conversation at a decent pace on hardware with no graphics card.

```bash
cmake -B build -DGGML_VULKAN=ON && cmake --build build -j --target llama-server
llama-server -m Qwen3.6-35B-A3B-UD-Q4_K_M.gguf --alias marina -ngl 999 -c 65536 -np 2 -fa on --jinja
```

The 780M only gets the RAM the kernel lets it map, so raise that with
`amdgpu.gttsize=20480 ttm.pages_limit=5242880` on the kernel command line.
The headless bridge needs `libportaudio2` and `libsndfile1` and the same
`server/requirements-mac.txt`, and runs with `MARINA_ROOT` pointing at the
code and `MARINA_DATA` at a writable folder for its config and memory.

  ## Clipboard

- The clipboard tool sends whatever is on your clipboard to the model, so it's
  only as private as your LLM endpoint. Turn it off with `tools.clipboard`.
- Texting goes through Telegram's servers, and bot chats are not end-to-end
  encrypted, so anything you text her, voice notes included, is readable by
  Telegram. The voice notes are transcribed and spoken on your own bridge,
  not by Telegram, but the audio still passes through them.
- `asr.offline: true` stops Faster-Whisper checking Hugging Face for model
  updates every time it loads.

The bridge only listens on `127.0.0.1`, so nothing else on your network can
reach it.

## Building from source

You only need this if you want to change her. To just run her, download the dmg.

### 1. Set up

```bash
./setup-mac.sh
```

This finds or installs Python 3.12 (macOS comes with 3.9, which is too old for
`onnxruntime`), creates `.venv`, installs the dependencies, downloads the Kokoro
voice model and installs the app's npm packages. It's fine to run it more than
once.

The `requirements.txt` at the root is GPT-SoVITS's dependency list (torch,
funasr, modelscope and so on). You don't need it on the Mac, which uses
`server/requirements-mac.txt`.

Keep the checkout somewhere that isn't Desktop, Documents or Downloads. macOS
protects those three with TCC, and a venv inside them is awkward to run from.

### 2. Configure

```bash
cp character_config.example.yaml character_config.yaml
```

The real config is gitignored because it holds your API key. Open it and change
whatever you need. If you skip this step the app writes the defaults out for you
on first run.

```yaml
llm:
  base_url: "http://127.0.0.1:11434/v1"   # your server, leave empty for OpenAI
  api_key: "ollama"                       # ignored locally but must be set
  model: "llama3.2:3b"

presets:
  default:
    system_prompt: |
      You are a helpful assistant named Marina.
      You speak like a snarky anime girl.

tts:
  provider: kokoro          # local, or 'sovits' for a remote GPT-SoVITS
  kokoro:
    voice: "af_heart"       # GET /voices lists all 54
```

### 3. Add your avatar

Add a `.vrm` file at `app/models/model.vrm`, or pick one with the model button
in the app. `.vrm` files are gitignored, so a fresh clone doesn't have one.

**VRoid Studio `.vroid` files won't work.** That's a project file with a
proprietary binary inside, not a 3D model. In VRoid Studio go to Export > VRM
instead. VRM 0.x and VRM 1.0 exports both load fine.

Her current look (snowflake jumper) is built from a VRoid export with
`scripts/snowflake-look/assemble.py`. Previews are in [docs/outfit](docs/outfit).

### 4. Run

Two terminals, no packaging step:

```bash
./start-bridge.sh     # the Python side with the mic, Whisper, your LLM and the voice
```

```bash
./start-app.sh        # the avatar
```

### 5. Package it

```bash
./build-app.sh
```

This downloads a relocatable Python 3.12, installs the backend's dependencies
into it, pulls the Whisper model, copies in the Kokoro voice and the avatar, and
hands the lot to electron-builder. Out comes `app/dist/Marina-1.1.0-arm64.dmg`
and a copy of Marina.app in `/Applications`.

The first run takes a few minutes and about 1.5 GB of disk. After that the
Python tarball is cached in `app/build/cache/`.

Nothing in the bundle points back at this folder, so the dmg works on a Mac that
has never seen the repo. That wasn't true before: the app used to record the
absolute path of the checkout at build time and load the venv out of it.

## Microphone permission

Recording happens in the Python process. In the packaged app that process lives
inside the bundle, so macOS asks for **Marina**. Allow it the first time.

Running from a checkout instead, the Python side is a child of your shell, so
macOS asks **the terminal you ran `./start-bridge.sh` from**.

Either way, if you dismissed the prompt, go to System Settings > Privacy &
Security > Microphone.

## Layout

```
character_config.yaml         personality, LLM endpoint, voice
memory.json                   the facts she remembers (readable, editable)
server/
  marina_server.py            local HTTP bridge the app talks to
  main_chat.py                terminal only client (no avatar)
  requirements-mac.txt        slim client deps
  process/
    config.py                 shared config loader
    asr_func/                 Faster-Whisper and the microphone recorder
    asr_func/vad.py           hearing you over her own voice, for barge in
    llm_funcs/llm_scr.py      chat completions client, streaming, tool calls
    text_func/speech.py       splits replies into speech and animation cues,
                              and into speakable chunks while streaming
    idle.py                   when she says something unprompted
    notice.py                 back after a while away, hours in one app
    call.py                   hands-free calls
    confirm.py                Allow / Deny before risky actions
    llm_funcs/fresh.py        keeping her from repeating herself
    memory/persona.py         who she is, and what's going on in her life
    memory/followup.py        asking how the thing you mentioned went
    memory/episode.py         what an older stretch of conversation was about
    memory/recall.py          bringing an older conversation back to mind
    mood.py                   a mood she keeps, with a floor
    gap.py                    how long since you last talked
    state.py                  mood and the like, shared between bridges
    ratings.py                thumbs up or down on a reply
    care.py                   noticing when you're low
    tools/context.py          time, frontmost app, battery
    tools/registry.py         timers, clipboard, links, remembering
    tools/reminders.py        reminders that survive a restart
    tools/lookup.py           web search, reading pages, weather
    tools/desk.py             calendar and what's playing
    tools/mac.py              commands, files, screen, mouse and keyboard
    tools/workspace.py        commands and files on her own machine, over SSH
    telegram.py               texting her, voice notes, texting first
    satellite.py              Wyoming server for an Echo in another room
    openai_api.py             OpenAI-style API for chat front ends
    vision/look.py            screenshot to vision model
    memory/store.py           facts, dated events and episodes, deduped and capped
    memory/extract.py         decides what is worth remembering
    tts_func/engine.py        picks the voice backend (kokoro or sovits)
    tts_func/sovits_ping.py   GPT-SoVITS HTTP client
models/kokoro/                local voice model (about 340 MB)
app/
  main.js                     Electron, the transparent always on top window
  preload.js                  IPC bridge
  renderer/app.js             three.js and three-vrm, lip sync, chat UI
  models/model.vrm            your avatar
  test/                       Electron scripts that load the avatar and check it
  build/backend/              staged by build-app.sh, copied into the bundle
room/persona.md               her persona for the Room of AIs
dot-bridge/                   the Echo Dot in the bedroom as her mic and speaker
scripts/                      occasional helpers (build-dmg.sh, download-kokoro.sh…)
appliance/                    the plug-in AI box (setup-lab3.sh)
```

Inside the packaged app the same pieces sit like this:

```
Marina.app/Contents/Resources/
  backend/python/             relocatable CPython 3.12 and the deps
  backend/server/             the Python source above
  backend/models/kokoro/      the voice
  backend/models/whisper/     speech recognition
  backend/character_config.example.yaml
  app.asar                    the Electron side and the avatar
```

Anything she writes goes to `~/Library/Application Support/Marina/`: the config,
`memory.json`, `chat_history.json` and `bridge.log`. The bundle itself stays
read-only. `MARINA_ROOT` and `MARINA_DATA` are what tell the Python side which
is which; without them it falls back to the repo, which is what happens when you
run from a checkout.

While the bridge is running there are API docs at `http://127.0.0.1:8765/docs`.

## Credits

Built on top of **[rayenfeng/riko_project](https://github.com/rayenfeng/riko_project)**,
which had the original terminal voice chat pipeline. The avatar app and
everything around it is new here.

**Avatar and rendering**
- [three-vrm](https://github.com/pixiv/three-vrm) for the VRM rig, expressions and spring bones
- [three.js](https://threejs.org) and [Electron](https://www.electronjs.org)
- [VRoid Studio](https://vroid.com/en/studio), where the character was made

**Speech**
- [Faster-Whisper](https://github.com/SYSTRAN/faster-whisper) for speech recognition
- [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) through
  [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx) for the voice
- [soxr](https://pypi.org/project/soxr/) for the pitch shift that keeps timing intact

**Language model**
- [Ollama](https://ollama.com), or any OpenAI compatible endpoint

**Optional**
- [GPT-SoVITS](https://github.com/RVC-Boss/GPT-SoVITS) as a voice cloning backend

MIT licensed.
