#include "rtc.h"
#include "bsp/esp-bsp.h"
#include "driver/i2c_master.h"
#include "esp_log.h"

#define PCF85063_ADDR 0x51
#define REG_SECONDS   0x04   // seconds..years run 0x04..0x0A, BCD

static const char *TAG = "rtc";
static i2c_master_dev_handle_t dev;

static uint8_t bcd2bin(uint8_t v) { return (v >> 4) * 10 + (v & 0x0F); }
static uint8_t bin2bcd(uint8_t v) { return ((v / 10) << 4) | (v % 10); }

esp_err_t pcf_init(void)
{
    i2c_master_bus_handle_t bus = bsp_i2c_get_handle();
    esp_err_t err = i2c_master_probe(bus, PCF85063_ADDR, 100);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "PCF85063 not found at 0x%02x", PCF85063_ADDR);
        return err;
    }
    i2c_device_config_t cfg = {
        .dev_addr_length = I2C_ADDR_BIT_LEN_7,
        .device_address = PCF85063_ADDR,
        .scl_speed_hz = 400000,
    };
    return i2c_master_bus_add_device(bus, &cfg, &dev);
}

bool pcf_read(time_t *utc)
{
    if (!dev) return false;
    uint8_t reg = REG_SECONDS, b[7];
    if (i2c_master_transmit_receive(dev, &reg, 1, b, sizeof b, 100) != ESP_OK) return false;
    bool stopped = b[0] & 0x80;   // OS flag: oscillator stopped since last set
    struct tm t = {
        .tm_sec  = bcd2bin(b[0] & 0x7F),
        .tm_min  = bcd2bin(b[1] & 0x7F),
        .tm_hour = bcd2bin(b[2] & 0x3F),
        .tm_mday = bcd2bin(b[3] & 0x3F),
        .tm_mon  = bcd2bin(b[5] & 0x1F) - 1,
        .tm_year = bcd2bin(b[6]) + 100,
    };
    // Interpret as UTC regardless of the TZ setting.
    char *tz = getenv("TZ");
    char saved[64] = "";
    if (tz) strlcpy(saved, tz, sizeof saved);
    setenv("TZ", "UTC0", 1); tzset();
    *utc = mktime(&t);
    if (saved[0]) setenv("TZ", saved, 1); else unsetenv("TZ");
    tzset();
    return !stopped;
}

esp_err_t pcf_write(time_t utc)
{
    if (!dev) return ESP_ERR_INVALID_STATE;
    struct tm t;
    gmtime_r(&utc, &t);
    uint8_t b[8] = {
        REG_SECONDS,
        bin2bcd(t.tm_sec),            // writing seconds also clears the OS flag
        bin2bcd(t.tm_min),
        bin2bcd(t.tm_hour),
        bin2bcd(t.tm_mday),
        (uint8_t)t.tm_wday,
        bin2bcd(t.tm_mon + 1),
        bin2bcd(t.tm_year % 100),
    };
    return i2c_master_transmit(dev, b, sizeof b, 100);
}
