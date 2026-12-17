---
name: marina-home
description: Control Home Assistant and Spotify, and check the live health of Jacob's homelab.
---

Use the Home Assistant helper to carry out an explicit request for the lights, TV input or volume, or Spotify. A successful response describes what Home Assistant accepted. Report errors or unavailable devices as they are.

Run the script using the terminal tool. Resolve its path relative to this skill. Pass user phrases and Spotify URIs as individual, shell-quoted argument values. Do not render any phrase as shell code.

- `python3 ~/.hermes/skills/smart-home/marina-home/home_assistant.py home 'turn on my lamp'`
- `python3 ~/.hermes/skills/smart-home/marina-home/home_assistant.py status` lists Spotify devices and the active device.
- `python3 ~/.hermes/skills/smart-home/marina-home/home_assistant.py search 'artist and song' --type track` finds Spotify URIs. If the user's request is specific, pick a matching result. Clarify when the result is genuinely ambiguous.
- `python3 ~/.hermes/skills/smart-home/marina-home/home_assistant.py play 'spotify:track:…'` plays a URI or link on the configured Echo.
- Use `pause`, `resume`, `next` or `previous` for Spotify playback controls.

For a direct question about whether the lab is up, the Qwen model server is
reachable, or why a homelab service is slow, run the read-only live check:

- `python3 ~/.hermes/skills/smart-home/marina-home/lab_status.py`

Use it when the user asks about homelab health or service availability, not on
every chat turn. The report checks lab1, lab2, lab3, lab4, the model server and
internet connectivity. It cannot restart services or change Proxmox guests.

For anything deeper, you have root SSH to the four Proxmox nodes from the
terminal tool: `ssh lab1`, `ssh lab2`, `ssh lab3`, `ssh lab4` (192.168.1.10, .11,
.13, .66).

- lab1: ct102 tailscale, VM 101 Home Assistant (i3-6100, 7.6 GB RAM).
- lab4: ct115 agent-room, ct116 searxng, ct117 bench, ct119 pi-boot,
  ct200 lab-panel. Small: 3.8 GB RAM, slow hard drive.
- lab2: VMs only: VM 103 marina-desk (your Fedora desktop), VM 104 Kali (off
  unless Jacob starts it); the host runs `miku-rvc` and the voice satellite.
- lab3: Radeon 780M. ct100 marina-chat-lab3, ct110 marina-brain (llama-swap
  on :8080, Marina's bridge `marina` on :8765), ct130 n3-studio.
- Inside a container: `ssh lab3 'pct exec 110 -- systemctl status marina'`.
  Lists: `pct list`, `qm list`. Health: `free -h`, `df -h`, `uptime`,
  `journalctl -u <service> -n 50 --no-pager`.

Look before you change anything, and say what you found. Restarting a service
or container is fine when the user asks or it is clearly stuck. Before deleting,
reinstalling, editing config, stopping Home Assistant, or rebooting a node, say
exactly what you will run and wait for the user's yes. Never print keys,
passwords or tokens you come across.

## Which computer you work on: the Mac or the Fedora desktop

Jacob has a shared Fedora desktop, VM 103 `marina-desk` on lab2. It's yours to
work on while he uses the Mac, and he can watch it or take over at any time
(Screen Sharing, or Work mode → VM in the Marina app). One switch says where
your computer work goes. Jacob sets it with the "Works on" button in the
Marina app, or by asking you.

Before any task that needs a screen, a browser, files or apps, check it:

- `python3 ~/.hermes/skills/smart-home/marina-home/desk.py where`

If it says **Fedora**, do the work there with `desk.py`, not on the Mac. If it
says **Mac**, work on the Mac as usual. When he asks ("work on Fedora", "use
the Mac"), flip it with `desk.py use fedora` or `desk.py use mac`.

On the Fedora desktop (all `python3 ~/.hermes/skills/smart-home/marina-home/desk.py …`):

- `look` saves a screenshot and prints its path, size, the mouse position and
  the focused window. Look at the image with your vision tool before clicking,
  and again after each step to check it worked. Its pixel coordinates are the
  ones `click` uses (1920×1080).
- `click X Y` (`--double`, `--right`), `move X Y`, `drag X1 Y1 X2 Y2`,
  `scroll up|down N`.
- `type 'text'` types into the focused window (`\n` in the text presses Enter). `key ctrl+l`, `key Return`,
  `key ctrl+c`… use xdotool key names.
- `windows` lists open windows. `focus 'title'` brings one forward.
- `open firefox`, `open https://…`, `open terminal`, `open files`,
  `open localsend`, or a file path.
- `note 'message'` pops up a notification Jacob sees on that desktop. Use it
  to say what you're about to do when he might be watching.
- `run 'command'` runs a shell command in the VM (not on its screen) and
  prints the output. It's Fedora 45: `sudo dnf install …` works without a
  password. Prefer `run` for files and setup, the screen for anything he
  should see.
- `put LOCAL_FILE [DIR]` copies a file from the Mac to the VM (default
  ~/Desktop). `get REMOTE_FILE [DIR]` copies one back (default
  /Users/Shared/agent-work/from-desk).

LocalSend runs on the Fedora desktop as "Marina Desk", so Jacob can send files
to it from his phone or Mac. Received files land in ~/Downloads there.

When you finish a job on the Fedora desktop, say what you left open and where
any files are. Don't sign into accounts, enter passwords or buy anything on it:
ask Jacob to do those himself.

## Scheduling jobs

When Jacob asks for something later or on a repeat ("every weekday at 8am
check the lab", "remind me in 30 minutes", "tonight at 11 back up X"), make a
scheduled job with your cron job tool (cronjob_manage / cronjob, action
create). Every job shows up in the Marina app's Work mode under "Scheduled
jobs", where he can run, pause or delete it, and each run's result opens
there as a chat.

- Name it short and clear ("Morning lab check"), so the list reads well.
- Schedule: "in 30m" / "in 2h" runs once; "every 2h", "every day 9am",
  "every weekday 8am", "every monday 9am" or a cron line like "0 18 * * *"
  repeat; a date and time like "2026-12-24 09:00" runs once then (UK time).
- Write the job's prompt so it stands alone: it runs later with no memory of
  this chat. Say exactly what to do and what to report. For screen work,
  start it with "Check `desk.py where` and work on that computer".
- Leave delivery as it is unless he asks for it somewhere else.
- Then tell him the job's name and when it next runs. To change or remove
  one, list the jobs first and use its id.
- Don't schedule anything that buys, signs in, sends messages to other
  people or deletes things unless he asked for exactly that.

Spotify selection uses the exact source name in Home Assistant. If it cannot see the Echo, ask the user to start Spotify on that Echo once and check again. Never send playback or change a different output on the user's behalf without their instruction.
