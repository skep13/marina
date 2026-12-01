# Letting her use your Mac

With `mac.enabled: true` on a bridge running on the Mac, she can run
commands, read and edit files in your home folder, look at the screen, and
click, type and scroll. It's off by default.

## Safeguards

- **Your OK first.** Using the mouse and keyboard needs your OK once per
  reply. Risky commands (deleting, `sudo`, `git push`, piping a download into
  a shell) need it every time. The app shows Allow and Deny, and no answer
  means no.
- **Secrets are off limits.** `~/.ssh`, keychains, password managers and the
  apps that hold them can't be read, written, opened or typed into.
- **macOS has to agree.** Grant Screen Recording and Accessibility to Marina
  under System Settings > Privacy & Security.

Only the desktop bridge has these tools. Telegram and chat front ends run on
the server and never get them.
