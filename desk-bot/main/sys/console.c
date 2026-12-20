#include "console.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "driver/usb_serial_jtag.h"
#include "driver/usb_serial_jtag_vfs.h"
#include "esp_heap_caps.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "net/arp_pin.h"
#include "net/bridge.h"
#include "net/wifi.h"
#include "sys/clock.h"
#include "sys/bot_config.h"
#include "sys/store.h"

// Split a line into up to `max` words; "double quotes" keep spaces.
static int split(char *line, char **argv, int max)
{
    int n = 0;
    char *p = line;
    while (*p && n < max) {
        while (*p == ' ') p++;
        if (!*p) break;
        if (*p == '"') {
            argv[n++] = ++p;
            while (*p && *p != '"') p++;
        } else {
            argv[n++] = p;
            while (*p && *p != ' ') p++;
        }
        if (*p) *p++ = 0;
    }
    return n;
}

static const char *net_name(net_state_t n)
{
    switch (n) {
    case NET_UP: return "on Wi-Fi";
    case NET_CONNECTING: return "joining Wi-Fi";
    case NET_SETUP: return "setup network open";
    default: return "off";
    }
}

static void status(void)
{
    store_t s;
    store_copy(&s);
    const config_t *c = config();
    time_t now = time(NULL);
    char when[32];
    strftime(when, sizeof when, "%Y-%m-%d %H:%M:%S", localtime(&now));
    printf("network: %s%s%s (saved: %s)\n", net_name(s.net), s.ip[0] ? " as " : "", s.ip,
           c->ssid[0] ? c->ssid : "none");
    printf("bridge:  %s, key %s, %s\n", c->bridge, c->key[0] ? "saved" : "NOT saved",
           s.bridge_ok ? "answering" : (s.bridge_error[0] ? s.bridge_error : "not tried yet"));
    char pin[48];
    arp_pin_describe(pin, sizeof pin);
    printf("arp pin: %s\n", pin);
    printf("marina:  state %d, warmth %.2f, energy %.2f, labs %d, model %s\n",
           s.state, s.warmth, s.energy, s.lab_count, s.model[0] ? s.model : "-");
    printf("clock:   %s (%s)\n", when, clock_source());
    printf("memory:  internal %u free, psram %u free\n",
           (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
           (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
    fflush(stdout);
}

static void run(char *line)
{
    char *argv[4];
    int argc = split(line, argv, 4);
    if (!argc) return;
    const char *cmd = argv[0];
    if (!strcmp(cmd, "wifi") && argc >= 2) {
        config_set_wifi(argv[1], argc >= 3 ? argv[2] : "");
        printf("saved network \"%s\"; joining\n", argv[1]);
        wifi_rejoin();
    } else if (!strcmp(cmd, "key") && argc >= 2) {
        config_set_key(argv[1]);
        printf("bot key saved\n");
        bridge_poll_now();
    } else if (!strcmp(cmd, "bridge")) {
        config_set_bridge(argc >= 2 ? argv[1] : NULL);
        printf("bridge: %s\n", config()->bridge);
        arp_pin_apply();
        bridge_poll_now();
    } else if (!strcmp(cmd, "bright") && argc >= 2) {
        config_set_bright(atoi(argv[1]), argc >= 3 ? atoi(argv[2]) : 0);
        printf("brightness %d%%, night %d%%\n", config()->bright, config()->night_bright);
    } else if (!strcmp(cmd, "pin") && argc >= 2) {
        printf(arp_pin_set(argv[1]) ? "pinned the bridge's address\n" : "use: pin aa:bb:cc:dd:ee:ff\n");
    } else if (!strcmp(cmd, "ap")) {
        unsigned b[6];
        if (argc >= 2 && sscanf(argv[1], "%x:%x:%x:%x:%x:%x", &b[0], &b[1], &b[2], &b[3], &b[4], &b[5]) == 6) {
            uint8_t m[6];
            for (int i = 0; i < 6; i++) m[i] = (uint8_t)b[i];
            config_set_bssid(m);
            printf("joining only that access point\n");
        } else {
            config_set_bssid(NULL);
            printf("any access point\n");
        }
        wifi_rejoin();
    } else if (!strcmp(cmd, "setup")) {
        wifi_open_setup();
        printf("setup network open\n");
    } else if (!strcmp(cmd, "forget")) {
        config_forget_wifi();
        printf("network forgotten; restart to open setup\n");
    } else if (!strcmp(cmd, "status")) {
        status();
    } else if (!strcmp(cmd, "T") && argc >= 2) {
        long long secs = atoll(argv[1]);
        if (secs > 1700000000LL) clock_set_utc((time_t)secs, "Mac");
    } else if (!strcmp(cmd, "restart")) {
        esp_restart();
    } else {
        printf("commands: wifi \"name\" \"password\" | key <key> | bridge <url> | "
               "bright <day> [night] | pin <mac> | ap [bssid] | setup | forget | status | restart\n");
    }
    fflush(stdout);
}

static void loop(void *arg)
{
    char line[200];
    size_t n = 0;
    for (;;) {
        uint8_t c;
        if (usb_serial_jtag_read_bytes(&c, 1, portMAX_DELAY) != 1) continue;
        if (c == '\r' || c == '\n') {
            line[n] = 0;
            if (n) run(line);
            n = 0;
        } else if (n < sizeof line - 1) {
            line[n++] = c;
        }
    }
}

void console_start(void)
{
    usb_serial_jtag_driver_config_t cfg = USB_SERIAL_JTAG_DRIVER_CONFIG_DEFAULT();
    if (usb_serial_jtag_driver_install(&cfg) == ESP_OK) {
        usb_serial_jtag_vfs_use_driver();
        xTaskCreatePinnedToCore(loop, "console", 4096, NULL, 2, NULL, 0);
    }
}
