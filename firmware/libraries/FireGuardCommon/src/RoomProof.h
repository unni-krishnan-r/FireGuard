#pragma once
#include "FireGuardProof.h"
#include <esp_random.h>
#include <mbedtls/md.h>
#include <nvs.h>

namespace fg3 {
class RoomProof {
  uint8_t key[32] = {}, boot[TAG] = {}, latest[TAG] = {};
  uint64_t epoch = 0, lastReserved = 0;
  uint32_t sampled = 0;
  bool known = false, initialized = false, valid = false;

  bool mac(const uint8_t *raw, size_t n, uint8_t *tag) const {
    uint8_t digest[32];
    const auto *md = mbedtls_md_info_from_type(MBEDTLS_MD_SHA256);
    if (!known || !md || mbedtls_md_hmac(md, key, sizeof(key), raw, n, digest)) return false;
    memcpy(tag, digest, TAG);
    return true;
  }

 public:
  // Called once with Wi-Fi active, then only before sequence exhaustion.
  // No erase, create-on-missing floor, or recovery by resetting to zero.
  bool reserve() {
    valid = false;
    initialized = true;
    esp_fill_random(boot, sizeof(boot));
    nvs_handle_t h;
    epoch = 0;
    uint8_t bits = 0;
    for (auto b : boot) bits |= b;
    if (!bits) return false;
    if (nvs_open("fireguard3", NVS_READWRITE, &h) != ESP_OK) return false;
    size_t len = sizeof(key);
    if (!known) {
      known = nvs_get_blob(h, "auth", key, &len) == ESP_OK && len == sizeof(key);
      uint8_t bits = 0;
      for (auto b : key) bits |= b;
      known = known && bits;
    }
    Floor old{}, next{}, readback{};
    len = sizeof(old);
    bool ok = known && nvs_get_blob(h, "floor", &old, &len) == ESP_OK &&
              len == sizeof(old) && old.value >= lastReserved && nextFloor(old, next) &&
              nvs_set_blob(h, "floor", &next, sizeof(next)) == ESP_OK &&
              nvs_commit(h) == ESP_OK;
    nvs_close(h);
    if (!ok || nvs_open("fireguard3", NVS_READONLY, &h) != ESP_OK) return false;
    len = sizeof(readback);
    ok = nvs_get_blob(h, "floor", &readback, &len) == ESP_OK && len == sizeof(readback) &&
         readback.value == next.value && readback.inverse == next.inverse;
    nvs_close(h);
    if (ok) epoch = lastReserved = next.value;
    return ok;
  }

  bool started() const { return initialized; }
  void invalidate() { valid = false; }

  bool encode(const Reading &r, Frame &f) {
    valid = false;
    if (!initialized || !r.seq) return false;
    memcpy(f.raw, epoch ? "FG3D" : "FG3U", 4);
    memcpy(f.raw + 4, &r, sizeof(r));
    memcpy(f.raw + 44, &epoch, 8);
    memcpy(f.raw + 52, boot, TAG);
    if (!mac(f.raw, BODY, f.raw + BODY)) return false;
    sampled = r.ms;
    memcpy(latest, f.raw + BODY, TAG);
    valid = epoch != 0;
    return true;
  }

  bool answer(Request &q, uint32_t now, uint32_t period) const {
    uint8_t tag[TAG];
    if (!valid || uint32_t(now - sampled) >= period || memcmp(q.raw, "FG3Q", 4) ||
        !equal16(latest, q.raw + 20) || !mac(q.raw, CHALLENGE, tag) ||
        !equal16(tag, q.raw + CHALLENGE)) return false;
    q.raw[3] = 'P';
    return mac(q.raw, CHALLENGE, q.raw + CHALLENGE);
  }
};
}  // namespace fg3
