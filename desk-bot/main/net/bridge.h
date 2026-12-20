#pragma once
#include <stdbool.h>

// Polls Marina's bridge (GET /v1/bot/status, the contract in
// tools/mock_bridge.py) with the bot-only key, and fills the store.
// The UI asks it to answer an approval or say the owner looked.

void bridge_start(void);
void bridge_poll_now(void);
void bridge_answer(const char *id, bool ok);   // POST /v1/bot/answer
void bridge_seen(void);                        // POST /v1/bot/seen (rate-limited)

// Tell the bridge (and so Marina) something happened at the bot: "tap",
// "pickup", "hi" or "labs". Rate-limited here; dropped if the bridge has no
// /v1/bot/event (404).
void bridge_event(const char *kind);
