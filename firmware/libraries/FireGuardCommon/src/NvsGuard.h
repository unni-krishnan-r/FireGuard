#pragma once

namespace fg3 {
// Arduino 3.3.0 formats NVS on two specific errors before setup(). Only
// return success or a generic failure to that caller. Never retry a fault.
struct Startup {
  bool ready = false, failed = false;
  constexpr bool observe(bool ok) {
    failed = failed || !ok;
    return ready = !failed;
  }
};
bool storageReady();
}
