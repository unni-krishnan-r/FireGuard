// Sanitized fixed-channel Gateway. No router credentials or remote service.
#include <FireGuardRadio.h>
#include <esp_idf_version.h>

#if __has_include("LocalConfig.h")
#include "LocalConfig.h"
#else
static constexpr Binding registry[] = {{}};
#endif
constexpr size_t roomCount = sizeof(registry) / sizeof(Binding);

QueueHandle_t readingQueue = nullptr;
portMUX_TYPE counterLock = portMUX_INITIALIZER_UNLOCKED;
Counters counters;
RadioRetry radio;
bool configured = false;

void handleData(const uint8_t *source, const uint8_t *data, int len) {
  // ESP-NOW receive callback runs in the Wi-Fi task. No waits or serial I/O.
  Outcome result = Outcome::BadPacket;
  if (data && len == int(sizeof(Reading))) {
    Reading reading;
    memcpy(&reading, data, sizeof(reading));
    result = receiveReading(registry, roomCount, source, reading,
      [](const Reading &r) { return xQueueSend(readingQueue, &r, 0) == pdTRUE; });
  }
  portENTER_CRITICAL(&counterLock);
  counters.record(result);
  portEXIT_CRITICAL(&counterLock);
}

#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 0, 0)
void onReceive(const esp_now_recv_info_t *info, const uint8_t *data, int len) {
  handleData(info ? info->src_addr : nullptr, data, len);
}
#else
void onReceive(const uint8_t *source, const uint8_t *data, int len) {
  handleData(source, data, len);
}
#endif

bool initializeGateway() {
  if (!readingQueue) readingQueue = xQueueCreate(20, sizeof(Reading));
  if (!readingQueue) {
    Serial.println("[ERROR] Queue creation failed");
    return false;
  }
  if (!beginRadio()) return false;
  if (esp_now_register_recv_cb(onReceive) != ESP_OK) {
    Serial.println("[ERROR] Callback setup failed");
    esp_now_deinit();
    return false;
  }
  Serial.println("[SYSTEM] Gateway ready");
  Serial.println("[SYSTEM] Waiting for RoomNodes...");
  return true;
}

void setup() {
  Serial.begin(115200);
  Serial.println("[INIT] Gateway USB serial; fixed-channel ESP-NOW");
  configured = validRegistry(registry, roomCount);
  if (!configured) Serial.println("[ERROR] invalid or missing registration; radio disabled");
}

void loop() {
  if (!configured) {
    delay(100);
    return;
  }
  uint32_t now = millis();
  serviceRadio(radio, now, initializeGateway);
  Reading r;
  if (!readingQueue) delay(50);
  else if (xQueueReceive(readingQueue, &r, pdMS_TO_TICKS(50)) == pdTRUE) {
    Serial.printf(DATA_FORMAT, r.room, (unsigned long)r.seq, r.temp, r.hum, r.gas, r.flame);
  }
  static uint32_t lastReport = 0;
  if (uint32_t(now - lastReport) >= 5000) {
    lastReport = now;
    portENTER_CRITICAL(&counterLock);
    Counters snapshot = counters;
    portEXIT_CRITICAL(&counterLock);
    Serial.printf("[RX] ready=%u channel_target=%u queued=%lu rejected=%lu bad=%lu unknown=%lu mismatch=%lu overflow=%lu\n",
                  unsigned(radio.ready), unsigned(RADIO_CHANNEL), (unsigned long)snapshot.queued,
                  (unsigned long)snapshot.rejected(), (unsigned long)snapshot.bad,
                  (unsigned long)snapshot.unknown, (unsigned long)snapshot.mismatch,
                  (unsigned long)snapshot.full);
  }
}
