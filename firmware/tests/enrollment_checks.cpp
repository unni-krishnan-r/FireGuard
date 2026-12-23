// Compile with -std=c++17 -fsyntax-only. All storage is constant-evaluated.
#include "Enrollment.h"
using namespace fg3;

namespace {
constexpr Pin pin{{2,0,0,0,0,1}, {{2,0,0,0,0,2}, "B1-F1-R1"}, {42, ~42ULL}, {}};
constexpr Key dummy{1};
constexpr Key other{2};
constexpr Key zero{};

enum Fault { None, Open, FloorWrite, FloorCommit, FloorRead, FloorMismatch,
             AuthWrite, AuthCommit, AuthRead, AuthMismatch, MarkerWrite,
             MarkerCommit, MarkerRead };

struct Fake {
  Startup startup{true, false};
  Fault fault = None;
  bool exists = false, hasFloor = false, hasKey = false, done = false;
  Floor floor{};
  Key stored{};
  unsigned writes = 0;

  constexpr bool target(const Pin &p, const Binding &peer) {
    return startup.ready && matches(p, peer, pin.station);
  }
  constexpr bool absent() { return !exists && fault != Open; }
  constexpr bool pinned(const Pin &, const Key &key) { return sameField(dummy, key); }
  constexpr void wipe(Key &key) { for (auto &b : key) b = 0; }
  constexpr bool writeFloor(Floor f) {
    ++writes;
    exists = true;
    if (fault == FloorWrite) return false;
    floor = f;
    hasFloor = true;
    return fault != FloorCommit;
  }
  constexpr bool readFloor(Floor &f) {
    f = floor;
    if (fault == FloorMismatch) ++f.value;
    return hasFloor && fault != FloorRead;
  }
  constexpr bool writeKey(const Key &key) {
    ++writes;
    if (fault == AuthWrite) return false;
    for (unsigned i = 0; i < sizeof(Key); ++i) stored[i] = key[i];
    hasKey = true;
    return fault != AuthCommit;
  }
  constexpr bool readKey(Key &key) {
    for (unsigned i = 0; i < sizeof(Key); ++i) key[i] = stored[i];
    if (fault == AuthMismatch) key[0] ^= 2;
    return hasKey && fault != AuthRead;
  }
  constexpr bool markComplete() {
    ++writes;
    if (fault == MarkerWrite) return false;
    done = true;
    return fault != MarkerCommit;
  }
  constexpr bool complete() { return done && fault != MarkerRead; }
};

constexpr bool blocked(Fake &s, uint64_t last = 0) {
  Key key{9};
  uint64_t epoch = 99;
  return !reserveGeneration(s, pin, pin.peer, last, key, epoch) && !epoch && !nonzero(key);
}

constexpr bool initial() {
  Fake s{};
  Pin wrong = pin;
  wrong.station[5] = 3;
  if (enroll(s, wrong, true, dummy) || enroll(s, pin, false, dummy) ||
      enroll(s, pin, true, zero) || enroll(s, pin, true, other)) return false;
  wrong = pin;
  wrong.initial.inverse = 0;
  if (enroll(s, wrong, true, dummy)) return false;
  wrong.initial = {UINT64_MAX, 0};
  if (enroll(s, wrong, true, dummy) || s.writes) return false;
  if (!enroll(s, pin, true, dummy) || s.writes != 3 || !s.done ||
      !sameFloor(s.floor, pin.initial) || !sameField(dummy, s.stored)) return false;
  if (enroll(s, pin, true, dummy) || s.writes != 3) return false;
  uint64_t epoch = 0;
  Key key{};
  Binding wrongPeer = pin.peer;
  wrongPeer.room[7] = '2';
  if (reserveGeneration(s, pin, wrongPeer, 0, key, epoch) || s.writes != 3) return false;
  if (!reserveGeneration(s, pin, pin.peer, 0, key, epoch) || epoch != 43 ||
      !sameField(key, dummy) || s.floor.inverse != ~43ULL) return false;
  if (!reserveGeneration(s, pin, pin.peer, epoch, key, epoch) || epoch != 44) return false;
  s.floor = {43, ~43ULL};
  return blocked(s, 44) && s.writes == 5;
}

constexpr bool interruptions() {
  for (int fault = Open; fault <= MarkerRead; ++fault) {
    Fake s{};
    s.fault = Fault(fault);
    if (enroll(s, pin, true, dummy)) return false;
    if (fault == Open) {
      if (s.writes) return false;
      continue;
    }
    auto writes = s.writes;
    s.fault = None;
    if (enroll(s, pin, true, dummy) || s.writes != writes) return false;
    // A lost final acknowledgement may leave an already complete, verified
    // pair. Never retry or replace it. Earlier interruptions cannot activate.
    if (s.done) {
      if (fault < MarkerCommit || !sameFloor(s.floor, pin.initial) ||
          !sameField(dummy, s.stored)) return false;
    } else if (!blocked(s) || s.writes != writes) return false;
  }
  return true;
}

constexpr bool damage() {
  Fake good{};
  if (!enroll(good, pin, true, dummy)) return false;
  for (int i = 0; i < 8; ++i) {
    Fake s = good;
    switch (i) {
      case 0: s.floor.inverse ^= 1; break;
      case 1: s.floor = {41, ~41ULL}; break;
      case 2: s.floor = {UINT64_MAX, 0}; break;
      case 3: s.stored[1] ^= 1; break;
      case 4: s.hasKey = false; break;
      case 5: s.hasFloor = false; break;
      case 6: s.done = false; break;
      case 7: s.startup.observe(false); break;
    }
    if (enroll(s, pin, true, dummy) || !blocked(s) || s.writes != 3) return false;
  }
  for (int i = FloorWrite; i <= FloorMismatch; ++i) {
    Fake s = good;
    s.fault = Fault(i);
    if (!blocked(s)) return false;
  }
  return true;
}

constexpr bool failedStartup() {
  Fake s{};
  s.startup = {};
  return !s.startup.ready && !s.startup.observe(false) && !s.startup.observe(true)
      && !enroll(s, pin, true, dummy) && blocked(s) && !s.writes;
}
static_assert(initial());
static_assert(interruptions());
static_assert(damage());
static_assert(failedStartup());
}
