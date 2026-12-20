#include "portal.h"
#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "esp_http_server.h"
#include "esp_log.h"
#include "esp_system.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "lwip/sockets.h"
#include "sys/bot_config.h"

static const char *TAG = "portal";
static httpd_handle_t server;
static TaskHandle_t dns_task;
static volatile bool dns_run;
static int dns_sock = -1;
static char networks[640];   // <option> list from a scan

// ---- DNS: every A query answers 192.168.4.1 ----

static void dns_loop(void *arg)
{
    struct sockaddr_in addr = {.sin_family = AF_INET, .sin_port = htons(53),
                               .sin_addr.s_addr = htonl(INADDR_ANY)};
    dns_sock = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    if (dns_sock < 0 || bind(dns_sock, (struct sockaddr *)&addr, sizeof addr) < 0) {
        ESP_LOGE(TAG, "dns socket failed");
        if (dns_sock >= 0) close(dns_sock);
        dns_sock = -1;
        dns_task = NULL;
        vTaskDelete(NULL);
    }
    struct timeval tv = {.tv_sec = 1};
    setsockopt(dns_sock, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof tv);
    uint8_t buf[512];
    while (dns_run) {
        struct sockaddr_in from;
        socklen_t fl = sizeof from;
        int n = recvfrom(dns_sock, buf, sizeof buf - 16, 0, (struct sockaddr *)&from, &fl);
        if (n < 12) continue;
        // Walk past the question name.
        int p = 12;
        while (p < n && buf[p]) p += buf[p] + 1;
        p += 5;   // zero byte + qtype + qclass
        if (p > n) continue;
        buf[2] = 0x81; buf[3] = 0x80;              // response, recursion available
        buf[6] = 0; buf[7] = 1;                    // one answer
        buf[8] = buf[9] = buf[10] = buf[11] = 0;
        const uint8_t ans[] = {0xC0, 0x0C, 0, 1, 0, 1, 0, 0, 0, 60, 0, 4, 192, 168, 4, 1};
        memcpy(buf + p, ans, sizeof ans);
        sendto(dns_sock, buf, p + sizeof ans, 0, (struct sockaddr *)&from, fl);
    }
    close(dns_sock);
    dns_sock = -1;
    dns_task = NULL;
    vTaskDelete(NULL);
}

// ---- the page ----

static const char PAGE_HEAD[] =
    "<!doctype html><html lang=en><head><meta charset=utf-8>"
    "<meta name=viewport content='width=device-width,initial-scale=1'>"
    "<title>Marina desk bot</title><style>"
    "body{margin:0;background:#000;color:#eee;font:17px/1.45 -apple-system,system-ui,sans-serif}"
    "main{max-width:420px;margin:0 auto;padding:28px 20px}"
    ".eyes{display:flex;gap:22px;justify-content:center;margin:8px 0 24px}"
    ".eyes i{width:46px;height:52px;border-radius:15px;display:block}"
    "h1{font-size:24px;margin:0 0 6px;text-align:center}p{color:#aaa;margin:0 0 20px;text-align:center}"
    "label{display:block;margin:16px 0 6px;font-weight:600}"
    "input{width:100%;box-sizing:border-box;padding:12px;border-radius:10px;border:1px solid #444;"
    "background:#111;color:#fff;font-size:17px}"
    "small{color:#888}button{margin-top:26px;width:100%;padding:15px;border:0;border-radius:26px;"
    "background:#ff9b3d;color:#1a0d02;font-size:18px;font-weight:700}"
    "</style></head><body><main>"
    "<div class=eyes><i style='background:#ff9b3d;box-shadow:0 0 14px #ff9b3d'></i>"
    "<i style='background:#3fa9ff;box-shadow:0 0 14px #3fa9ff'></i></div>";

static esp_err_t get_root(httpd_req_t *req)
{
    const config_t *c = config();
    httpd_resp_set_type(req, "text/html");
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");
    httpd_resp_send_chunk(req, PAGE_HEAD, HTTPD_RESP_USE_STRLEN);
    char *b = malloc(2048);
    if (!b) return httpd_resp_send_500(req);
    snprintf(b, 2048,
        "<h1>Hi, I'm Marina's desk bot</h1><p>Tell me your home Wi-Fi so I can reach her.</p>"
        "<form method=post action=/save>"
        "<label for=s>Wi-Fi name</label><input id=s name=ssid list=nets required value=\"\" autocapitalize=off>"
        "<datalist id=nets>%s</datalist>"
        "<label for=p>Wi-Fi password</label><input id=p name=pass type=password>"
        "<label for=k>Bot key</label><input id=k name=key type=password autocapitalize=off>"
        "<small>%s</small>"
        "<label for=b>Bridge</label><input id=b name=bridge value=\"%s\" autocapitalize=off>"
        "<small>Marina's bridge on lab3.</small>"
        "<button>Save and join</button></form></main></body></html>",
        networks, c->key[0] ? "One is saved already: leave it empty to keep it." :
                              "The bot-only key from the bridge's config.",
        c->bridge);
    httpd_resp_send_chunk(req, b, HTTPD_RESP_USE_STRLEN);
    free(b);
    return httpd_resp_send_chunk(req, NULL, 0);
}

static void url_decode(char *s)
{
    char *w = s;
    for (char *r = s; *r; r++) {
        if (*r == '+') *w++ = ' ';
        else if (*r == '%' && isxdigit((unsigned char)r[1]) && isxdigit((unsigned char)r[2])) {
            char h[3] = {r[1], r[2], 0};
            *w++ = (char)strtol(h, NULL, 16);
            r += 2;
        } else *w++ = *r;
    }
    *w = 0;
}

static bool field(const char *body, const char *name, char *out, size_t n)
{
    out[0] = 0;
    // Decode before checking the byte limit. A single encoded byte can
    // occupy three characters on the wire.
    char encoded[3 * 96 + 1];
    if (httpd_query_key_value(body, name, encoded, sizeof encoded) != ESP_OK) return false;
    url_decode(encoded);
    if (strlen(encoded) >= n || strpbrk(encoded, "\r\n")) return false;
    strcpy(out, encoded);
    return true;
}

static void restart_soon(void *arg)
{
    vTaskDelay(pdMS_TO_TICKS(1500));
    esp_restart();
}

static esp_err_t post_save(httpd_req_t *req)
{
    int len = req->content_len;
    if (len <= 0 || len > 1024) return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "bad form");
    char *body = calloc(1, len + 1);
    if (!body) return httpd_resp_send_500(req);
    int got = 0;
    while (got < len) {
        int r = httpd_req_recv(req, body + got, len - got);
        if (r <= 0) { free(body); return ESP_FAIL; }
        got += r;
    }
    char ssid[33], pass[65], key[96], bridge[96];
    bool valid = field(body, "ssid", ssid, sizeof ssid) &&
                 field(body, "pass", pass, sizeof pass) &&
                 field(body, "key", key, sizeof key) &&
                 field(body, "bridge", bridge, sizeof bridge);
    free(body);
    if (!valid || strpbrk(bridge, "<>\" ") ||
        (bridge[0] && strncmp(bridge, "http://", 7)))
        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Check field lengths and local http:// bridge URL");
    if (config()->key[0] && !key[0] && strcmp(bridge[0] ? bridge : CFG_DEFAULT_BRIDGE, config()->bridge))
        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Enter your bot key again to change bridge");
    if (!ssid[0]) return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Wi-Fi name needed");
    config_set_wifi(ssid, pass);
    if (key[0]) config_set_key(key);
    config_set_bridge(bridge);
    ESP_LOGI(TAG, "saved network \"%s\"%s; restarting", ssid, key[0] ? " and a new key" : "");
    httpd_resp_set_type(req, "text/html");
    httpd_resp_send_chunk(req, PAGE_HEAD, HTTPD_RESP_USE_STRLEN);
    httpd_resp_send_chunk(req, "<h1>Thanks</h1><p>I'm joining your Wi-Fi now. You can leave "
                               "this network.</p></main></body></html>", HTTPD_RESP_USE_STRLEN);
    httpd_resp_send_chunk(req, NULL, 0);
    xTaskCreate(restart_soon, "restart", 2048, NULL, 5, NULL);
    return ESP_OK;
}

// Anything else (phones probing for a captive portal) goes to the form.
static esp_err_t redirect(httpd_req_t *req)
{
    httpd_resp_set_status(req, "302 Found");
    httpd_resp_set_hdr(req, "Location", "http://192.168.4.1/");
    return httpd_resp_send(req, NULL, 0);
}

static void scan_networks(void)
{
    networks[0] = 0;
    wifi_scan_config_t sc = {.show_hidden = false};
    if (esp_wifi_scan_start(&sc, true) != ESP_OK) return;
    uint16_t n = 16;
    wifi_ap_record_t *aps = calloc(n, sizeof *aps);
    if (!aps) return;
    esp_wifi_scan_get_ap_records(&n, aps);
    size_t used = 0;
    for (int i = 0; i < n; i++) {
        const char *name = (const char *)aps[i].ssid;
        if (!name[0] || strpbrk(name, "<>\"&")) continue;
        int w = snprintf(networks + used, sizeof networks - used, "<option value=\"%s\">", name);
        if (w < 0 || used + w >= sizeof networks) break;
        used += w;
    }
    free(aps);
}

void portal_start(void)
{
    if (server) return;
    scan_networks();
    httpd_config_t cfg = HTTPD_DEFAULT_CONFIG();
    cfg.uri_match_fn = httpd_uri_match_wildcard;
    cfg.stack_size = 6144;
    cfg.max_open_sockets = 4;
    cfg.lru_purge_enable = true;
    if (httpd_start(&server, &cfg) != ESP_OK) {
        ESP_LOGE(TAG, "web server failed");
        return;
    }
    const httpd_uri_t root = {.uri = "/", .method = HTTP_GET, .handler = get_root};
    const httpd_uri_t save = {.uri = "/save", .method = HTTP_POST, .handler = post_save};
    const httpd_uri_t any = {.uri = "/*", .method = HTTP_GET, .handler = redirect};
    httpd_register_uri_handler(server, &root);
    httpd_register_uri_handler(server, &save);
    httpd_register_uri_handler(server, &any);
    dns_run = true;
    xTaskCreate(dns_loop, "dns", 3072, NULL, 4, &dns_task);
}

void portal_stop(void)
{
    dns_run = false;
    if (server) httpd_stop(server);
    server = NULL;
}
