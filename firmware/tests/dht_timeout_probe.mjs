// Offline only. Compile the supplied Adafruit DHT driver with a simulated pin.
// Count GPIO reads with interrupts masked. WebAssembly timing is irrelevant.
import { execFileSync } from 'node:child_process'
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import assert from 'node:assert/strict'

const [, , clang, library] = process.argv
assert(clang && library, 'Usage: node dht_timeout_probe.mjs <clang++> <DHT library directory>')
const dir = mkdtempSync(join(tmpdir(), 'fg-dht-probe-'))
const output = join(dir, 'probe.wasm')
writeFileSync(join(dir, 'Arduino.h'), `
#pragma once
using uint8_t = unsigned char;
using uint32_t = unsigned int;
using word = unsigned int;
#define UINT32_MAX 0xffffffffU
#define NAN __builtin_nanf("")
enum { LOW, HIGH, OUTPUT, INPUT_PULLUP };
double pow(double, double), sqrt(double), abs(double);
static unsigned count, scenario, mhz, pulse, ticks;
static bool masked;
unsigned microsecondsToClockCycles(unsigned us) { return us * mhz; }
void pinMode(int, int) {}
void digitalWrite(int, int) {}
void delay(int) {}
void delayMicroseconds(int) {}
void noInterrupts() { masked = true; }
void interrupts() { masked = false; }
unsigned millis() { return 2000; }
int digitalRead(int pin) {
  if (!masked || pin != 27) __builtin_trap();
  ++count;
  // For partial responses, complete the initial LOW and HIGH waits.
  if (scenario >= 2 && count <= 4) return count == 2 || count == 3;
  if (scenario >= 4) {
    // 51.2 percent, 25.6 Celsius, then checksum (corrupt in case 5).
    const unsigned bytes[] = {2, 0, 1, 0, scenario == 4 ? 3u : 2u};
    if (pulse >= 80) __builtin_trap();
    unsigned bit = pulse / 2;
    bool one = bytes[bit / 8] & (128 >> (bit % 8));
    unsigned width = pulse % 2 ? (one ? 70 : 28) : 50;
    if (++ticks > width) { ticks = 0; ++pulse; }
    return pulse % 2;
  }
  return scenario & 1;
}
`)
const args = ['--target=wasm32', '-nostdlib', '-std=c++17', '-O2', '-fno-exceptions',
  '-Wl,--no-entry', '-Wl,--export=probe', '-I', dir, '-I', resolve(library), '-o', output, '-x', 'c++', '-']
const input = `
#include "DHT.cpp"
extern "C" unsigned probe(unsigned mode, unsigned frequency) {
  scenario = mode;
  mhz = frequency;
  count = pulse = ticks = 0;
  DHT sensor(27, DHT22);
  sensor.begin();
  float t = sensor.readTemperature();
  unsigned first = count;
  float h = sensor.readHumidity();
  if (masked || count != first) __builtin_trap();
  if (mode == 4) {
    if (t != 25.6f || h != 51.2f) __builtin_trap();
  } else if (!__builtin_isnan(t) || !__builtin_isnan(h)) __builtin_trap();
  return count;
}
`
// Only the temporary source copy is patched. Never touch the installed library.
const patch = fileURLToPath(new URL('../patches/adafruit-dht-1.4.7-early-timeout.patch', import.meta.url))
writeFileSync(join(dir, 'DHT.cpp'), readFileSync(join(library, 'DHT.cpp'), 'utf8').replaceAll('\r\n', '\n'))
for (const patched of [false, true]) {
  if (patched) execFileSync('git', ['apply', '--include=DHT.cpp', '-'], {
    cwd: dir, input: readFileSync(patch, 'utf8').replaceAll('\r\n', '\n')
  })
  execFileSync(clang, args, { cwd: dir, input })
  const { instance } = await WebAssembly.instantiate(readFileSync(output))
  for (const mhz of [160, 240]) {
    const counts = [0, 1, 2, 3, 4, 5].map(mode => instance.exports.probe(mode, mhz))
    const limit = mhz * 1000
    assert.deepEqual(counts.slice(0, 2), [limit + 1, limit + 2])
    const partial = patched ? [limit + 5, limit + 6] : [40 * (limit + 2) + 4, 40 * (limit + 2) + 4]
    assert.deepEqual(counts.slice(2, 4), partial)
    console.log({ patched, mhz, counts })
  }
}
