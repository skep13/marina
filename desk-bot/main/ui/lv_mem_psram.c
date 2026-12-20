// LVGL's heap in PSRAM. Widgets, styles and glyph caches are many small
// allocations; with plain malloc those land in internal RAM, which Wi-Fi,
// Bluetooth and the display DMA buffers need.

#include "lvgl.h"
#include "esp_heap_caps.h"

#define PREFER MALLOC_CAP_SPIRAM, MALLOC_CAP_INTERNAL

void lv_mem_init(void) {}
void lv_mem_deinit(void) {}
lv_mem_pool_t lv_mem_add_pool(void *mem, size_t bytes) { return NULL; }
void lv_mem_remove_pool(lv_mem_pool_t pool) {}
void *lv_malloc_core(size_t size) { return heap_caps_malloc_prefer(size, 2, PREFER); }
void *lv_realloc_core(void *p, size_t size) { return heap_caps_realloc_prefer(p, size, 2, PREFER); }
void lv_free_core(void *p) { heap_caps_free(p); }
void lv_mem_monitor_core(lv_mem_monitor_t *mon) {}
lv_result_t lv_mem_test_core(void) { return LV_RESULT_OK; }
