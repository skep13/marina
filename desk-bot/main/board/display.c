#include "display.h"
#include "bsp/esp-bsp.h"
#include "bsp/display.h"
#include "bsp/touch.h"
#include "esp_check.h"
#include "esp_heap_caps.h"
#include "esp_lcd_panel_io.h"
#include "esp_lcd_panel_ops.h"
#include "esp_lcd_touch.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "lvgl.h"

#define H_RES       480
#define V_RES       480
#define BUF_LINES   40                       // 2 x 38.4 KB of internal DMA RAM
#define BUF_BYTES   (H_RES * BUF_LINES * 2)

static const char *TAG = "display";

static esp_lcd_panel_handle_t panel;
static esp_lcd_panel_io_handle_t io;
static esp_lcd_touch_handle_t touch;
static lv_display_t *disp;
static SemaphoreHandle_t lock;
static volatile bool screen_on = true;
static int brightness = 80;
static display_touch_cb_t touch_cb;
static bool swallow_touch;

void display_lock(void)   { xSemaphoreTakeRecursive(lock, portMAX_DELAY); }
void display_unlock(void) { xSemaphoreGiveRecursive(lock); }

// ---- panel ----

static bool on_color_done(esp_lcd_panel_io_handle_t panel_io, esp_lcd_panel_io_event_data_t *edata, void *ctx)
{
    lv_display_flush_ready((lv_display_t *)ctx);
    return false;
}

static void flush_cb(lv_display_t *d, const lv_area_t *a, uint8_t *px)
{
    if (!screen_on) {               // panel asleep: nothing to send
        lv_display_flush_ready(d);
        return;
    }
    lv_draw_sw_rgb565_swap(px, lv_area_get_size(a));   // panel wants big-endian RGB565
    esp_err_t err = esp_lcd_panel_draw_bitmap(panel, a->x1, a->y1, a->x2 + 1, a->y2 + 1, px);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "flush failed: %s", esp_err_to_name(err));
        lv_display_flush_ready(d);
    }
}

// The CO5300 needs windows that start on an even pixel and have even sizes.
static void round_area(lv_event_t *e)
{
    lv_area_t *a = lv_event_get_param(e);
    a->x1 &= ~1;
    a->y1 &= ~1;
    a->x2 |= 1;
    a->y2 |= 1;
}

// ---- touch ----

static void touch_read(lv_indev_t *indev, lv_indev_data_t *data)
{
    esp_lcd_touch_point_data_t p[1];
    uint8_t n = 0;
    if (esp_lcd_touch_read_data(touch) == ESP_OK) {
        esp_lcd_touch_get_data(touch, p, &n, 1);
    }
    bool down = n > 0;
    if (down && touch_cb) touch_cb();

    if (!screen_on && down) swallow_touch = true;   // waking touch: don't click anything
    if (swallow_touch) {
        if (!down) swallow_touch = false;
        data->state = LV_INDEV_STATE_RELEASED;
        return;
    }
    data->state = down ? LV_INDEV_STATE_PRESSED : LV_INDEV_STATE_RELEASED;
    if (down) {
        data->point.x = p[0].x;
        data->point.y = p[0].y;
    }
}

// ---- LVGL task ----

static uint32_t tick_ms(void) { return (uint32_t)(esp_timer_get_time() / 1000); }

static void lvgl_task(void *arg)
{
    for (;;) {
        display_lock();
        uint32_t wait = lv_timer_handler();
        display_unlock();
        if (wait < 2) wait = 2;
        if (wait > 30) wait = 30;
        if (!screen_on) wait = 100;   // timers still run, at a calmer pace
        vTaskDelay(pdMS_TO_TICKS(wait));
    }
}

esp_err_t display_init(void)
{
    lock = xSemaphoreCreateRecursiveMutex();

    const bsp_display_config_t pcfg = {.max_transfer_sz = BUF_BYTES};
    ESP_RETURN_ON_ERROR(bsp_display_new(&pcfg, &panel, &io), TAG, "panel");

    // Waveshare starts at 270 degrees (MADCTL 0xA0). One clockwise
    // quarter-turn brings the display and touch back to native axes.
    ESP_RETURN_ON_ERROR(bsp_display_rotation_set(BSP_DISPLAY_ROTATE_0), TAG, "rotation");
    bsp_display_cfg_t tcfg = {
        .touch_flags = {.swap_xy = 0, .mirror_x = 0, .mirror_y = 0},
    };
    ESP_RETURN_ON_ERROR(bsp_touch_new(&tcfg, &touch), TAG, "touch");

    lv_init();
    lv_tick_set_cb(tick_ms);

    disp = lv_display_create(H_RES, V_RES);
    lv_display_set_color_format(disp, LV_COLOR_FORMAT_RGB565);
    void *b1 = heap_caps_malloc(BUF_BYTES, MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);
    void *b2 = heap_caps_malloc(BUF_BYTES, MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);
    ESP_RETURN_ON_FALSE(b1 && b2, ESP_ERR_NO_MEM, TAG, "draw buffers");
    lv_display_set_buffers(disp, b1, b2, BUF_BYTES, LV_DISPLAY_RENDER_MODE_PARTIAL);
    lv_display_set_flush_cb(disp, flush_cb);
    lv_display_add_event_cb(disp, round_area, LV_EVENT_INVALIDATE_AREA, NULL);

    const esp_lcd_panel_io_callbacks_t cbs = {.on_color_trans_done = on_color_done};
    ESP_RETURN_ON_ERROR(esp_lcd_panel_io_register_event_callbacks(io, &cbs, disp), TAG, "io cb");

    lv_indev_t *indev = lv_indev_create();
    lv_indev_set_type(indev, LV_INDEV_TYPE_POINTER);
    lv_indev_set_read_cb(indev, touch_read);
    lv_indev_set_display(indev, disp);

    display_set_brightness(brightness);

    // Core 1 for drawing; Wi-Fi and Bluetooth live on core 0.
    xTaskCreatePinnedToCore(lvgl_task, "lvgl", 8192, NULL, 4, NULL, 1);
    ESP_LOGI(TAG, "ready: %d-line DMA buffers, %u KB internal free",
             BUF_LINES, (unsigned)(heap_caps_get_free_size(MALLOC_CAP_INTERNAL) / 1024));
    return ESP_OK;
}

void display_set_brightness(int percent)
{
    if (percent < 5) percent = 5;
    if (percent > 100) percent = 100;
    brightness = percent;
    if (screen_on) bsp_display_brightness_set(percent);
}

void display_set_on(bool on)
{
    display_lock();
    if (on == screen_on) {
        display_unlock();
        return;
    }
    if (on) {
        esp_lcd_panel_disp_sleep(panel, false);
        vTaskDelay(pdMS_TO_TICKS(10));
        esp_lcd_panel_disp_on_off(panel, true);
        screen_on = true;
        bsp_display_brightness_set(brightness);
        // Everything drawn while asleep was skipped; repaint it all.
        lv_obj_invalidate(lv_layer_bottom());
        lv_obj_invalidate(lv_screen_active());
        lv_obj_invalidate(lv_layer_top());
    } else {
        bsp_display_brightness_set(0);
        screen_on = false;
        esp_lcd_panel_disp_on_off(panel, false);
        esp_lcd_panel_disp_sleep(panel, true);
    }
    display_unlock();
}

bool display_is_on(void) { return screen_on; }

void display_on_touch(display_touch_cb_t cb) { touch_cb = cb; }
