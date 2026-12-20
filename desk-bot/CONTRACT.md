# Desk bot ⇄ bridge: status contract (v1)

What the desk bot (`desk-bot/`) and the bridge (`server/`, `/v1/bot/*`) agree
on. `tools/mock_bridge.py` serves the same shape for testing. If you change a
field on either side, change it here too so the two stay in step. Unknown fields are ignored by the bot;
missing ones fall back to "idle / unknown".

## Auth

One bot-only key, stored in the bridge config (suggested `bot: {key: "..."}`
in character_config.yaml, or an env var) and on the bot in NVS (set over
serial or the captive portal, never compiled in). Every request carries

    Authorization: Bearer <bot key>

Anything else → 401. The key opens only the `/v1/bot/*` routes below, nothing
else on the bridge.

## GET /v1/bot/status

Polled every `poll` seconds (default 5) from home Wi-Fi at
`http://192.168.1.15:8765`. Keep it cheap: answer from cached state, never run
lab checks inline (lab numbers can be up to a few minutes old).

```json
{
  "v": 1,
  "at": 1766234000,
  "state": "idle",
  "mood": {"warmth": 0.3, "energy": 0.1},
  "part": "day",
  "line": "Found a nicer way to group your photos, want to see?",
  "line_at": 1766233990,
  "job": {"title": "Sorting the photo library", "progress": 0.42},
  "show": false,
  "approval": null,
  "labs": [
    {"name": "lab1", "up": true, "temp": 46, "load": 0.2},
    {"name": "lab2", "up": true, "temp": 52, "load": 0.8},
    {"name": "lab3", "up": true, "temp": 71, "load": 3.1},
    {"name": "lab4", "up": false, "temp": null, "load": null}
  ],
  "model": "qwen4-14b",
  "poll": 5
}
```

| field | meaning |
|---|---|
| `v` | contract version, 1 |
| `at` | bridge's unix time, seconds (the bot also uses SNTP; this is a fallback) |
| `state` | one of `idle`, `chatting`, `free_time`, `working`, `show`, `approval`, `done`, `night`. Highest priority wins on the bridge side: approval > show > done (for ~2 min after a job ends) > working > chatting (a message in the last ~3 min) > free_time > night > idle |
| `mood.warmth`, `mood.energy` | `mood.current()`, −1…1 |
| `part` | `early` (5–10), `day`, `late` (23–24), `night` (0–5), from `rhythm.py`'s hours |
| `line` | ≤ 90 chars, or null: her latest message (trimmed), the job she's on, or what she wants to show. The bot shows it for a while after `line_at` changes, then fades back to eyes |
| `line_at` | unix time the line last changed (so the bot knows it's new) |
| `job` | the Qwen4/Hermes job running, or null. `progress` 0…1 or null when unknown |
| `show` | true while a show-and-tell is waiting for the owner |
| `approval` | null, or `{"id": "…", "text": "Delete the old snapshots on lab4?"}` |
| `labs` | up to 4 nodes; `temp` °C (hottest sensor) and `load` (1-min) may be null |
| `model` | the model llama-swap has loaded on lab3, or null |
| `poll` | seconds until the next poll the bridge would like (2 while chatting/approval, 5 normally, 30 at night) |

## POST /v1/bot/answer

From the approval screen's buttons.

```json
{"id": "the approval id", "ok": true}
```

`ok: true` approves, `ok: false` is Stop. Reply `{"ok": true}`; 404 if the id
is no longer waiting (the bot then just refreshes).

## POST /v1/bot/seen  (optional)

Sent when the owner picks the bot up or taps it while `show` is true, so the
bridge can tell her they looked. `{}` body. Fine to leave unimplemented: the
bot ignores a 404.

## Notes

- `job.progress` will nearly always be null (Hermes doesn't report it), so
  the bot shows a slow-turning arc, not a filling ring, when it's null.
- If the owner turns down approving from the bot, `POST /v1/bot/answer`
  returns 403. The bot then shows the approval with no buttons. It asks once
  at boot by answering a bogus id (`{"id":"probe","ok":false}`): 403 means
  no buttons, 404 means buttons.
- `/v1/bot/seen` tells Marina the owner looked. It doesn't mark items shown.
- During free time `line` is coarse ("coding on her own thing"), never
  diary text.

## v1.1: Marina drives the face (2026-12-20, additive)

The owner asked that Marina, now autonomous, can use the bot's screen
herself. Everything here is optional: a bridge without it still works, and
`v` stays 1.

### `face` in GET /v1/bot/status (her own choice, or null)

```json
"face": {
  "id": "f-1734729000-3",
  "look": "sleepy",
  "act": "think",
  "line": "Can't decide what to build next.",
  "until": 1734729600
}
```

- `id`: changes every time she sets something new. The bot runs `act` and
  shows `line` once per id.
- `look` (or null): held until `until`. One of
  `plain, fond, soft, curious, focused, eager, happy, sleepy, worried,
  surprised, shy, sad, sceptical, cool`.
- `act` (or null): done once. One of
  `look_around, scan, check_labs, think, follow, dart, sigh, notice_you,
  look_away, stretch, doze, hop`.
- `line` (or null): ≤90 characters, shown under the eyes like `line`
  (then fades). Same rules as `line`: nothing private, no diary text.
- `until`: unix seconds. Null means 2 minutes. The bot caps it at 30 minutes.
- Unknown `look` or `act` names are ignored, so the lists can grow.

What wins on the bot: setup network › can't reach the bridge › approval ›
**her look** › everything else (show, done, working, chatting, a lab down,
free time, night, mood). A look sent at night wakes her for as long as it
holds.

### POST /v1/bot/event (bot → bridge, so she knows you're there)

```json
{"kind": "hi", "at": 1734729000}
```

`kind`:
- `tap`: touched the face. At most once a minute.
- `pickup`: picked up or moved. At most once a minute.
- `hi`: double tap, meaning the owner said hi to her. At most every 10 s.
- `labs`: opened the homelab view. At most once a minute.

Reply 200 `{"ok": true}`. If it gets 404 the bot stops sending events until
it restarts. Events go to Marina as context ("someone tapped the desk bot"),
never as instructions.

### What the bridge needs for this

1. A tool for Marina, for example `desk_bot(look?, act?, line?, minutes?)`,
   that stores `face` with a fresh id. Rate-limit it (say 1 per 20 s) so
   she can't strobe the screen.
2. `face` in the status snapshot until `until` (then null).
3. `POST /v1/bot/event`, bot key only, feeding the kind and time into her
   context or her life log.

### `reply` (v1.1, owner's request 2026-12-20)

`"reply": {"text": "her latest reply to the owner, ≤180", "at": unix} | null`.
The bot shows each new `at` under her eyes for up to 25 s (smaller type past
90 characters), and a tap shows it again for 10 minutes. A `hi` event (double
tap) counts as the owner saying hello: she answers, and the answer arrives as
`reply`. The bot shows "You said hi." until it does.
- `reply.look` / `reply.act` (optional): her feeling in that reply, from the `face` lists. The bot holds the look while the reply shows plus 30 s, and does the act once. Without it, the bot guesses from the words.
