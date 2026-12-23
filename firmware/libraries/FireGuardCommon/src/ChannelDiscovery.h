#pragma once
#include "FireGuardCommon.h"

// Unauthenticated hints only. Neither endpoint accepts a peer address or
// a new tuning instruction from the wire. The requester chooses the channel.
namespace discovery {
constexpr bool valid(unsigned ch) { return ch >= 1 && ch <= 13; }
struct Message {
  uint8_t magic[4] = {'F','G','C','?'};
  uint8_t channel = 0;
  uint8_t nonce[8] = {};
  constexpr bool is(char kind) const {
    return magic[0]=='F' && magic[1]=='G' && magic[2]=='C' && magic[3]==kind && valid(channel);
  }
};
static_assert(sizeof(Message)==13);

constexpr size_t registeredPeer(const Binding *table, size_t count, const uint8_t *mac) {
  if (mac) for (size_t i=0; i<count; ++i)
    if (sameField(table[i].address, mac)) return i;
  return count;
}

struct Tracker {
  static constexpr uint32_t dwell=180, heartbeat=3000, rest=5000;
  uint32_t last=0, wait=0;
  uint8_t first=0, count=0, index=0, misses=0;
  bool pending=false, linked=false;
  Message probe{};

  constexpr bool configure(unsigned start, unsigned channels) {
    if (!valid(start) || !channels || channels > 14-start) return false;
    *this = Tracker{};
    first = start;
    count = channels;
    return true;
  }
  // One attempt at most per loop, including after millis() rolls over.
  constexpr bool due(uint32_t now) {
    if (!count || uint32_t(now-last)<wait) return false;
    last = now;
    if (pending) {
      pending = false;
      if (linked) {
        if (++misses < 3) {
          wait = 750;
          return false;
        }
        linked = false;
        index = 0;
      } else if (++index == count) {
        index = 0;
        wait = rest;
        return false;
      }
    }
    probe.channel = first+index;
    pending = true;
    wait = dwell;
    return true;
  }
  constexpr bool accept(const Message &reply, unsigned actual, uint32_t now) {
    if (!pending || uint32_t(now-last)>=dwell || !reply.is('!') ||
        actual!=probe.channel || reply.channel!=actual ||
        !sameField(probe.nonce, reply.nonce)) return false;
    pending=false;
    linked=true;
    misses=0;
    last=now;
    wait=heartbeat;
    return true;
  }
};

enum class Action { Idle, Join, Disconnect };
struct Association {
  uint32_t last=0;
  bool joining=false, cooldown=false;
  constexpr Action tick(uint32_t now, bool connected) {
    if (connected) {
      joining=cooldown=false;
      return Action::Idle;
    }
    if (joining) {
      if (uint32_t(now-last)<12000) return Action::Idle;
      joining=false;
      cooldown=true;
      last=now;
      return Action::Disconnect;
    }
    if (cooldown && uint32_t(now-last)<15000) return Action::Idle;
    joining=true;
    last=now;
    return Action::Join;
  }
};
}
