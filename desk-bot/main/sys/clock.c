#include "clock.h"
#include <stdlib.h>
#include <string.h>
#include <sys/time.h>
#include "board/rtc.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#define UK_TZ "GMT0BST,M3.5.0/1,M10.5.0"

static const char *TAG = "clock";
static const char *source = "build";
static bool set;

void clock_set_utc(time_t utc, const char *src)
{
    struct timeval tv = {.tv_sec = utc};
    settimeofday(&tv, NULL);
    pcf_write(utc);
    source = src;
    set = true;
    ESP_LOGI(TAG, "time set from %s: %lld", src, (long long)utc);
}

bool clock_is_set(void) { return set; }
const char *clock_source(void) { return source; }

void clock_init(void)
{
    setenv("TZ", UK_TZ, 1);
    tzset();

    pcf_init();
    time_t t = 0;
    if (pcf_read(&t) && t >= BUILD_EPOCH) {
        struct timeval tv = {.tv_sec = t};
        settimeofday(&tv, NULL);
        source = "RTC";
        set = true;
    } else {
        ESP_LOGW(TAG, "RTC not set; using build time until NTP or the bridge sets it");
        struct timeval tv = {.tv_sec = BUILD_EPOCH};
        settimeofday(&tv, NULL);
    }

}
