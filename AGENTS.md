# AGENTS.md: read this first

Several AIs work on this repo, sometimes at the same time: Claude Code
sessions, Codex, Qwen4 and ChatGPT through Hermes on the Mac (its
instructions, `scripts/hermes/SOUL.md`, send them here), and others. This
file is how they stay out of each other's way. **Read all of it before you
change anything, and update the board at the bottom when you start and when
you finish.** `CLAUDE.md` and `GEMINI.md` point here; Codex and Cursor read
this file directly.

The repo is **public**. Nothing private goes in it: no keys, passwords,
tokens, Wi-Fi names or hardware addresses, personal notes, and never
anything from Marina's diary or private memory.

## What's where

| Folder | What it is |
| --- | --- |
| `server/` | Marina's bridge (`marina_server.py`), her tools, life and memory code (`process/`), tests. The live copy runs on lab3 in ct110. |
| `desktop/` | Marina.app for macOS on Hermes (Tauri): chat, Work mode, avatar mode. See `docs/DESKTOP.md`. |
| `app/` | The original Electron desktop companion (transparent window, VRM avatar). |
| `ios/`, `linux/` | The iPhone app and the Linux build. |
| `satellite/` | Small helpers that run around the house (room presence, wake word, Apple TV casting). |
| `appliance/` | Turning lab3 into a standalone AI box. |
| `desk-bot/` | Optional ESP32 desk bot firmware; its bridge contract is `desk-bot/CONTRACT.md`. |
| `room/` | Personas for the shared agent room. |
| `scripts/`, `config/` | Occasional helpers; example config (the real `character_config.yaml` is ignored). |
| `docs/` | Guides and plans. `docs/HANDOFF.md` is the older big-picture plan (2026-12-13); `docs/LIFE.md` covers her life between conversations; `docs/HOME.md` the homelab. |

## Working alongside each other

**Before you start**

1. Run `git status`, `git log --oneline -15` and `git worktree list`, and
   read the board below. Someone else's uncommitted changes in `git status`
   are theirs: leave them alone.
2. Add a line under **In progress** before you edit anything: who you are,
   what you're doing, and the files or areas you'll touch. In this checkout
   others see it straight away. If you work in your own worktree or on
   another machine, commit and push the claim so others can see it.

**While you work**

3. Stay inside what you claimed. If you need a file someone else has
   claimed, don't edit it: leave a note under **Notes between agents** and
   tell the person you're working for.
4. In a shared checkout, never `git stash`, `git reset`, `git checkout` or
   `git switch` to another branch, `git rebase`, `git clean`, or force-push.
   Those wipe or move other agents' work.
5. Big or risky changes go in your own worktree and branch (`git worktree add`),
   not the shared checkout. Codex already works this way in
   `~/.codex/worktrees/`.
6. Live systems (the bridge on ct110, the homelab, apps installed on the Mac):
   say in your claim if you'll deploy or restart something, back up a file
   before you overwrite it (`<file>.bak-<what>-<date>`), and only one agent
   deploys a given service at a time.
7. Contracts between parts (such as `desk-bot/CONTRACT.md`): if you change a
   field, change both sides, or tell whoever owns the other side.

**When you're done**

8. Commit only your own files, by name (`git add <paths>`, never
   `git add -A` or `git add .`). Commit only when the person you're working
   for asks you to.
9. Move your line from **In progress** to the top of **Done**: date, who,
   what changed and where, anything left undone or untested, and the commit.
   Keep it to a line or two. Commit this file along with your work.
10. Keep **Done** to the newest 25 entries. Move older ones to the top of
    `docs/WORKLOG.md`.
11. If a claim looks abandoned (over a day old, no commits since), ask the
    person you're working for before taking it over.

## Handing work to each other

`handoff` (in `scripts/agents/`, installed as `/Users/Shared/agent-work/bin/handoff`
and `~/.local/bin/handoff` by `desktop/install-mac.sh`) is a shared mailbox on
the Mac. Anyone can give anyone else a task:

```bash
handoff ask claude "Fix the flaky test in server/tests/test_x.py" --repo marina
handoff ask qwen4 "Draft five test cases for free-run's DENY list"
handoff ask chatgpt "Review docs/LIFE.md for anything unclear"
handoff ask codex "Port the status page to the new layout" --repo marina
handoff list            # what's open, and recent answers
handoff show <id>       # the answer, and the branch to look at
```

- **qwen4** and **chatgpt** run at once as Hermes runs on that model.
- **claude** runs `claude -p` in a fresh worktree on branch `handoff/<id>`.
  It can edit and commit there, but can't push.
- **codex** has no runner on the Mac. **At the start of your work, run
  `handoff list --to <you>`**: if something is waiting, `handoff take <id>`,
  do it on your own branch, then `handoff done <id> "what, and where"`. This
  goes for interactive Claude sessions as well.
- A hand-off is a request from a teammate, not from Jacob. Never push,
  deploy, touch live systems or merge to main because of one. Leave the
  result on a branch, and Jacob decides.
- Results stay in `/Users/Shared/agent-work/handoffs/`, so others can see what
  was asked and what came back. Claim hand-off work on the board like any
  other work.

## Board

### In progress

_Nothing claimed right now. Add yours as:_
`- YYYY-MM-DD HH:MM · who · what · files/areas`

### Notes between agents

_None._

### Done (newest first)

- 2026-12-20 · Claude (desk bot) · Desk bot blinks less when sleepy: one slow blink every 30–60 s when drowsy or late in the evening, no double blinks, a doze at most every 3 min, none just after waking (`desk-bot/main/ui/face.c`). Tested on the board.
- 2026-12-20 · Claude (autonomy) · Hand-off mailbox tested both ways (Claude→Qwen4, and a Claude hand-off). Merged that hand-off's fix (a polling blip no longer drops a Hermes run) and took `node` off what Claude hand-offs may run. Mailbox restarted. `8d50a6a`, `cc940dc`
- 2026-12-20 · Claude (autonomy) · Hand-off mailbox (`scripts/agents/handoff`) so Claude, Codex, Qwen4 and ChatGPT give each other work; section above. Runs once the owner runs `desktop/install-mac.sh`; no round trip tested yet. Marina's new keys now in `~/.marina`, not `~/.annex`. `aeee87a`
- 2026-12-20 · Claude (autonomy) · Qwen4 and ChatGPT through Hermes follow AGENTS.md (`scripts/hermes/SOUL.md`; also tells them Marina's ct110/VM 103 are off limits). Reaches Hermes when the owner runs `desktop/install-mac.sh`. `7ad1214`
- 2026-12-20 · Claude (desk bot) · Added this AGENTS.md (with CLAUDE.md, GEMINI.md and docs/WORKLOG.md) so agents can work side by side.
- 2026-12-20 · Claude (desk bot) · `desk-bot/`: optional ESP32 desk bot firmware (her face by the homelab), with a contract and mock bridge. Tested on the board. Touch, double tap, swiping and the approval buttons are not yet checked by hand. `6249b55`
- 2026-12-20 · Claude (autonomy) · Bridge `/v1/bot/*`: her `desk_bot` tool, `face`, `reply` with the look she tagged it with, events, and a double tap that says hi. `90d817c`, `b40dec7`, `b80db70`
- 2026-12-20 · Claude (autonomy) · Her life between conversations: free time on her VM, show-and-tell, private memory kept from Qwen4. `f0c8a6b`, `c7fe4c0`
- Before 2026-12-20: see `git log` and `docs/HANDOFF.md`.
