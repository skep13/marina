// Marina's desk bot: firmware for the Waveshare ESP32-S3-Touch-AMOLED-2.16.
//
//   board/   panel + touch + LVGL port, IO18 button, AXP2101, PCF85063, QMI8658
//   sys/     store, saved config, clock, serial console
//   net/     home Wi-Fi + setup page, the bridge poller
//   ui/      her face (eye renderer) and the homelab view; LVGL task only
//
// Background tasks write to the store; the UI tick reads it. Nothing but the
// LVGL task touches LVGL.

#include "nvs_flash.h"
#include "esp_event.h"
#include "esp_log.h"
#include "esp_heap_caps.h"
#include "bsp/esp-bsp.h"
#include "board/button.h"
#include "board/display.h"
#include "board/imu.h"
#include "board/pmu.h"
#include "net/bridge.h"
#include "net/wifi.h"
#include "sys/clock.h"
#include "sys/bot_config.h"
#include "sys/console.h"
#include "sys/store.h"
#include "ui/ui.h"

static const char *TAG = "bot";

void app_main(void)
{
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        nvs_flash_erase();
        nvs_flash_init();
    }
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    store_init();
    config_load();

    ESP_ERROR_CHECK(bsp_i2c_init());
    pmu_init();
    clock_init();

    ESP_ERROR_CHECK(display_init());
    display_set_brightness(config()->bright);

    display_lock();
    ui_init();
    display_unlock();

    button_init();
    imu_start(ui_moved);
    console_start();
    wifi_start();
    bridge_start();

    ESP_LOGI(TAG, "running; internal free %u (largest DMA block %u), psram free %u",
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
             (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_DMA),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
}
