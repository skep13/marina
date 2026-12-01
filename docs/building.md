# Building from source

You only need this to change her. To just run her, download the dmg from
[Releases](https://github.com/skep13/marina/releases/latest).

Keep the checkout somewhere other than Desktop, Documents or Downloads. macOS
protects those folders, and a venv inside them is awkward to run from.

## 1. Set up

```bash
./setup-mac.sh
```

This finds or installs Python 3.12 (the system 3.9 is too old for
`onnxruntime`), creates `.venv`, installs the dependencies, downloads the
Kokoro voice model and installs the app's npm packages. It's safe to run more
than once.

## 2. Configure

```bash
cp config/character_config.example.yaml character_config.yaml
```

The real config is gitignored because it holds your API key. If you skip this
step the app writes the defaults out on first run.

```yaml
llm:
  base_url: "http://127.0.0.1:11434/v1"   # your server, empty for OpenAI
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

## 3. Add an avatar

Put a `.vrm` file at `app/models/model.vrm`, or pick one with the model
button in the app. `.vrm` files are gitignored, so a fresh clone has none.

VRoid Studio `.vroid` files won't load: that's a project file, not a model.
Use **Export > VRM** in VRoid Studio instead (VRM 0.x and 1.0 both work).

Her current look is built from a VRoid export with
[`scripts/snowflake-look/assemble.py`](../scripts/snowflake-look/assemble.py).

## 4. Run

In two terminals:

```bash
./start-bridge.sh     # Python side: mic, Whisper, your LLM and the voice
```

```bash
./start-app.sh        # the avatar
```

While the bridge is running, its API docs are at
`http://127.0.0.1:8765/docs`.

## 5. Package

```bash
./build-app.sh
```

This downloads a relocatable Python 3.12, installs the backend into it, pulls
the Whisper model, copies in the Kokoro voice and the avatar, and hands it all
to electron-builder. The result is `app/dist/Marina-1.1.0-arm64.dmg`, plus a
copy of Marina.app in `/Applications`.

The first run takes a few minutes and about 1.5 GB of disk; the Python
tarball is then cached in `app/build/cache/`. Nothing in the bundle points
back at the checkout, so the dmg works on any Mac.

## Microphone permission

Recording happens in the Python process. In the packaged app macOS asks on
behalf of **Marina**; running from a checkout, it asks for **the terminal you
started `./start-bridge.sh` from**. If you dismissed the prompt, go to System
Settings > Privacy & Security > Microphone.

## Project layout

```
config/                       example config, lore format, sample voice
server/
  marina_server.py            local HTTP bridge the app talks to
  main_chat.py                terminal-only client (no avatar)
  requirements-mac.txt        Python dependencies
  process/
    config.py                 config loader
    asr_func/                 Faster-Whisper, the mic recorder, barge-in
    llm_funcs/                chat client, tool calls, keeping her fresh
    text_func/speech.py       splits replies into speech and animation cues
    memory/                   facts, episodes, persona, follow-ups, recall
    tools/                    timers, reminders, lookup, calendar, Mac, workspace
    tts_func/                 voice backends (Kokoro or GPT-SoVITS)
    idle.py, notice.py        speaking unprompted, noticing you're back
    mood.py, care.py          her mood, noticing when you're low
    call.py, confirm.py       hands-free calls, Allow / Deny
    telegram.py               texting
    satellite.py              Wyoming server for an Echo
    openai_api.py             OpenAI-style API for chat front ends
app/
  main.js                     Electron: the transparent, always-on-top window
  renderer/                   three.js and three-vrm, lip sync, animation, chat UI
  models/model.vrm            your avatar
  test/                       Electron scripts that render and check the avatar
ios/                          the iPhone app
linux/                        Linux build of the app
appliance/                    the plug-in AI box
dot-bridge/                   an Echo Dot as her mic and speaker
room/                         her persona for the Room of AIs
scripts/                      build helpers, outfit tools, benchmarks
docs/                         guides and images
```

Inside the packaged app:

```
Marina.app/Contents/Resources/
  backend/python/             relocatable CPython 3.12 and the deps
  backend/server/             the Python source
  backend/models/             Kokoro voice and Whisper
  backend/config/             the example config
  app.asar                    the Electron side and the avatar
```

Anything she writes goes to `~/Library/Application Support/Marina/`: the
config, `memory.json`, `chat_history.json` and `bridge.log`. The bundle stays
read-only. `MARINA_ROOT` and `MARINA_DATA` tell the Python side which is
which; without them it uses the repo, as when running from a checkout.
