#include "pmu.h"
#include "bsp/esp-bsp.h"
#include "driver/i2c_master.h"
#include "esp_log.h"

#define AXP2101_ADDR   0x34
#define REG_STATUS1    0x00   // bit5 VBUS good, bit3 battery present
#define REG_STATUS2    0x01   // bits 7:5 = 001 while charging
#define REG_GAUGE_CTRL 0x18   // bit3 fuel gauge enable
#define REG_BAT_DET    0x68   // bit0 battery detection enable
#define REG_PERCENT    0xA4

static const char *TAG = "pmu";
static i2c_master_dev_handle_t dev;

static int rd(uint8_t reg)
{
    uint8_t v;
    if (i2c_master_transmit_receive(dev, &reg, 1, &v, 1, 100) != ESP_OK) return -1;
    return v;
}

static void set_bit(uint8_t reg, uint8_t bit)
{
    int v = rd(reg);
    if (v < 0) return;
    uint8_t b[2] = {reg, (uint8_t)(v | (1 << bit))};
    i2c_master_transmit(dev, b, 2, 100);
}

esp_err_t pmu_init(void)
{
    i2c_master_bus_handle_t bus = bsp_i2c_get_handle();
    esp_err_t err = i2c_master_probe(bus, AXP2101_ADDR, 100);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "AXP2101 not found");
        return err;
    }
    i2c_device_config_t cfg = {
        .dev_addr_length = I2C_ADDR_BIT_LEN_7,
        .device_address = AXP2101_ADDR,
        .scl_speed_hz = 400000,
    };
    ESP_ERROR_CHECK(i2c_master_bus_add_device(bus, &cfg, &dev));
    // Only turn on measurement. Charger settings are left at the chip's defaults.
    set_bit(REG_BAT_DET, 0);
    set_bit(REG_GAUGE_CTRL, 3);
    return ESP_OK;
}

pmu_status_t pmu_read(void)
{
    pmu_status_t s = {.percent = -1};
    if (!dev) return s;
    int s1 = rd(REG_STATUS1), s2 = rd(REG_STATUS2);
    if (s1 < 0) return s;
    s.usb = s1 & (1 << 5);
    s.battery = s1 & (1 << 3);
    s.charging = s2 >= 0 && ((s2 >> 5) & 0x07) == 0x01;
    if (s.battery) {
        int p = rd(REG_PERCENT);
        s.percent = (p >= 0 && p <= 100) ? p : -1;
    }
    return s;
}
