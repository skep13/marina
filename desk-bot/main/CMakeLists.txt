idf_component_register(
    SRCS
        "main.c"
        "board/display.c" "board/button.c" "board/pmu.c" "board/rtc.c" "board/imu.c"
        "sys/store.c" "sys/config.c" "sys/clock.c" "sys/console.c" "sys/util.c"
        "net/wifi.c" "net/portal.c" "net/bridge.c" "net/arp_pin.c"
        "ui/lv_mem_psram.c" "ui/face.c" "ui/ui.c"
    INCLUDE_DIRS "."
    EMBED_FILES "assets/fonts/SourceSerif4-Regular.ttf" "assets/fonts/SourceSerif4-It.ttf"
    PRIV_REQUIRES
        esp_driver_gpio esp_driver_usb_serial_jtag esp_timer nvs_flash esp_lcd
        esp_event json esp_wifi esp_netif esp_http_client esp_http_server lwip esp_app_format
)

# Fallback clock: if the RTC has never been set, start from the build time.
string(TIMESTAMP BUILD_EPOCH "%s" UTC)
target_compile_definitions(${COMPONENT_LIB} PRIVATE BUILD_EPOCH=${BUILD_EPOCH})

# LVGL calls these from its own library, which links after main: pull the
# PSRAM allocator in explicitly.
target_link_libraries(${COMPONENT_LIB} INTERFACE "-u lv_mem_init")
