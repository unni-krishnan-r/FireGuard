#pragma once
#include "FireGuardProof.h"
#include <esp_random.h>
#include <mbedtls/md.h>
#include "NvsStore.h"
#ifdef FIREGUARD_BOOT_TRIAL
#include "BootTrial.h"
#endif

namespace fg3 {
class RoomProof {
#ifdef FIREGUARD_BOOT_TRIAL
  BootTrial trial;
#endif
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
  bool reserve(const Pin &pin, const Binding &peer
#ifdef FIREGUARD_BOOT_TRIAL
               , const uint8_t (&context)[TAG]
#endif
               ) {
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
#ifdef FIREGUARD_BOOT_TRIAL
    known = trial.begin(store,pin,peer,lastReserved,key,context);
#else
    known = reserveGeneration(store, pin, peer, lastReserved, key, epoch);
    if (known) lastReserved = epoch;
#endif
    return known;
  }

#ifdef FIREGUARD_BOOT_TRIAL
  bool released() const { return known && trial.ready() && epoch; }
  bool offer(const Binding &peer, Frame &f) {
    return known && trial.offer(peer,boot,[this](auto p, size_t n, auto t){return mac(p,n,t);},f);
  }
  void accept(const Pin &pin, const Binding &peer, const Request &q) {
    NvsStore store;
    if (known && trial.accept(store,pin,peer,q,[this](auto p, size_t n, auto t){return mac(p,n,t);},epoch)
        && released()) lastReserved = epoch;
    if (trial.held()) {
      known = false;
      store.wipe(key);
    }
  }
#endif
  bool started() const { return initialized; }
  void invalidate() { valid = false; }

  bool encode(const Reading &r, Frame &f) {
    valid = false;
#ifdef FIREGUARD_BOOT_TRIAL
    if (!released()) return false;
#endif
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
