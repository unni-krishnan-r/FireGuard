#pragma once
#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include "FireGuardCommon.h"
#include "ChannelDiscovery.h"

// Both applications own their radio and use only the ESP32 station interface.
inline uint8_t activeChannel() {
  uint8_t actual = 0;
  wifi_second_chan_t secondary;
  bool known = esp_wifi_get_channel(&actual, &secondary) == ESP_OK;
  return known && discovery::valid(actual) ? actual : 0;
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

inline void serviceRadio(RadioRetry &state, uint32_t now, bool (*initialize)(),
                         bool allowAssociation = false) {
  if (state.due(now)) {
    Serial.printf("[INIT] attempt=%u/%u auto-channel\n", unsigned(state.attempts + 1),
                  unsigned(state.limit));
    state.finish(now, initialize());
    if (state.ready) Serial.println("[INIT] ESP-NOW initialized");
    else if (state.exhausted()) Serial.println("[ERROR] radio recovery exhausted");
    else Serial.println("[RADIO] offline; retry pending");
  }
  static uint32_t checked = 0;
  if (state.ready && uint32_t(now - checked) >= 5000) {
    checked = now;
    // A router channel switch is normal. Only the gateway can associate.
    if (!allowAssociation && WiFi.status() == WL_CONNECTED) radioLost(state, now);
  }
}
