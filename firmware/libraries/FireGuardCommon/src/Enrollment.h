#pragma once
#include "FireGuardProof.h"
#include "NvsGuard.h"

namespace fg3 {
// Private build inputs. Neither application image contains an auth key.
struct Pin {
  uint8_t station[6];
  Binding peer;
  Floor initial;
  uint8_t digest[32];
};
using Key = uint8_t[32];

constexpr bool matches(const Pin &pin, const Binding &peer, const uint8_t *station) {
  Floor unused{};
  return validRegistry(&peer, 1) && validAddress(station) &&
         !sameField(peer.address, station) && sameField(pin.station, station) &&
         sameField(peer.address, pin.peer.address) && sameField(peer.room, pin.peer.room) &&
         nextFloor(pin.initial, unused);
}

constexpr bool nonzero(const Key &key) {
  uint8_t bits = 0;
  for (auto b : key) bits |= b;
  return bits != 0;
}

constexpr bool sameFloor(Floor a, Floor b) {
  return a.value == b.value && a.inverse == b.inverse;
}

// Store operations include commit and close. Each read reopens read-only.
// Authorization exists only in the separate initial-enrollment application.
template<class Store>
constexpr bool enroll(Store &s, const Pin &pin, bool authorized, const Key &key) {
  if (!authorized || !s.target(pin, pin.peer) || !nonzero(key) ||
      !s.pinned(pin, key) || !s.absent()) return false;
  Floor check{};
  if (!s.writeFloor(pin.initial) || !s.readFloor(check) || !sameFloor(check, pin.initial))
    return false;
  Key stored{};
  const bool ok = s.writeKey(key) && s.readKey(stored) && s.pinned(pin, stored);
  s.wipe(stored);
  // A torn attempt remains quarantined even if both blobs reached flash.
  return ok && s.markComplete() && s.complete();
}

template<class Store>
constexpr bool reserveGeneration(Store &s, const Pin &pin, const Binding &peer,
                                 uint64_t last, Key &key, uint64_t &epoch) {
  epoch = 0;
  s.wipe(key);
  Floor old{}, next{}, check{};
  if (!s.target(pin, peer) || !s.complete() || !s.readFloor(old) ||
      old.value < pin.initial.value || (last && old.value != last) ||
      !nextFloor(old, next) || !s.readKey(key) || !nonzero(key) || !s.pinned(pin, key) ||
      !s.writeFloor(next) || !s.readFloor(check) || !sameFloor(check, next)) {
    s.wipe(key);
    return false;
  }
  epoch = next.value;
  return true;
}
}
