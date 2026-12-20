#include "wifi.h"
#include <stdio.h>
#include <stdatomic.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include <string.h>
#include "esp_event.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_netif_sntp.h"
#include "esp_random.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "net/arp_pin.h"
#include "net/portal.h"
#include "sys/clock.h"
#include "sys/bot_config.h"
#include "sys/store.h"

#define SETUP_SSID      "Marina-setup"
#define SETUP_AFTER_US  (60 * 1000000LL)   // can't join this long: open setup too

static const char *TAG = "wifi";
static esp_timer_handle_t retry_timer, setup_timer;
static atomic_bool up, setup_on, opening;
static bool sntp_started;
static int failures;

static void set_net(net_state_t st, const char *ip)
{
    store_t *s = store_lock();
    s->net = st;
    snprintf(s->ip, sizeof s->ip, "%s", ip ? ip : "");
    s->have_wifi = config()->ssid[0] != 0;
    s->have_key = config()->key[0] != 0;
    store_unlock(true);
}

static void connect_sta(void)
{
    const config_t *c = config();
    if (!c->ssid[0] || up || opening) return;
    wifi_config_t wc = {0};
    memcpy(wc.sta.ssid, c->ssid, strlen(c->ssid));
    memcpy(wc.sta.password, c->pass, strlen(c->pass));
    wc.sta.threshold.authmode = c->pass[0] ? WIFI_AUTH_WPA_PSK : WIFI_AUTH_OPEN;
    wc.sta.pmf_cfg.capable = true;
    // Strongest access point of the network, unless one is pinned (`ap` on the
    // console): frames from lab3's mesh disc didn't reach the bot on the hub.
    wc.sta.scan_method = WIFI_ALL_CHANNEL_SCAN;
    wc.sta.sort_method = WIFI_CONNECT_AP_BY_SIGNAL;
    static const uint8_t none[6] = {0};
    // After 4 misses in a row the pinned access point is ignored until the next join.
    if (memcmp(c->bssid, none, 6) && failures < 4) {
        wc.sta.bssid_set = true;
        memcpy(wc.sta.bssid, c->bssid, 6);
    }
    esp_wifi_set_config(WIFI_IF_STA, &wc);
    esp_wifi_connect();
    if (!setup_on) set_net(NET_CONNECTING, NULL);
}

static void open_setup(bool manual);
static void on_retry(void *arg) { connect_sta(); }
static void on_setup_timer(void *arg)
{
    if (!up) {
        ESP_LOGW(TAG, "can't join \"%s\"; opening the setup network as well", config()->ssid);
        open_setup(false);
    }
}

static void on_time(struct timeval *tv) { clock_set_utc(tv->tv_sec, "NTP"); }

static void on_event(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
        connect_sta();
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        wifi_event_sta_disconnected_t *d = data;
        if (up) ESP_LOGW(TAG, "lost the network (reason %d)", d->reason);
        if (up && !setup_on && !esp_timer_is_active(setup_timer))
            esp_timer_start_once(setup_timer, SETUP_AFTER_US);
        up = false;
        if (opening || !config()->ssid[0]) return;
        failures++;
        int secs = failures < 3 ? 2 : failures < 6 ? 5 : failures < 10 ? 15 : 30;
        if (!setup_on) set_net(NET_CONNECTING, NULL);
        esp_timer_stop(retry_timer);
        esp_timer_start_once(retry_timer, (uint64_t)secs * 1000000);
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        if (opening) return;
        esp_timer_stop(retry_timer);
        ip_event_got_ip_t *e = data;
        char ip[16];
        snprintf(ip, sizeof ip, IPSTR, IP2STR(&e->ip_info.ip));
        wifi_ap_record_t ap;
        if (esp_wifi_sta_get_ap_info(&ap) == ESP_OK)
            ESP_LOGI(TAG, "on \"%s\" as %s via %02x:%02x:%02x:%02x:%02x:%02x (%d dBm)", config()->ssid, ip,
                     ap.bssid[0], ap.bssid[1], ap.bssid[2], ap.bssid[3], ap.bssid[4], ap.bssid[5], ap.rssi);
        up = true;
        failures = 0;
        esp_timer_stop(setup_timer);
        if (setup_on) {          // the home network came back: close setup
            portal_stop();
            esp_wifi_set_mode(WIFI_MODE_STA);
            setup_on = false;
        }
        set_net(NET_UP, ip);
        arp_pin_apply();
        if (!sntp_started) {
            esp_sntp_config_t sc = ESP_NETIF_SNTP_DEFAULT_CONFIG("pool.ntp.org");
            sc.sync_cb = on_time;
            esp_netif_sntp_init(&sc);
            sntp_started = true;
        }
    }
}

// A scan can take seconds. Never block LVGL or the ESP timer task.
static bool open_manual;   // opened by hand (long press, console): give the phone time

static void open_task(void *unused)
{
    esp_timer_stop(retry_timer);
    esp_timer_stop(setup_timer);
    up = false;
    esp_wifi_disconnect();
    char pass[16];
    snprintf(pass, sizeof pass, "%08lu", (unsigned long)(esp_random() % 100000000UL));
    wifi_config_t ap = {0};
    snprintf((char *)ap.ap.ssid, sizeof ap.ap.ssid, "%s", SETUP_SSID);
    ap.ap.ssid_len = strlen(SETUP_SSID);
    snprintf((char *)ap.ap.password, sizeof ap.ap.password, "%s", pass);
    ap.ap.authmode = WIFI_AUTH_WPA2_PSK;
    ap.ap.max_connection = 2;
    ap.ap.channel = 6;
    esp_wifi_set_mode(WIFI_MODE_APSTA);
    esp_wifi_set_config(WIFI_IF_AP, &ap);
    setup_on = true;


    store_t *s = store_lock();
    s->net = NET_SETUP;
    snprintf(s->setup_ssid, sizeof s->setup_ssid, "%s", SETUP_SSID);
    snprintf(s->setup_pass, sizeof s->setup_pass, "%s", pass);
    store_unlock(true);
    portal_start();
    opening = false;
    // Rejoin home after a minute when setup opened because home was missing (it
    // closes again once home is back); after ten when someone opened it on purpose.
    if (config()->ssid[0]) esp_timer_start_once(retry_timer, open_manual ? 600000000ULL : 60000000ULL);
    ESP_LOGI(TAG, "setup network \"%s\" is up (password on the screen)", SETUP_SSID);
    vTaskDelete(NULL);
}

static void open_setup(bool manual)
{
    if (setup_on || atomic_exchange(&opening, true)) return;
    open_manual = manual;
    if (xTaskCreate(open_task, "setup", 6144, NULL, 4, NULL) != pdPASS)
        opening = false;
}

void wifi_open_setup(void) { open_setup(true); }

void wifi_rejoin(void)
{
    failures = 0;
    esp_wifi_disconnect();
    esp_wifi_set_mode(setup_on ? WIFI_MODE_APSTA : WIFI_MODE_STA);
    connect_sta();
    esp_timer_stop(setup_timer);
    esp_timer_start_once(setup_timer, SETUP_AFTER_US);
}

bool wifi_is_up(void) { return up; }

void wifi_start(void)
{
    ESP_ERROR_CHECK(esp_netif_init());
    esp_netif_create_default_wifi_sta();
    esp_netif_create_default_wifi_ap();
    wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&cfg));
    esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, on_event, NULL);
    esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, on_event, NULL);
    esp_wifi_set_storage(WIFI_STORAGE_RAM);   // our own NVS keeps the network

    const esp_timer_create_args_t r = {.callback = on_retry, .name = "wifi retry"};
    const esp_timer_create_args_t t = {.callback = on_setup_timer, .name = "wifi setup"};
    esp_timer_create(&r, &retry_timer);
    esp_timer_create(&t, &setup_timer);

    esp_netif_set_hostname(esp_netif_get_handle_from_ifkey("WIFI_STA_DEF"), "marina-bot");
    set_net(NET_OFF, NULL);
    if (config()->ssid[0]) {
        esp_wifi_set_mode(WIFI_MODE_STA);
        ESP_ERROR_CHECK(esp_wifi_start());
        // USB-powered: no power save. With it on, the radio dozed through lab3's
        // late proxy-ARP replies for ct110 (192.168.1.15) and the bridge never answered.
        esp_wifi_set_ps(WIFI_PS_NONE);
        esp_timer_start_once(setup_timer, SETUP_AFTER_US);
    } else {
        esp_wifi_set_mode(WIFI_MODE_STA);
        ESP_ERROR_CHECK(esp_wifi_start());
        open_setup(false);
    }
}
