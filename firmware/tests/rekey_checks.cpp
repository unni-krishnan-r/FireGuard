// Compile-time fault injection. Deliberately no reserve, erase or floor-write API.
#include "../RekeyOnce/Transition.h"
using namespace fg3;
namespace {
constexpr Pin prior{{2,0,0,0,0,1}, {{2,0,0,0,0,2}, "B1-F1-R101"}, {0, ~0ULL}, {1}};
constexpr Pin next{{2,0,0,0,0,1}, {{2,0,0,0,0,2}, "B1-F1-R101"}, {104, ~104ULL}, {2}};
constexpr Key fresh{2}, stale{1}, zero{};

struct Store {
  Floor actual = next.initial;
  Key key{1};
  uint8_t done = 1;
  int writes = 0, failedWrite = 0;
  bool corrupt = false;
  constexpr bool target(const Pin &p, const Binding &b) { return matches(p, b, prior.station); }
  constexpr bool complete() { return done == 1; }
  constexpr bool incomplete() { return done == 0; }
  constexpr bool readFloor(Floor &f) { f = actual; return true; }
  constexpr bool readKey(Key &k) {
    for (unsigned i=0; i<32; ++i) k[i] = key[i];
    return true;
  }
  constexpr bool pinned(const Pin &p, const Key &k) { return sameField(p.digest, k); }
  constexpr void wipe(Key &k) { for (auto &b : k) b = 0; }
  constexpr bool marker(uint8_t m) {
    if (++writes == failedWrite) return false;
    done = m;
    return true;
  }
  constexpr bool replaceKey(const Key &k) {
    if (++writes == failedWrite || done != 0) return false;
    for (unsigned i=0; i<32; ++i) key[i] = k[i];
    if (corrupt) key[0] ^= 4;
    return true;
  }
};

constexpr bool holds() {
  Store s{};
  if (rotation::rotate(s, prior, next, fresh, false) ||
      rotation::rotate(s, prior, next, stale, true) ||
      rotation::rotate(s, prior, next, zero, true)) return false;
  for (int i=0; i<8; ++i) {
    Store bad{};
    Pin p = next;
    if (i == 0) ++p.station[5];
    if (i == 1) ++p.peer.address[5];
    if (i == 2) ++p.peer.room[9];
    if (i == 3) bad.key[0] = 3;
    if (i == 4) bad.done = 0;
    if (i == 5) bad.actual = {105, ~105ULL};
    if (i == 6) bad.actual = {103, ~103ULL};
    if (i == 7) bad.actual.inverse = 0;
    if (rotation::rotate(bad, prior, p, fresh, true) || bad.writes) return false;
  }
  for (int i=1; i<=4; ++i) {
    Store bad{};
    bad.failedWrite = i;
    bad.corrupt = i == 4;
    if (rotation::rotate(bad, prior, next, fresh, true) ||
        !sameFloor(bad.actual, next.initial) || (i > 1 && bad.complete())) return false;
  }
  return !s.writes && rotation::rotate(s, prior, next, fresh, true) &&
         !rotation::rotate(s, prior, next, fresh, true) && s.writes == 3 &&
         s.complete() && sameField(s.key, fresh) && sameFloor(s.actual, next.initial);
}
static_assert(holds());
}
