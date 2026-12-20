#pragma once
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "esp_err.h"

// PCF85063 real-time clock on the shared I2C bus. Stores UTC.
esp_err_t pcf_init(void);
// Returns false if the chip's clock was stopped (never set, or lost power).
bool pcf_read(time_t *utc);
esp_err_t pcf_write(time_t utc);
