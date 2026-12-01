# A speaker in another room

An old Echo running [TECHO5](https://github.com/HuskerMinion/techo5) instead
of Alexa can be her ears and voice in another room. It listens for the wake
word itself, sends what you say to her Whisper, and plays her answer in her
own Kokoro voice.

TECHO5 runs on the Echo Dot 2nd and 3rd gen (D9N29T only, not the one with a
clock), the Echo 2nd gen and some Echo Shows. See
[TECHO5 Dot](https://github.com/HuskerMinion/techo5-dot) for unlocking and
installing it.

## Setup

1. On the bridge, set `bridge.host: "0.0.0.0"` and a long random `api.key`.
   Under `satellite`, set `enabled: true` and `allow` to the Echo's address.
   Restart the bridge.
2. On the Echo's setup page, go to **Sound & Voice** > **Voice assistant** and
   choose *Speech and a chat model, directly*:
   - Speech to text and text to speech: `<bridge address>:10300` (leave the
     voice empty)
   - Chat model endpoint: `http://<bridge address>:8765/v1`
   - Model: `marina-voice`, key: your `api.key`

She keeps her memory and personality there, and talks the way she would out
loud, without `*actions*`. The Echo needs the bridge awake, so this suits a
bridge on an always-on server more than a laptop.

[`dot-bridge/`](../../dot-bridge/) has the setup for using the Echo Dot as
her mic and speaker.
