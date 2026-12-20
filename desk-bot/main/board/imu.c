#include "imu.h"
#include <math.h>
#include "bsp/esp-bsp.h"
#include "driver/i2c_master.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#define REG_WHO_AM_I 0x00   // reads 0x05
#define REG_CTRL1    0x02
#define REG_CTRL2    0x03   // accel range and rate
#define REG_CTRL7    0x08   // sensor enable
#define REG_AX_L     0x35
#define LSB_PER_G    8192.0f   // ±4 g

#define JOLT_G       0.35f     // sudden change from the resting vector (a tap on the glass is ~0.2)
#define TILT_COS     0.94f     // ~20° away from where it rested
#define QUIET_US     (1500 * 1000)

static const char *TAG = "imu";
static i2c_master_dev_handle_t dev;
static imu_moved_cb_t moved;

static esp_err_t wr(uint8_t reg, uint8_t v)
{
    uint8_t b[2] = {reg, v};
    return i2c_master_transmit(dev, b, 2, 50);
}

static bool read_accel(float a[3])
{
    uint8_t reg = REG_AX_L, b[6];
    if (i2c_master_transmit_receive(dev, &reg, 1, b, 6, 50) != ESP_OK) return false;
    for (int i = 0; i < 3; i++) a[i] = (int16_t)(b[2 * i] | b[2 * i + 1] << 8) / LSB_PER_G;
    return true;
}

static void loop(void *arg)
{
    float rest[3] = {0, 0, 1}, slow[3] = {0, 0, 1};
    bool primed = false;
    int64_t last_fire = 0, rest_at = 0;
    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(20));
        float a[3];
        if (!read_accel(a)) continue;
        if (!primed) {
            for (int i = 0; i < 3; i++) rest[i] = slow[i] = a[i];
            primed = true;
            continue;
        }
        int64_t now = esp_timer_get_time();
        float jolt = 0, dot = 0, nr = 0, ns = 0;
        for (int i = 0; i < 3; i++) {
            slow[i] += 0.04f * (a[i] - slow[i]);
            float d = a[i] - slow[i];
            jolt += d * d;
            dot += rest[i] * slow[i];
            nr += rest[i] * rest[i];
            ns += slow[i] * slow[i];
        }
        float cosang = dot / (sqrtf(nr * ns) + 1e-6f);
        bool fire = sqrtf(jolt) > JOLT_G || cosang < TILT_COS;
        if (fire && now - last_fire > QUIET_US) {
            last_fire = now;
            ESP_LOGI(TAG, "moved (jolt %.3f g, tilt %.0f deg)", sqrtf(jolt),
                     acosf(fminf(1, fmaxf(-1, cosang))) * 57.3f);
            if (moved) moved();
        }
        // Once it has been still for a while, that's the new resting pose.
        if (sqrtf(jolt) > 0.03f) rest_at = now;
        else if (now - rest_at > 3 * 1000000LL) {
            for (int i = 0; i < 3; i++) rest[i] = slow[i];
            rest_at = now;
        }
    }
}

esp_err_t imu_start(imu_moved_cb_t cb)
{
    moved = cb;
    i2c_master_bus_handle_t bus = bsp_i2c_get_handle();
    uint8_t addr = 0;
    if (i2c_master_probe(bus, 0x6B, 50) == ESP_OK) addr = 0x6B;
    else if (i2c_master_probe(bus, 0x6A, 50) == ESP_OK) addr = 0x6A;
    if (!addr) {
        ESP_LOGW(TAG, "QMI8658 not found; no pick-up wake");
        return ESP_ERR_NOT_FOUND;
    }
    i2c_device_config_t cfg = {.dev_addr_length = I2C_ADDR_BIT_LEN_7, .device_address = addr,
                               .scl_speed_hz = 400000};
    ESP_ERROR_CHECK(i2c_master_bus_add_device(bus, &cfg, &dev));
    uint8_t reg = REG_WHO_AM_I, who = 0;
    i2c_master_transmit_receive(dev, &reg, 1, &who, 1, 50);
    wr(REG_CTRL1, 0x40);        // register auto-increment, little endian
    wr(REG_CTRL2, 0x16);        // ±4 g, 125 Hz
    wr(REG_CTRL7, 0x01);        // accelerometer on
    ESP_LOGI(TAG, "QMI8658 at 0x%02x (id 0x%02x)", addr, who);
    xTaskCreatePinnedToCore(loop, "imu", 3072, NULL, 3, NULL, 0);
    return ESP_OK;
}
