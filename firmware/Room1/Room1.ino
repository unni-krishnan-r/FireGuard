// Sanitized RoomNode. LocalConfig supplies this room and its Gateway destination.
#include <FireGuardRadio.h>
#include <RoomProof.h>
#ifdef FIREGUARD_BOOT_TRIAL
#include "BootContext.h"
#endif
#if __has_include("EnrollmentPin.h")
#include "EnrollmentPin.h"
#else
static constexpr fg3::Pin enrollmentPin{};
#endif
#include <esp_idf_version.h>
#include <DHT.h>
#include <math.h>
#if __has_include("LocalConfig.h")
#include "LocalConfig.h"
#else
static constexpr Binding gatewayPeer = {};
#endif

RadioRetry radio;
fg3::RoomProof proof;
QueueHandle_t commands = nullptr;
QueueHandle_t hints = nullptr;
discovery::Tracker tracker;
portMUX_TYPE proofMux = portMUX_INITIALIZER_UNLOCKED;
uint32_t proofDrops = 0;

#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 0, 0)
void receiveProof(const esp_now_recv_info_t *info, const uint8_t *data, int len) {
  const uint8_t *address = info ? info->src_addr : nullptr;
#else
void receiveProof(const uint8_t *address, const uint8_t *data, int len) {
#endif
  if (address && data && len == int(sizeof(discovery::Message)) &&
      sameField(gatewayPeer.address, address) && !memcmp(data, "FGC!", 4)) {
    xQueueOverwrite(hints, data);
    return;
  }
  if (address && data && len == int(fg3::CONTROL) &&
      sameField(gatewayPeer.address, address) && (!memcmp(data, "FG3Q", 4)
#ifdef FIREGUARD_BOOT_TRIAL
        || !memcmp(data,"FG4A",4) || !memcmp(data,"FG4C",4)
#endif
      ) &&
      fg3::route(&gatewayPeer, 1, data)) {
    if (xQueueSend(commands, data, 0) != pdTRUE) {
      portENTER_CRITICAL(&proofMux);
      if (proofDrops != UINT32_MAX) ++proofDrops;
      portEXIT_CRITICAL(&proofMux);
    }
  }
}
bool configured = false;
#define ENABLE_DHT22 true
#define ENABLE_FLAME true
#define ENABLE_MQ2   true

#define ENABLE_FLAME_DIGITAL false

#define SEND_MS 2000

#define DHT_PIN       27
#define DHT_TYPE      DHT22

#define FLAME_AO_PIN  35
#define FLAME_DO_PIN  32

#define MQ2_AO_PIN    34

#define ADC_SAMPLES 10

const uint32_t MQ2_WARMUP_MS = 600000UL;

const int SENSOR_UNAVAILABLE = -1;

DHT dht(DHT_PIN, DHT_TYPE);

Reading reading;
uint32_t sequenceNumber = 0, lastSendTime = 0, mq2StartTime = 0;
int readAnalogAverage(uint8_t pin) {

  uint32_t total = 0;

  for (int i = 0; i < ADC_SAMPLES; i++) {
    total += analogRead(pin);
    delay(2);
  }

  return total / ADC_SAMPLES;
}

void readDHT22(Reading &r) {

  r.temp = NAN;
  r.hum = NAN;

  if (!ENABLE_DHT22) {
    return;
  }

  float temperature = dht.readTemperature();
  float humidity = dht.readHumidity();

  if (!acceptDhtFields(r, temperature, humidity))
    Serial.println("[DHT22] One or more channels unavailable");
}

void readFlameSensor(Reading &r) {

  r.flame = SENSOR_UNAVAILABLE;

  if (!ENABLE_FLAME) {
    return;
  }

  r.flame = readAnalogAverage(FLAME_AO_PIN);
}

bool isMQ2Ready() {

  if (!ENABLE_MQ2) {
    return false;
  }

  static bool ready = false;
  ready = warmupComplete(ready, millis(), mq2StartTime, MQ2_WARMUP_MS);
  return ready;
}

void readMQ2(Reading &r) {

  r.gas = SENSOR_UNAVAILABLE;

  if (!ENABLE_MQ2) {
    return;
  }

  if (!isMQ2Ready()) {
    return;
  }

  r.gas = readAnalogAverage(MQ2_AO_PIN);
}

void readSensors(Reading &r) {

  memset(&r, 0, sizeof(r));

  snprintf(r.room, sizeof(r.room), "%s", gatewayPeer.room);

  r.seq = ++sequenceNumber;

  readDHT22(r);
  readFlameSensor(r);
  readMQ2(r);

  r.ms = millis();
}

bool beginReservation() {
#ifdef FIREGUARD_BOOT_TRIAL
  return proof.reserve(enrollmentPin, gatewayPeer, bootContext);
#else
  return proof.reserve(enrollmentPin, gatewayPeer);
#endif
}

bool initializeNode() {
  if (!commands) commands = xQueueCreate(4, sizeof(fg3::Request));
  if (!hints) hints = xQueueCreate(1, sizeof(discovery::Message));
  if (!commands || !hints) return false;
  if (!beginRadio()) return false;
  wifi_country_t country{};
  if (esp_wifi_get_country(&country) != ESP_OK || !tracker.configure(country.schan, country.nchan)) {
    esp_now_deinit();
    return false;
  }
  xQueueReset(hints);
  if (!proof.started() && !beginReservation())
    Serial.println("[ERROR] identity storage unavailable; no verified samples");
  esp_now_peer_info_t peer = {};
  memcpy(peer.peer_addr, gatewayPeer.address, 6);
  peer.channel = 0; // Follow the station as discovery changes channels.
  peer.ifidx = WIFI_IF_STA;
  peer.encrypt = false;
  if (esp_now_add_peer(&peer) != ESP_OK || esp_now_register_recv_cb(receiveProof) != ESP_OK) {
    Serial.println("[ERROR] peer registration failed");
    esp_now_deinit();
    return false;
  }
  Serial.println("[SYSTEM] RoomNode ready");
  return true;
}

void discover(uint32_t now) {
  discovery::Message reply;
  bool wasLinked = tracker.linked;
  if (xQueueReceive(hints, &reply, 0) == pdTRUE &&
      tracker.accept(reply, activeChannel(), now) && !wasLinked)
    Serial.printf("[RADIO] gateway hint on channel %u\n", unsigned(reply.channel));
  if (!tracker.due(now)) return;
  if (wasLinked && !tracker.linked) Serial.println("[RADIO] searching again");
  auto &probe = tracker.probe;
  esp_fill_random(probe.nonce, sizeof(probe.nonce));
  if (activeChannel() != probe.channel &&
      esp_wifi_set_channel(probe.channel, WIFI_SECOND_CHAN_NONE) != ESP_OK) return;
  esp_now_send(gatewayPeer.address, reinterpret_cast<const uint8_t *>(&probe), sizeof(probe));
}

void setup() {
  Serial.begin(115200);
  Serial.println("[INIT] RoomNode ESP-NOW discovery");
  configured = fg3::NvsStore::target(enrollmentPin, gatewayPeer);
  if (!configured) {
    Serial.println("[ERROR] invalid or missing registration; sampling and radio disabled");
    return;
  }
  analogReadResolution(12);
  // Both AO inputs use the same range. Core 3.3.0 attaches each channel on
  // its first analogRead, so per-pin configuration here would be ignored.
  analogSetAttenuation(ADC_11db);

  if (ENABLE_DHT22) {

    dht.begin();

    Serial.println("[INIT] DHT22 enabled");
  }

  if (ENABLE_FLAME) {

    pinMode(FLAME_AO_PIN, INPUT);

    if (ENABLE_FLAME_DIGITAL) {

      pinMode(FLAME_DO_PIN, INPUT);
    }

    Serial.println("[INIT] KY-026 enabled");
  }

  if (ENABLE_MQ2) {

    pinMode(MQ2_AO_PIN, INPUT);

    mq2StartTime = millis();

    Serial.println("[INIT] MQ-2 warming up");

  } else {

    Serial.println("[INIT] MQ-2 disabled");
  }

  lastSendTime = millis();
}

void loop() {
  if (!configured) {
    delay(100);
    return;
  }
  uint32_t now = millis();
  serviceRadio(radio, now, initializeNode);
  if (radio.ready) discover(millis());
#ifdef FIREGUARD_BOOT_TRIAL
  if (!proof.released()) {
    static uint32_t lastOffer = 0;
    if (radio.ready && tracker.linked) {
      fg3::Request reply;
      if (xQueueReceive(commands, &reply, 0) == pdTRUE)
        proof.accept(enrollmentPin,gatewayPeer,reply);
      if (uint32_t(now-lastOffer) >= SEND_MS) {
        lastOffer = now;
        fg3::Frame offer;
        if (proof.offer(gatewayPeer,offer))
          esp_now_send(gatewayPeer.address,offer.raw,sizeof(offer));
      }
    }
    delay(5);
    return;
  }
#endif
  if (uint32_t(now - lastSendTime) >= SEND_MS) {
    lastSendTime = now;
    proof.invalidate();
    portENTER_CRITICAL(&proofMux);
    const uint32_t dropped = proofDrops;
    proofDrops = 0;
    portEXIT_CRITICAL(&proofMux);
    if (dropped) Serial.printf("[RX] dropped challenges=%lu\n", (unsigned long)dropped);
    if (sequenceNumber == UINT32_MAX) {
      if (radio.ready && !beginReservation())
        Serial.println("[ERROR] generation unavailable");
      if (!radio.ready) return;  // never wrap without a reservation
      sequenceNumber = 0;
#ifdef FIREGUARD_BOOT_TRIAL
      return;
#endif
    }
    readSensors(reading);
    if (radio.ready && tracker.linked) {
      fg3::Frame frame{};
      if (!proof.encode(reading, frame)) {
        Serial.println("[ERROR] signing unavailable");
      delay(5);
        return;
      }
      esp_err_t result = esp_now_send(gatewayPeer.address, frame.raw, sizeof(frame));
      if (result != ESP_OK) {
        Serial.printf("[TX] submission failed code=%d\n", int(result));
        if (result == ESP_ERR_ESPNOW_NOT_INIT || result == ESP_ERR_ESPNOW_NOT_FOUND)
          radioLost(radio, now);
      }
    } else {
      Serial.println("[TX] radio unavailable");
    }
  }
  fg3::Request q;
  if (radio.ready && tracker.linked && xQueueReceive(commands, &q, 0) == pdTRUE &&
      proof.answer(q, millis(), SEND_MS) &&
      esp_now_send(gatewayPeer.address, q.raw, sizeof(q)) != ESP_OK)
    Serial.println("[TX] proof unavailable");
  delay(5);
}
