#pragma once
#include "FireGuardProof.h"
#include <esp_random.h>
#include <mbedtls/md.h>
#include "NvsStore.h"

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
  bool reserve(const Pin &pin, const Binding &peer) {
    valid = false;
    known = false;
    NvsStore store;
    store.wipe(key);
    initialized = true;
    esp_fill_random(boot, sizeof(boot));
    epoch = 0;
    uint8_t bits = 0;
    for (auto b : boot) bits |= b;
    if (!bits) return false;
    known = reserveGeneration(store, pin, peer, lastReserved, key, epoch);
    if (known) lastReserved = epoch;
    return known;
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
