#pragma once
#include "FireGuardCommon.h"

// FG3 wire bytes, little-endian ESP32. Never cast unaligned radio memory.
namespace fg3 {
constexpr size_t TAG = 16, DATA = 84, CONTROL = 68;
constexpr size_t BODY = DATA - TAG, CHALLENGE = CONTROL - TAG;
static_assert(__BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__, "FG3 little endian");
struct Frame { uint8_t raw[DATA]; };
struct Request { uint8_t raw[CONTROL]; };
struct Floor { uint64_t value, inverse; };
static_assert(sizeof(Floor) == 16, "floor width");

constexpr bool nextFloor(Floor old, Floor &next) {
  if (old.inverse != ~old.value || old.value == UINT64_MAX) return false;
  next.value = old.value + 1;
  next.inverse = ~next.value;
  return true;
}

inline bool equal16(const uint8_t *a, const uint8_t *b) {
  uint8_t diff = 0;
  for (size_t i = 0; i < TAG; ++i) diff |= a[i] ^ b[i];
  return diff == 0;
}

inline const Binding *route(const Binding *table, size_t count, const uint8_t *raw) {
  char room[16];
  memcpy(room, raw + 4, sizeof(room));
  if (!validRoom(room)) return nullptr;
  for (size_t i = 0; i < count; ++i)
    if (sameField(table[i].room, room)) return table + i;
  return nullptr;
}

constexpr int digit(char c) {
  return c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : -1;
}
inline bool request(const char *line, size_t n, Request &out) {
  if (n != 5 + 2 * CONTROL || memcmp(line, "ASK3,", 5)) return false;
  for (size_t i = 0; i < CONTROL; ++i) {
    int hi = digit(line[5 + 2*i]), lo = digit(line[6 + 2*i]);
    if (hi < 0 || lo < 0) return false;
    out.raw[i] = uint8_t(hi * 16 + lo);
  }
  return !memcmp(out.raw, "FG3Q", 4)
#ifdef FIREGUARD_BOOT_TRIAL
      || !memcmp(out.raw,"FG4A",4) || !memcmp(out.raw,"FG4C",4)
#endif
      ;
}
}  // namespace fg3
