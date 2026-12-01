# Her own machine

Give her a Linux box (a Debian VM works well) and she can actually do things
on it: run commands, read and edit files, build and test code. Ask her to make
you something and she will write it, run it, fix what breaks and tell you how
it went. You can SSH into the same machine and pick up where she left off.

## Seeing the screen

`look_at_desktop` screenshots the machine and shows it to her model, so after
changing a theme she looks at the result instead of guessing. That needs a
model that takes images; for llama.cpp, start it with the model's `--mmproj`
file.

## A shared terminal

With a desktop on the machine (XFCE over RustDesk, for example), logging in
can open a shared terminal: `marina-tmux`, a tmux session where her commands
scroll past in the top pane and the bottom pane is yours. If you tell her to
look at an error, she reads your pane. Over SSH:

```bash
ssh -t marina@<host> marina-tmux
```

The script is [`server/workspace/marina-tmux`](../../server/workspace/marina-tmux);
copy it to `/usr/local/bin` on the machine.

## Access

She gets in with an SSH key of her own, so she can do exactly what that
account can do, and taking it away means deleting one line from its
`authorized_keys`. See `workspace:` in the config.

Give her a machine you don't mind her breaking. The presentation preset turns
this off so guests can't talk her into running things.
