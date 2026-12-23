// Single-use, isolated fixture only. No Wi-Fi, radio, sensors or command shell.
#include <NvsStore.h>
#if __has_include("EnrollmentPin.h")
#include "EnrollmentPin.h"
#else
#error "A separately authorized private EnrollmentPin.h is required"
#endif

class InitialStore : public fg3::NvsStore {
 public:
  bool absent() {
    nvs_handle_t h;
    const esp_err_t result = nvs_open(space, NVS_READONLY, &h);
    if (result == ESP_OK) nvs_close(h);
    // Even an empty namespace can be evidence of interrupted enrollment.
    return result == ESP_ERR_NVS_NOT_FOUND;
  }
  bool writeKey(const fg3::Key &key) { return put("auth", key); }
  bool markComplete() { return put("complete", uint8_t(1)); }
};

void setup() {
  Serial.begin(115200);
  InitialStore store;
  if (!store.target(enrollmentPin, enrollmentPin.peer) || !store.absent()) {
    Serial.println("FG3 HOLD");
    return;
  }
  // A single fixed binary transfer on a physically protected connection.
  // No line editor, echo, retries, read-out, replacement or erase operation.
  Serial.setTimeout(5000);
  Serial.println("FG3 WAIT");
  char consent[4]{};
  fg3::Key key{};
  const bool authorized = Serial.readBytes(consent, 4) == 4 && !memcmp(consent, "FG3I", 4);
  const bool ok = authorized && Serial.readBytes(key, sizeof(key)) == sizeof(key) &&
                  fg3::enroll(store, enrollmentPin, authorized, key);
  store.wipe(key);
  Serial.println(ok ? "FG3 STORED" : "FG3 HOLD");
}

void loop() { delay(1000); }
