#pragma once
#include <stdbool.h>
#include "esp_err.h"

// QMI8658 accelerometer: tells when the bot is picked up, nudged or tipped.
// A 50 Hz task compares each sample with a slowly-following gravity vector;
// a jolt or a change of tilt calls the callback (from that task).

typedef void (*imu_moved_cb_t)(void);
esp_err_t imu_start(imu_moved_cb_t cb);
