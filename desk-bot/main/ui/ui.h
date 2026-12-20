#pragma once
#include <stdbool.h>

// The bot's two views in a tileview: her face (tile 0) and, a swipe to the
// left, the homelab. Built once; a 50 ms UI timer inside the LVGL task picks
// her expression, text and brightness from the store.

void ui_init(void);             // with the display lock held
void ui_moved(void);            // the IMU felt a pick-up or a nudge (any task)
