#include "arp_pin.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "esp_netif.h"
#include "lwip/etharp.h"
#include "lwip/ip4_addr.h"
#include "lwip/netif.h"
#include "lwip/tcpip.h"
#include "nvs.h"
#include "sys/bot_config.h"

#define DROP_AFTER 10            // failed requests in a row with a pin -> drop it

static const char *TAG = "arp";
static uint8_t mac[6];
static uint32_t mac_ip;        // the IP that hardware address belongs to
static bool have_mac, pinned;
static ip4_addr_t pinned_ip;
static int fails;
static bool loaded;

// The bridge's IP, if its URL uses a plain IPv4 address.
static bool bridge_ip(ip4_addr_t *ip)
{
    const char *u = config()->bridge;
    const char *p = strstr(u, "://");
    p = p ? p + 3 : u;
    char host[32];
    int n = 0;
    while (p[n] && p[n] != ':' && p[n] != '/' && n < (int)sizeof host - 1) { host[n] = p[n]; n++; }
    host[n] = 0;
    return ip4addr_aton(host, ip) == 1;
}

static void load(void)
{
    nvs_handle_t h;
    uint8_t b[10];
    size_t len = sizeof b;
    have_mac = false;
    if (nvs_open("bot", NVS_READONLY, &h) != ESP_OK) return;
    if (nvs_get_blob(h, "arpmac2", b, &len) == ESP_OK && len == 10) {
        memcpy(mac, b, 6);
        memcpy(&mac_ip, b + 6, 4);
        have_mac = true;
    }
    nvs_close(h);
}

static void save(bool keep)
{
    nvs_handle_t h;
    if (nvs_open("bot", NVS_READWRITE, &h) != ESP_OK) return;
    nvs_erase_key(h, "arpmac");          // the old form, without the IP
    if (keep) {
        uint8_t b[10];
        memcpy(b, mac, 6);
        memcpy(b + 6, &mac_ip, 4);
        nvs_set_blob(h, "arpmac2", b, 10);
    } else nvs_erase_key(h, "arpmac2");
    nvs_commit(h);
    nvs_close(h);
}

// ---- in the lwIP thread ----

typedef struct { bool add; ip4_addr_t ip; struct eth_addr eth; } job_t;

static void run_job(void *arg)
{
    job_t *j = arg;
    if (j->add) etharp_add_static_entry(&j->ip, &j->eth);
    else etharp_remove_static_entry(&j->ip);
    free(j);
}

static void post(bool add, const ip4_addr_t *ip)
{
    job_t *j = calloc(1, sizeof *j);
    if (!j) return;
    j->add = add;
    j->ip = *ip;
    memcpy(j->eth.addr, mac, 6);
    if (tcpip_callback(run_job, j) != ERR_OK) free(j);
}

typedef struct { ip4_addr_t ip; uint8_t out[6]; bool found; SemaphoreHandle_t done; } find_t;

static void run_find(void *arg)
{
    find_t *f = arg;
    struct netif *nif;
    NETIF_FOREACH(nif) {
        struct eth_addr *eth;
        const ip4_addr_t *got;
        if (etharp_find_addr(nif, &f->ip, &eth, &got) >= 0) {
            memcpy(f->out, eth->addr, 6);
            f->found = true;
            break;
        }
    }
    xSemaphoreGive(f->done);
}

// ---- api ----

void arp_pin_apply(void)
{
    if (!loaded) { load(); loaded = true; }
    ip4_addr_t ip;
    if (pinned && pinned_ip.addr) { post(false, &pinned_ip); pinned = false; }
    if (!have_mac || !bridge_ip(&ip) || ip.addr != mac_ip) return;   // learnt for another host
    post(true, &ip);
    pinned = true;
    pinned_ip = ip;
    fails = 0;
    ESP_LOGI(TAG, "pinned %s at %02x:%02x:%02x:%02x:%02x:%02x", ip4addr_ntoa(&ip),
             mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
}

void arp_pin_result(bool reached)
{
    ip4_addr_t ip;
    if (reached) {
        fails = 0;
        if (pinned || !bridge_ip(&ip)) return;
        // Reached it by plain ARP: remember the address it answered with.
        find_t f = {.ip = ip, .done = xSemaphoreCreateBinary()};
        if (!f.done) return;
        if (tcpip_callback(run_find, &f) == ERR_OK) xSemaphoreTake(f.done, pdMS_TO_TICKS(500));
        vSemaphoreDelete(f.done);
        if (!f.found) return;
        memcpy(mac, f.out, 6);
        mac_ip = ip.addr;
        have_mac = true;
        save(true);
        arp_pin_apply();
        return;
    }
    if (pinned && ++fails >= DROP_AFTER) {
        ESP_LOGW(TAG, "bridge still unreachable with the pinned address; dropping it");
        post(false, &pinned_ip);
        pinned = false;
        have_mac = false;
        save(false);
        fails = 0;
    }
}

bool arp_pin_set(const char *s)
{
    unsigned b[6];
    if (sscanf(s, "%x:%x:%x:%x:%x:%x", &b[0], &b[1], &b[2], &b[3], &b[4], &b[5]) != 6) return false;
    ip4_addr_t ip;
    if (!bridge_ip(&ip)) return false;
    for (int i = 0; i < 6; i++) mac[i] = (uint8_t)b[i];
    mac_ip = ip.addr;
    have_mac = true;
    save(true);
    arp_pin_apply();
    return true;
}

void arp_pin_describe(char *out, int n)
{
    if (!have_mac) snprintf(out, n, "none (plain ARP)");
    else snprintf(out, n, "%02x:%02x:%02x:%02x:%02x:%02x%s", mac[0], mac[1], mac[2], mac[3], mac[4],
                  mac[5], pinned ? " (pinned)" : " (saved)");
}
