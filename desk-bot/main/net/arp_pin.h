#pragma once
#include <stdbool.h>

// Pins the bridge's hardware address. ct110 sits behind lab3, which answers
// ARP for it (proxy ARP) over its own Wi-Fi link, and on this network those
// answers often never reach the bot, so the bridge looks unreachable. Once
// the bot has reached the bridge, the address it used is saved (NVS) and
// added as a static ARP entry on every later join. If the bridge then stays
// unreachable for a few minutes the pin is dropped and plain ARP takes over.

void arp_pin_apply(void);              // on joining Wi-Fi, or after the bridge URL changes
void arp_pin_result(bool reached);     // after every bridge request
bool arp_pin_set(const char *mac);     // "aa:bb:cc:dd:ee:ff" for the bridge host, from the console
void arp_pin_describe(char *out, int n);
