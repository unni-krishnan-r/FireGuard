// Temporary, isolated bench candidate only. No radio, shell, erase or key export.
// Both device pins must be supplied privately for this specific transition.
#include <NvsStore.h>
#include "Transition.h"
#include "PriorPin.h"
#include "EnrollmentPin.h"

class RotationStore : public fg3::NvsStore {
 public:
  static bool marker(uint8_t value) { return put("complete", value); }
  static bool incomplete() {
    uint8_t value = 1;
    return get("complete", value) && value == 0;
  }
  static bool replaceKey(const fg3::Key &key) { return put("auth", key); }
};

void setup() {
  Serial.begin(115200);
  RotationStore store;
  if (!rotation::ready(store, priorPin, enrollmentPin)) {
    Serial.println("FG3 HOLD");
    return;
  }
  // Separate one-shot protocol. Never accept an InitialEnroll packet.
  Serial.println("FG3 REKEY WAIT");
  uint32_t started = millis();
  uint8_t packet[36]{};
  size_t used = 0;
  while (used < sizeof(packet) && uint32_t(millis() - started) < 5000) {
    int value = Serial.read();
    if (value >= 0) packet[used++] = uint8_t(value);
    else delay(1);
  }
  fg3::Key candidate{};
  memcpy(candidate, packet + 4, sizeof(candidate));
  bool confirmed = used == sizeof(packet) && !memcmp(packet, "FG3R", 4) &&
                   !Serial.available() && uint32_t(millis() - started) < 5000;
  mbedtls_platform_zeroize(packet, sizeof(packet));
  bool ok = rotation::rotate(store, priorPin, enrollmentPin, candidate, confirmed);
  store.wipe(candidate);
  Serial.println(ok ? "FG3 REKEY STORED" : "FG3 HOLD");
}

void loop() { delay(1000); }
