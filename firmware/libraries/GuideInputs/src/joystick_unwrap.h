// Pure C++17 int8 wrap-around clamp for the M5StickC JoyStick Hat (U073, STM32F030).
//
// Hardware quirk: past full deflection, the hat's int8 output can overflow (-129..-165 -> +127..+91,
// or +128..+165 -> -128..-91). Unlike a 1-sample glitch, pressing firmly against the physical wall
// during a ski turn can keep the reading in that wrapped zone for hundreds of milliseconds.
//
// Once an axis jumps from near a rail (|last| >= kWrapRail) into the opposite-sign far zone
// (|v| >= kWrapFar) within kWrapGapMs, we latch that rail and keep clamping to +-127 for as long
// as consecutive timely reads stay deep in the wrapped zone (|v| >= kWrapHold, capped at kWrapMaxHold
// reads). A mid-range reading (e.g. a real flick to +40) releases the latch at once. As soon as
// the stick eases back onto the true side or returns toward centre, the latch clears immediately.
#pragma once

#include <stdint.h>

struct JoystickUnwrapAxis {
  static constexpr int kWrapRail = 85;
  static constexpr int kWrapFar = 32;   // |v| needed to START a latch (jump from the opposite rail)
  static constexpr int kWrapHold = 85;  // |v| needed to STAY latched; real overflow reads are ~91..127,
                                        // so a genuine thumb at +32..+84 must not be mistaken for one
  static constexpr uint16_t kWrapMaxHold = 2000;  // backstop: ~10 s of reads at 200 Hz (safe for long carving turns)
  static constexpr uint32_t kWrapGapMs = 60;

  int8_t last = 0;  // latest unwrapped reading (-127..127)
  uint16_t hold = 0;  // reads held on the current latch
  int8_t rail = 0;  // -1 while latched on negative wrap, +1 on positive wrap, 0 otherwise

  static int8_t clamp127(int8_t v) { return (v == -128) ? -127 : v; }

  int8_t step(int8_t v, bool recent, uint32_t& wrap_count) {
    if (!recent) {
      rail = 0;
      hold = 0;
      last = clamp127(v);
      return last;
    }
    if (rail < 0) {
      if (v >= kWrapHold && hold < kWrapMaxHold) {
        hold++;
        wrap_count++;
        last = -127;
        return -127;
      }
      rail = 0;
      hold = 0;
    } else if (rail > 0) {
      if (v <= -kWrapHold && hold < kWrapMaxHold) {
        hold++;
        wrap_count++;
        last = 127;
        return 127;
      }
      rail = 0;
      hold = 0;
    } else {
      if (last <= -kWrapRail && v >= kWrapFar) {
        rail = -1;
        hold = 1;
        wrap_count++;
        last = -127;
        return -127;
      }
      if (last >= kWrapRail && v <= -kWrapFar) {
        rail = 1;
        hold = 1;
        wrap_count++;
        last = 127;
        return 127;
      }
    }
    last = clamp127(v);
    return last;
  }
};
