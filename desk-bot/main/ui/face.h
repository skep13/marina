#pragma once
#include <stdint.h>
#include "lvgl.h"

// Marina's face: two glowing rounded eyes, orange on the viewer's left and
// blue on the right, on true black. Drawn by a small signed-distance
// renderer into an RGB565 canvas (480x320, PSRAM), redrawing only the
// rectangle the eyes moved through. Expressions blend into each other;
// breathing, irregular blinks, glances and a slow burn-in drift run on top.

typedef enum {
    EXP_IDLE, EXP_FOND, EXP_COOL, EXP_CHAT, EXP_CURIOUS, EXP_WORKING,
    EXP_SHOW, EXP_APPROVAL, EXP_DONE, EXP_NIGHT, EXP_DROWSY, EXP_WORRIED,
    EXP_SETUP, EXP_SURPRISED, EXP_SHY, EXP_SAD, EXP_SCEPTICAL, EXP_COUNT
} expr_t;

#define FACE_TOP 40          // canvas y on the screen
#define FACE_H   320

lv_obj_t *face_create(lv_obj_t *parent);
void face_set(expr_t e);
expr_t face_get(void);
void face_set_mood(float warmth, float energy);   // -1..1: picks idle micro-expressions, blink pace
void face_poke(void);                   // touched or picked up: look at them, blink
void face_drift(int *dx, int *dy);      // the burn-in offset, for text to follow
void face_pause(bool paused);           // stop drawing (e.g. homelab view showing)

// Things that happen in her world, for the face to react to.
typedef enum { FACE_EV_LINE, FACE_EV_LAB_DOWN, FACE_EV_LAB_UP, FACE_EV_YOU } face_event_t;
void face_react(face_event_t ev);
typedef enum { FACE_PART_DAY, FACE_PART_EARLY, FACE_PART_LATE } face_part_t;
void face_set_part(face_part_t p);           // mornings she stretches, late she dozes

// Marina's own choices (contract v1.1 `face`): by name, -1 if unknown.
int face_look_by_name(const char *name);   // an expr_t
int face_act_by_name(const char *name);
void face_do_act(int act);                 // from face_act_by_name
