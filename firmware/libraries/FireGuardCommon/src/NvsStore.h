#pragma once
#include "Enrollment.h"
#include <esp_mac.h>
#include <mbedtls/platform_util.h>
#include <mbedtls/sha256.h>
#include <nvs.h>

namespace fg3 {
class NvsStore {
 protected:
  static constexpr const char *space = "fireguard3";

  template<class T>
  static bool get(const char *name, T &value) {
    nvs_handle_t h;
    if (!storageReady() || nvs_open(space, NVS_READONLY, &h) != ESP_OK) return false;
    size_t size = sizeof(T);
    bool ok = nvs_get_blob(h, name, &value, &size) == ESP_OK && size == sizeof(T);
    nvs_close(h);
    return ok;
  }

  template<class T>
  static bool put(const char *name, const T &value) {
    nvs_handle_t h;
    if (!storageReady() || nvs_open(space, NVS_READWRITE, &h) != ESP_OK) return false;
    bool ok = nvs_set_blob(h, name, &value, sizeof(T)) == ESP_OK && nvs_commit(h) == ESP_OK;
    nvs_close(h);
    return ok;
  }

 public:
  static bool target(const Pin &pin, const Binding &peer) {
    uint8_t address[6]{};
    return storageReady() && esp_read_mac(address, ESP_MAC_WIFI_STA) == ESP_OK &&
           matches(pin, peer, address);
  }
  static bool pinned(const Pin &pin, const Key &key) {
    uint8_t digest[32]{};
    if (mbedtls_sha256(key, sizeof(key), digest, 0) != 0) return false;
    uint8_t diff = 0;
    for (size_t i = 0; i < sizeof(digest); ++i) diff |= digest[i] ^ pin.digest[i];
    return diff == 0;
  }
  static void wipe(Key &key) { mbedtls_platform_zeroize(key, sizeof(key)); }
  static bool readFloor(Floor &f) { return get("floor", f); }
  static bool writeFloor(Floor f) { return put("floor", f); }
  static bool readKey(Key &key) { return get("auth", key); }
  static bool complete() {
    uint8_t marker = 0;
    return get("complete", marker) && marker == 1;
  }
};
}
