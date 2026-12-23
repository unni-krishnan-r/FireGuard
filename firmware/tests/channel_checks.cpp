// Compile-time checks using the same scheduling code as the two boards.
#include "ChannelDiscovery.h"
#include "FireGuardProof.h"

using namespace discovery;
constexpr bool exercise() {
  Tracker node;
  if (node.configure(0,11) || node.configure(2,13) || !node.configure(1,13)) return false;
  uint32_t now=UINT32_MAX-400;
  unsigned samples=0, attempts=0;
  Message stale{};
  for (unsigned ms=0; ms<42000; ms+=5, now+=5) {
    if (ms%2000==0) ++samples;
    // Initial channel 11, AP moves to 6, gateway down, returns on 13.
    unsigned gateway=ms<6000 ? 11 : ms<15000 ? 6 : ms<28000 ? 0 : 13;
    if (node.due(now)) {
      ++attempts;
      node.probe.nonce[0]=uint8_t(attempts);
      auto answer=node.probe;
      if (!answer.is('?') || node.accept(answer, answer.channel, now)) return false;
      answer.magic[3]='!';
      if (node.accept(stale,answer.channel,now) || node.accept(answer,0,now)) return false;
      stale=answer;
      if (answer.channel==gateway) {
        if (!node.accept(answer,gateway,now+1) || node.accept(answer,gateway,now+2)) return false;
      }
    }
    if ((ms==3000 || ms==14000 || ms==41000) &&
        (!node.linked || node.probe.channel!=gateway)) return false;
    if (ms==25000 && node.linked) return false;
  }
  return samples==21 && attempts<100;
}
constexpr bool offline() {
  Tracker node;
  node.configure(1,11);
  for (unsigned i=0;i<11;++i) {
    if (!node.due(i*180) || node.probe.channel!=i+1 || node.due(i*180+179)) return false;
    Message late=node.probe;
    late.magic[3]='!';
    if (node.accept(late,i+1,i*180+180)) return false;
  }
  return !node.due(1980) && !node.due(6979) && node.due(6980);
}
constexpr bool router() {
  Association wifi;
  uint32_t t=UINT32_MAX-50;
  return wifi.tick(t,false)==Action::Join && wifi.tick(t+11999,false)==Action::Idle &&
         wifi.tick(t+12000,false)==Action::Disconnect && wifi.tick(t+26999,false)==Action::Idle &&
         wifi.tick(t+27000,false)==Action::Join && wifi.tick(t+28000,true)==Action::Idle &&
         wifi.tick(t+30000,false)==Action::Join;
}
constexpr Binding peers[]={{{2,0,0,0,0,1},"B1-F1-R101"},{{2,0,0,0,0,2},"B1-F1-R102"}};
constexpr uint8_t other[]={2,0,0,0,0,3};
static_assert(registeredPeer(peers,2,peers[1].address)==1 && registeredPeer(peers,2,other)==2);
static_assert(sizeof(Message)!=sizeof(Reading) && sizeof(Message)!=fg3::CONTROL && sizeof(Message)!=fg3::DATA);
static_assert(exercise() && offline() && router());
