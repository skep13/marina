# Marina desk bot (optional add-on)

Not needed to run Marina. If you have a Waveshare ESP32-S3-Touch-AMOLED-2.16,
this firmware turns it into a little face for her that sits by the homelab.
The bridge side (`/v1/bot/*`, her `desk_bot` tool) is in `server/`; the
status contract is in [CONTRACT.md](CONTRACT.md).


Firmware for the Waveshare ESP32-S3-Touch-AMOLED-2.16 (480×480 AMOLED, CST9217
touch, AXP2101, PCF85063, QMI8658), turning the old Moonwake Watch into a
desk bot that sits by the homelab and is mostly a face for Marina: two
glowing eyes, the left one orange and the right one blue, on true black.
No speaker, no Bluetooth.

The old watch firmware and the board's factory image are backed up
outside this repo.

## What it shows

- **Face** (`ui/face.c`): the eyes are drawn by a small signed-distance
  renderer into a 480×320 canvas, with springs between expressions,
  breathing, irregular blinks, glances with perspective, squash and stretch,
  and mood-weighted micro-expressions (squint, sceptic, surprise, tilt,
  sleepy, shy) while she's idle.
- **Acts** (`face.c`, "acts"): every 10–40 s she does something on her own:
  looks around the room, scans, checks on the homelab (down and right),
  thinks, follows something only she can see, darts, sighs, notices you,
  looks away shyly; stretches in the morning and dozes late. Picked by
  expression, mood and time of day. What happens in her world starts one at
  once: a new line (she glances down at it, then at you), a lab going down
  (startled look at the servers) or coming back (pleased squint), being
  picked up (a hello, at most once every 20 s). Blinks come every 4.5–16 s,
  and the eager bounce comes in short bursts of different hops with rests.
- **Her own face** (contract v1.1): Marina can choose a look (plain, fond,
  soft, curious, focused, eager, happy, sleepy, worried, surprised, shy,
  sad, sceptical, cool) for up to 30 minutes, do an act once, and say a
  line, through a tool on the bridge. Her look beats everything except
  approval, setup and an unreachable bridge, and wakes her at night.
- **You, to her:** a tap, picking her up, opening the labs view, and a
  double tap go to the bridge as events, so she knows you're there. A
  double tap says hello: she hops, the bot shows "You said hi.", and her
  answer appears under her eyes.
- **Her replies:** her latest reply to you (`reply`, from any chat) shows
  under the eyes when it arrives; a tap shows it again for 10 minutes. Her
  eyes take the reply's feeling while it shows and for 30 s after: the
  `look` she tagged it with, or a guess from the words (worried, sad,
  sleepy, shy, surprised, happy, fond, sceptical, a question → curious,
  "!" → eager, otherwise soft).
- **Expressions** from the bridge's `state`, picked in `ui.c` `pick()`:
  approval (looks at you, brighter, Stop / Hold ✓) › her look › show (eager bounce) ›
  done (happy squint) › working (focused, reading flicks, thin ring) ›
  chatting (soft smile) › a lab down for 90 s (worried) › free time
  (curious) › night (asleep, dimmed) › idle from warmth and energy (fond,
  plain or cool). Cool also covers "can't reach the bridge".
- **Line:** her short `line` fades in under the eyes, then back to just eyes.
  A tap shows it again (a pick-up doesn't). Something she made is eager
  for 10 minutes or until you've seen it on the bot, then she calms down
  and reminds you about every 30 minutes.
- **Labs** (swipe left, or a short press of IO18): lab1–lab4 up or down,
  temperature, load, and the model lab3 has loaded. Goes back to the face
  after a minute.
- **Night:** dimmed (`bright` night value), and the eyes drift ±18 px a
  minute against burn-in (±10 px by day).
- **Waking:** a tap or a pick-up (QMI8658 jolt or tilt) brightens the
  screen for 20 s.

## How data gets here

The bot polls the Marina bridge on ct110 (`http://192.168.1.15:8765`) with
a bot-only key: `GET /v1/bot/status`, `POST /v1/bot/answer`, `POST
/v1/bot/seen` and `POST /v1/bot/event`. The contract (v1, plus v1.1 for
`face` and events) is in
([CONTRACT.md](CONTRACT.md)). At boot it sends a probe answer: 404 means
answers are on (buttons shown), 403 means they're off.

`tools/mock_bridge.py` serves the same routes on port 8766 and cycles
through every state (type a state name to pin one, `cycle` to resume,
`face <look|-> [act|-] [line]` to send her a face, `face off`); `--tour`
walks every state, look and act once;
point the bot at it with `bridge http://<mac-ip>:8766` and back with
`bridge`.

## Set up

1. Build and flash from this folder (ESP-IDF 5.5, in `~/esp/esp-idf-v5.5`):

   ```bash
   cd desk-bot
   . ~/esp/esp-idf-v5.5/export.sh
   idf.py -B build-desk -D SDKCONFIG=build-desk/sdkconfig build
   idf.py -B build-desk -D SDKCONFIG=build-desk/sdkconfig -p /dev/cu.usbmodem1101 flash
   ```

2. Wi-Fi and the key are never compiled in. Either over USB serial:

   ```
   wifi "network" "password"
   key <bot key>
   ```

   or, with nothing saved (or no join within 60 s, or a long press of
   IO18), the bot opens **Marina-setup** with the password on its screen;
   join it and the captive portal asks for the network, the key and the
   bridge.

Other console commands: `status`, `bridge [url]`, `bright <day> [night]`,
`ap [bssid]`, `pin <mac>`, `setup`, `forget`, `T <unix>`, `restart`. Secrets
are never printed. `tools/listen.py [secs]` streams the log.

## Layout

```
main/board/  panel + touch + LVGL port (internal DMA buffers), IO18, AXP2101, RTC, QMI8658
main/sys/    shared store, config (NVS "bot"), clock, serial console
main/net/    Wi-Fi + setup network, captive portal, bridge poller, ARP pin
main/ui/     face renderer, face/labs screens
```

Background tasks write to `sys/store`. The UI tick, inside the LVGL task,
copies the store when its version changes. Nothing else touches LVGL.

## Notes from building it

- **Reaching ct110.** lab3 is on Wi-Fi only and answers ARP for ct110 by
  proxy. On the mesh, the bot on a different disc than lab3 sent its SYNs
  fine but never got the replies (lab3 couldn't even ping it), while the Mac
  could. Fixes: power save off (USB-powered), `ap <bssid>` pins
  the disc lab3 uses (after 4 failed joins it takes any disc), and once the
  bridge answers, its hardware address is pinned as a static ARP entry
  (dropped after 10 failures in a row). `status` shows both.
- The renderer splits rows between both cores and fills the solid middle of
  each eye in one run: about 26 ms a frame for a full redraw (it was 100).
  Frames with no visible change are skipped.
- Waveshare's `bsp_display_start()` keeps LVGL's draw buffers in PSRAM, and
  QSPI DMA can't read PSRAM, so `board/display.c` uses internal DMA buffers
  and puts LVGL's own heap in PSRAM (`ui/lv_mem_psram.c`).
- The panel needs even-aligned areas and big-endian RGB565.
- Tiny TTF isn't safe with more than one draw unit.
- Don't put LVGL in IRAM (`LV_ATTRIBUTE_FAST_MEM_USE_IRAM`): the link fails
  with a "dangerous relocation".
