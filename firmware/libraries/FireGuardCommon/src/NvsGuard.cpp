#include "NvsGuard.h"
#include <nvs_flash.h>

extern "C" esp_err_t __real_nvs_flash_init(void);
namespace {
fg3::Startup startup;
// Keep a live link dependency even if --wrap is accidentally omitted.
esp_err_t (*volatile initialize)() = __real_nvs_flash_init;
}

extern "C" esp_err_t __wrap_nvs_flash_init(void) {
  if (startup.failed) return ESP_FAIL;
  return startup.observe(initialize() == ESP_OK) ? ESP_OK : ESP_FAIL;
}

bool fg3::storageReady() {
  return initialize && startup.ready && !startup.failed;
}
