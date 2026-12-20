#pragma once
#include <stdbool.h>

// Home Wi-Fi only. With a saved network the bot joins it and keeps
// retrying. With none, or when it can't join within a minute, it also opens
// its own "Marina-setup" network (WPA2, a fresh 8-digit password shown on
// screen) with a captive page (net/portal.c) where a phone enters the home
// Wi-Fi and the bot key. The serial console (sys/console.c) can do the same.

void wifi_start(void);
void wifi_open_setup(void);     // e.g. long press on IO18
void wifi_rejoin(void);         // after the saved network changed
bool wifi_is_up(void);
