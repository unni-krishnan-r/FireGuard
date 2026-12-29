#pragma once
#include "Enrollment.h"

// Offline trial only. Room key and boot ID never leave the existing RoomProof owner.
// H = request exact successor, A = arm, R = committed readback, C = confirmation.
// A and C reference the full preceding frame MAC. No fallback to local reservation.
namespace fg3 {
class BootTrial {
  enum Phase { Hold, Hello, Readback, Confirmed } phase = Hold;
  Floor prior{}, next{};
  uint8_t ticket[TAG]{};
  Frame frame{};
  bool sent = false;

  template<class Store>
  bool check(Store &store, const Pin &pin, const Binding &peer, Floor expected) {
    Floor actual{};
    return store.target(pin,peer) && store.complete() && store.readFloor(actual) && sameFloor(actual,expected);
  }

 public:
  bool ready() const { return phase == Confirmed; }
  bool held() const { return phase == Hold; }

  template<class Store>
  bool begin(Store &store, const Pin &pin, const Binding &peer, uint64_t last,
             Key &key, const uint8_t (&context)[TAG]) {
    phase = Hold;
    sent = false;
    uint8_t bits = 0;
    for (auto b : context) bits |= b;
    if (!bits || !store.target(pin,peer) || !store.complete() || !store.readFloor(prior) ||
        prior.value < pin.initial.value || (last && prior.value != last) || !nextFloor(prior,next) ||
        !store.readKey(key) || !nonzero(key) || !store.pinned(pin,key)) {
      store.wipe(key);
      return false;
    }
    memcpy(ticket,context,TAG);
    phase = Hello;
    return true;
  }

  template<class Sign>
  bool offer(const Binding &peer, const uint8_t (&boot)[TAG], Sign sign, Frame &out) {
    if (held() || ready()) return false;
    memcpy(frame.raw, phase == Hello ? "FG4H" : "FG4R", 4);
    memcpy(frame.raw+4,peer.room,16);
    memcpy(frame.raw+20,phase == Hello ? &prior : &next,sizeof(Floor));
    memcpy(frame.raw+36,ticket,TAG);
    memcpy(frame.raw+52,boot,TAG);
    sent = sign(frame.raw,BODY,frame.raw+BODY);
    if (sent) out = frame;
    return sent;
  }

  template<class Store, class Sign>
  bool accept(Store &store, const Pin &pin, const Binding &peer, const Request &q, Sign sign, uint64_t &epoch) {
    uint8_t tag[TAG]{}, bits = 0;
    if (!sent || held() || ready() || memcmp(q.raw,phase == Hello ? "FG4A" : "FG4C",4) ||
        memcmp(q.raw+4,peer.room,16) || !equal16(q.raw+20,frame.raw+BODY) ||
        !sign(q.raw,CHALLENGE,tag) || !equal16(tag,q.raw+CHALLENGE)) return false;
    if (phase == Hello) {
      for (size_t i=36; i<52; ++i) bits |= q.raw[i];
      if (!bits) return false;
      phase = Hold;
      sent = false;
      if (!check(store,pin,peer,prior) || !store.writeFloor(next) || !check(store,pin,peer,next)) return false;
      memcpy(ticket,q.raw+36,TAG);
      phase = Readback;
    } else {
      if (!equal16(ticket,q.raw+36)) return false;
      phase = Hold;
      if (!check(store,pin,peer,next)) return false;
      epoch = next.value;
      phase = Confirmed;
    }
    return true;
  }
};
}
