# Calls and Rainy Day Café

## Calling her

Press call in her window or the tray menu, or **V** in Rainy Day Café. She
picks up with a greeting that fits the conversation so far, and from then on
it's turns: you talk, she answers, the mic opens again.

While a call is on she talks like someone on the phone: short spoken
sentences, no lists, no `*actions*`. Nothing she'd say unprompted interrupts
a call. The call screen has a timer, mute and hang-up.

On the Mac the bridge does the listening. In a browser, such as a phone on
the AI box's Wi-Fi, the page listens instead. The bridge side is
`/call/start`, `/call/end` and `/call`
([`server/process/call.py`](../../server/process/call.py)).

## Rainy Day Café

[Rainy Day Café](https://github.com/skep13/games/tree/main/cozy-cafe) (in
`skep13/games`) is an isometric coffee shop game, built as a native Mac app
(`cozy-cafe/build-app.sh` there installs it to /Applications). You run the
counter across 13 stations, hire staff and decorate.

Marina works shifts there. The game connects to her bridge, so it's really
her: she reacts to a perfect cup, a customer walking out, a new decoration or
outfit, and to how the day went, and she greets you with what she remembers.

Call her with **V** and the café pauses while you talk. Press **K** to keep
playing during the call, and she talks about the game as it happens. The game
finds her bridge on the same Mac, on the AI box's Wi-Fi or on your home
network.
