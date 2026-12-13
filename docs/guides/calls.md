# Hands-free calls

Press Call in Marina's window or the tray menu. She greets you based on the
conversation, then listens and answers in turns. The call screen has a timer,
mute and hang-up controls.

During a call, she keeps replies short and spoken, and does not interrupt with
unprompted remarks. The bridge handles listening in the Mac app. In a browser,
such as a phone on the AI box's Wi-Fi, the page listens instead.

The bridge endpoints are `/call/start`, `/call/end` and `/call` in
[`server/process/call.py`](../../server/process/call.py).
