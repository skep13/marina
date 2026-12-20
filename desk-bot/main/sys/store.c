#include "store.h"
#include <math.h>
#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

static store_t s;
static SemaphoreHandle_t mu;

void store_init(void)
{
    mu = xSemaphoreCreateMutex();
    memset(&s, 0, sizeof s);
    s.warmth = 0.3f;
    s.energy = 0.1f;
    s.progress = -1;
    s.can_answer = -1;
}

store_t *store_lock(void)
{
    xSemaphoreTake(mu, portMAX_DELAY);
    return &s;
}

void store_unlock(bool changed)
{
    if (changed) s.version++;
    xSemaphoreGive(mu);
}

uint32_t store_version(void) { return s.version; }

void store_copy(store_t *out)
{
    xSemaphoreTake(mu, portMAX_DELAY);
    *out = s;
    xSemaphoreGive(mu);
}
