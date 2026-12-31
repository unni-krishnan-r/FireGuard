#pragma once
#include <Enrollment.h>

// Offline review candidate. This is separate from first enrollment and is
// never linked into the producer. Neither pin nor floor is taken from UART.
namespace rotation {
using namespace fg3;

template<class Store>
constexpr bool credential(Store &store, const Pin &pin) {
  Key readback{};
  bool ok = store.readKey(readback) && nonzero(readback) && store.pinned(pin, readback);
  store.wipe(readback);
  return ok;
}

template<class Store>
constexpr bool atFloor(Store &store, const Pin &next) {
  Floor actual{};
  return store.readFloor(actual) && sameFloor(actual, next.initial);
}

template<class Store>
constexpr bool ready(Store &store, const Pin &prior, const Pin &next) {
  return store.target(prior, next.peer) && store.target(next, prior.peer) &&
         sameField(prior.station, next.station) && !sameField(prior.digest, next.digest) &&
         next.initial.value && next.initial.value >= prior.initial.value &&
         store.complete() && atFloor(store, next) && credential(store, prior);
}

template<class Store>
constexpr bool rotate(Store &store, const Pin &prior, const Pin &next,
                      const Key &candidate, bool authorized) {
  if (!authorized || !nonzero(candidate) || !store.pinned(next, candidate) ||
      store.pinned(prior, candidate) || !ready(store, prior, next)) return false;
  // Require an explicit incomplete state before touching auth. Never erase,
  // create a floor, advance it, or retry after an ambiguous commit.
  return store.marker(0) && store.incomplete() && atFloor(store, next) &&
         store.replaceKey(candidate) && credential(store, next) &&
         store.incomplete() && atFloor(store, next) &&
         store.marker(1) && store.complete() && credential(store, next) && atFloor(store, next);
}
}
