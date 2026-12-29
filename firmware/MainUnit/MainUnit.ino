// USB always remains available. Only a private configuration enables Firebase.
#include <FireGuardRadio.h>
#include <NvsGuard.h>
#include <FireGuardProof.h>
#include <esp_idf_version.h>

#if __has_include("LocalConfig.h")
#include "LocalConfig.h"
#else
static constexpr Binding registry[] = {{}};
#endif
constexpr size_t roomCount = sizeof(registry) / sizeof(Binding);
#if __has_include("FirebaseConfig.h")
#include "FirebaseConfig.h"
#include "FirebaseRelay.h"
#define FG_WIRELESS 1
#else
#define FG_WIRELESS 0
#endif

QueueHandle_t readingQueue = nullptr;
QueueHandle_t probes[roomCount] = {};
struct Packet { uint8_t len; fg3::Frame frame; };
portMUX_TYPE counterLock = portMUX_INITIALIZER_UNLOCKED;
Counters counters;
RadioRetry radio;
bool configured = false;

void handleData(const uint8_t *source, const uint8_t *data, int len) {
  // ESP-NOW receive callback runs in the Wi-Fi task. No waits or serial I/O.
  if (data && len == int(sizeof(discovery::Message))) {
    size_t i = discovery::registeredPeer(registry, roomCount, source);
    if (i < roomCount && !memcmp(data, "FGC?", 4)) xQueueOverwrite(probes[i], data);
    return;
  }
  Outcome result = Outcome::BadPacket;
  Packet packet{};
  if (source && data && ((len == int(fg3::DATA) &&
      (!memcmp(data, "FG3D", 4) || !memcmp(data, "FG3U", 4)
#ifdef FIREGUARD_BOOT_TRIAL
       || !memcmp(data,"FG4H",4) || !memcmp(data,"FG4R",4)
#endif
      )) ||
      (len == int(fg3::CONTROL) && !memcmp(data, "FG3P", 4)))) {
    const Binding *route = fg3::route(registry, roomCount, data);
    if (!route) result = Outcome::RoomMismatch;
    else if (!sameField(route->address, source)) result = Outcome::UnknownSender;
    else {
      packet.len = uint8_t(len);
      memcpy(packet.frame.raw, data, len);
      result = xQueueSend(readingQueue, &packet, 0) == pdTRUE ? Outcome::Queued : Outcome::Full;
    }
  } else if (data && len == int(sizeof(Reading))) {
    Reading reading;
    memcpy(&reading, data, sizeof(reading));
    result = receiveReading(registry, roomCount, source, reading,
      [&packet](const Reading &r) {
        packet.len = sizeof(r);
        memcpy(packet.frame.raw, &r, sizeof(r));
        return xQueueSend(readingQueue, &packet, 0) == pdTRUE;
      });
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
  for (auto &queue : probes) {
    if (!queue) queue = xQueueCreate(1, sizeof(discovery::Message));
    if (!queue) return false;
  }
  if (!readingQueue) readingQueue = xQueueCreate(20, sizeof(Packet));
  if (!readingQueue) {
    Serial.println("[ERROR] Queue creation failed");
    return false;
  }
  if (!beginRadio()) return false;
  for (const auto &entry : registry) {
    esp_now_peer_info_t peer = {};
    memcpy(peer.peer_addr, entry.address, 6);
    peer.channel = 0; // Follow the associated AP, including channel switches.
    peer.ifidx = WIFI_IF_STA;
    if (esp_now_add_peer(&peer) != ESP_OK) {
      esp_now_deinit();
      return false;
    }
  }
  if (esp_now_register_recv_cb(onReceive) != ESP_OK) {
    Serial.println("[ERROR] Callback setup failed");
    esp_now_deinit();
    return false;
  }
  Serial.println("[SYSTEM] Gateway ready");
  Serial.println("[SYSTEM] Waiting for RoomNodes...");
  return true;
}

void answerDiscovery(uint32_t now) {
  static uint32_t sent[roomCount] = {};
  for (size_t i=0; i<roomCount; ++i) {
    discovery::Message request;
    if (uint32_t(now-sent[i]) < 80 || xQueueReceive(probes[i], &request, 0) != pdTRUE ||
        !request.is('?') || request.channel != activeChannel()) continue;
    sent[i] = now;
    request.magic[3] = '!';
    esp_now_send(registry[i].address, reinterpret_cast<const uint8_t *>(&request), sizeof(request));
  }
}

void setup() {
  Serial.begin(115200);
  Serial.println("[INIT] Gateway USB serial; automatic-channel ESP-NOW");
  configured = fg3::storageReady() && validRegistry(registry, roomCount);
#if FG_WIRELESS
  if (configured) relay::start();
#endif
  if (!configured) Serial.println("[ERROR] invalid or missing registration; radio disabled");
}

// The host and RoomNode authenticate each other. The Gateway routes only.
void forwardRequest() {
  static char line[5 + 2 * fg3::CONTROL];
  static size_t used = 0;
  static bool discard = false;
  for (unsigned i = 0; i < 256 && Serial.available(); ++i) {
    int c = Serial.read();
    if (c < 0) break;
    if (c != '\n') {
      if (used == sizeof(line)) discard = true;
      else line[used++] = char(c);
      continue;
    }
    fg3::Request q{};
    if (radio.ready && !discard && fg3::request(line, used, q)) {
      const Binding *dest = fg3::route(registry, roomCount, q.raw);
      if (dest && esp_now_send(dest->address, q.raw, sizeof(q)) != ESP_OK)
        Serial.println("[TX] challenge unavailable");
    }
    used = 0;
    discard = false;
  }
}

void loop() {
  if (!configured) {
    delay(100);
    return;
  }
  uint32_t now = millis();
#if FG_WIRELESS
  if (radio.ready) relay::network(now);
#endif
  serviceRadio(radio, now, initializeGateway, FG_WIRELESS);
  if (radio.ready) answerDiscovery(now);
  forwardRequest();
  Packet packet;
  if (!readingQueue) delay(50);
  else if (xQueueReceive(readingQueue, &packet, pdMS_TO_TICKS(10)) == pdTRUE) {
    if (packet.len == sizeof(Reading)) {
      Reading r;
      memcpy(&r, packet.frame.raw, sizeof(r));
      Serial.printf(DATA_FORMAT, r.room, (unsigned long)r.seq, r.temp, r.hum, r.gas, r.flame);
    } else {
      static const char hex[] = "0123456789abcdef";
      char line[6 + 2 * fg3::DATA + 1];
      memcpy(line, "DATA3,", 6);
      size_t n = 6;
      for (size_t i = 0; i < packet.len; ++i) {
        uint8_t b = packet.frame.raw[i];
        line[n++] = hex[b >> 4];
        line[n++] = hex[b & 15];
      }
      line[n++] = '\n';
      Serial.write(reinterpret_cast<const uint8_t *>(line), n);
#if FG_WIRELESS
      relay::offer(packet.frame, packet.len);
#endif
    }
  }
  static uint32_t lastReport = 0;
  if (uint32_t(now - lastReport) >= 5000) {
    lastReport = now;
    portENTER_CRITICAL(&counterLock);
    Counters snapshot = counters;
    portEXIT_CRITICAL(&counterLock);
    Serial.printf("[RX] ready=%u channel_target=%u queued=%lu rejected=%lu bad=%lu unknown=%lu mismatch=%lu overflow=%lu\n",
                  unsigned(radio.ready), unsigned(activeChannel()), (unsigned long)snapshot.queued,
                  (unsigned long)snapshot.rejected(), (unsigned long)snapshot.bad,
                  (unsigned long)snapshot.unknown, (unsigned long)snapshot.mismatch,
                  (unsigned long)snapshot.full);
  }
}
