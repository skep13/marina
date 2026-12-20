#include "ui.h"
#include <ctype.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include "board/button.h"
#include "board/display.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "face.h"
#include "lvgl.h"
#include "net/bridge.h"
#include "net/wifi.h"
#include "sys/bot_config.h"
#include "sys/store.h"

static const char *TAG = "ui";

#define TICK_MS          50
#define LINE_MS          9000      // her line stays this long, plus a bit per character
#define JOB_MS           20000
#define SHOW_EAGER_MS    (10 * 60 * 1000)   // eager about a new thing this long, unless you've seen it
#define SHOW_REMIND_MS   (30 * 60 * 1000)   // then a brief reminder about this often
#define WORRY_MS         90000     // worried look after a node drops
#define WAKE_MS          20000     // brighter / drowsy after a touch at night
#define LABS_BACK_MS     60000     // homelab view returns to her face

#define C_ORANGE lv_color_hex(0xff9b3d)
#define C_BLUE   lv_color_hex(0x3fa9ff)
#define C_TEXT   lv_color_hex(0xffffff)
#define C_DIM    lv_color_hex(0x9a9a9a)
#define C_JOB    lv_color_hex(0x8fb0ff)
#define C_UP     lv_color_hex(0x4fd18b)
#define C_DOWN   lv_color_hex(0xff5c5c)

extern const uint8_t serif_start[]    asm("_binary_SourceSerif4_Regular_ttf_start");
extern const uint8_t serif_end[]      asm("_binary_SourceSerif4_Regular_ttf_end");
extern const uint8_t serif_it_start[] asm("_binary_SourceSerif4_It_ttf_start");
extern const uint8_t serif_it_end[]   asm("_binary_SourceSerif4_It_ttf_end");

static lv_font_t *f_serif, *f_italic, *f_lab, *f_small;

static store_t S;
static uint32_t seen_version = UINT32_MAX;

static lv_obj_t *tv, *tile_face, *tile_labs;
static lv_obj_t *line_lbl, *job_lbl, *ring, *ask_lbl, *btn_row, *btn_stop, *btn_ok;
static lv_obj_t *chip, *chip_lbl, *clock_lbl, *setup_title, *setup_hint;
static lv_obj_t *lab_dot[LABS_MAX], *lab_name[LABS_MAX], *lab_temp[LABS_MAX], *lab_bar[LABS_MAX];
static lv_obj_t *lab_row[LABS_MAX], *model_lbl, *labs_note;

static int64_t line_until, job_until, worry_until, woke_at, labs_since;
static long shown_line_at = -1;
// Her replies, and what you just did (a hello), shown in the same place.
static long shown_reply_at = -1;
static int64_t reply_until, you_until;
static int reply_expr = -1;          // the feeling of her last reply, held a while
static int64_t reply_expr_until;
#define REPLY_LOOK_MS    30000     // her reply's look stays this long after the text goes

// When the bridge doesn't say how a reply feels, a rough guess from the words.
static bool has(const char *t, const char *const *words)
{
    for (; *words; words++)
        if (strstr(t, *words)) return true;
    return false;
}

static int guess_look(const char *text)
{
    char t[200];
    size_t n = 0;
    for (; text[n] && n < sizeof t - 1; n++) t[n] = (char)tolower((unsigned char)text[n]);
    t[n] = 0;
    static const char *const sad[] = {"sorry", "sad", "unfortunately", "rough day", "that's hard", "miss you",
                                      "lonely", "\xf0\x9f\x98\xa2", "\xf0\x9f\x98\x94", NULL};
    static const char *const worried[] = {"oh no", "worried", "careful", "are you ok", "are you okay",
                                          "hope you're", "be safe", "uh oh", NULL};
    static const char *const sleepy[] = {"tired", "sleepy", "yawn", " bed", "goodnight", "good night", NULL};
    static const char *const shy[] = {"blush", "flatter", "stop it", "you're sweet", "\xf0\x9f\x98\x8a",
                                      "\xf0\x9f\xa5\xb0", NULL};
    static const char *const fond[] = {"thank", "aww", "love you", "\xe2\x9d\xa4", "<3", "glad you",
                                       "proud of you", NULL};
    static const char *const happy[] = {"haha", "hehe", "lol", "yay", "love it", "amazing", "great", "nice!",
                                        "brilliant", "\xf0\x9f\x98\x82", "\xf0\x9f\x98\x84", NULL};
    static const char *const surprised[] = {"wow", "whoa", "no way", "really!", "wait,", "what?!", NULL};
    static const char *const sceptic[] = {"hmm", "not sure", "are you sure", "really?", "i doubt", "suspicious",
                                          NULL};
    if (has(t, worried)) return EXP_WORRIED;
    if (has(t, sad)) return EXP_SAD;
    if (has(t, sleepy)) return EXP_DROWSY;
    if (has(t, shy)) return EXP_SHY;
    if (has(t, surprised)) return EXP_SURPRISED;
    if (has(t, happy)) return EXP_DONE;
    if (has(t, fond)) return EXP_FOND;
    if (has(t, sceptic)) return EXP_SCEPTICAL;
    size_t len = strlen(t);
    while (len && (t[len - 1] == ' ' || t[len - 1] == '.')) len--;
    if (len && t[len - 1] == '?') return EXP_CURIOUS;
    if (strchr(t, '!')) return EXP_SHOW;
    return EXP_CHAT;
}
#define REPLY_AGAIN_S    600       // a tap shows her last reply again this long after it came
// Something she made waits until it's opened in chat, which can be hours.
// The bot is eager about it for a while, then calm with a reminder now and then.
static long show_key = -1, show_seen_key = -1;     // the item (its line_at)
static int64_t show_since, show_remind_at;
static char shown_job[72];
static int8_t lab_was_up[LABS_MAX] = {-1, -1, -1, -1};
static char answered_id[48];
static volatile bool moved_flag;
static int cur_bright = -1;

static int64_t now_ms(void) { return esp_timer_get_time() / 1000; }

// ---- helpers ----

static lv_obj_t *label(lv_obj_t *parent, const lv_font_t *font, lv_color_t color)
{
    lv_obj_t *l = lv_label_create(parent);
    lv_obj_set_style_text_font(l, font ? font : &lv_font_montserrat_24, 0);
    lv_obj_set_style_text_color(l, color, 0);
    lv_label_set_text(l, "");
    return l;
}

static void set_text(lv_obj_t *l, const char *t)
{
    if (strcmp(lv_label_get_text(l), t)) lv_label_set_text(l, t);
}

static void fade_cb(void *o, int32_t v) { lv_obj_set_style_opa(o, (lv_opa_t)v, 0); }

// Fade an object in or out; it is hidden once fully faded. The wanted state
// is kept in the object's user data (1 hidden, 2 shown) so a call every tick
// doesn't restart the fade.
static void show(lv_obj_t *o, bool on)
{
    intptr_t want = on ? 2 : 1;
    intptr_t was = (intptr_t)lv_obj_get_user_data(o);
    if (was == want) return;
    if (!was && !on && lv_obj_is_hidden(o)) {
        lv_obj_set_user_data(o, (void *)want);
        return;
    }
    lv_obj_set_user_data(o, (void *)want);
    lv_anim_delete(o, fade_cb);
    lv_opa_t opa = lv_obj_is_hidden(o) ? 0 : lv_obj_get_style_opa(o, 0);
    if (on) lv_obj_set_hidden(o, false);
    lv_anim_t a;
    lv_anim_init(&a);
    lv_anim_set_var(&a, o);
    lv_anim_set_exec_cb(&a, fade_cb);
    lv_anim_set_duration(&a, on ? 350 : 600);
    lv_anim_set_values(&a, opa, on ? LV_OPA_COVER : 0);
    lv_anim_start(&a);
}

static void hide_faded(lv_obj_t *o)
{
    if ((intptr_t)lv_obj_get_user_data(o) == 1 && lv_obj_get_style_opa(o, 0) == 0)
        lv_obj_set_hidden(o, true);
}

// poke: a tap or pick-up (she looks at you). Only a tap brings her line back:
// a nudge or a pick-up shouldn't make her repeat herself.
static void touch_wake(bool poke, bool tap)
{
    woke_at = now_ms();
    if (poke) face_poke();
    if (S.show) {
        ESP_LOGI("ui", "seen (%s)", poke ? "tap or pick-up" : "button");
        bridge_seen();
        show_seen_key = S.line_at;     // you've seen it here: no more bouncing about it
    }
    // Bring the line or the job back for another look.
    if (tap && S.state != BOT_APPROVAL) {
        if (S.reply[0] && S.reply_at && time(NULL) - S.reply_at < REPLY_AGAIN_S)
            reply_until = now_ms() + LINE_MS + 50 * (int)strlen(S.reply);
        else if (S.line[0]) line_until = now_ms() + LINE_MS;
    }
    if (S.job[0]) job_until = now_ms() + JOB_MS;
}

// ---- events ----

static void on_face_click(lv_event_t *e)
{
    touch_wake(true, true);
    bridge_event("tap");
}

// Double tap: you said hi. She hops, and the bridge tells her.
static void on_face_double(lv_event_t *e)
{
    face_do_act(face_act_by_name("hop"));
    bridge_event("hi");
    you_until = now_ms() + 3500;      // "You said hi." until her answer comes
    reply_until = 0;
}

static void on_answer(lv_event_t *e)
{
    bool ok = lv_event_get_user_data(e) != NULL;
    if (!S.approval_id[0] || !S.bridge_ok || S.net != NET_UP || S.can_answer == 0) return;
    snprintf(answered_id, sizeof answered_id, "%s", S.approval_id);
    bridge_answer(S.approval_id, ok);
    lv_obj_set_hidden(btn_row, true);
    set_text(ask_lbl, "Sending…");
    face_poke();
}

static void on_tile(lv_event_t *e)
{
    bool labs = lv_tileview_get_tile_active(tv) == tile_labs;
    face_pause(labs);
    labs_since = labs ? now_ms() : 0;
    if (labs) bridge_event("labs");
}

// The IMU settles for a few seconds after boot: moves then aren't someone
// picking her up (and mustn't mark a show item as seen).
void ui_moved(void)
{
    if (esp_timer_get_time() > 6 * 1000000LL) moved_flag = true;
}

// ---- building ----

static lv_obj_t *button(lv_obj_t *parent, const char *text, bool primary)
{
    lv_obj_t *b = lv_button_create(parent);
    lv_obj_set_size(b, 188, 68);
    lv_obj_set_style_radius(b, 34, 0);
    lv_obj_set_style_shadow_width(b, 0, 0);
    lv_obj_set_style_bg_color(b, primary ? C_ORANGE : lv_color_black(), 0);
    lv_obj_set_style_bg_opa(b, LV_OPA_COVER, 0);
    lv_obj_set_style_border_width(b, primary ? 0 : 2, 0);
    lv_obj_set_style_border_color(b, lv_color_hex(0x5a5a5a), 0);
    lv_obj_t *l = label(b, &lv_font_montserrat_24, primary ? lv_color_hex(0x1a0d02) : C_TEXT);
    lv_label_set_text(l, text);
    lv_obj_center(l);
    return b;
}

static void build_face(void)
{
    lv_obj_t *t = tile_face;
    lv_obj_set_clickable(t, true);
    lv_obj_add_event_cb(t, on_face_click, LV_EVENT_SHORT_CLICKED, NULL);
    lv_obj_add_event_cb(t, on_face_double, LV_EVENT_DOUBLE_CLICKED, NULL);

    ring = lv_arc_create(t);
    lv_obj_set_size(ring, 452, 452);
    lv_obj_center(ring);
    lv_arc_set_bg_angles(ring, 0, 360);
    lv_arc_set_range(ring, 0, 1000);
    lv_obj_remove_style(ring, NULL, LV_PART_KNOB);
    lv_obj_set_clickable(ring, false);
    lv_obj_set_style_arc_width(ring, 3, LV_PART_MAIN);
    lv_obj_set_style_arc_color(ring, lv_color_hex(0x16203a), LV_PART_MAIN);
    lv_obj_set_style_arc_width(ring, 3, LV_PART_INDICATOR);
    lv_obj_set_style_arc_color(ring, lv_color_hex(0x5b8cff), LV_PART_INDICATOR);
    lv_obj_set_style_arc_opa(ring, LV_OPA_70, LV_PART_INDICATOR);
    lv_obj_set_hidden(ring, true);

    face_create(t);

    line_lbl = label(t, f_italic, lv_color_hex(0xdcdcdc));
    lv_obj_set_width(line_lbl, 392);
    lv_label_set_long_mode(line_lbl, LV_LABEL_LONG_WRAP);
    lv_obj_set_style_text_align(line_lbl, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_set_pos(line_lbl, 44, 318);
    lv_obj_set_hidden(line_lbl, true);

    job_lbl = label(t, &lv_font_montserrat_20, C_JOB);
    lv_obj_set_width(job_lbl, 400);
    lv_label_set_long_mode(job_lbl, LV_LABEL_LONG_DOT);
    lv_obj_set_style_text_align(job_lbl, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_set_pos(job_lbl, 40, 332);
    lv_obj_set_hidden(job_lbl, true);

    ask_lbl = label(t, f_serif, C_TEXT);
    lv_obj_set_width(ask_lbl, 392);
    lv_label_set_long_mode(ask_lbl, LV_LABEL_LONG_WRAP);
    lv_obj_set_style_text_align(ask_lbl, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_set_pos(ask_lbl, 44, 296);
    lv_obj_set_hidden(ask_lbl, true);

    btn_row = lv_obj_create(t);
    lv_obj_remove_style_all(btn_row);
    lv_obj_set_size(btn_row, 392, 68);
    lv_obj_set_pos(btn_row, 44, 372);
    lv_obj_set_flex_flow(btn_row, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(btn_row, LV_FLEX_ALIGN_SPACE_BETWEEN, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    btn_stop = button(btn_row, "Stop", false);
    btn_ok = button(btn_row, "Hold " LV_SYMBOL_OK, true);
    lv_obj_add_event_cb(btn_stop, on_answer, LV_EVENT_CLICKED, NULL);
    // Approve needs a hold (LVGL long press, 600 ms): a stray touch can't approve.
    lv_obj_add_event_cb(btn_ok, on_answer, LV_EVENT_LONG_PRESSED, (void *)1);
    lv_obj_set_hidden(btn_row, true);

    chip = lv_obj_create(t);
    lv_obj_remove_style_all(chip);
    lv_obj_set_size(chip, LV_SIZE_CONTENT, 44);
    lv_obj_set_style_bg_color(chip, lv_color_hex(0x1a0b0b), 0);
    lv_obj_set_style_bg_opa(chip, LV_OPA_COVER, 0);
    lv_obj_set_style_radius(chip, 22, 0);
    lv_obj_set_style_pad_hor(chip, 18, 0);
    lv_obj_set_style_pad_column(chip, 10, 0);
    lv_obj_set_flex_flow(chip, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(chip, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    lv_obj_t *dot = lv_obj_create(chip);
    lv_obj_remove_style_all(dot);
    lv_obj_set_size(dot, 12, 12);
    lv_obj_set_style_radius(dot, 6, 0);
    lv_obj_set_style_bg_color(dot, C_DOWN, 0);
    lv_obj_set_style_bg_opa(dot, LV_OPA_COVER, 0);
    chip_lbl = label(chip, &lv_font_montserrat_20, lv_color_hex(0xffb3b3));
    lv_obj_align(chip, LV_ALIGN_TOP_MID, 0, 340);
    lv_obj_set_hidden(chip, true);

    clock_lbl = label(t, &lv_font_montserrat_24, lv_color_hex(0x3a3a3a));
    lv_obj_align(clock_lbl, LV_ALIGN_BOTTOM_MID, 0, -46);
    lv_obj_set_hidden(clock_lbl, true);

    setup_title = label(t, f_serif, C_TEXT);
    lv_label_set_text(setup_title, "I need your Wi-Fi.");
    lv_obj_align(setup_title, LV_ALIGN_TOP_MID, 0, 318);
    setup_hint = label(t, &lv_font_montserrat_20, lv_color_hex(0xa0a0a0));
    lv_obj_set_width(setup_hint, 420);
    lv_obj_set_style_text_align(setup_hint, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_set_style_text_line_space(setup_hint, 6, 0);
    lv_obj_set_pos(setup_hint, 30, 366);
    lv_obj_set_hidden(setup_title, true);
    lv_obj_set_hidden(setup_hint, true);
}

static lv_obj_t *mini_eye(lv_obj_t *parent, lv_color_t c)
{
    lv_obj_t *o = lv_obj_create(parent);
    lv_obj_remove_style_all(o);
    lv_obj_set_size(o, 44, 48);
    lv_obj_set_style_radius(o, 14, 0);
    lv_obj_set_style_bg_color(o, c, 0);
    lv_obj_set_style_bg_opa(o, LV_OPA_COVER, 0);
    lv_obj_set_style_shadow_color(o, c, 0);
    lv_obj_set_style_shadow_width(o, 22, 0);
    lv_obj_set_style_shadow_opa(o, LV_OPA_50, 0);
    return o;
}

static void build_labs(void)
{
    lv_obj_t *t = tile_labs;
    lv_obj_t *eyes = lv_obj_create(t);
    lv_obj_remove_style_all(eyes);
    lv_obj_set_size(eyes, 140, 60);
    lv_obj_align(eyes, LV_ALIGN_TOP_MID, 0, 34);
    lv_obj_set_flex_flow(eyes, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(eyes, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    lv_obj_set_style_pad_column(eyes, 24, 0);
    mini_eye(eyes, C_ORANGE);
    mini_eye(eyes, C_BLUE);

    for (int i = 0; i < LABS_MAX; i++) {
        lv_obj_t *r = lab_row[i] = lv_obj_create(t);
        lv_obj_remove_style_all(r);
        lv_obj_set_size(r, 392, 56);
        lv_obj_set_pos(r, 44, 124 + i * 62);
        lv_obj_set_flex_flow(r, LV_FLEX_FLOW_ROW);
        lv_obj_set_flex_align(r, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
        lv_obj_set_style_pad_column(r, 16, 0);
        lv_obj_t *d = lab_dot[i] = lv_obj_create(r);
        lv_obj_remove_style_all(d);
        lv_obj_set_size(d, 12, 12);
        lv_obj_set_style_radius(d, 6, 0);
        lv_obj_set_style_bg_opa(d, LV_OPA_COVER, 0);
        lab_name[i] = label(r, f_lab, C_TEXT);
        lv_obj_set_width(lab_name[i], 78);
        lab_temp[i] = label(r, f_lab, lv_color_hex(0xc0c0c0));
        lv_obj_set_width(lab_temp[i], 76);
        lv_obj_set_style_text_align(lab_temp[i], LV_TEXT_ALIGN_RIGHT, 0);
        lv_obj_t *b = lab_bar[i] = lv_bar_create(r);
        lv_obj_set_size(b, 150, 8);
        lv_bar_set_range(b, 0, 100);
        lv_obj_set_style_bg_color(b, lv_color_hex(0x1c1c22), LV_PART_MAIN);
        lv_obj_set_style_bg_opa(b, LV_OPA_COVER, LV_PART_MAIN);
        lv_obj_set_style_bg_color(b, C_BLUE, LV_PART_INDICATOR);
        lv_obj_set_hidden(r, true);
    }
    model_lbl = label(t, &lv_font_montserrat_20, lv_color_hex(0xa0a0a0));
    lv_obj_set_width(model_lbl, 392);
    lv_label_set_long_mode(model_lbl, LV_LABEL_LONG_DOT);
    lv_obj_set_pos(model_lbl, 44, 382);
    labs_note = label(t, &lv_font_montserrat_20, lv_color_hex(0x707070));
    lv_obj_set_width(labs_note, 392);
    lv_obj_set_style_text_align(labs_note, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_set_pos(labs_note, 44, 230);
}

// ---- per-tick logic ----

static bool is_night(void)
{
    if (S.have_status) return S.state == BOT_NIGHT || (S.part == PART_NIGHT && S.state == BOT_IDLE);
    time_t t = time(NULL);
    struct tm tm;
    localtime_r(&t, &tm);
    return tm.tm_hour >= 0 && tm.tm_hour < 6;
}

static void update_labs(void)
{
    int down = 0;
    for (int i = 0; i < LABS_MAX; i++) {
        if (i >= S.lab_count) {
            lv_obj_set_hidden(lab_row[i], true);
            continue;
        }
        const lab_t *L = &S.labs[i];
        lv_obj_set_hidden(lab_row[i], false);
        lv_obj_set_style_bg_color(lab_dot[i], L->up == 1 ? C_UP : L->up == 0 ? C_DOWN : C_DIM, 0);
        set_text(lab_name[i], L->name);
        lv_obj_set_style_text_color(lab_name[i], L->up == 0 ? lv_color_hex(0x707070) : C_TEXT, 0);
        char t[16];
        if (L->up == 0) snprintf(t, sizeof t, "down");
        else if (isnan(L->temp)) snprintf(t, sizeof t, "–");
        else snprintf(t, sizeof t, "%.0f°", L->temp);
        set_text(lab_temp[i], t);
        lv_obj_set_style_text_color(lab_temp[i], L->up == 0 ? lv_color_hex(0xff8a8a) :
                                    (!isnan(L->temp) && L->temp >= 70) ? lv_color_hex(0xffc27a) :
                                    lv_color_hex(0xc0c0c0), 0);
        // Load bar: per-core load isn't known here, so 4.0 fills it.
        int pct = (L->up == 1 && !isnan(L->load)) ? (int)fminf(100, L->load * 25) : 0;
        lv_bar_set_value(lab_bar[i], pct, LV_ANIM_ON);

        if (lab_was_up[i] == 1 && L->up == 0) {
            worry_until = now_ms() + WORRY_MS;
            char c[40];
            snprintf(c, sizeof c, "%s went down", L->name);
            set_text(chip_lbl, c);
            ESP_LOGW(TAG, "%s went down", L->name);
            face_react(FACE_EV_LAB_DOWN);
        } else if (lab_was_up[i] == 0 && L->up == 1) {
            face_react(FACE_EV_LAB_UP);
        }
        lab_was_up[i] = L->up;
        if (L->up == 0) down++;
    }
    if (S.model[0]) {
        char m[80];
        snprintf(m, sizeof m, "lab3 has %s loaded", S.model);
        set_text(model_lbl, m);
    } else set_text(model_lbl, S.have_status ? "No model loaded on lab3" : "");
    set_text(labs_note, S.lab_count ? "" : S.have_status ? "No lab readings yet." :
                                          "Waiting for the bridge.");
}

// Her own look (contract v1.1), while it holds; -1 if none.
static int her_look(void)
{
    if (!S.face_id[0] || !S.face_look[0] || time(NULL) >= S.face_until) return -1;
    return face_look_by_name(S.face_look);
}

static expr_t pick(int64_t now)
{
    if (S.net == NET_SETUP) return EXP_SETUP;
    if (S.have_status && (!S.bridge_ok || S.net != NET_UP)) return EXP_COOL;
    if (!S.have_status) {
        return is_night() ? EXP_NIGHT : EXP_IDLE;
    }
    bool woke = woke_at && now - woke_at < WAKE_MS;
    if (S.state == BOT_APPROVAL) return EXP_APPROVAL;
    int hers = her_look();
    if (hers >= 0) return (expr_t)hers;
    if (reply_expr >= 0 && now < reply_expr_until) return (expr_t)reply_expr;
    switch (S.state) {
    case BOT_SHOW:
        if (show_seen_key != S.line_at && now - show_since < SHOW_EAGER_MS) return EXP_SHOW;
        break;                                // calm now: mood picks the face below
    case BOT_DONE: return EXP_DONE;
    case BOT_WORKING: return EXP_WORKING;
    case BOT_CHATTING: return EXP_CHAT;
    default: break;
    }
    if (now < worry_until) return EXP_WORRIED;
    if (S.state == BOT_FREE_TIME) return EXP_CURIOUS;
    if (is_night()) return woke ? EXP_DROWSY : EXP_NIGHT;
    if (!S.bridge_ok) return EXP_COOL;          // can't reach her: a bit flat
    if (S.warmth < 0.1f || S.energy <= -0.35f) return EXP_COOL;
    if (S.warmth >= 0.65f || S.energy >= 0.45f) return EXP_FOND;
    return EXP_IDLE;
}

static void place(lv_obj_t *o, int x, int y, int dx, int dy)
{
    lv_obj_set_pos(o, x + dx, y + dy);
}

static void tick(lv_timer_t *timer)
{
    int64_t now = now_ms();
    bool changed = store_version() != seen_version;
    if (changed) {
        store_copy(&S);
        seen_version = S.version;
        update_labs();
    }
    if (moved_flag) {
        moved_flag = false;
        touch_wake(true, false);
        face_react(FACE_EV_YOU);      // picked up: she notices you
        bridge_event("pickup");
    }
    switch (button_poll()) {
    case BUTTON_SHORT:
        lv_tileview_set_tile(tv, lv_tileview_get_tile_active(tv) == tile_face ? tile_labs : tile_face,
                             LV_ANIM_ON);
        touch_wake(false, false);
        break;
    case BUTTON_LONG:
        lv_tileview_set_tile(tv, tile_face, LV_ANIM_OFF);
        wifi_open_setup();
        break;
    default: break;
    }
    if (labs_since && now - labs_since > LABS_BACK_MS && !lv_indev_active()) {
        lv_tileview_set_tile(tv, tile_face, LV_ANIM_ON);
        labs_since = 0;
    }

    expr_t e = pick(now);
    face_set(e);
    face_set_mood(S.warmth, S.energy);
    face_set_part(S.part == PART_EARLY ? FACE_PART_EARLY : S.part == PART_LATE ? FACE_PART_LATE : FACE_PART_DAY);
    int dx, dy;
    face_drift(&dx, &dy);

    // A new thing to show: be eager about it. Later, remind now and then (by day).
    if (S.state == BOT_SHOW && S.line_at != show_key) {
        show_key = S.line_at;
        show_since = now;
        show_remind_at = now + SHOW_EAGER_MS + SHOW_REMIND_MS;
    }
    if (S.state == BOT_SHOW && now >= show_remind_at && !is_night()) {
        show_remind_at = now + SHOW_REMIND_MS;
        line_until = now + LINE_MS;
        face_do_act(face_act_by_name("notice_you"));
    }

    // Her line: new ones show for a while, then fade back to just eyes.
    // While chatting, `line` is her reply, and the tagged `reply` (same time,
    // with her look) follows 1-10 s later: wait for that rather than show it twice.
    static int64_t line_wait_since;
    bool reply_pending = S.state == BOT_CHATTING && S.line_at > S.reply_at;
    if (S.line_at != shown_line_at && reply_pending) {
        if (!line_wait_since) line_wait_since = now;
        if (now - line_wait_since < 11000) goto line_done;
    }
    line_wait_since = 0;
    if (S.line_at != shown_line_at) {
        bool first = shown_line_at == -1;
        shown_line_at = S.line_at;
        if (S.state == BOT_CHATTING && S.reply_at && S.line_at <= S.reply_at) {
            // the reply shows this one
        } else if (S.line[0] && !(first && S.state == BOT_IDLE)) {
            line_until = now + LINE_MS + 60 * (int)strlen(S.line);
            if (line_until - now > 16000) line_until = now + 16000;
            face_react(FACE_EV_LINE);
        }
    }
line_done:
    // Something she chose for the face: do the act, say the line, once per id.
    static char face_done_id[40];
    static char her_line[100];
    static int64_t her_line_until;
    if (S.face_id[0] && strcmp(S.face_id, face_done_id)) {
        snprintf(face_done_id, sizeof face_done_id, "%s", S.face_id);
        ESP_LOGI(TAG, "her face: look %s, act %s, line %s", S.face_look[0] ? S.face_look : "-",
                 S.face_act[0] ? S.face_act : "-", S.face_line[0] ? "yes" : "-");
        if (S.face_look[0] && is_night()) woke_at = now;     // she wakes for it
        int a = face_act_by_name(S.face_act);
        if (S.face_line[0]) {
            snprintf(her_line, sizeof her_line, "%s", S.face_line);
            her_line_until = now + LINE_MS + 60 * (int)strlen(her_line);
            if (her_line_until - now > 16000) her_line_until = now + 16000;
            line_until = her_line_until;
            if (a < 0) face_react(FACE_EV_LINE);
        }
        if (a >= 0) face_do_act(a);
    }
    // A new reply from her: show it a while (longer for longer ones).
    if (S.reply_at != shown_reply_at) {
        bool first = shown_reply_at == -1;
        shown_reply_at = S.reply_at;
        if (S.reply[0] && (!first || time(NULL) - S.reply_at < REPLY_AGAIN_S)) {
            reply_until = now + LINE_MS + 70 * (int)strlen(S.reply);
            if (reply_until - now > 25000) reply_until = now + 25000;
            you_until = 0;
            her_line_until = 0;
            // Her feeling in it: as she tagged it, or a guess from the words.
            int tagged = face_look_by_name(S.reply_look);
            reply_expr = tagged >= 0 ? tagged : guess_look(S.reply);
            reply_expr_until = reply_until + REPLY_LOOK_MS;
            if (is_night()) woke_at = now;
            int act = face_act_by_name(S.reply_act);
            if (act >= 0) face_do_act(act);
            else face_react(FACE_EV_LINE);
            ESP_LOGI(TAG, "her reply (%d chars), look %d%s", (int)strlen(S.reply), reply_expr,
                     tagged >= 0 ? " (hers)" : " (guessed)");
        }
    }
    const char *line = (now < you_until) ? "You said hi." :
                       (now < her_line_until && her_line[0]) ? her_line :
                       (now < reply_until && S.reply[0]) ? S.reply : S.line;
    if (now < you_until || (now < reply_until && line == S.reply)) line_until = now + 200;
    char note[64];
    if ((!S.have_status || !S.bridge_ok || S.net != NET_UP) && S.net != NET_SETUP) {
        // Not talking to the bridge yet: say why, softly.
        if (S.net == NET_CONNECTING || S.net == NET_OFF) snprintf(note, sizeof note, "Looking for the Wi-Fi…");
        else snprintf(note, sizeof note, "%s", S.bridge_error[0] ? S.bridge_error : "Finding Marina…");
        note[0] = (char)toupper((unsigned char)note[0]);
        line = note;
        line_until = now + 1000;
    }
    bool want_line = now < line_until && line[0] && e != EXP_APPROVAL && e != EXP_SETUP &&
                     e != EXP_NIGHT && (e != EXP_WORKING || line == her_line || line == S.reply);
    if (want_line) {
        bool lng = strlen(line) > 90;     // long replies: smaller, wider
        lv_obj_set_style_text_font(line_lbl, lng ? f_small : f_italic, 0);
        lv_obj_set_width(line_lbl, lng ? 432 : 392);
        set_text(line_lbl, line);
    }
    show(line_lbl, want_line);
    place(line_lbl, lv_obj_get_width(line_lbl) > 400 ? 24 : 44, 318, dx, dy);

    // Job title and the ring while Qwen4 works.
    if (strcmp(S.job, shown_job)) {
        snprintf(shown_job, sizeof shown_job, "%s", S.job);
        if (S.job[0]) job_until = now + JOB_MS;
    }
    bool working = e == EXP_WORKING;
    char jt[96];
    if (S.progress >= 0) snprintf(jt, sizeof jt, "%s · %d%%", S.job, (int)(S.progress * 100 + 0.5f));
    else snprintf(jt, sizeof jt, "%s", S.job);
    if (working) set_text(job_lbl, jt);
    show(job_lbl, working && now < job_until && S.job[0]);
    place(job_lbl, 40, 332, dx, dy);
    if (working) {
        lv_obj_set_hidden(ring, false);
        if (S.progress >= 0) {
            lv_arc_set_rotation(ring, 270);
            lv_arc_set_value(ring, (int)(S.progress * 1000));
        } else {
            // Unknown progress: a short arc turning slowly round the edge.
            static int ang;
            ang = (ang + 3) % 360;
            lv_arc_set_rotation(ring, ang);
            lv_arc_set_value(ring, 180);
        }
    } else lv_obj_set_hidden(ring, true);

    // Approval: the question, and buttons unless the bridge refuses answers.
    bool asking = e == EXP_APPROVAL && S.approval_text[0];
    if (asking && S.answer_status && !strcmp(answered_id, S.approval_id)) {
        if (S.answer_status == 200) set_text(ask_lbl, "Answer received.");
        else if (S.answer_status == 403) set_text(ask_lbl, "Please answer in chat.");
        else if (S.answer_status == 404) set_text(ask_lbl, "This request has expired.");
        else answered_id[0] = 0;
    }
    if (asking && strcmp(answered_id, S.approval_id)) {
        set_text(ask_lbl, S.approval_text);
        if (S.can_answer != 0) lv_obj_set_hidden(btn_row, false);
        else lv_obj_set_hidden(btn_row, true);
    }
    if (!asking) lv_obj_set_hidden(btn_row, true);
    show(ask_lbl, asking);

    // A node dropped.
    show(chip, e == EXP_WORRIED);

    // Night: a faint clock that drifts with her.
    bool night = e == EXP_NIGHT || e == EXP_DROWSY;
    if (night) {
        time_t t = time(NULL);
        char c[8];
        strftime(c, sizeof c, "%H:%M", localtime(&t));
        set_text(clock_lbl, c);
        lv_obj_align(clock_lbl, LV_ALIGN_BOTTOM_MID, dx * 2, -46 + dy);
    }
    show(clock_lbl, night);

    // First start: how to reach the setup page.
    bool setup = e == EXP_SETUP;
    if (setup) {
        char h[120];
        snprintf(h, sizeof h, "On your phone, join  %s\npassword  %s\nand follow the page that opens.",
                 S.setup_ssid, S.setup_pass);
        set_text(setup_hint, h);
    }
    show(setup_title, setup);
    show(setup_hint, setup);

    lv_obj_t *fading[] = {line_lbl, job_lbl, ask_lbl, chip, clock_lbl, setup_title, setup_hint};
    for (size_t i = 0; i < sizeof fading / sizeof fading[0]; i++) hide_faded(fading[i]);

    // Brightness: dim through the dark hours whatever the face is doing; asleep
    // at the night level, awake (woken, her look, a reply, an ask, no bridge)
    // at three times that (at least 30 %).
    int want = config()->bright;
    bool dark;
    if (S.have_status) dark = S.state == BOT_NIGHT || S.part == PART_NIGHT;
    else {
        time_t t = time(NULL);
        struct tm tm;
        localtime_r(&t, &tm);
        dark = tm.tm_hour < 6;
    }
    if (dark) {
        int awake = config()->night_bright * 3 > 30 ? config()->night_bright * 3 : 30;
        want = e == EXP_NIGHT ? config()->night_bright : awake;
        if (want > config()->bright) want = config()->bright;
    }
    if (want != cur_bright) {
        cur_bright = want;
        display_set_brightness(want);
    }
}

void ui_init(void)
{
    f_serif = lv_tiny_ttf_create_data(serif_start, serif_end - serif_start, 24);
    f_italic = lv_tiny_ttf_create_data(serif_it_start, serif_it_end - serif_it_start, 25);
    f_lab = lv_tiny_ttf_create_data(serif_start, serif_end - serif_start, 26);
    f_small = lv_tiny_ttf_create_data(serif_it_start, serif_it_end - serif_it_start, 21);   // long replies
    lv_font_t *fonts[] = {f_serif, f_italic, f_lab, f_small};
    for (int i = 0; i < 4; ++i)
        if (fonts[i]) fonts[i]->fallback = i == 3 ? &lv_font_montserrat_20 : &lv_font_montserrat_24;

    lv_obj_t *scr = lv_screen_active();
    lv_obj_set_style_bg_color(scr, lv_color_black(), 0);
    lv_obj_set_style_bg_opa(scr, LV_OPA_COVER, 0);
    lv_obj_set_scrollable(scr, false);

    tv = lv_tileview_create(scr);
    lv_obj_set_style_bg_color(tv, lv_color_black(), 0);
    lv_obj_set_style_bg_opa(tv, LV_OPA_COVER, 0);
    lv_obj_set_scrollbar_mode(tv, LV_SCROLLBAR_MODE_OFF);
    tile_face = lv_tileview_add_tile(tv, 0, 0, LV_DIR_RIGHT);
    tile_labs = lv_tileview_add_tile(tv, 1, 0, LV_DIR_LEFT);
    lv_obj_add_event_cb(tv, on_tile, LV_EVENT_VALUE_CHANGED, NULL);

    build_face();
    build_labs();
    store_copy(&S);
    update_labs();
    lv_timer_create(tick, TICK_MS, NULL);
}
