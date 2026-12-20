#pragma once
#include <stdbool.h>

// The IO18 key (Key3, top-left; active low with a 10k pull-up on the board).
typedef enum { BUTTON_NONE, BUTTON_SHORT, BUTTON_LONG } button_event_t;

void button_init(void);
// Next queued press, or BUTTON_NONE. Read from the UI tick.
button_event_t button_poll(void);
