# Texting her on Telegram

Telegram is how she lives on your phone. It's a real chat: she shows as
typing, splits what she says into separate texts, answers a voice note with a
voice note in her own voice, and every so often messages you first. Timers
you set while texting go off as texts.

## Setup

1. Message [@BotFather](https://t.me/BotFather), send `/newbot` and copy the
   token it gives you.
2. In the config of an always-on bridge, set `telegram.enabled: true` and
   paste the token into `telegram.token`. Restart the bridge.
3. Message your bot. It replies with your chat id. Put that in
   `telegram.owner_chat_id` and restart again.

## Commands

| Command | What it does |
| --- | --- |
| `/reset` | Clears the conversation |
| `/quiet` / `/unquiet` | Stops or resumes her texting first |
| `/good` / `/bad` | Rates her last reply (saved to `ratings.jsonl`) |

Only your chat can talk to her; anyone else is just told their chat id.

Run this on one bridge only, because two bridges polling the same bot steal
each other's messages. A bridge on an always-on server means she can still
text you while the Mac is asleep.

> **Privacy:** bot chats aren't end-to-end encrypted, so Telegram can read
> what you send her, voice notes included. Voice notes are transcribed and
> spoken on your own bridge, but the audio passes through Telegram.
