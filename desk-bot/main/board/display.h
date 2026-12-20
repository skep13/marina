#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "esp_err.h"

// The CO5300 AMOLED panel, the CST9220 touch controller, and the LVGL port
// that drives them. Replaces Waveshare's bsp_display_start(), whose LVGL
// adapter kept its draw buffers in PSRAM: the QSPI DMA can't read PSRAM, so
// every flush needed a bounce buffer from internal RAM and frames were
// dropped once that ran out. Here the draw buffers are internal DMA RAM.

esp_err_t display_init(void);

// All LVGL calls from outside the LVGL task must hold this lock.
// The UI itself runs inside the LVGL task (timers and events), so it never
// needs to take it.
void display_lock(void);
void display_unlock(void);

// Screen power. Off: brightness 0, panel asleep, flushes skipped.
void display_set_on(bool on);
bool display_is_on(void);
void display_set_brightness(int percent);   // 5..100

// Called from the touch read path whenever a finger is down. The first touch
// while the screen is off is swallowed (it only wakes the watch).
typedef void (*display_touch_cb_t)(void);
void display_on_touch(display_touch_cb_t cb);
