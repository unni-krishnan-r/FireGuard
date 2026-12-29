// Run the exact C++ state machine with the Python witness's wire transcript.
// Only simulated storage and a public deterministic fixture key are used.
import { execFileSync } from 'node:child_process'
import { createHmac } from 'node:crypto'
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import assert from 'node:assert/strict'

const [clang] = process.argv.slice(2)
const { context, hello, arm, readback, confirm } = JSON.parse(readFileSync(0, 'utf8'))
const dir = mkdtempSync(join(tmpdir(), 'fg-boot-'))
const output = join(dir, 'trial.wasm')
writeFileSync(
  join(dir, 'string.h'),
  `
#pragma once
#include <stddef.h>
extern "C" void *memcpy(void *d,const void *s,size_t n){
  for(size_t i=0;i<n;++i)((char*)d)[i]=((const char*)s)[i]; return d;
}
extern "C" void *memset(void *d,int c,size_t n){
  for(size_t i=0;i<n;++i)((char*)d)[i]=c; return d;
}
extern "C" int memcmp(const void *a,const void *b,size_t n) {
  for(size_t i=0;i<n;++i)if(((const char*)a)[i]!=((const char*)b)[i])return 1;
  return 0;
}
`,
)
const input = `
#include <BootTrial.h>
using namespace fg3;
extern "C" __attribute__((import_module("env"),import_name("sign"))) bool sign(const uint8_t*,size_t,uint8_t*);
struct Fake {
  Floor value{1,~uint64_t(1)};
  int writes=0, fault=0;
  bool target(const Pin&,const Binding&){return true;}
  bool complete(){return fault!=1;}
  bool readFloor(Floor &out){out=value;return fault!=2 || !writes;}
  bool writeFloor(Floor f){++writes;value=f;if(fault==3)value.inverse=0;return fault!=4;}
  bool readKey(Key &k){k[0]=1;return true;}
  bool pinned(const Pin&,const Key&){return fault!=5;}
  void wipe(Key& k){memset(k,0,32);}
};
Pin pin{{2,0,0,0,0,2},{{2,0,0,0,0,1},"B41-F1-R1"},{1,~uint64_t(1)},{}};
uint8_t boot[16]={3},context[16]={${[...Buffer.from(context, 'hex')]}};
Frame f{};
Request q{};
Fake store;
BootTrial trial;
uint64_t epoch=0;
extern "C" int start(int mode){
  store.fault=mode;
  Key k{};
  return trial.begin(store,pin,pin.peer,0,k,context);
}
extern "C" uint8_t *offer(){return trial.offer(pin.peer,boot,sign,f)?f.raw:nullptr;}
extern "C" uint8_t *buffer(){return q.raw;}
extern "C" int accept(){return trial.accept(store,pin,pin.peer,q,sign,epoch);}
extern "C" int writes(){return store.writes;}
extern "C" int ready(){return trial.ready() && epoch==2;}
extern "C" void rollback(){store.value={1,~uint64_t(1)};}
`
execFileSync(
  clang,
  [
    '--target=wasm32',
    '-nostdlib',
    '-ffreestanding',
    '-std=c++17',
    '-O2',
    '-fno-exceptions',
    '-Wl,--no-entry',
    ...['start', 'offer', 'buffer', 'accept', 'writes', 'ready', 'rollback'].map((s) => '-Wl,--export=' + s),
    '-I',
    dir,
    '-I',
    resolve('firmware/libraries/FireGuardCommon/src'),
    '-o',
    output,
    '-x',
    'c++',
    '-',
  ],
  { input },
)
const module = new WebAssembly.Module(readFileSync(output))
for (let fault = 0; fault <= 7; fault++) {
  const mem = (p, n) => Buffer.from(api.memory.buffer, p, n)
  const { exports: api } = new WebAssembly.Instance(module, {
    env: {
      sign(p, n, d) {
        createHmac('sha256', Buffer.alloc(32, 1)).update(mem(p, n)).digest().copy(mem(d, 16), 0, 0, 16)
        return 1
      },
    },
  })
  const command = (wire, corrupt = false) => {
    const q = mem(api.buffer(), 68)
    Buffer.from(wire.slice(5), 'hex').copy(q)
    if (corrupt) q[67] ^= 1
    return api.accept()
  }
  const offer = () => 'DATA3,' + mem(api.offer(), 84).toString('hex')
  const ok = api.start(fault)
  if ([1, 5].includes(fault)) {
    assert(!ok && !api.offer())
    continue
  }
  assert(ok)
  assert.equal(offer(), hello)
  assert(!command(arm, true) && !command(confirm) && !api.writes())
  if ([2, 3, 4].includes(fault)) {
    assert(!command(arm) && !command(arm) && !api.ready() && !api.offer())
    assert.equal(api.writes(), 1)
    continue
  }
  assert(command(arm) && !api.ready())
  assert.equal(offer(), readback)
  assert(!command(arm) && !command(confirm, true) && !api.ready())
  assert.equal(api.writes(), 1)
  if (fault === 6) api.rollback()
  if (fault === 7) continue // Power lost before confirmation. No telemetry released.
  assert.equal(command(confirm), fault === 6 ? 0 : 1)
  assert.equal(api.ready(), fault === 6 ? 0 : 1)
  assert(!command(confirm) && !api.offer())
}
console.log('Firmware / Python transcript and eight simulated storage scenarios passed')
