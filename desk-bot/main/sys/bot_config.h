#pragma once
#include <stdbool.h>
#include <stdint.h>

// Saved settings (NVS namespace "bot"). Set over the USB serial console
// (sys/console.c) or the Wi-Fi setup page (net/portal.c); nothing is
// compiled in. The Wi-Fi password and bot key are never printed back.

#define CFG_DEFAULT_BRIDGE "http://192.168.1.15:8765"

typedef struct {
    char ssid[33];
    char pass[65];
    char key[96];          // bot-only key for the bridge's /v1/bot/* routes
    char bridge[96];       // base URL, no trailing slash
    uint8_t bright;        // daytime brightness, 5..100 %
    uint8_t night_bright;  // night brightness, 5..100 %
    uint8_t bssid[6];      // join only this access point (all zero: any)
} config_t;

void config_load(void);
const config_t *config(void);
// Each saves at once. Strings are copied (and trimmed to fit).
void config_set_wifi(const char *ssid, const char *pass);
void config_set_key(const char *key);
void config_set_bridge(const char *url);   // NULL or "" -> default
void config_set_bright(int day, int night);
void config_forget_wifi(void);
void config_set_bssid(const uint8_t bssid[6]);   // NULL: any access point
