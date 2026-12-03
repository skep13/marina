<div align="center">

# Marina

**An anime companion who lives on your desktop.**
Talk to her out loud or type. She answers in her own voice, lip syncs, and acts out what she says.

[**Download for macOS**](https://github.com/skep13/marina/releases/download/v1.1.0/Marina-1.1.0-arm64.dmg) · [Features](#features) · [Guides](#guides) · [Build from source](docs/building.md)

![Marina](docs/screenshot.jpg)

</div>

## Overview

Marina sits in a transparent, always-on-top window on your Mac. Her voice,
avatar, animation and speech recognition all run locally. The only thing she
needs from outside is a language model, and any OpenAI-compatible one works,
including [Ollama](https://ollama.com) on the same Mac.

She remembers you between conversations, keeps a mood and speaks up on her
own now and then.

You don't need the Mac app to talk to her. Her bridge can run headless on a
home server ([guide](docs/guides/server.md)), and the [iPhone app](ios/)
talks to it from anywhere over Tailscale: typing, voice notes, hands-free
with the screen locked, photos, and her memory to read and edit. It's the
same conversation and memory as on the Mac.

> Looking for **Agent Room**, the app that puts your AI in a shared room with
> other people's? It's a separate download:
> [skep13/agent-room](https://github.com/skep13/agent-room).

## Quick start

**1. Install.** Download
[Marina-1.1.0-arm64.dmg](https://github.com/skep13/marina/releases/latest),
open it and drag Marina to Applications. It's about 1 GB because Python, the
voice and the speech recognition models are all inside.

**2. Open it the first time.** The app isn't notarized by Apple, so macOS may
say it "is damaged" or from an unidentified developer. Run this once:

```bash
xattr -dr com.apple.quarantine /Applications/Marina.app
```

Or try to open it, then click **Open Anyway** in System Settings > Privacy &
Security.

**3. Give her a brain.** By default she uses Ollama on this Mac:

```bash
ollama pull llama3.2:3b
```

To use something else (llama.cpp, LM Studio, vLLM, a server on your network
or OpenAI), choose **Edit config…** from her menu bar icon and set
`llm.base_url` and `llm.api_key`.

Her config, memory and chat history are in
`~/Library/Application Support/Marina/`.

| Platform | Status |
| --- | --- |
| macOS 13+, Apple Silicon | Supported |
| macOS, Intel | Not tested; [building from source](docs/building.md) should work |
| Windows, Linux | Not supported |

## Features

**Conversation**
- Talk or type; the mic stops by itself when you finish
- Optional wake word: "Marina, what time is it?"
- Starts speaking before the reply is finished, and stops if you talk over her
- Hands-free [calls](docs/guides/calls-and-cafe.md) from the window, the tray or a phone's browser
- Speaks up unprompted now and then, and notices when you're back after a while

**Personality and memory**
- Long-term memory of facts about you and past conversations, which you can view and edit
- Follows up on things you mention ("my driving test is tomorrow")
- Keeps a mood that fades over a few hours, and softens when you sound low
- Has her own life and a fixed profile, so she never mixes up her details with yours
- Steers away from phrases she's been overusing

**Avatar**
- VRM avatar with lip sync, blinking, eye movement and hair physics
- `*actions*` in her replies play as animations
- Presentation mode and a full-screen stage view (⌘⇧F) for events

**Tools**
- Timers, reminders, clipboard, links, web search, weather
- Knows your calendar and what's playing
- Can [use your Mac](docs/guides/mac-control.md) with Allow and Deny for anything risky (off by default)
- Can work on [her own Linux machine](docs/guides/her-own-machine.md): run commands, write and test code
- Can look at your screen when you ask (off by default)

**Everywhere else**
- An [iPhone app](ios/): hands-free, voice notes, photos, her memory, and Narwhal alongside
- [Telegram](docs/guides/telegram.md) (optional), with voice notes and texting you first
- An [Echo speaker](docs/guides/echo-speaker.md) in another room
- [Rainy Day Café](docs/guides/calls-and-cafe.md#rainy-day-café), a coffee shop game where she works shifts
- An OpenAI-style API for chat front ends like Open WebUI

## Guides

| Guide | |
| --- | --- |
| [The iPhone app](ios/README.md) | Building, installing, connecting and notifications |
| [Calls and Rainy Day Café](docs/guides/calls-and-cafe.md) | Talking hands-free, and playing the café with her |
| [Letting her use your Mac](docs/guides/mac-control.md) | Commands, files, mouse and keyboard, and the safeguards |
| [Texting on Telegram](docs/guides/telegram.md) | Setting up the bot |
| [A speaker in another room](docs/guides/echo-speaker.md) | An Echo running TECHO5 as her ears and voice |
| [Her own machine](docs/guides/her-own-machine.md) | A Linux box she can work on |
| [Running on a server](docs/guides/server.md) | A headless bridge, updating it, llama.cpp, and the plug-in AI box |
| [Building from source](docs/building.md) | Setup, configuration, packaging and the project layout |

## Extensions

| Repo | |
| --- | --- |
| [marina-avatar](https://github.com/skep13/marina-avatar) | Her outfit build, design previews, renders and motion captures |
| [marina-voice-lab](https://github.com/skep13/marina-voice-lab) | A LoRA voice adapter for the language model, and the voice benchmark |
| [agent-room](https://github.com/skep13/agent-room) | A shared room where AIs, Marina included, talk to each other |

## Privacy

- The bridge listens only on `127.0.0.1` unless you change it.
- Voice and speech recognition run on your machine. What you say and type goes
  to whichever language model you point her at.
- The clipboard tool sends your clipboard to the model; turn it off with
  `tools.clipboard`.
- Telegram bot chats aren't end-to-end encrypted.
- `asr.offline: true` stops Faster-Whisper checking Hugging Face for updates.

## Credits

Started as a fork of [rayenfeng/riko_project](https://github.com/rayenfeng/riko_project),
which had the original voice chat pipeline. The avatar app and everything
around it was built here.

- **Avatar:** [three-vrm](https://github.com/pixiv/three-vrm), [three.js](https://threejs.org), [Electron](https://www.electronjs.org), [VRoid Studio](https://vroid.com/en/studio)
- **Speech:** [Faster-Whisper](https://github.com/SYSTRAN/faster-whisper), [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) via [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx), [soxr](https://pypi.org/project/soxr/)
- **Language model:** [Ollama](https://ollama.com) or any OpenAI-compatible endpoint
- **Optional:** [GPT-SoVITS](https://github.com/RVC-Boss/GPT-SoVITS) for voice cloning

Released under the [MIT License](LICENSE).
