// Compile with C++17 or newer. Synthetic inputs only. No runtime or device required.
#include "FireGuardCommon.h"
#include "FireGuardProof.h"

constexpr bool allocations() {
  fg3::Floor dst{};
  return fg3::nextFloor({0, UINT64_MAX}, dst) && dst.value == 1 && dst.inverse == ~uint64_t(1)
      && !fg3::nextFloor({1, 0}, dst) && !fg3::nextFloor({UINT64_MAX, 0}, dst)
      && fg3::nextFloor({UINT64_MAX - 1, 1}, dst) && dst.value == UINT64_MAX;
}
static_assert(allocations() && sizeof(fg3::Frame) == 84 && sizeof(fg3::Request) == 68);
static_assert(fg3::digit('a') == 10 && fg3::digit('A') < 0 && fg3::digit('9') == 9);

constexpr bool registrationAndDelivery() {
  Binding table[MAX_ROOMS] = {};
  if (validRegistry(table, 1)) return false;
  for (size_t i = 0; i < MAX_ROOMS; ++i) {
    table[i] = Binding{{2, 0, 0, 0, 0, uint8_t(i + 1)}, "B9-F9-R0"};
    table[i].room[7] = char('1' + i);
    if (!validRegistry(table, i + 1)) return false;
  }
  if (validRegistry(table, 0) || validRegistry(table, 4)) return false;
  Binding bad[2] = {table[0], table[0]};
  bad[1].address[5] = 2;
  if (validRegistry(bad, 2)) return false; // repeated room
  bad[1] = table[1];
  bad[1].address[5] = 1;
  if (validRegistry(bad, 2)) return false; // repeated sender
  bad[1].address[0] = 1;
  if (validRegistry(bad, 2)) return false; // multicast

  Reading msg = {"B9-F9-R1", UINT32_MAX, 24.5f, 55.5f, -1, 4095, 123};
  unsigned calls = 0;
  Counters counts;
  auto deliver = [&](const uint8_t *source, bool space) {
    Outcome result = receiveReading(table, MAX_ROOMS, source, msg,
      [&](const Reading &copy) {
        ++calls;
        return space && copy.seq == UINT32_MAX && copy.gas == -1 && copy.ms == 123;
      });
    counts.record(result);
    return result;
  };
  uint8_t unknown[6] = {2};
  if (deliver(table[0].address, true) != Outcome::Queued ||
      deliver(table[0].address, false) != Outcome::Full ||
      deliver(table[1].address, true) != Outcome::RoomMismatch ||
      deliver(unknown, true) != Outcome::UnknownSender ||
      deliver(nullptr, true) != Outcome::BadPacket) return false;
  msg.room[15] = 'X';
  if (deliver(table[0].address, true) != Outcome::BadPacket) return false;
  for (char &c : msg.room) c = '1';
  if (deliver(table[0].address, true) != Outcome::BadPacket) return false;
  msg.room[0] = 0;
  if (deliver(table[0].address, true) != Outcome::BadPacket) return false;
  return calls == 2 && counts.queued == 1 && counts.full == 1 &&
         counts.rejected() == 6 && counts.unknown == 1 && counts.mismatch == 1 && counts.bad == 4;
}

constexpr bool retryPolicy() {
  RadioRetry startup;
  uint32_t now = UINT32_MAX - 100;
  for (unsigned i = 0; i < 5; ++i) {
    if (!startup.due(now)) return false;
    startup.finish(now, false);
    if (startup.due(now + 4999)) return false;
    now += 5000;
  }
  if (!startup.exhausted() || startup.due(now)) return false;
  RadioRetry recovered;
  recovered.finish(0, false);
  if (!recovered.due(5000)) return false;
  recovered.finish(5000, true);
  if (!recovered.ready || recovered.due(10000)) return false;
  recovered.lost(10000);
  if (recovered.ready || recovered.due(14999) || !recovered.due(15000)) return false;
  recovered.finish(15000, true);
  return recovered.ready;
}

static_assert(registrationAndDelivery(), "sender, room, queue and counter policy");
static_assert(retryPolicy(), "bounded startup, timer wrap and recovery");

constexpr bool independentFields() {
  Reading r{};
  r.hum = -1;
  if (acceptDhtFields(r, 66, 101) || r.temp != 66 || r.hum != -1) return false;
  r.temp = -99;
  if (acceptDhtFields(r, -41, 59) || r.hum != 59 || r.temp != -99) return false;
  return acceptDhtFields(r, 80, 100) && r.temp == 80 && r.hum == 100;
}
static_assert(independentFields(), "valid DHT sibling must survive range rejection");
static_assert(!warmupComplete(false, 599999, 0, 600000) &&
              warmupComplete(false, 600000, 0, 600000) &&
              warmupComplete(true, 0, 0, 600000) &&
              warmupComplete(false, 599999, UINT32_MAX, 600000), "warmup and wrap");
