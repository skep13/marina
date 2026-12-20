#include "bot_config.h"
#include <stdio.h>
#include <string.h>
#include "nvs.h"

static config_t c = {.bridge = CFG_DEFAULT_BRIDGE, .bright = 70, .night_bright = 8};

static void get_str(nvs_handle_t h, const char *k, char *out, size_t n)
{
    size_t len = n;
    if (nvs_get_str(h, k, out, &len) != ESP_OK) out[0] = 0;
}

void config_load(void)
{
    nvs_handle_t h;
    if (nvs_open("bot", NVS_READONLY, &h) != ESP_OK) return;
    get_str(h, "ssid", c.ssid, sizeof c.ssid);
    get_str(h, "pass", c.pass, sizeof c.pass);
    get_str(h, "key", c.key, sizeof c.key);
    get_str(h, "bridge", c.bridge, sizeof c.bridge);
    if (!c.bridge[0]) strcpy(c.bridge, CFG_DEFAULT_BRIDGE);
    uint8_t v;
    if (nvs_get_u8(h, "bright", &v) == ESP_OK && v >= 5 && v <= 100) c.bright = v;
    if (nvs_get_u8(h, "nbright", &v) == ESP_OK && v >= 5 && v <= 100) c.night_bright = v;
    size_t bl = 6;
    if (nvs_get_blob(h, "bssid", c.bssid, &bl) != ESP_OK || bl != 6) memset(c.bssid, 0, 6);
    nvs_close(h);
}

const config_t *config(void) { return &c; }

static void save(void)
{
    nvs_handle_t h;
    if (nvs_open("bot", NVS_READWRITE, &h) != ESP_OK) return;
    nvs_set_str(h, "ssid", c.ssid);
    nvs_set_str(h, "pass", c.pass);
    nvs_set_str(h, "key", c.key);
    nvs_set_str(h, "bridge", c.bridge);
    nvs_set_u8(h, "bright", c.bright);
    nvs_set_u8(h, "nbright", c.night_bright);
    nvs_set_blob(h, "bssid", c.bssid, 6);
    nvs_commit(h);
    nvs_close(h);
}

void config_set_wifi(const char *ssid, const char *pass)
{
    snprintf(c.ssid, sizeof c.ssid, "%s", ssid ? ssid : "");
    snprintf(c.pass, sizeof c.pass, "%s", pass ? pass : "");
    save();
}

void config_set_key(const char *key)
{
    snprintf(c.key, sizeof c.key, "%s", key ? key : "");
    save();
}

void config_set_bridge(const char *url)
{
    if (!url || !url[0]) url = CFG_DEFAULT_BRIDGE;
    snprintf(c.bridge, sizeof c.bridge, "%s", url);
    size_t n = strlen(c.bridge);
    while (n && c.bridge[n - 1] == '/') c.bridge[--n] = 0;
    save();
}

static int clamp(int v) { return v < 5 ? 5 : v > 100 ? 100 : v; }

void config_set_bright(int day, int night)
{
    if (day > 0) c.bright = clamp(day);
    if (night > 0) c.night_bright = clamp(night);
    save();
}

void config_forget_wifi(void)
{
    c.ssid[0] = c.pass[0] = 0;
    save();
}

void config_set_bssid(const uint8_t bssid[6])
{
    if (bssid) memcpy(c.bssid, bssid, 6);
    else memset(c.bssid, 0, 6);
    save();
}
