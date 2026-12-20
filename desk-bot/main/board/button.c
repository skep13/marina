#include "button.h"
#include "driver/gpio.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "board/display.h"

#define PIN        GPIO_NUM_18
#define LONG_MS    800
#define SAMPLE_MS  10
#define SAMPLE_OFF_MS 40   // screen off: fewer wake-ups, still catches a press

static QueueHandle_t events;

static void task(void *arg)
{
    int stable = 1, count = 0;
    int64_t down_at = 0;
    bool long_sent = false;
    for (;;) {
        int level = gpio_get_level(PIN);
        // Debounce: a level has to hold for 3 samples (30 ms).
        if (level != stable) {
            if (++count >= 3) {
                stable = level;
                count = 0;
                if (stable == 0) {
                    down_at = esp_timer_get_time();
                    long_sent = false;
                } else if (!long_sent) {
                    button_event_t ev = BUTTON_SHORT;
                    xQueueSend(events, &ev, 0);
                }
            }
        } else {
            count = 0;
        }
        if (stable == 0 && !long_sent && esp_timer_get_time() - down_at > LONG_MS * 1000) {
            long_sent = true;
            button_event_t ev = BUTTON_LONG;
            xQueueSend(events, &ev, 0);
        }
        vTaskDelay(pdMS_TO_TICKS(display_is_on() || stable == 0 ? SAMPLE_MS : SAMPLE_OFF_MS));
    }
}

void button_init(void)
{
    gpio_config_t io = {
        .pin_bit_mask = 1ULL << PIN,
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_ENABLE,
    };
    gpio_config(&io);
    events = xQueueCreate(8, sizeof(button_event_t));
    xTaskCreatePinnedToCore(task, "button", 2560, NULL, 5, NULL, 0);
}

button_event_t button_poll(void)
{
    button_event_t ev = BUTTON_NONE;
    if (events) xQueueReceive(events, &ev, 0);
    return ev;
}
