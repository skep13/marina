#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <time.h>

// What the background tasks know, for the UI. Writers (Wi-Fi, the bridge
// poller, the IMU) take the lock, change things and bump `version`; the UI
// tick copies the store when the version moves. Nothing but the LVGL task
// touches LVGL.

#define LABS_MAX 4

typedef enum {
    BOT_IDLE, BOT_CHATTING, BOT_FREE_TIME, BOT_WORKING,
    BOT_SHOW, BOT_APPROVAL, BOT_DONE, BOT_NIGHT,
} bot_state_t;

typedef enum { PART_DAY, PART_EARLY, PART_LATE, PART_NIGHT } part_t;

typedef enum {
    NET_OFF,          // no Wi-Fi saved, setup network not up yet
    NET_CONNECTING,   // joining the saved network
    NET_UP,           // on the home network
    NET_SETUP,        // own "Marina-setup" network is up for the phone
} net_state_t;

typedef struct {
    char name[12];
    int8_t up;        // 1 up, 0 down, -1 unknown
    float temp;       // °C, NAN if unknown
    float load;       // 1-min load, NAN if unknown
} lab_t;

typedef struct {
    uint32_t version;

    // Network
    net_state_t net;
    char ip[16];
    char setup_ssid[24];
    char setup_pass[16];
    bool have_wifi;          // a home network is saved
    bool have_key;           // a bot key is saved

    // Bridge
    bool bridge_ok;          // last poll answered
    time_t bridge_at;        // last good answer (uptime seconds)
    char bridge_error[48];
    bool have_status;        // at least one good answer since boot

    bot_state_t state;
    float warmth, energy;
    part_t part;
    char line[100];
    long line_at;
    char job[72];
    float progress;          // 0..1, or <0 when unknown
    bool show;
    char approval_id[48];
    char approval_text[180];
    int answer_status;
    int8_t can_answer;       // 1 buttons, 0 the bridge refuses answers, -1 unknown
    lab_t labs[LABS_MAX];
    int lab_count;
    char model[48];

    // Her latest reply to the owner, anywhere (contract v1.1 `reply`).
    char reply[200];
    long reply_at;           // unix, 0 none
    char reply_look[16];     // her feeling in it (a look name), may be empty
    char reply_act[16];

    // Her own choice for the face (contract v1.1), or face_id empty.
    char face_id[40];
    char face_look[16];      // name, as sent
    char face_act[16];
    char face_line[100];
    time_t face_until;       // unix seconds
} store_t;

void store_init(void);
store_t *store_lock(void);
void store_unlock(bool changed);
uint32_t store_version(void);
// A copy of the whole store (taken under the lock).
void store_copy(store_t *out);
