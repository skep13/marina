#pragma once
#include <stdbool.h>
#include "esp_err.h"

// AXP2101 power chip: read-only status, plus switching on the fuel gauge.
typedef struct {
    bool battery;    // battery connected
    bool usb;        // USB power present
    bool charging;
    int  percent;    // 0..100, or -1 without a battery
} pmu_status_t;

esp_err_t pmu_init(void);
pmu_status_t pmu_read(void);
