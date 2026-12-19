#pragma once
#include <stddef.h>
#include <stdint.h>
#include <string.h>

// Same native ESP32 ABI as both preserved sketches.
struct Reading {
  char room[16];
  uint32_t seq;
  float temp;
  float hum;
  int gas;
  int flame;
  uint32_t ms;
};
static_assert(alignof(Reading) == 4 && sizeof(Reading) == 40, "Reading ABI");
static_assert(sizeof(float) == 4 && sizeof(int) == 4 && sizeof(uint32_t) == 4, "widths");
static_assert(offsetof(Reading, room) == 0 && offsetof(Reading, seq) == 16 &&
              offsetof(Reading, temp) == 20 && offsetof(Reading, hum) == 24 &&
              offsetof(Reading, gas) == 28 && offsetof(Reading, flame) == 32 &&
              offsetof(Reading, ms) == 36, "Reading offsets");

constexpr uint8_t RADIO_CHANNEL = 1;
constexpr char DATA_FORMAT[] = "DATA,%s,%lu,%.1f,%.1f,%d,%d\n";
constexpr size_t MAX_ROOMS = 3;

// Caller initializes both fields to NAN. Keep an independently valid sibling.
constexpr bool acceptDhtFields(Reading &r, float t, float h) {
  const bool temperatureOk = t >= -40.0f && t <= 80.0f;
  const bool humidityOk = h >= 0.0f && h <= 100.0f;
  if (temperatureOk) r.temp = t;
  if (humidityOk) r.hum = h;
  return temperatureOk && humidityOk;
}

constexpr bool warmupComplete(bool latched, uint32_t now, uint32_t start, uint32_t interval) {
  return latched || uint32_t(now - start) >= interval;
}

struct Binding {
  uint8_t address[6];
  char room[16];
};

constexpr bool validAddress(const uint8_t *addr) {
  if (!addr || (addr[0] & 1)) return false;
  for (size_t i = 0; i < 6; ++i) if (addr[i]) return true;
  return false;
}

template<typename T, size_t N>
constexpr bool sameField(const T (&a)[N], const T *b) {
  for (size_t i = 0; i < N; ++i) if (a[i] != b[i]) return false;
  return true;
}

constexpr bool validRoom(const char (&room)[16]) {
  // Require a terminator and canonical zero padding before parsing.
  bool ended = false;
  for (char c : room) {
    if (!c) ended = true;
    else if (ended) return false;
  }
  if (!ended) return false;
  const char *p = room;
  for (const char *field = "BFR"; *field; ++field) {
    if (*field != 'B' && *p++ != '-') return false;
    if (*p++ != *field || *p < '0' || *p > '9') return false;
    while (*p >= '0' && *p <= '9') ++p;
  }
  return *p == 0;
}

constexpr bool validRegistry(const Binding *table, size_t count) {
  if (!table || count == 0 || count > MAX_ROOMS) return false;
  for (size_t i = 0; i < count; ++i) {
    if (!validAddress(table[i].address) || !validRoom(table[i].room)) return false;
    for (size_t j = 0; j < i; ++j) {
      if (sameField(table[i].address, table[j].address) ||
          sameField(table[i].room, table[j].room)) return false;
    }
  }
  return true;
}

enum class Outcome { Queued, BadPacket, UnknownSender, RoomMismatch, Full };

struct Counters {
  uint32_t queued = 0, bad = 0, unknown = 0, mismatch = 0, full = 0;
  constexpr void record(Outcome result) {
    switch (result) {
      case Outcome::Queued: ++queued; break;
      case Outcome::BadPacket: ++bad; break;
      case Outcome::UnknownSender: ++unknown; break;
      case Outcome::RoomMismatch: ++mismatch; break;
      case Outcome::Full: ++full; break;
    }
  }
  constexpr uint32_t rejected() const { return bad + unknown + mismatch; }
};

// Only called after validRegistry. Matching a source address is not authentication.
template<class Enqueue>
constexpr Outcome receiveReading(const Binding *table, size_t count, const uint8_t *source,
                                 const Reading &r, Enqueue enqueue) {
  if (!source || !validRoom(r.room)) return Outcome::BadPacket;
  for (size_t i = 0; i < count; ++i) {
    if (!sameField(table[i].address, source)) continue;
    if (!sameField(table[i].room, r.room)) return Outcome::RoomMismatch;
    return enqueue(r) ? Outcome::Queued : Outcome::Full;
  }
  return Outcome::UnknownSender;
}

struct RadioRetry {
  static constexpr uint8_t limit = 5;
  uint8_t attempts = 0;
  uint32_t last = 0;
  bool ready = false;

  constexpr bool due(uint32_t now) const {
    return !ready && attempts < limit && (!attempts || uint32_t(now - last) >= 5000);
  }
  constexpr void finish(uint32_t now, bool success) {
    last = now;
    ++attempts;
    ready = success;
  }
  constexpr bool exhausted() const { return !ready && attempts >= limit; }
  constexpr void lost(uint32_t now) {
    ready = false;
    last = now;  // Keep the boot-wide attempt bound even on repeated channel drift.
  }
};
