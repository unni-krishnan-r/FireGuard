#pragma once
#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include "FireGuardCommon.h"

// Both applications own their radio and use only the ESP32 station interface.
inline bool channelOK() {
  uint8_t actual = 0;
  wifi_second_chan_t secondary;
  bool known = esp_wifi_get_channel(&actual, &secondary) == ESP_OK;
  if (!known || actual != RADIO_CHANNEL || WiFi.status() == WL_CONNECTED) {
    Serial.printf("[RADIO] channel fault expected=%u actual=%u associated=%u\n",
                  unsigned(RADIO_CHANNEL), unsigned(actual), unsigned(WiFi.status() == WL_CONNECTED));
    return false;
  }
  return true;
}

inline bool beginRadio() {
  WiFi.persistent(false);
  if (!WiFi.mode(WIFI_STA)) {
    Serial.println("[ERROR] station setup failed");
    return false;
  }
  WiFi.setAutoReconnect(false);
  WiFi.setSleep(false);
  if (WiFi.status() == WL_CONNECTED) WiFi.disconnect(false, false);
  if (esp_wifi_set_channel(RADIO_CHANNEL, WIFI_SECOND_CHAN_NONE) != ESP_OK || !channelOK()) {
    Serial.println("[ERROR] fixed channel unavailable");
    return false;
  }
  if (esp_now_init() != ESP_OK) {
    Serial.println("[ERROR] ESP-NOW init failed");
    return false;
  }
  return true;
}

inline void radioLost(RadioRetry &state, uint32_t now) {
  state.lost(now);
  esp_now_deinit();
  Serial.println(state.exhausted() ? "[ERROR] radio recovery exhausted" : "[RADIO] offline; retry pending");
}

inline void serviceRadio(RadioRetry &state, uint32_t now, bool (*initialize)()) {
  if (state.due(now)) {
    Serial.printf("[INIT] attempt=%u/%u fixed_channel=%u\n", unsigned(state.attempts + 1),
                  unsigned(state.limit), unsigned(RADIO_CHANNEL));
    state.finish(now, initialize());
    if (state.ready) Serial.println("[INIT] ESP-NOW initialized");
    else if (state.exhausted()) Serial.println("[ERROR] radio recovery exhausted");
    else Serial.println("[RADIO] offline; retry pending");
  }
  static uint32_t checked = 0;
  if (state.ready && uint32_t(now - checked) >= 5000) {
    checked = now;
    if (!channelOK()) radioLost(state, now);
  }
}
