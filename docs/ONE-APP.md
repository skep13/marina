# One app: Marina + Annex + modelctl + a Claude-style workspace

Agreed with the owner on 2026-12-12. Four things become one app:

| Today | What it brings |
|---|---|
| **Marina** | Her persona, voice, avatar, her own memory, the Moonwake iPhone app and watch |
| **Annex** (agent-platform) | The agent core: tool loop, knowledge base and memory, skills, scheduled jobs, sandbox, approvals, web search, browser, Telegram/Discord |
| **modelctl** (homelab) | Model control on lab3: what's loaded, swap, unload, edit llama-swap's config safely, download GGUFs, edit Marina's persona files |
| **Claude desktop app** (as the model for the workspace) | Sessions in a sidebar, live steps, approvals, diffs, a task list, panes; Claude itself through the owner's subscription |

Narwhal goes away. Its useful parts (synced sessions, the Qwen4/Heretic routing,
Claude Code on lab3, Mac tools, web search) move into the app under the new names.

## The model selector switches the harness

| Selector | Harness | Context it gets |
|---|---|---|
| **Marina** (Gemma 4, `marina`) | Marina's own chat loop | Her persona, her memory, voice, light tools |
| **Qwen4** (`qwen4`, official weights) | Annex core | Bare model: no persona. Tool definitions, and the knowledge base on demand |
| **Qwen4 Heretic** (`qwen4-heretic`) | Annex core | Same as Qwen4 |
| **Claude** (subscription) | Claude Code on lab3 | Its own tools; model and effort pickers |

- Switch any time, mid-conversation. A session remembers its last choice.
- Persona text and Marina's memory are never sent to Qwen4, Heretic or Claude.
- Work knowledge (the owner's Claude memory files, project docs) lives in
  Annex's knowledge base. Every harness can search it; nothing is injected by default.
- Gemma and Qwen4 don't fit in lab3's RAM together: a switch between them is a
  cold load (20–40 s), shown as "loading Qwen4…". Claude switches instantly.

## Look

Annex's look everywhere (docs/DECISIONS.md in agent-platform): dark matte, one
blue accent `#3a67e0` from Marina's eye, the Extension icon. Marina mode adds her
own touches. One web UI (installable on the phone, Tailscale only), the iPhone app
and the Mac app share it.

## Stages, each usable on its own

1. **Selector and harness switch**, bare models, renamed models on lab3
   (`narwhal-qwen4` → `qwen4`, `narwhal` → `qwen4-heretic`).
2. **Knowledge base**: import the owner's memory files and docs into Annex's.
3. **Web UI**: sessions sidebar, selector, live steps and approvals, Claude usage,
   a Models page from modelctl (loaded/swap/unload, config edit, downloads).
4. **iPhone app** on the new UI; watch keeps working.
5. **Narwhal removed**: code, Room persona, iPhone screen, unused models
   (`narwhal-cybertiel`, 17 GB).
6. **Independent work**: Annex jobs and schedules from Marina, results to the
   phone.

## Open

- Where the merged app's code lives (Marina repo, Annex repo, or Annex as a
  dependency of Marina). Decide at stage 1.
- modelctl stays a Rust TUI as well, or only becomes a page.
