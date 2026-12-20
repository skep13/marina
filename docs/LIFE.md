# Marina's life between conversations: design (draft for approval)

Status: **approved 2026-12-20 with the recommended Decide picks; built and tested
in the repo. Not deployed to lab3, the VM isn't set up, and no Hermes job exists
yet.** The "Build status" section at the end lists what is done and what is still open.
Sections marked **Decide** were settled with the recommended pick.

## What changes for you

- A few times a day, when you're not talking to her, Marina has **free time** on
  her own Fedora desktop (VM 103 `marina-desk`). She does what she likes there
  (browses, writes, makes small things, tinkers with her own code) and keeps a
  diary.
- A short list of **standing projects** gets worked on at night by Qwen4
  through Hermes, in a sandbox folder.
- When you next talk, she **brings up** what she made or what a project
  finished, once each.
- Her diary turns into **lasting things she knows about herself** (likes,
  lessons, skills). These grow over time and go into her prompt.
- **Qwen4 never sees her personal memory.** The audit below found the ways it
  could today, and each one gets fixed.
- Nothing she does unattended leaves the VM or the sandbox without your yes.
- A small **status route** tells the desk bot what she's doing and how she feels.

## 1. Free time (Gemma, on her VM)

### Who runs it

The bridge on lab3 ct110 runs it, on her own `marina` model: Gemma 4 26B with
her voice LoRA. That model already loads the Gemma vision projector
(`--mmproj`, checked live today), so she sees her own screenshots directly. No
separate vision model is needed.

Hermes is **not** involved. Free time and her diary stay Gemma-side, and no
Qwen4 request is ever made for them.

The bridge drives the VM over SSH itself, with a key of its own. The VM
commands come from `scripts/hermes/desk.py` (look, click, type, key, open,
scroll, run), moved into a shared module so the two copies can't drift apart.

### When

| Setting (`life.free_time` in character_config.yaml) | Default |
|---|---|
| sessions per day | 3 |
| window | 10:00–22:30 (never in `idle:` quiet hours 23–09) |
| minimum gap between sessions | 2 h |
| length | up to 25 min or 40 steps, whichever comes first |

Each morning the bridge picks that day's start times at random inside the
window. A session is **put off by 20 minutes** if any of these is true:

- you've talked to her in the last 20 minutes, or a call is on
- someone used the VM's desktop in the last 10 minutes (`xprintidle`), which
  covers you in Work mode → VM and Hermes working on Fedora
- a Hermes run or job is going (so the two never fight over lab3)
- the VM is off (that session is skipped and noted)

If you message her during a session, the session stops at its next step. Her
reply isn't slowed down by it, and the diary says she got interrupted. lab3
serves one big model at a time, so this also keeps your chat fast.

### How a session goes

1. **Pick.** She gets her persona, her growth memories (section 4), her last
   three diary entries, the list of things in her `~/play` folder and the time
   of day. She chooses what to do and says why in a sentence.
2. **Do.** In a loop she gets a screenshot, then answers with one action as
   JSON: `look`, `click x y`, `type`, `key`, `open`, `scroll`, `run` (shell, in
   her sandbox), `write path text`, `note` (a line for her diary), `ask` (an
   outward thing she wants to do; see section 6) or `done`.
3. **Write it up.** She writes a diary entry in her own voice: what she did,
   why, how it went, what she might do next. She also says whether she made
   something worth showing you.

The session prompt is short and says what it's for. It's her time, so nothing
needs to be useful. Making things, wandering around the web and leaving
something half-finished are all fine. She has no accounts, so no signing in,
posting or buying.

### The sandbox on the VM

- **Decide:** Free time should run as a **separate Linux user, `marina-free`,
  with its own home directory set to mode 700.** Hermes's `desk.py` logs in as
  `marina`, which can't read that home. So Qwen4 can't open her files, her
  browser history or anything she typed into them. She still uses the same
  screen (display :0), with read access to the X cookie. (Recommended. The
  simpler option is one user for both. Then anything she writes on the VM is
  readable by Hermes jobs.)
- She works in `~/play/<project>/`. Each project is a local git repo with no
  remote.
- Her **diary and memories are never stored on the VM**, only on ct110.
- An outbound firewall rule for `marina-free` (iptables owner match) allows
  web browsing (80/443 and DNS) and nothing else. That rules out SSH, mail and
  other ports.

### Storage (ct110 data folder, next to memory.json)

- `life/diary.jsonl`: one line per session:
  `{id, at, minutes, did, why, how_it_went, next, made: [paths], show: bool, interrupted: bool}`
- `life/sessions/<id>.jsonl`: the step log, for debugging. Kept 14 days.
  Screenshots are not kept.

## 2. Background projects (Qwen4, through Hermes)

### The list

`life/projects.json` on ct110 holds a short list (at most 5 active):
`{id, title, brief, origin: hers|yours, status: proposed|active|paused|done, folder, job_id, last_run, runs}`.

- **Yours:** you tell her ("give yourself a project: a little weather page for
  the desk bot"). It becomes active right away.
- **Hers:** after free time, or in chat, she can propose one. It stays
  `proposed` until you say yes in chat. Qwen4 runs unattended, so it only
  starts on briefs you've approved.
- New chat tools: `project_add`, `project_propose`, `project_list`,
  `project_pause`, `project_done`. An app view can come later.

### When and where

- **One project a night, at 01:30.** Between 21:00 and midnight, the bridge
  makes a **one-off Hermes job** named `Marina project: <title>` for 01:30. It
  takes the active project that has waited longest. The job runs on Hermes's
  default model, which is Qwen4, and the brief asks it to stop after about 40
  minutes. 01:30 is in her quiet hours: Gemma isn't needed then, and loading
  Qwen4 doesn't make you wait for a slow reply.
  - *Changed from the draft.* The draft had one standing cron job reading a
    `TONIGHT.md` file. That would have needed the bridge on ct110 to write a
    file on the Mac, which it can't do. Each night's job now carries its own
    brief, appears in Work mode under its own name, and is deleted once its
    result has been read.
  - Only once a night, as decided.
- Sandbox: `/Users/Shared/agent-work/projects/<slug>/` on the Mac. Each one is
  a local git repo with no remote.
- The brief Hermes gets has only the project's title and brief, the folder,
  the notes Qwen4 left last time (`NOTES.md` in that folder) and the rules
  (section 6). Nothing about Marina, you or your chats goes in.

### What comes back

The brief ends by asking for five lines: `DID:`, `SHOW: yes/no`, `TITLE:`,
`SUMMARY:` and `NEEDS APPROVAL:`. The bridge already watches job runs
(`hermes.check_jobs`, which pushes to ntfy). When a project job has run:

- it reads those lines and updates the project;
- it adds a show-and-tell item when `SHOW: yes`;
- it files an ask when something needs your OK;
- it reads **every tool call in the run's Hermes transcript** (not what Qwen4
  says it did). On anything outward, such as `git push`, adding a remote,
  `ssh`/`scp`, `sudo`, a POST with curl, a publish command, or `rm -r` outside
  the projects folder, it pauses the project and files an ask that tells you.

Information only goes one way. Qwen4's results may reach Marina. Nothing of
Marina's goes to Qwen4.

## 3. Show and tell

`life/showtell.json` holds items like
`{id, at, from: free_time|project, title, summary, where, shown_at}`.

- **In your next conversation:** you send your first message after a gap of
  at least 30 minutes (any route: app, phone, Telegram, voice). Up to two
  unshown items ride on that message as a turn note, the same way mood and
  rhythm notes do:

  > (Note to you: since you last talked you made / your project finished: …
  > Bring it up yourself, naturally, once; don't recite it.)

- An item is **marked shown** once the reply that carried it has been
  delivered. If the reply fails, the item stays in the queue.
- **Unprompted:** the idle opener (which already sometimes tells news "from her
  own day") uses an unshown item first, then a real diary entry from today,
  and only then the made-up storyline threads in `persona.py`. So her real day
  replaces the made-up one when she has one. The existing `idle:` limits and
  quiet hours still apply.
- Items more than 7 days old drop off unshown. `GET /life/showtell` lists them
  for the app.

## 4. Self-improvement

After each free-time session, Gemma reads the new diary entry with her
existing growth items and returns at most three changes as JSON:
`{kind: like|dislike|lesson|skill, text: "You ..."}`.

- These are stored in `memory.json` with `source: "growth"` and a `kind`. They
  sit next to facts, self notes, jokes and episodes, so the memory page shows
  them and you can pin or delete them.
- Something she's already noted gets stronger instead of duplicated
  (`strength += 1`, matched with the same `_similar` used for facts). At most
  40 are kept. When it's full, the weakest and oldest go first. Pinned ones
  always stay.
- **In her prompt:** her 15 strongest go into a new block, "Things you've found
  out about yourself in your own time". The system prompt only changes after a
  session, so the llama.cpp prompt cache isn't thrown away on every turn.
- The rhythm "busy" note and the idle opener use today's real diary entry
  instead of a storyline thread, when there is one.

Episodes and extracted facts (`episode.py`, `extract.py`) stay as they are.

## 5. Separation audit: personal memory vs Qwen4

The rule: **nothing from memory.json, chat history, episodes, diary, growth,
mood or persona ever goes into a request to Qwen4 or Hermes.** Hermes gets task
briefs only, and Hermes memory stays project-only.

### Findings

| # | Path | Leak today? | Fix |
|---|---|---|---|
| A | **Desktop app "Shared memory"** (desktop/ui/chat.js). After every turn, `rememberTurn()` saves a clip of the exchange in `recent`, including direct chats with Marina, along with any "remember that …" you said to her. `withContext()` then adds `recent`, `notes` and `tasks` to every message sent through Hermes, and that includes Qwen4. | **Yes** (checked in the code) | Skip `rememberTurn` for Marina (Gemma) turns completely. Wipe the `recent`/`notes` lines that came from her once, when the app starts. |
| B | **Desktop app, switching model in one of her chats.** Open a Marina chat, pick Qwen4, then Retry or Edit: `resend()` sends up to 24 earlier turns to Hermes as a recap. | Possible | Lock the model picker on chats in `herChats`. Retry or Edit stays on Marina. |
| C | **Gemma chats routed through Hermes** in VM mode (`direct` false). Her replies end up in Hermes sessions, which Hermes summarises (probably with Qwen4) and can search later. | Possible | Her chats always go straight to her bridge. They never become a Hermes session, VM mode included. |
| D | **Hermes can ask Marina.** Hermes's `.env` has `MARINA_BRIDGE_KEY`, and its default provider list includes `marina`. A Qwen4 run with a terminal could call `model: marina` and ask what she knows about you. | Possible | Give Hermes its own key that only opens `/v1/homelab/status`, and take `marina` out of Hermes's providers. The desktop app talks to the bridge directly anyway. |
| E | **Root SSH from Hermes to lab3.** Any Hermes model can `ssh lab3 'pct exec 110 -- cat …/memory.json'`, or curl `127.0.0.1:8765/memory` inside ct110, where the request counts as "local". | Possible | Require a token for `/memory*` and `/shared/*` even from loopback. Put her data files (memory.json, chat_history.json, state.json, `life/`) in a folder only the bridge user can read. Give Hermes an SSH account on lab3 that can't `pct exec` into ct110 (a forced-command, health-check-only key). **Decide:** this narrows the lab access Hermes has today. |
| F | **Her own tools writing briefs.** `hermes_task` and `schedule_job` send only the text Gemma writes. With her memory in context, she can copy personal details into it. | Possible | Use the brief checker (below), and add a line to both tool descriptions about what may go in. |
| G | **Bridge model switch.** If `/model` or an `llm.routes` entry ever picks a Qwen4 model, her full memory prompt goes to Qwen4. | No (the config says `marina`), but nothing stops it | `backend.set_model` and routes refuse `qwen4*`/`narwhal*` models for her. |
| H | **Narwhal Mac tools** (`read_file`, `search_files`) can read memory.json, chat_history.json and state.json in this checkout. | Possible (Narwhal is retired, but the code is still there) | Add those paths to the tools' deny list. |
| – | Server-side prompts for narwhal*, the `/v1` routes for named models, Hermes SOUL.md, MEMORY.md and USER.md, and `configure.py` | No | Nothing to fix. The test below keeps it that way. |

### Enforcement, beyond fixing each leak

1. **Brief checker** (`process/life/firewall.py`). Every text the bridge sends
   to Hermes passes through it: `hermes_task`, `schedule_job`, project briefs
   and each nightly job. It compares the text with her personal memory (facts, self
   notes, jokes, episodes, growth, diary, recent chat). Wording that clearly
   overlaps (shared 6-word runs or high `_similar` scores) is refused. Gemma
   then gets: "That brief contains something from your personal memory; write
   it as a plain task." Your own words, which you asked her to pass on, are
   still fine. The check is on her memory, not on your request.
2. **Import wall test.** A test fails if `process/tools/hermes.py` or
   `process/life/projects.py` imports `process.memory`, `llm_scr` memory
   helpers, `persona`, `mood` or `state` chat keys. A second test checks that
   the request bodies hold only the brief.
3. **Hermes memory stays project-only.** `configure.py` keeps Hermes's
   MEMORY.md and USER.md to house and work notes (true today). The audit
   checks that nothing syncs her memory into them, and the test above covers
   `configure.py` too.
4. **Bridge memory routes.** Requests from loopback are trusted. Hermes on the
   Mac reaches the bridge through the SSH tunnel, which also arrives as
   loopback, so it could read `/memory`. See the fix in the table.

## 6. Guardrails

Outward actions are git push, sending a message or email, posting, deleting
outside the sandbox, buying anything, signing in, and changing anything on
lab, Mac or Home Assistant. Unattended work never does any of these. If she or
a project wants one, it becomes an **ask**:

- `life/asks.json`: `{id, at, from, what, why, status: waiting|yes|no}`. Asks
  come up in show and tell ("I wanted to put the poem generator on GitHub, can
  I?"). Only your yes in chat approves one (tool `ask_answer`). The approved
  action then runs the next time it's needed, in a normal Hermes or chat turn
  you can see.
- **Free time:** the actions are limited to the list in section 1. `run` goes
  through a wrapper on the VM (`~/bin/free-run`) that runs as `marina-free`
  with its working folder in `~/play`. The wrapper refuses `sudo`, `ssh`/`scp`,
  `git push`/`remote add`, `curl`/`wget` with POST or upload flags, `rm`
  outside `~/play`, `dnf`, `systemctl` and `mail`. The firewall stops what it
  misses. With no accounts or saved logins, she can't post or buy through the
  browser either.
- **Qwen4 projects:** the brief states the rules (folder only, no push, no
  sending, no deleting outside, write needs into `NEEDS-APPROVAL.md` and stop).
  After each run, the bridge checks that the project's repo still has no
  remote and that nothing outside its folder changed (an mtime scan of the
  projects root). If either check fails, the project is paused and you're
  told. If Hermes supports command approval rules, `configure.py` also sets
  `git push` to require approval.
- **Caps and off switch:** 3 free-time sessions a day, 1 project run a night,
  at most 5 active projects. `life.enabled: false` turns it all off. "Take a
  break from free time" in chat pauses it until you say otherwise.

## 7. Status feed (for the desk bot)

This uses the desk bot session's contract: `desk-bot-status-contract.md` in the
shared side-session notes, which the firmware is already built against. I
won't restate it here. These are the points where it meets this design:

- **`GET /v1/bot/status`**, authenticated with a **bot-only key**
  (`bot: {key: …}` in character_config.yaml). In `shared_guard`, that key opens
  `/v1/bot/*` and nothing else. The route asks for the key even from loopback,
  in line with fix E.
- **`state`** follows the contract's order: approval > show > done > working >
  chatting > free_time > night > idle. `working` means a Qwen4/Hermes run or
  job is going (the nightly project or a `hermes_task`). `approval` means an
  ask (section 6) is waiting. `show` means the show-and-tell queue has an
  unshown item.
- **`line`** is her latest message to you, cut to 90 characters, or the title
  of a waiting ask or show item. During free time it's a coarse word for what
  she's doing ("coding on her own thing"). It never contains diary text.
- **`job.progress`** is null in practice, because Hermes doesn't report
  progress.
- **`labs`** and **`model`** come from a background thread that refreshes
  every 2 minutes: lab health, plus llama-swap's `/running` with the key the
  bridge already has. They're never checked inline.
- **`POST /v1/bot/answer {id, ok}`** answers an ask. **Decide:** this means a
  tap on the bot counts as your yes, alongside saying yes in chat. I think
  that's fine, because the bot sits on your desk and has its own key.
- **`POST /v1/bot/seen`** tells her you looked at the bot. It doesn't mark
  show-and-tell items shown: an item is marked shown only once she has told
  you about it in a conversation.

## Build order and tests

1. `/v1/bot/*` routes, bot key and show-and-tell queue (no VM or Hermes needed). Tests: state
   order, `shown_at` marking, turn note.
2. Separation fixes, firewall and import-wall tests.
3. Growth memories in `store.py` and the prompt block. Tests: dedupe,
   strength, cap and eviction.
4. Free-time scheduler and session loop, with a fake VM in tests (timing,
   quiet hours, deferral, interruption, action parsing, sandbox refusals). Then
   one real session run by hand once you've approved the VM setup.
5. Projects, the nightly one-off job, the result reader and asks. Tests use a fake
   Hermes like `test_hermes_jobs.py`.

## Needs your OK before I do it

- [x] This design (approved 2026-12-20), with the four **Decide** points: `marina-free` user, nightly-only runs, approving asks from the bot, narrower Hermes SSH
- [ ] Setting up the VM: run `scripts/life/setup-marina-free.sh` on marina-desk
      (the `marina-free` user, firewall, root-owned `/usr/local/bin/free-run`)
      with a new key from ct110, kept in the bridge's `life/desk-key`
- [ ] Deploying the bridge changes to lab3 ct110 (restarts the bridge)
- [ ] Turning on `life.projects.enabled` on lab3. From then on the bridge
      makes one one-off Hermes job each night at 01:30.
- [ ] Setting a `bot.key` on lab3 and giving it to the desk bot

## Build status (2026-12-20)

**Built, tested and live on lab3.** `server/tests/test_life.py` has 33 tests.
The only failures in the whole suite are 2 in `test_workspace_jobs.py`, which
were already failing: its fake announce callback doesn't take `speaker=`.

- `server/process/life/`: `status`, `showtell`, `asks`, `diary`, `growth`,
  `firewall`, `vm`, `freetime`, `projects`, plus the chat tools `my_projects`,
  `answer_ask` and `free_time`.
- Bridge routes: `/v1/bot/status`, `/v1/bot/answer`, `/v1/bot/seen` (bot key
  only), and `/life/showtell` and `/life/projects` (local).
- Growth memories in `memory/store.py`, shown in her prompt.
- Show-and-tell and asks notes in `turn_notes`. Her real diary is used before
  the storyline threads in idle openers and the rhythm "busy" note.

**Deployed (ct110, 2026-12-20).** Backups: `/opt/marina/server.bak-before-life-20261220.tgz`
and `character_config.yaml.bak-before-life-20261220`. The live tree is an older
branch, so changed files were merged onto it rather than copied over.

- Config: `life.enabled`, `life.bot_answers`, `life.free_time.enabled`
  (`vm_host` `marina-free@192.168.1.77`, since ct110 has no mDNS) and
  `life.projects.enabled` (`run_at` 01:30) are on. `bot.key` is set; the Mac
  copy is `~/.marina/desk-bot-key`. `bridge.status_key` is set; the Mac copy is
  `~/.annex/marina-status-key`.
- The bridge's VM key is `/var/lib/marina/life/desk-key`
  (`marina-bridge-free-time@ct110`).

**VM (marina-desk).** `setup-marina-free.sh` ran: user `marina-free`,
`free-run` as its forced command, nft table `marina_free` (kept by
`marina-free-nft.service`), and an X grant at login. `marina`'s passwordless
sudo was removed (backup `/root/90-cloud-init-users.bak-before-life`).
**Root on the VM now needs a password that hasn't been set**, and the guest
agent can't help because it's SELinux-confined. Set one from the Proxmox console
(`lab2` → VM 103 → Console, log in as root or use rescue mode), or put a sudo
line back. `xprintidle` isn't installed (no root for dnf), so `vm.idle()` uses a
libXss fallback through `free-run run`.

**Free time on the real VM.** Four test sessions ran. What they showed, and the fixes:

- She got stuck clicking an editor's Save dialog. The prompt now tells her to use
  `write` and `run`, and a note is added when the same step repeats three times.
- Screenshots were scaled to 1280 wide, so her clicks landed in the wrong
  place. They are now full size (1920).
- She wrote paths as `~/play/x.py`, which `free-run` read as `play/~/play/x.py`.
  `freetime.play_path` now normalises them.
- Windows left over from the last session are closed before and after each
  session, only her own (`pkill -u marina-free`).
- The fourth session worked. She wrote `~/play/pattern_gen.py`, ran it, wrote a
  diary entry, made a show-and-tell item and learned two growth memories. The
  growth memories and diaries from the first three tests were removed (backup
  `memory.json.bak-before-life-cleanup`).

**Separation audit.**

- **A, B, F, G:** fixed, as described above.
- **C:** in guest (VM) mode the desktop app now sends Gemma chats straight to
  her bridge, the same as in normal mode, never through the guest's Hermes.
  `desktop/tests/chat.cjs` checks this.
- **D:** Hermes has no `marina` provider and no `MARINA_BRIDGE_KEY`
  (`configure.py` removes both). Its `marina-bridge-key` is the status-only key.
  The bridge refuses that key on every route except `/v1/homelab/status` (403,
  checked live). **This takes effect on the Mac when `bash desktop/install-mac.sh`
  is run** (it needs an administrator password). Until then Hermes's old copy of
  the bridge key still works.
- **E:** `bridge.trust_loopback: false` is available. Hermes's root key on all
  five cluster nodes now has a forced command, `/usr/local/sbin/hermes-ssh-guard`
  (`scripts/life/hermes-ssh-guard`). The guard refuses `pct exec/enter/push/pull 110`,
  guest exec into VM 103, her disks, backups and data paths, `nsenter`, and
  interactive shells, and logs each refusal (`journalctl -t hermes-ssh-guard`).
  This was checked live: Hermes ran `pct status 110` and it worked, then
  `pct exec 110 -- ls /var/lib/marina` and it was refused. Root can get around a
  command filter, so this stops honest mistakes and makes attempts visible. It
  isn't a sandbox. Backup: `/root/authorized_keys.bak-before-hermes-guard-20261220`
  on lab3. Hermes's key is also in `marina@marina-desk` for the shared desktop
  (`desk.py`). `marina-free`'s home is mode 700, so that key can't read her
  free-time files.
- **H:** the Narwhal Mac tool runner isn't in this repo (Narwhal is retired), so
  its path deny list belongs wherever that app lives, if it still runs.

**Desk bot v1.1 (2026-12-20): she drives the face.** Live on ct110 (backup
`/root/server.bak-before-bot-v11.tgz`).

- Her tool `desk_bot(look, act, line, minutes)` and the free-time action
  `bot` set `face` in `/v1/bot/status`: `{id, look, act, line, until}`.
  - It can be set at most once every 20 s.
  - A look holds 2 minutes by default and 30 at most.
  - A line that repeats her diary is refused, because the screen is in the room.
- `POST /v1/bot/event {kind: tap|pickup|hi|labs, at}` (bot key only) records
  that they touched the bot. Her next reply gets it once as a note: context,
  never instructions, and only events from the last 30 minutes. An unknown
  kind gets 422.


**Desk bot: hellos and replies (2026-12-20).**

- A double tap (`hi` event) counts as them saying hi. She answers it as a real
  turn ("hi (on the desk bot)"), which is saved to her history like any chat.
  The turn runs in the background, at most once every 10 s, and never two at
  once.
- `/v1/bot/status` has `reply`: `{text, at}`, her latest answer to them from
  any channel. `text` is at most 180 characters, cut at a sentence end where
  one is near, with actions like `*waves*` removed. It's null until she has
  replied since the bridge started.
- `reply` also has `look` and `act`, from the bot's `face` lists, or null.
  After each reply, her own model (slot 1, a short prompt of about 150
  tokens) says how she looked saying it. `reply` waits up to 10 s for that
  answer, then goes out without it. A newer reply always replaces an older
  one, even if the older one is tagged later. A hidden marker in the reply
  itself was rejected: every channel (app stream, Telegram, voice, `/v1`)
  would have had to remove it before showing or speaking the reply.
