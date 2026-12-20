#include "face.h"
#include <math.h>
#include <string.h>
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_random.h"
#include "esp_timer.h"
#include "esp_attr.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"

#define W        480
#define H        FACE_H
#define GLOW     30.0f        // glow reach outside the eye, px
#define PIVOT_X  240.0f
#define PIVOT_Y  174.0f       // canvas y of the eyes' centre line (screen 214)
#define FRAME_MS 33

static const char *TAG = "face";

typedef struct {
    float w, h, r;            // size and corner radius
    float sm, sec, srx, sry;  // smile cut from below: amount, ellipse centre and radii (x h, x w, x h)
    float lid;                // top lid: share of the eye covered from above, 0..1
    float tilt;               // lid tilt, radians: + inner corner lower (cross), - outer lower (sad)
} eye_t;

typedef struct {
    eye_t e[2];               // viewer-left (orange), viewer-right (blue)
    float ox, oy;             // where she looks / sits
    float rot;                // head tilt, radians
    float bright, glow;
} pose_t;

typedef struct {
    pose_t p;
    bool glance;              // random glances
    float blink;              // blink interval scale, 0 = no blinking
    float breathe_s;          // breathing period
    float bounce_s, bounce_px;
    bool reading;             // eyes flick along lines
} look_t;

#define EYE(w_, h_, r_) {.w = w_, .h = h_, .r = r_, .sec = 1.68f, .srx = .5f, .sry = .4f}
#define BOTH(w_, h_, r_) {EYE(w_, h_, r_), EYE(w_, h_, r_)}

static look_t looks[EXP_COUNT];

static void init_looks(void)
{
    const pose_t base = {.e = BOTH(116, 128, 34), .bright = 1, .glow = 1};
    for (int i = 0; i < EXP_COUNT; i++)
        looks[i] = (look_t){.p = base, .glance = true, .blink = 1, .breathe_s = 4.6f};

    look_t *l = &looks[EXP_FOND];
    l->p.e[0] = l->p.e[1] = (eye_t)EYE(124, 140, 36);
    l->p.bright = 1.05f;
    l->blink = 0.8f;

    l = &looks[EXP_COOL];
    for (int i = 0; i < 2; i++) { l->p.e[i] = (eye_t)EYE(116, 96, 26); l->p.e[i].lid = .38f; l->p.e[i].tilt = .08f; }
    l->p.bright = 0.8f; l->p.ox = -22; l->p.oy = 10;
    l->glance = false; l->blink = 1.5f;

    l = &looks[EXP_CHAT];
    for (int i = 0; i < 2; i++)
        l->p.e[i] = (eye_t){.w = 116, .h = 96, .r = 32, .sm = 1, .sec = .68f, .srx = .525f, .sry = .385f};
    l->breathe_s = 5.5f;

    l = &looks[EXP_CURIOUS];
    l->p.e[0] = (eye_t)EYE(128, 146, 36);
    l->p.e[1] = (eye_t)EYE(104, 104, 30);
    l->p.rot = -8 * (float)M_PI / 180; l->p.ox = 14; l->p.oy = -12;
    l->glance = false;

    l = &looks[EXP_WORKING];
    for (int i = 0; i < 2; i++) { l->p.e[i] = (eye_t)EYE(116, 84, 24); l->p.e[i].lid = .32f; l->p.e[i].tilt = .05f; }
    l->glance = false; l->reading = true; l->blink = 1.3f;

    l = &looks[EXP_SHOW];
    l->p.e[0] = l->p.e[1] = (eye_t)EYE(130, 146, 38);
    l->glance = true; l->bounce_s = 1.6f; l->bounce_px = 14;   // looks about between hops

    l = &looks[EXP_APPROVAL];
    l->p.e[0] = l->p.e[1] = (eye_t)EYE(124, 138, 36);
    l->p.bright = 1.1f; l->p.glow = 1.5f; l->glance = false;

    l = &looks[EXP_DONE];
    for (int i = 0; i < 2; i++)
        l->p.e[i] = (eye_t){.w = 120, .h = 84, .r = 42, .sm = 1, .sec = .62f, .srx = .46f, .sry = .577f};
    l->p.oy = -6; l->glance = false; l->blink = 0; l->bounce_s = 2.4f; l->bounce_px = 10;

    l = &looks[EXP_NIGHT];
    l->p.e[0] = l->p.e[1] = (eye_t)EYE(108, 12, 6);
    l->p.bright = 0.55f; l->p.glow = 0.7f;
    l->glance = false; l->blink = 0; l->breathe_s = 9;

    l = &looks[EXP_DROWSY];
    for (int i = 0; i < 2; i++) { l->p.e[i] = (eye_t)EYE(114, 110, 30); l->p.e[i].lid = .55f; }
    l->p.bright = 0.8f; l->blink = 1.8f; l->breathe_s = 7;

    l = &looks[EXP_WORRIED];
    for (int i = 0; i < 2; i++) { l->p.e[i] = (eye_t)EYE(116, 124, 32); l->p.e[i].lid = .2f; l->p.e[i].tilt = -.42f; }
    l->p.ox = 4; l->p.oy = 12; l->glance = false;

    l = &looks[EXP_SETUP];
    l->p.oy = -30;

    l = &looks[EXP_SURPRISED];
    l->p.e[0] = l->p.e[1] = (eye_t)EYE(132, 158, 40);
    l->p.oy = -8; l->p.bright = 1.08f; l->glance = false; l->blink = 1.6f;

    l = &looks[EXP_SHY];
    for (int i = 0; i < 2; i++) {
        l->p.e[i] = (eye_t){.w = 112, .h = 104, .r = 32, .sm = .45f, .sec = .7f, .srx = .55f, .sry = .42f};
        l->p.e[i].lid = .18f;
    }
    l->p.ox = 22; l->p.oy = 16; l->p.rot = .05f; l->glance = false;

    l = &looks[EXP_SAD];
    for (int i = 0; i < 2; i++) { l->p.e[i] = (eye_t)EYE(112, 112, 30); l->p.e[i].lid = .3f; l->p.e[i].tilt = -.32f; }
    l->p.oy = 16; l->p.bright = .8f; l->glance = false; l->breathe_s = 6.5f; l->blink = 1.4f;

    l = &looks[EXP_SCEPTICAL];
    l->p.e[0] = (eye_t)EYE(116, 128, 34);
    l->p.e[1] = (eye_t)EYE(116, 96, 30);
    l->p.e[1].lid = .42f; l->p.e[1].tilt = .14f;
    l->p.e[0].h += 10;
    l->p.ox = 10; l->glance = false;
}

// ---- state ----

static lv_obj_t *canvas;
static uint16_t *buf;
static expr_t expr = EXP_IDLE;
static pose_t cur;
static float energy;
static bool paused;
static int64_t last_us;

static struct { float x, y, tx, ty, tau; int64_t next_us, hold_until_us; } gl = {.tau = 0.09f};
static struct { int64_t start_us, next_us; bool twice; } bk;
static struct { float x, y, tx, ty; int64_t next_us; } dr;
static float reading_t;
static pose_t vel;            // spring velocities, same layout as the pose

// Little expressions now and then while she's idle, picked by mood.
enum { MICRO_NONE = -1, MICRO_SQUINT, MICRO_SKEPTIC, MICRO_SURPRISE, MICRO_TILT, MICRO_SLEEPY, MICRO_SHY, MICRO_N };
static struct { int kind; int64_t until_us, next_us; float sign; } micro = {.kind = MICRO_NONE};
static float warmth = 0.3f;

typedef struct { int x1, y1, x2, y2; bool any; } box_t;
static box_t last_box;
static float last_key[16];

static float frand(void) { return (esp_random() & 0xFFFFFF) / (float)0x1000000; }
static float lerp(float a, float b, float k) { return a + (b - a) * k; }

// Springs, not plain easing: shapes overshoot a touch and settle, so a change
// of expression has some life in it.
static void spring_pose(pose_t *c, pose_t *v, const pose_t *t, float dt)
{
    const float K = 170, C = 2 * 13.04f * 0.72f;   // stiffness, damping (slightly under-damped)
    float *a = (float *)c, *vv = (float *)v;
    const float *b = (const float *)t;
    int steps = dt > 0.02f ? 2 : 1;
    float h = dt / steps;
    for (int s = 0; s < steps; s++)
        for (size_t i = 0; i < sizeof(pose_t) / sizeof(float); i++) {
            vv[i] += (K * (b[i] - a[i]) - C * vv[i]) * h;
            a[i] += vv[i] * h;
        }
}

static bool micro_allowed(void)
{
    return expr == EXP_IDLE || expr == EXP_FOND || expr == EXP_COOL || expr == EXP_CHAT ||
           expr == EXP_CURIOUS;
}

static void micro_pick(int64_t now)
{
    // Weights from her mood.
    float w[MICRO_N] = {0};
    w[MICRO_SQUINT] = 0.5f + fmaxf(0, warmth) * 2;
    w[MICRO_SHY] = 0.2f + fmaxf(0, warmth - 0.4f) * 2;
    w[MICRO_SURPRISE] = 0.3f + fmaxf(0, energy) * 2;
    w[MICRO_TILT] = 0.6f;
    w[MICRO_SLEEPY] = 0.15f + fmaxf(0, -energy) * 2.5f;
    w[MICRO_SKEPTIC] = 0.25f + fmaxf(0, 0.2f - warmth) * 3;
    float sum = 0;
    for (int i = 0; i < MICRO_N; i++) sum += w[i];
    float r = frand() * sum;
    int k = 0;
    while (k < MICRO_N - 1 && (r -= w[k]) > 0) k++;
    micro.kind = k;
    micro.sign = frand() < 0.5f ? -1 : 1;
    micro.until_us = now + (int64_t)((1.2f + 1.6f * frand()) * 1e6f);
}

static void micro_apply(pose_t *t, int64_t now)
{
    if (!micro_allowed()) { micro.kind = MICRO_NONE; return; }
    if (micro.kind == MICRO_NONE) {
        if (!micro.next_us) micro.next_us = now + 8000000;
        if (now < micro.next_us) return;
        micro_pick(now);
    }
    if (now >= micro.until_us) {
        micro.kind = MICRO_NONE;
        micro.next_us = now + (int64_t)((9 + 16 * frand()) * 1e6f);
        return;
    }
    switch (micro.kind) {
    case MICRO_SQUINT:
        for (int i = 0; i < 2; i++) {
            t->e[i].sm = 0.8f; t->e[i].sec = .7f; t->e[i].srx = .55f; t->e[i].sry = .42f;
        }
        t->oy -= 4;
        break;
    case MICRO_SKEPTIC: {
        int i = micro.sign > 0 ? 1 : 0;
        t->e[i].lid = .42f; t->e[i].tilt = .12f;
        t->e[!i].h += 8;
        t->ox += 10 * micro.sign;
        break;
    }
    case MICRO_SURPRISE:
        for (int i = 0; i < 2; i++) { t->e[i].w += 10; t->e[i].h += 18; t->e[i].lid = 0; }
        t->oy -= 6;
        break;
    case MICRO_TILT:
        t->rot += 0.09f * micro.sign;
        t->ox += 8 * micro.sign;
        break;
    case MICRO_SLEEPY:
        for (int i = 0; i < 2; i++) t->e[i].lid = fmaxf(t->e[i].lid, .48f);
        t->oy += 6;
        break;
    case MICRO_SHY:
        for (int i = 0; i < 2; i++) { t->e[i].sm = .45f; t->e[i].lid = fmaxf(t->e[i].lid, .18f); }
        t->oy += 14;
        t->ox += 12 * micro.sign;
        break;
    }
}

// ---- acts ----
//
// Little things she does on her own, so the face is never just a loop: looks
// around the room, checks on the homelab (down and to the right, where the
// servers sit), thinks, follows something only she can see, sighs, notices
// you. Each act is a few steps: where to look, how fast to get there, how
// long to stay, and a small change to the eyes. They come every 10-40 s,
// picked by expression, mood and time of day; reactions to what happens in
// her world (a new line, a lab going down or coming back) start one at once.

typedef struct {
    float x, y;        // gaze target (pixels the eyes move)
    float tau;         // how fast she gets there (s, smaller is quicker)
    float hold;        // how long she stays (s)
    float lid, size, squint, rot;  // lid at least, size scale (+), smile amount, head tilt (rad)
    float hop;         // a little hop at the start of the step (px)
} step_t;

typedef struct { const char *name; const step_t *steps; int n; } act_t;

#define ACT(name_, ...) static const step_t name_##_steps[] = {__VA_ARGS__};
#define S_(...) {__VA_ARGS__}

ACT(look_around,
    S_(.x = -44, .y = -2, .tau = .18f, .hold = 1.1f),
    S_(.x = -44, .y = 4, .tau = .3f, .hold = .5f),
    S_(.x = 42, .y = -3, .tau = .16f, .hold = 1.3f),
    S_(.x = 0, .y = 0, .tau = .2f, .hold = .6f))
ACT(scan,
    S_(.x = -40, .y = -6, .tau = .25f, .hold = .4f),
    S_(.x = -14, .y = -8, .tau = .5f, .hold = .2f),
    S_(.x = 14, .y = -8, .tau = .5f, .hold = .2f),
    S_(.x = 40, .y = -6, .tau = .5f, .hold = .7f),
    S_(.x = 0, .y = 0, .tau = .25f, .hold = .4f))
ACT(check_labs,
    S_(.x = 36, .y = 22, .tau = .2f, .hold = .4f),
    S_(.x = 38, .y = 24, .tau = .3f, .hold = 1.8f, .lid = .22f),
    S_(.x = 30, .y = 20, .tau = .3f, .hold = .5f),
    S_(.x = 0, .y = 0, .tau = .22f, .hold = .3f))
ACT(think,
    S_(.x = -26, .y = -22, .tau = .35f, .hold = 2.2f, .lid = .12f, .rot = -.05f),
    S_(.x = -20, .y = -18, .tau = .5f, .hold = .8f, .lid = .12f, .rot = -.05f),
    S_(.x = 0, .y = 0, .tau = .25f, .hold = .3f))
ACT(follow,
    S_(.x = -30, .y = -14, .tau = .09f, .hold = .35f, .size = .04f),
    S_(.x = -6, .y = -20, .tau = .12f, .hold = .25f, .size = .04f),
    S_(.x = 18, .y = -8, .tau = .12f, .hold = .3f, .size = .04f),
    S_(.x = 34, .y = 8, .tau = .14f, .hold = .45f, .size = .04f),
    S_(.x = 10, .y = 16, .tau = .16f, .hold = .5f, .size = .04f),
    S_(.x = 0, .y = 0, .tau = .2f, .hold = .4f))
ACT(dart,
    S_(.x = 46, .y = -4, .tau = .05f, .hold = .5f, .size = .08f),
    S_(.x = 0, .y = 0, .tau = .2f, .hold = .4f))
ACT(sigh,
    S_(.x = 0, .y = 10, .tau = .5f, .hold = .9f, .lid = .3f, .size = -.06f),
    S_(.x = -8, .y = 14, .tau = .6f, .hold = .8f, .lid = .3f, .size = -.06f),
    S_(.x = 0, .y = 0, .tau = .4f, .hold = .3f))
ACT(notice_you,
    S_(.x = 0, .y = -2, .tau = .12f, .hold = .6f, .size = .07f, .hop = 6),
    S_(.x = 0, .y = -2, .tau = .2f, .hold = 1.6f, .size = .04f, .squint = .5f),
    S_(.x = 0, .y = 0, .tau = .3f, .hold = .3f))
ACT(read_line,     // a line of hers appears under the eyes: she glances at it, then at you
    S_(.x = 0, .y = 26, .tau = .2f, .hold = 1.4f, .lid = .15f),
    S_(.x = -14, .y = 26, .tau = .4f, .hold = .5f, .lid = .15f),
    S_(.x = 0, .y = 0, .tau = .2f, .hold = 1.0f, .squint = .25f))
ACT(lab_down,      // startled look at the homelab
    S_(.x = 40, .y = 24, .tau = .05f, .hold = 1.6f, .size = .1f),
    S_(.x = 36, .y = 22, .tau = .3f, .hold = 1.2f),
    S_(.x = 0, .y = 0, .tau = .25f, .hold = .3f))
ACT(lab_up,        // it's back: a look, and a pleased squint
    S_(.x = 36, .y = 22, .tau = .15f, .hold = 1.0f),
    S_(.x = 0, .y = 0, .tau = .2f, .hold = 1.2f, .squint = .7f, .hop = 5))
ACT(stretch,       // mornings
    S_(.x = 0, .y = -12, .tau = .6f, .hold = 1.0f, .size = .12f, .lid = 0),
    S_(.x = 0, .y = 4, .tau = .5f, .hold = .6f, .lid = .35f, .size = -.04f),
    S_(.x = 0, .y = 0, .tau = .3f, .hold = .3f))
ACT(doze,          // late: lids sink, then she catches herself
    S_(.x = 0, .y = 10, .tau = 1.2f, .hold = 2.4f, .lid = .5f),
    S_(.x = 0, .y = 14, .tau = 1.2f, .hold = 1.6f, .lid = .7f),
    S_(.x = 0, .y = -4, .tau = .06f, .hold = .7f, .size = .08f),
    S_(.x = 0, .y = 0, .tau = .3f, .hold = .3f))
ACT(hop,           // a happy little bounce, on request
    S_(.x = 0, .y = 0, .tau = .1f, .hold = .45f, .squint = .5f, .hop = 12),
    S_(.x = 0, .y = 0, .tau = .1f, .hold = .45f, .squint = .5f, .hop = 9),
    S_(.x = 0, .y = 0, .tau = .2f, .hold = .6f, .squint = .4f))
ACT(look_away,     // shy, when she's fond of you
    S_(.x = -34, .y = 14, .tau = .25f, .hold = 1.4f, .squint = .4f, .rot = -.04f),
    S_(.x = 0, .y = 0, .tau = .3f, .hold = .5f, .squint = .3f))

#define A(name_) {#name_, name_##_steps, sizeof name_##_steps / sizeof name_##_steps[0]}
enum { A_LOOK_AROUND, A_SCAN, A_CHECK_LABS, A_THINK, A_FOLLOW, A_DART, A_SIGH, A_NOTICE_YOU,
       A_READ_LINE, A_LAB_DOWN, A_LAB_UP, A_STRETCH, A_DOZE, A_LOOK_AWAY, A_HOP, A_N };
static const act_t acts[A_N] = {
    A(look_around), A(scan), A(check_labs), A(think), A(follow), A(dart), A(sigh), A(notice_you),
    A(read_line), A(lab_down), A(lab_up), A(stretch), A(doze), A(look_away), A(hop),
};

static struct {
    int act, step;            // act < 0: none
    int64_t step_until, next_us;
    float hop_t;              // seconds since the step's hop started
} life = {.act = -1};
static face_part_t day_part = FACE_PART_DAY;

static void act_start(int a, int64_t now)
{
    life.act = a;
    life.step = 0;
    life.step_until = now + (int64_t)(acts[a].steps[0].hold * 1e6f) + 150000;
    life.hop_t = 0;
    micro.kind = MICRO_NONE;            // one thing at a time
    gl.hold_until_us = 0;
    ESP_LOGI(TAG, "act %s", acts[a].name);
}

// Which acts suit the moment, weighted.
static int act_pick(void)
{
    float w[A_N] = {0};
    bool late = day_part == FACE_PART_LATE, early = day_part == FACE_PART_EARLY;
    float e = energy, wm = warmth;
    switch (expr) {
    case EXP_IDLE: case EXP_FOND: case EXP_COOL: case EXP_CURIOUS:
        w[A_LOOK_AROUND] = 1.2f;
        w[A_SCAN] = 0.8f;
        w[A_CHECK_LABS] = 1.0f;
        w[A_THINK] = 0.7f + (expr == EXP_CURIOUS ? 1 : 0);
        w[A_FOLLOW] = 0.4f + fmaxf(0, e) * 1.5f + (expr == EXP_CURIOUS ? 0.8f : 0);
        w[A_DART] = 0.3f + fmaxf(0, e);
        w[A_SIGH] = 0.2f + fmaxf(0, -e) * 1.5f + (expr == EXP_COOL ? 0.6f : 0);
        w[A_NOTICE_YOU] = 0.4f + fmaxf(0, wm) * 1.5f;
        w[A_LOOK_AWAY] = fmaxf(0, wm - 0.4f) * 2;
        w[A_STRETCH] = early ? 1.5f : 0;
        w[A_DOZE] = late ? 1.2f + fmaxf(0, -e) : 0;
        break;
    case EXP_CHAT:      // mostly with you; the odd glance away
        w[A_THINK] = 1; w[A_LOOK_AWAY] = 0.6f; w[A_NOTICE_YOU] = 0.8f;
        break;
    case EXP_WORKING:   // looks up from the work now and then
        w[A_CHECK_LABS] = 1.2f; w[A_THINK] = 0.8f; w[A_NOTICE_YOU] = 0.3f;
        break;
    case EXP_SHOW:      // eager: keeps checking whether you're there
        w[A_NOTICE_YOU] = 1.2f; w[A_LOOK_AROUND] = 0.8f;
        break;
    case EXP_DROWSY:
        w[A_DOZE] = 1.5f; w[A_SIGH] = 0.5f;
        break;
    default:
        return -1;
    }
    float sum = 0;
    for (int i = 0; i < A_N; i++) sum += w[i];
    if (sum <= 0) return -1;
    float r = frand() * sum;
    for (int i = 0; i < A_N; i++)
        if ((r -= w[i]) <= 0) return i;
    return A_N - 1;
}

static void act_schedule(int64_t now)
{
    float lively = 1 - 0.3f * energy;           // livelier mood, more often
    float gap = (10 + 28 * frand()) * lively;
    if (expr == EXP_WORKING) gap += 20;
    if (day_part == FACE_PART_LATE) gap *= 1.4f;
    life.next_us = now + (int64_t)(gap * 1e6f);
}

// Runs every frame: steps through the current act, or starts the next.
// Returns true while an act is steering the gaze.
static bool act_run(int64_t now, float dt, pose_t *t, float *hop_y)
{
    *hop_y = 0;
    if (expr == EXP_NIGHT || expr == EXP_APPROVAL || expr == EXP_SETUP) {
        if (life.act >= 0 && life.act != A_LAB_DOWN) life.act = -1;
        if (life.act < 0) { if (!life.next_us || life.next_us < now) act_schedule(now); return false; }
    }
    if (expr == EXP_DONE || expr == EXP_WORRIED || expr >= EXP_SURPRISED) {   // no spontaneous acts
        if (life.act < 0) { if (!life.next_us || life.next_us < now) act_schedule(now); return false; }
    }
    if (life.act < 0) {
        if (!life.next_us) act_schedule(now);
        if (now < life.next_us) return false;
        int a = act_pick();
        // Dozing off reads as a long blink: not more than once every 3 minutes.
        static int64_t last_doze;
        if (a == A_DOZE) {
            if (last_doze && now - last_doze < 180000000LL) a = A_SIGH;
            else last_doze = now;
        }
        act_schedule(now);
        if (a < 0) return false;
        act_start(a, now);
    }
    const act_t *A = &acts[life.act];
    if (now >= life.step_until) {
        if (++life.step >= A->n) {
            life.act = -1;
            return false;
        }
        const step_t *st = &A->steps[life.step];
        life.step_until = now + (int64_t)(st->hold * (0.8f + 0.4f * frand()) * 1e6f) +
                          (int64_t)(st->tau * 2.5e6f);
        life.hop_t = 0;
    }
    const step_t *st = &A->steps[life.step];
    gl.tx = st->x;
    gl.ty = st->y;
    gl.tau = st->tau;
    for (int i = 0; i < 2; i++) {
        t->e[i].w *= 1 + st->size;
        t->e[i].h *= 1 + st->size;
        if (st->lid > t->e[i].lid) t->e[i].lid = st->lid;
        if (st->squint > 0 && t->e[i].sm < st->squint) {
            t->e[i].sm = st->squint; t->e[i].sec = .7f; t->e[i].srx = .55f; t->e[i].sry = .42f;
        }
    }
    t->rot += st->rot;
    if (st->hop > 0) {
        life.hop_t += dt;
        if (life.hop_t < 0.38f) *hop_y = -st->hop * sinf((float)M_PI * life.hop_t / 0.38f);
    }
    return true;
}

void face_react(face_event_t ev)
{
    int64_t now = esp_timer_get_time();
    int a = -1;
    switch (ev) {
    case FACE_EV_LINE:     if (expr != EXP_NIGHT && expr != EXP_APPROVAL && expr != EXP_WORKING) a = A_READ_LINE; break;
    case FACE_EV_LAB_DOWN: a = A_LAB_DOWN; break;
    case FACE_EV_LAB_UP:   if (expr != EXP_NIGHT) a = A_LAB_UP; break;
    case FACE_EV_YOU: {
        // Being held keeps firing; one hello is enough until she's been put down a while.
        static int64_t last_you;
        if (expr != EXP_NIGHT && expr != EXP_APPROVAL && now - last_you > 20000000) a = A_NOTICE_YOU;
        last_you = now;
        break;
    }
    }
    if (a >= 0) act_start(a, now);
}

void face_set_part(face_part_t p) { day_part = p; }

int face_act_by_name(const char *n)
{
    for (int i = 0; n && i < A_N; i++)
        if (!strcmp(n, acts[i].name) && i != A_READ_LINE && i != A_LAB_DOWN && i != A_LAB_UP) return i;
    return -1;
}

int face_look_by_name(const char *n)
{
    static const struct { const char *name; expr_t e; } map[] = {
        {"plain", EXP_IDLE}, {"fond", EXP_FOND}, {"soft", EXP_CHAT}, {"curious", EXP_CURIOUS},
        {"focused", EXP_WORKING}, {"eager", EXP_SHOW}, {"happy", EXP_DONE}, {"sleepy", EXP_DROWSY},
        {"worried", EXP_WORRIED}, {"surprised", EXP_SURPRISED}, {"shy", EXP_SHY}, {"sad", EXP_SAD},
        {"sceptical", EXP_SCEPTICAL}, {"skeptical", EXP_SCEPTICAL}, {"cool", EXP_COOL},
    };
    for (size_t i = 0; n && i < sizeof map / sizeof map[0]; i++)
        if (!strcmp(n, map[i].name)) return map[i].e;
    return -1;
}

void face_do_act(int a)
{
    if (a >= 0 && a < A_N && expr != EXP_NIGHT && expr != EXP_SETUP) act_start(a, esp_timer_get_time());
}

// ---- rendering ----

typedef struct {
    float cx, cy, hw, hh, r;
    float sm_y, sm_rx, sm_ry, sm_k;  // smile ellipse (eye-local), sm_k: 0 off
    float lid_y, lid_tan, lid_cos, side_x;  // top lid line (eye-local); side_x mirrors so + is the inner side
    bool lid_on;
    float cr, cg, cb;                // colour x brightness
    float glow;
    int x1, y1, x2, y2;              // bounds incl. glow
} reye_t;

static float cos_r, sin_r;
static bool rotated;
static float glow_lut[257];      // 0.5 * (1 - d/GLOW)^2 over d in [0, GLOW]

static void init_lut(void)
{
    for (int i = 0; i <= 256; i++) {
        float t = 1 - i / 256.0f;
        glow_lut[i] = 0.5f * t * t;
    }
}

// Brightness 0..1 of one eye at eye-local (x, y).
static inline IRAM_ATTR float shade(const reye_t *e, float x, float y)
{
    float qx = fabsf(x) - e->hw + e->r, qy = fabsf(y) - e->hh + e->r;
    float d = (qx > 0 && qy > 0) ? sqrtf(qx * qx + qy * qy) - e->r : fmaxf(qx, qy) - e->r;
    if (d > GLOW) return 0;
    if (e->sm_k > 0) {
        // Smile: an ellipse cut out from below.
        float ex = x / e->sm_rx, ey = (y - e->sm_y) / e->sm_ry;
        float de = (sqrtf(ex * ex + ey * ey) - 1) * fminf(e->sm_rx, e->sm_ry);
        if (-de > d) d = -de;
    }
    if (e->lid_on) {
        // Top lid: everything above a (tilted) line is cut away.
        float dp = (e->lid_y + e->lid_tan * (e->side_x * x) - y) * e->lid_cos;
        if (dp > d) d = dp;
    }
    if (d <= -0.5f) return 1;
    float a = 0.5f - d;
    if (a > 1) a = 1;
    if (d <= 0) return a;
    if (d >= GLOW) return 0;
    float g = e->glow * glow_lut[(int)(d * (256 / GLOW))];
    return (a > 0 ? a : 0) + (1 - (a > 0 ? a : 0)) * g;
}

static void make_eye(reye_t *r, const eye_t *e, int side, float ox, float oy, float blink,
                     float bright, float glow)
{
    static const float col[2][3] = {{255, 155, 61}, {63, 169, 255}};
    float w = e->w, h = e->h * blink;
    if (h < 4) h = 4;
    r->hw = w / 2;
    r->hh = h / 2;
    r->r = fminf(e->r, fminf(r->hw, r->hh));
    r->cx = (side == 0 ? 206 - w / 2 : 274 + w / 2) + ox;
    r->cy = PIVOT_Y + oy;
    r->sm_k = e->sm;
    if (e->sm > 0.01f) {
        // Amount slides the ellipse up into the eye from below.
        r->sm_y = (e->sec + (1 - e->sm) * 1.0f) * h;
        r->sm_rx = fmaxf(e->srx * w, 1);
        r->sm_ry = fmaxf(e->sry * h, 1);
    } else r->sm_k = 0;
    r->lid_on = e->lid > 0.005f || fabsf(e->tilt) > 0.005f;
    r->lid_y = -r->hh + e->lid * h;
    r->lid_tan = tanf(e->tilt);
    r->lid_cos = cosf(e->tilt);
    r->side_x = side == 0 ? 1 : -1;
    r->cr = col[side][0] * bright;
    r->cg = col[side][1] * bright;
    r->cb = col[side][2] * bright;
    r->glow = glow;
    float reach = (fabsf(cur.rot) > 0.01f ? sqrtf(r->hw * r->hw + r->hh * r->hh) : fmaxf(r->hw, r->hh)) + GLOW + 2;
    float rx = fabsf(cur.rot) > 0.01f ? reach : r->hw + GLOW + 2;
    float ry = fabsf(cur.rot) > 0.01f ? reach : r->hh + GLOW + 2;
    // Tilt moves the centre too.
    float dx = r->cx - PIVOT_X, dy = r->cy - PIVOT_Y;
    float mx = dx * cos_r - dy * sin_r + PIVOT_X, my = dx * sin_r + dy * cos_r + PIVOT_Y;
    r->x1 = (int)floorf(mx - rx); r->x2 = (int)ceilf(mx + rx);
    r->y1 = (int)floorf(my - ry); r->y2 = (int)ceilf(my + ry);
}

static void clip(box_t *b)
{
    if (b->x1 < 0) b->x1 = 0;
    if (b->y1 < 0) b->y1 = 0;
    if (b->x2 > W - 1) b->x2 = W - 1;
    if (b->y2 > H - 1) b->y2 = H - 1;
}

static void grow(box_t *b, int x1, int y1, int x2, int y2)
{
    if (!b->any) { *b = (box_t){x1, y1, x2, y2, true}; return; }
    if (x1 < b->x1) b->x1 = x1;
    if (y1 < b->y1) b->y1 = y1;
    if (x2 > b->x2) b->x2 = x2;
    if (y2 > b->y2) b->y2 = y2;
}

static inline IRAM_ATTR uint16_t pack(float r, float g, float b)
{
    int R = r > 255 ? 255 : (int)r, G = g > 255 ? 255 : (int)g, B = b > 255 ? 255 : (int)b;
    return (uint16_t)(((R >> 3) << 11) | ((G >> 2) << 5) | (B >> 3));
}

static inline IRAM_ATTR void put(uint16_t *px, const reye_t *e, float i)
{
    float r = e->cr * i, g = e->cg * i, b = e->cb * i;
    if (*px) {   // the other eye's glow is already here: add
        uint16_t o = *px;
        r += ((o >> 11) & 31) * (255 / 31.0f);
        g += ((o >> 5) & 63) * (255 / 63.0f);
        b += (o & 31) * (255 / 31.0f);
    }
    *px = pack(r, g, b);
}

// The solid inside of an eye on this row, as a half-width around its centre,
// or < 0 when the row has none (or a cut crosses it: shade per pixel then).
static float interior(const reye_t *e, float ly, float x_lo, float x_hi)
{
    if (rotated) return -1;
    float qy = fabsf(ly) - e->hh + e->r, half;
    if (qy <= 0) half = e->hh > 0 ? e->hw - 0.5f : -1;
    else if (qy <= e->r - 0.5f) half = e->hw - e->r + sqrtf((e->r - 0.5f) * (e->r - 0.5f) - qy * qy);
    else return -1;
    if (e->sm_k > 0 && ly > e->sm_y - e->sm_ry - GLOW) return -1;
    if (e->lid_on) {
        float d1 = (e->lid_y + e->lid_tan * (e->side_x * x_lo) - ly) * e->lid_cos;
        float d2 = (e->lid_y + e->lid_tan * (e->side_x * x_hi) - ly) * e->lid_cos;
        if (d1 > -0.5f || d2 > -0.5f) return -1;
    }
    return half;
}

static IRAM_ATTR void render_row(const reye_t *e, box_t area, int y)
{
    uint16_t *row = buf + y * W;
    memset(row + area.x1, 0, (area.x2 - area.x1 + 1) * 2);
    float py = y + 0.5f;
    for (int k = 0; k < 2; k++) {
        const reye_t *E = &e[k];
        if (y < E->y1 || y > E->y2) continue;
        int xs = E->x1 > area.x1 ? E->x1 : area.x1, xe = E->x2 < area.x2 ? E->x2 : area.x2;
        if (xs > xe) continue;
        if (!rotated) {
            float ly = py - E->cy;
            float half = interior(E, ly, -E->hw, E->hw);
            int f1 = 1, f2 = 0;   // solid run, screen x
            if (half > 0) {
                f1 = (int)ceilf(E->cx - half - 0.5f);
                f2 = (int)floorf(E->cx + half - 0.5f);
                if (f1 < xs) f1 = xs;
                if (f2 > xe) f2 = xe;
            }
            for (int x = xs; x <= xe; x++) {
                if (x == f1 && f2 >= f1) {
                    uint16_t c = pack(E->cr, E->cg, E->cb);
                    for (; x <= f2; x++) row[x] = c;
                    x--;
                    continue;
                }
                float i = shade(E, x + 0.5f - E->cx, ly);
                if (i > 0.002f) put(&row[x], E, i);
            }
        } else {
            for (int x = xs; x <= xe; x++) {
                float dx = x + 0.5f - PIVOT_X, dy = py - PIVOT_Y;
                float rx = dx * cos_r + dy * sin_r + PIVOT_X, ry = -dx * sin_r + dy * cos_r + PIVOT_Y;
                float i = shade(E, rx - E->cx, ry - E->cy);
                if (i > 0.002f) put(&row[x], E, i);
            }
        }
    }
}

// Rows are shared between both cores: this task takes the odd ones.
static struct { const reye_t *e; box_t area; } job;
static SemaphoreHandle_t job_go, job_done;

static void helper(void *arg)
{
    for (;;) {
        xSemaphoreTake(job_go, portMAX_DELAY);
        int y0 = job.area.y1 + 1;
        for (int y = y0; y <= job.area.y2; y += 2) render_row(job.e, job.area, y);
        xSemaphoreGive(job_done);
    }
}

static void render(const reye_t *e, box_t area)
{
    rotated = fabsf(cur.rot) > 0.002f;
    job.e = e;
    job.area = area;
    xSemaphoreGive(job_go);
    for (int y = area.y1; y <= area.y2; y += 2) render_row(e, area, y);
    xSemaphoreTake(job_done, portMAX_DELAY);
}

// ---- motion ----

static float blink_factor(int64_t now)
{
    const look_t *l = &looks[expr];
    if (l->blink <= 0) { bk.next_us = now + 30000000; return 1; }   // asleep; just woken, no blink for a while
    if (now >= bk.next_us && !bk.start_us) bk.start_us = now;
    if (bk.start_us) {
        float t = (now - bk.start_us) / 1000.0f;   // ms
        float f;
        if (t < 70) f = 1 - 0.92f * (t / 70);
        else if (t < 120) f = 0.08f;
        else if (t < 240) f = 0.08f + 0.92f * ((t - 120) / 120);
        else {
            f = 1;
            bk.start_us = 0;
            if (!bk.twice && expr != EXP_DROWSY && day_part != FACE_PART_LATE && frand() < 0.08f) {
                bk.twice = true;
                bk.next_us = now + 180000;
            } else {
                bk.twice = false;
                float lively = 1 - 0.2f * (energy > 0 ? energy : 0);
                // 4.5-11 s apart, sometimes a long stare of up to 16 s. Sleepy
                // (drowsy, or late in the evening): one slow blink every 30-60 s.
                float gap = 4.5f + 6.5f * frand();
                if (frand() < 0.2f) gap += 5;
                gap *= l->blink * lively;
                if (expr == EXP_DROWSY || day_part == FACE_PART_LATE) gap = 30 + 30 * frand();
                bk.next_us = now + (int64_t)(gap * 1e6f);
            }
        }
        return f;
    }
    return 1;
}

static void glance(int64_t now, float dt, bool steered)
{
    const look_t *l = &looks[expr];
    if (steered) {
        // an act set gl.tx/ty/tau
    } else if (now < gl.hold_until_us) {
        gl.tx = gl.ty = 0;
        gl.tau = 0.08f;
    } else if (!l->glance) {
        gl.tx = gl.ty = 0;
        gl.tau = 0.15f;
        gl.next_us = now + 1000000;
    } else if (now >= gl.next_us) {
        // Mostly small looks near the middle, sometimes further, sometimes a
        // slow drift instead of a flick; and back to you fairly often.
        float r = frand();
        if (r < 0.3f) { gl.tx = 0; gl.ty = 0; }
        else {
            float far = frand() < 0.25f ? 38 : 20;
            gl.tx = (frand() * 2 - 1) * far;
            gl.ty = (frand() * 2 - 1) * far * 0.4f;
        }
        gl.tau = frand() < 0.2f ? 0.45f : 0.06f + 0.06f * frand();
        float lively = 1 - 0.3f * energy;
        gl.next_us = now + (int64_t)((1.2f + 4.5f * frand()) * lively * 1e6f);
    }
    float k = 1 - expf(-dt / gl.tau);
    gl.x = lerp(gl.x, gl.tx, k);
    gl.y = lerp(gl.y, gl.ty, k);
}

static void reading(float dt, float *x, float *y)
{
    static const float steps[][2] = {{-22, -6}, {-8, -6}, {7, -6}, {22, -6},
                                     {-22, 4}, {-7, 4}, {8, 4}, {22, 4}};
    reading_t += dt;
    if (reading_t >= 6) reading_t -= 6;
    int i = (int)(reading_t / 0.72f);
    if (i > 7) i = 7;
    *x = steps[i][0];
    *y = steps[i][1];
}

// Hops come in short bursts of different sizes with rests between, not a
// steady beat: 1-3 hops, each 0.42-0.7 s and 55-100 % of bounce_px, often
// with a little sideways lean, then 2.5-4.5 x bounce_s of stillness.
static struct { float t, dur, h, lean, rest; int left; } hop;

static float bounce(float dt, const look_t *l, float *x)
{
    *x = 0;
    if (l->bounce_s <= 0) { hop.t = hop.dur = 0; hop.left = 0; hop.rest = 0.6f; return 0; }
    if (hop.dur <= 0) {                        // resting
        hop.rest -= dt;
        if (hop.rest > 0) return 0;
        if (hop.left <= 0) hop.left = 1 + esp_random() % 3;
        hop.dur = 0.42f + 0.28f * frand();
        hop.h = l->bounce_px * (0.55f + 0.45f * frand());
        hop.lean = frand() < 0.5f ? 0 : (frand() < 0.5f ? -1 : 1) * (3 + 4 * frand());
        hop.t = 0;
    }
    hop.t += dt;
    float p = hop.t / hop.dur;
    if (p >= 1) {
        hop.dur = 0;
        hop.rest = --hop.left > 0 ? 0.05f + 0.12f * frand() : l->bounce_s * (2.5f + 2.0f * frand());
        return 0;
    }
    // Up and down, with a small settle at the end of the last hop.
    float y = p < 0.8f ? -hop.h * sinf((float)M_PI * p / 0.8f)
                       : (hop.left == 1 ? 0.18f * hop.h * sinf((float)M_PI * (p - 0.8f) / 0.2f) : 0);
    *x = hop.lean * sinf((float)M_PI * p);
    return y;
}

static void drift(int64_t now, float k)
{
    if (now >= dr.next_us) {
        float sx = expr == EXP_NIGHT ? 18 : 10, sy = expr == EXP_NIGHT ? 12 : 8;
        dr.tx = (frand() * 2 - 1) * sx;
        dr.ty = (frand() * 2 - 1) * sy;
        dr.next_us = now + 60 * 1000000LL;
    }
    dr.x = lerp(dr.x, dr.tx, k);
    dr.y = lerp(dr.y, dr.ty, k);
}

static void tick(lv_timer_t *t)
{
    int64_t now = esp_timer_get_time();
    float dt = last_us ? (now - last_us) / 1e6f : 0.033f;
    last_us = now;
    if (dt > 0.2f) dt = 0.2f;
    if (paused) return;

    const look_t *l = &looks[expr];
    pose_t target = l->p;
    float act_hop;
    bool steered = act_run(now, dt, &target, &act_hop);
    if (!steered) micro_apply(&target, now);
    spring_pose(&cur, &vel, &target, dt);
    float k_fast = 1 - expf(-dt / 0.07f);
    glance(now, dt, steered);
    static float rx, ry;
    if (l->reading && !steered) {
        float tx, ty;
        reading(dt, &tx, &ty);
        rx = lerp(rx, tx, k_fast);
        ry = lerp(ry, ty, k_fast);
    } else {
        rx = lerp(rx, 0, k_fast);
        ry = lerp(ry, 0, k_fast);
    }
    drift(now, 1 - expf(-dt / 4.0f));
    float secs = now / 1e6f;
    float breathe = -5 * 0.5f * (1 - cosf(2 * (float)M_PI * secs / l->breathe_s));
    float hop_x, hop_y = bounce(dt, l, &hop_x);
    float ox = cur.ox + gl.x + rx + dr.x + hop_x;
    float oy = cur.oy + gl.y + ry + dr.y + breathe + hop_y + act_hop;
    float blink = blink_factor(now);

    // Skip the frame when nothing visible moved (to a quarter pixel).
    float key[16] = {roundf(ox * 4), roundf(oy * 4), roundf(blink * 200), roundf(cur.rot * 2000),
                     roundf(cur.bright * 200), roundf(cur.glow * 100),
                     roundf(cur.e[0].w * 4), roundf(cur.e[0].h * 4), roundf(cur.e[1].w * 4),
                     roundf(cur.e[1].h * 4), roundf(cur.e[0].sm * 100), roundf((cur.e[0].lid + cur.e[1].lid) * 200 + (cur.e[0].tilt - cur.e[1].tilt) * 50),
                     roundf(cur.e[0].r * 4), roundf(cur.e[1].r * 4), roundf(cur.e[1].sm * 100), roundf((cur.e[0].lid - cur.e[1].lid + cur.e[0].tilt) * 300)};
    if (!memcmp(key, last_key, sizeof key)) return;
    memcpy(last_key, key, sizeof key);

    cos_r = cosf(cur.rot);
    sin_r = sinf(cur.rot);
    reye_t e[2];
    // Squash and stretch: rising stretches, landing squashes; closing lids
    // widen the eye a touch.
    static float prev_oy, squash;
    float vy = (oy - prev_oy) / (dt > 0.001f ? dt : 0.033f);
    prev_oy = oy;
    float want_sq = fmaxf(-0.12f, fminf(0.12f, -vy * 0.0022f));
    squash = lerp(squash, want_sq, 1 - expf(-dt / 0.05f));
    // Perspective: the eye on the side she looks toward is a little bigger.
    float look = gl.x + rx;
    eye_t shaped[2];
    for (int i = 0; i < 2; i++) {
        shaped[i] = cur.e[i];
        float persp = 1 + (i == 0 ? -look : look) / 260.0f;
        shaped[i].w *= persp * (1 - squash * 0.5f) * (1 + 0.08f * (1 - blink));
        shaped[i].h *= persp * (1 + squash);
        make_eye(&e[i], &shaped[i], i, ox, oy, blink, cur.bright, cur.glow);
    }

    box_t now_box = {0};
    for (int i = 0; i < 2; i++) grow(&now_box, e[i].x1, e[i].y1, e[i].x2, e[i].y2);
    clip(&now_box);
    box_t area = now_box;
    if (last_box.any) grow(&area, last_box.x1, last_box.y1, last_box.x2, last_box.y2);
    clip(&area);
    last_box = now_box;

    int64_t t0 = esp_timer_get_time();
    render(e, area);
    static int frames;
    static int64_t spent;
    spent += esp_timer_get_time() - t0;
    if (++frames == 300) {
        ESP_LOGI(TAG, "render %.1f ms a frame", spent / 1000.0 / frames);
        frames = 0;
        spent = 0;
    }
    lv_area_t a = {area.x1, area.y1, area.x2, area.y2};
    lv_obj_invalidate_area(canvas, &(lv_area_t){a.x1 + lv_obj_get_x(canvas), a.y1 + lv_obj_get_y(canvas),
                                                  a.x2 + lv_obj_get_x(canvas), a.y2 + lv_obj_get_y(canvas)});
}

lv_obj_t *face_create(lv_obj_t *parent)
{
    init_looks();
    init_lut();
    cur = looks[EXP_IDLE].p;
    job_go = xSemaphoreCreateBinary();
    job_done = xSemaphoreCreateBinary();
    xTaskCreatePinnedToCore(helper, "face", 3072, NULL, 4, NULL, 0);
    buf = heap_caps_calloc(W * H, 2, MALLOC_CAP_SPIRAM);
    canvas = lv_canvas_create(parent);
    lv_canvas_set_buffer(canvas, buf, W, H, LV_COLOR_FORMAT_RGB565);
    lv_obj_set_pos(canvas, 0, FACE_TOP);
    lv_obj_set_clickable(canvas, false);
    int64_t now = esp_timer_get_time();
    bk.next_us = now + 1500000;
    gl.next_us = now + 2500000;
    dr.next_us = now + 60 * 1000000LL;
    lv_timer_create(tick, FRAME_MS, NULL);
    return canvas;
}

void face_set(expr_t e)
{
    if (e == expr || e >= EXP_COUNT) return;
    ESP_LOGI(TAG, "expression %d -> %d", expr, e);
    expr = e;
    reading_t = 0;
}

expr_t face_get(void) { return expr; }
void face_set_mood(float w, float e) { warmth = w; energy = e; }

void face_poke(void)
{
    int64_t now = esp_timer_get_time();
    gl.hold_until_us = now + 2500000;
    if (looks[expr].blink > 0 && !bk.start_us) bk.next_us = now + 250000;
    // Stop and look at you (but let a hello or a reaction finish).
    if (life.act >= 0 && life.act != A_LAB_DOWN && life.act != A_NOTICE_YOU && life.act != A_READ_LINE)
        life.act = -1;
}

void face_drift(int *dx, int *dy)
{
    *dx = (int)lroundf(dr.x);
    *dy = (int)lroundf(dr.y);
}

void face_pause(bool p)
{
    paused = p;
    if (!p) memset(last_key, 0, sizeof last_key);
}
