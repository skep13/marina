#include "bridge.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "cJSON.h"
#include "esp_http_client.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "esp_heap_caps.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "net/arp_pin.h"
#include "net/wifi.h"
#include "sys/clock.h"
#include "sys/bot_config.h"
#include "sys/store.h"
#include "sys/util.h"

static const char *TAG = "bridge";
static TaskHandle_t task;

#define BODY_MAX 6144
static char *body;
static int body_len;

static volatile bool want_poll, want_seen;
static char answer_id[48];
static volatile int answer_ok = -1;   // -1 none pending
static int64_t last_seen_us;

// Events for the bridge, newest kept per kind.
static const char *ev_kinds[] = {"tap", "pickup", "hi", "labs"};
static const int ev_every_s[] = {60, 60, 10, 60};
#define EV_N 4
static volatile bool ev_pending[EV_N];
static int64_t ev_last_us[EV_N];
static time_t ev_at[EV_N];
static bool events_off;           // the bridge has no /v1/bot/event

static esp_err_t on_http(esp_http_client_event_t *e)
{
    if (e->event_id == HTTP_EVENT_ON_DATA && body) {
        int n = e->data_len;
        if (body_len + n > BODY_MAX - 1) n = BODY_MAX - 1 - body_len;
        if (n > 0) {
            memcpy(body + body_len, e->data, n);
            body_len += n;
        }
    }
    return ESP_OK;
}

// One request. Returns the HTTP status, or -1 when the bridge didn't answer.
static int request(const char *path, const char *post_json)
{
    const config_t *c = config();
    char url[160], auth[112];
    snprintf(url, sizeof url, "%s%s", c->bridge, path);
    snprintf(auth, sizeof auth, "Bearer %s", c->key);
    body_len = 0;
    esp_http_client_config_t hc = {
        .url = url, .disable_auto_redirect = true, .timeout_ms = 6000, .event_handler = on_http,
        .method = post_json ? HTTP_METHOD_POST : HTTP_METHOD_GET,
        .keep_alive_enable = true, .buffer_size = 1024,
    };
    esp_http_client_handle_t h = esp_http_client_init(&hc);
    if (!h) return -1;
    esp_http_client_set_header(h, "Authorization", auth);
    if (post_json) {
        esp_http_client_set_header(h, "Content-Type", "application/json");
        esp_http_client_set_post_field(h, post_json, strlen(post_json));
    }
    esp_err_t err = esp_http_client_perform(h);
    // A 401 without WWW-Authenticate comes back as an error, but with its status.
    int status = esp_http_client_get_status_code(h);
    if (err != ESP_OK && status < 100) status = -1;
    arp_pin_result(status > 0);
    if (err != ESP_OK) ESP_LOGD(TAG, "%s: %s", path, esp_err_to_name(err));
    esp_http_client_cleanup(h);
    body[body_len] = 0;
    return status;
}

static const char *jstr(cJSON *o, const char *k)
{
    cJSON *v = cJSON_GetObjectItemCaseSensitive(o, k);
    return cJSON_IsString(v) ? v->valuestring : NULL;
}

static double jnum(cJSON *o, const char *k, double dflt)
{
    cJSON *v = cJSON_GetObjectItemCaseSensitive(o, k);
    return cJSON_IsNumber(v) ? v->valuedouble : dflt;
}

static bot_state_t parse_state(const char *s)
{
    static const char *names[] = {"idle", "chatting", "free_time", "working",
                                  "show", "approval", "done", "night"};
    for (int i = 0; s && i < 8; i++)
        if (!strcmp(s, names[i])) return (bot_state_t)i;
    return BOT_IDLE;
}

static part_t parse_part(const char *s)
{
    if (!s) return PART_DAY;
    if (!strcmp(s, "early")) return PART_EARLY;
    if (!strcmp(s, "late")) return PART_LATE;
    if (!strcmp(s, "night")) return PART_NIGHT;
    return PART_DAY;
}

static void copy_clean(char *out, size_t n, const char *in)
{
    snprintf(out, n, "%s", in ? in : "");
    util_clean_message(out);
}

// Returns the poll interval the bridge asked for (seconds).
static int apply_status(void)
{
    cJSON *j = cJSON_Parse(body);
    if (!jstr(j, "state")) { cJSON_Delete(j); return -1; }
    store_t *s = store_lock();
    s->state = parse_state(jstr(j, "state"));
    cJSON *mood = cJSON_GetObjectItemCaseSensitive(j, "mood");
    if (cJSON_IsObject(mood)) {
        s->warmth = (float)jnum(mood, "warmth", 0.3);
        s->energy = (float)jnum(mood, "energy", 0.1);
    }
    s->part = parse_part(jstr(j, "part"));
    copy_clean(s->line, sizeof s->line, jstr(j, "line"));
    s->line_at = (long)jnum(j, "line_at", 0);
    cJSON *job = cJSON_GetObjectItemCaseSensitive(j, "job");
    if (cJSON_IsObject(job)) {
        copy_clean(s->job, sizeof s->job, jstr(job, "title"));
        s->progress = (float)jnum(job, "progress", -1);
    } else {
        s->job[0] = 0;
        s->progress = -1;
    }
    s->show = cJSON_IsTrue(cJSON_GetObjectItemCaseSensitive(j, "show"));
    cJSON *ap = cJSON_GetObjectItemCaseSensitive(j, "approval");
    if (cJSON_IsObject(ap)) {
        snprintf(s->approval_id, sizeof s->approval_id, "%s", jstr(ap, "id") ? jstr(ap, "id") : "");
        copy_clean(s->approval_text, sizeof s->approval_text, jstr(ap, "text"));
    } else {
        s->approval_id[0] = s->approval_text[0] = 0;
    }
    s->lab_count = 0;
    cJSON *labs = cJSON_GetObjectItemCaseSensitive(j, "labs"), *l;
    cJSON_ArrayForEach(l, labs) {
        if (s->lab_count >= LABS_MAX) break;
        lab_t *L = &s->labs[s->lab_count++];
        snprintf(L->name, sizeof L->name, "%s", jstr(l, "name") ? jstr(l, "name") : "?");
        cJSON *up = cJSON_GetObjectItemCaseSensitive(l, "up");
        L->up = cJSON_IsBool(up) ? cJSON_IsTrue(up) : -1;
        L->temp = (float)jnum(l, "temp", NAN);
        L->load = (float)jnum(l, "load", NAN);
    }
    snprintf(s->model, sizeof s->model, "%s", jstr(j, "model") ? jstr(j, "model") : "");
    cJSON *rp = cJSON_GetObjectItemCaseSensitive(j, "reply");
    if (cJSON_IsObject(rp) && jstr(rp, "text")) {
        copy_clean(s->reply, sizeof s->reply, jstr(rp, "text"));
        s->reply_at = (long)jnum(rp, "at", 0);
        snprintf(s->reply_look, sizeof s->reply_look, "%s", jstr(rp, "look") ? jstr(rp, "look") : "");
        snprintf(s->reply_act, sizeof s->reply_act, "%s", jstr(rp, "act") ? jstr(rp, "act") : "");
    } else {
        s->reply_look[0] = s->reply_act[0] = 0;
        s->reply[0] = 0;
        s->reply_at = 0;
    }
    cJSON *f = cJSON_GetObjectItemCaseSensitive(j, "face");
    if (cJSON_IsObject(f) && jstr(f, "id")) {
        snprintf(s->face_id, sizeof s->face_id, "%s", jstr(f, "id"));
        snprintf(s->face_look, sizeof s->face_look, "%s", jstr(f, "look") ? jstr(f, "look") : "");
        snprintf(s->face_act, sizeof s->face_act, "%s", jstr(f, "act") ? jstr(f, "act") : "");
        copy_clean(s->face_line, sizeof s->face_line, jstr(f, "line"));
        time_t now = time(NULL);
        double until = jnum(f, "until", 0);
        if (until <= 0) until = now + 120;
        if (until > now + 1800) until = now + 1800;
        s->face_until = (time_t)until;
    } else {
        s->face_id[0] = s->face_look[0] = s->face_act[0] = s->face_line[0] = 0;
        s->face_until = 0;
    }
    s->bridge_ok = true;
    s->have_status = true;
    s->bridge_error[0] = 0;
    s->bridge_at = (time_t)(esp_timer_get_time() / 1000000);
    store_unlock(true);

    // No NTP yet: take the bridge's clock if ours is far off.
    double at = jnum(j, "at", 0);
    if (at > 1.7e9 && !clock_is_set()) clock_set_utc((time_t)at, "bridge");
    int poll = (int)jnum(j, "poll", 5);
    cJSON_Delete(j);
    return poll;
}

static void fail(const char *why)
{
    store_t *s = store_lock();
    bool changed = s->bridge_ok || strcmp(s->bridge_error, why);
    s->bridge_ok = false;
    snprintf(s->bridge_error, sizeof s->bridge_error, "%s", why);
    store_unlock(changed);
}

static void loop(void *arg)
{

    int fails = 0;
    for (;;) {
        int wait = 5;
        if (!wifi_is_up()) {
            wait = 2;
        } else if (!config()->key[0]) {
            fail("no bot key saved");
            wait = 10;
        } else {
            if (answer_ok >= 0) {
                char js[96];
                snprintf(js, sizeof js, "{\"id\":\"%s\",\"ok\":%s}", answer_id, answer_ok ? "true" : "false");
                answer_ok = -1;
                int st = request("/v1/bot/answer", js);
                store_t *result = store_lock();
                result->answer_status = st;
                result->can_answer = st == 403 ? 0 : -1;
                store_unlock(true);
            }
            if (want_seen) {
                want_seen = false;
                ESP_LOGI(TAG, "seen -> %d", request("/v1/bot/seen", "{}"));
            }
            for (int i = 0; i < EV_N && !events_off; i++) {
                if (!ev_pending[i]) continue;
                ev_pending[i] = false;
                char js[64];
                snprintf(js, sizeof js, "{\"kind\":\"%s\",\"at\":%lld}", ev_kinds[i], (long long)ev_at[i]);
                int es = request("/v1/bot/event", js);
                ESP_LOGI(TAG, "event %s -> %d", ev_kinds[i], es);
                if (es == 404) events_off = true;
            }
            int st = request("/v1/bot/status", NULL);
            if (st == 200) {
                if (fails) ESP_LOGI(TAG, "bridge answering again");
                fails = 0;
                int poll = apply_status();
                if (poll < 0) fail("bad answer");
                else wait = poll < 2 ? 2 : poll > 60 ? 60 : poll;
            } else {
                char why[48];
                if (st == 401) snprintf(why, sizeof why, "the bridge refused the bot key");
                else if (st < 0) snprintf(why, sizeof why, "can't reach the bridge");
                else snprintf(why, sizeof why, "bridge said %d", st);
                if (!fails++) ESP_LOGW(TAG, "%s (%s)", why, config()->bridge);
                fail(why);
                wait = fails < 3 ? 5 : 15;
            }
        }
        ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(wait * 1000));
    }
}

void bridge_start(void)
{
    body = heap_caps_malloc(BODY_MAX, MALLOC_CAP_SPIRAM);
    if (!body) { fail("no memory for bridge"); return; }
    xTaskCreatePinnedToCore(loop, "bridge", 8192, NULL, 3, &task, 0);
}

void bridge_poll_now(void) { if (task) xTaskNotifyGive(task); }

void bridge_answer(const char *id, bool ok)
{
    snprintf(answer_id, sizeof answer_id, "%s", id);
    for (char *p = answer_id; *p; p++) if (*p == '"' || *p == '\\') *p = '_';
    store_t *s = store_lock();
    s->answer_status = 0;
    store_unlock(true);
    answer_ok = ok;
    bridge_poll_now();
}

void bridge_seen(void)
{
    int64_t now = esp_timer_get_time();
    if (last_seen_us && now - last_seen_us < 60 * 1000000LL) return;
    last_seen_us = now;
    want_seen = true;
    bridge_poll_now();
}

void bridge_event(const char *kind)
{
    if (events_off) return;
    int64_t now = esp_timer_get_time();
    for (int i = 0; i < EV_N; i++) {
        if (strcmp(kind, ev_kinds[i])) continue;
        if (ev_last_us[i] && now - ev_last_us[i] < ev_every_s[i] * 1000000LL) return;
        ev_last_us[i] = now;
        ev_at[i] = time(NULL);
        ev_pending[i] = true;
        bridge_poll_now();
        return;
    }
}
