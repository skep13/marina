#pragma once
#include <stdbool.h>
#include <time.h>

// Wall-clock time. The RTC (PCF85063) holds UTC across restarts; NTP (once on Wi-Fi),
// the bridge's clock, or tools/settime.py set it.

void clock_init(void);                  // TZ, then system time from the RTC
void clock_set_utc(time_t utc, const char *source);
bool clock_is_set(void);                // false until set from a real source
const char *clock_source(void);         // "NTP", "bridge", "Mac", "RTC", "build"
