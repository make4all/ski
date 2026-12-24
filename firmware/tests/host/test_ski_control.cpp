// Native Mac/Linux C++17 unit tests for SkiControl + SkiLink protocol.
// Run via: make -C firmware test
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <vector>

#include "joystick_unwrap.h"
#include "ski_alarm_mute.h"
#include "ski_battery.h"
#include "ski_config.h"
#include "ski_demo.h"
#include "ski_falls.h"
#include "ski_plan_engine.h"
#include "ski_protocol.h"
#include "ski_telemetry.h"

using namespace ski_cfg;
using namespace ski_ctl;

static int g_passed = 0;
static int g_failed = 0;

#define CHECK(cond)                                                              \
  do {                                                                           \
    if (!(cond)) {                                                               \
      fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);            \
      g_failed++;                                                                \
      return;                                                                    \
    }                                                                            \
  } while (0)

#define RUN_TEST(fn)                                                             \
  do {                                                                           \
    int before = g_failed;                                                       \
    fn();                                                                        \
    if (g_failed == before) {                                                    \
      g_passed++;                                                                \
      printf("  PASS %s\n", #fn);                                                \
    } else {                                                                     \
      printf("  FAIL %s\n", #fn);                                                \
    }                                                                            \
  } while (0)

static StepInput baseInput(uint32_t t, bool connected = true) {
  StepInput in;
  in.now_ms = t;
  in.connected = connected;
  return in;
}

static bool allOff(const StepOutput& out) {
  for (uint8_t i = 0; i < kMotorCount; ++i) {
    if (out.duty[i] != 0) return false;
  }
  return true;
}

static void test_protocol_frames() {
  ski::MotorFrame tx = {};
  tx.hdr = ski::makeHeader(ski::kMsgMotors, ski::kMotorFlagSleeping | ski::kMotorFlagLatchEnabled);
  tx.seq = 42;
  tx.duty[kChestLeft] = 14;
  tx.duty[kLeftArm] = 15;
  tx.freq = kVibraFreqIndex;
  tx.sleep_seq = 3;
  tx.wake_seq = 2;
  tx.alarm_seq = 1;
  tx.reset_seq = 4;
  tx.guide_ms = 123456;

  ski::MotorFrame rx = {};
  CHECK(ski::parseFrame(reinterpret_cast<const uint8_t*>(&tx), sizeof(tx), ski::kMsgMotors, rx));
  CHECK(rx.seq == 42);
  CHECK(rx.duty[kChestLeft] == 14);
  CHECK(rx.duty[kLeftArm] == 15);
  CHECK(rx.sleep_seq == 3 && rx.wake_seq == 2 && rx.alarm_seq == 1 && rx.reset_seq == 4);
  CHECK(rx.guide_ms == 123456);

  // Reject wrong type or truncated frame
  CHECK(!ski::parseFrame(reinterpret_cast<const uint8_t*>(&tx), sizeof(tx) - 1, ski::kMsgMotors, rx));
  CHECK(!ski::parseFrame(reinterpret_cast<const uint8_t*>(&tx), sizeof(tx), ski::kMsgCommand, rx));

  // Signed elapsedMs: RX timestamp 1 ms ahead of loop `now` must NOT wrap to ~4.29e9 ms
  const uint32_t loop_now = 1000;
  const uint32_t rx_ahead = 1001;
  CHECK(ski::elapsedMs(loop_now, rx_ahead) == -1);
  CHECK(ski::elapsedMs(loop_now, rx_ahead) <= static_cast<int32_t>(ski::kLinkTimeoutMs));
  CHECK(!(ski::elapsedMs(loop_now, rx_ahead) > static_cast<int32_t>(ski::kLinkTimeoutMs)));
  // Real timeout & uint32 rollover both behave correctly (kLinkTimeoutMs = 350 ms)
  CHECK(ski::kLinkTimeoutMs == 350);
  CHECK(ski::elapsedMs(0x00000010u, 0xFFFFFFF0u) == 32);
  CHECK(ski::elapsedMs(0xFFFFFFF0u, 0xFFFFFFF1u) == -1);
  CHECK(ski::elapsedMs(2000u, 1650u) <= static_cast<int32_t>(ski::kLinkTimeoutMs));
  CHECK(ski::elapsedMs(2000u, 1649u) > static_cast<int32_t>(ski::kLinkTimeoutMs));
}

static void test_default_idle_and_optional_pulse() {
  PlanEngine eng;
  auto out = eng.step(baseInput(0));
  CHECK(allOff(out));
  CHECK(out.hasLabel("READY"));

  EngineConfig cfg;
  cfg.idle_pulse_enabled = true;
  PlanEngine eng2(cfg);
  auto o1 = eng2.step(baseInput(50));
  CHECK(o1.duty[kLeftArm] == kDutyWeak);
  CHECK(o1.hasLabel("IDLE PULSE"));
  auto o2 = eng2.step(baseInput(500));
  CHECK(o2.duty[kLeftArm] == 0);
}

static void test_steer1_rabbit_hop() {
  EngineConfig cfg;
  cfg.steer_mode = 1;
  PlanEngine eng(cfg);

  // Sharp right -> R-R-R (original 40 ms ON / 40 ms OFF = 80 ms SOA, d14-d15)
  auto in = baseInput(0);
  in.x = 1.0f;
  auto o0 = eng.step(in);
  CHECK(o0.hasLabel("SHARP R"));
  CHECK(o0.duty[kChestRight] == kDutyStrong && o0.duty[kChestLeft] == 0);

  // Gap at t=50 ms (40..80 ms)
  in.now_ms = 50;
  auto o1 = eng.step(in);
  CHECK(o1.duty[kChestRight] == 0 && o1.duty[kChestLeft] == 0);

  // Medium right -> L-R-R (tap 0 = chest_left, tap 1 = chest_right at 80..120 ms)
  in = baseInput(500);
  in.x = 0.65f;
  in.y = 0.65f;
  auto m0 = eng.step(in);
  CHECK(m0.hasLabel("RIGHT"));
  CHECK(m0.duty[kChestLeft] >= kDutyRabbitLow && m0.duty[kChestRight] == 0);

  in.now_ms = 590;  // step 1 (80..120 ms)
  auto m1 = eng.step(in);
  CHECK(m1.duty[kChestRight] >= kDutyRabbitLow && m1.duty[kChestLeft] == 0);
}

static void test_steer6_fast_soft_rabbit() {
  EngineConfig cfg;
  cfg.steer_mode = 6;
  PlanEngine eng(cfg);
  CHECK(strcmp(steerLabel(6), "RABBIT2") == 0);

  // Sharp right -> R-R-R at d13 urgent, 25 ms ON / 10 ms OFF = 35 ms SOA
  auto in = baseInput(0);
  in.x = 1.0f;
  auto o0 = eng.step(in);
  CHECK(o0.hasLabel("SHARP R"));
  CHECK(o0.duty[kChestRight] == kRabbit2DutyHigh && o0.duty[kChestLeft] == 0);

  // Gap at t=30 ms (25..35 ms)
  in.now_ms = 30;
  auto o1 = eng.step(in);
  CHECK(o1.duty[kChestRight] == 0 && o1.duty[kChestLeft] == 0);

  // Tap 1 at t=40 ms (35..60 ms)
  in.now_ms = 40;
  auto o2 = eng.step(in);
  CHECK(o2.duty[kChestRight] == kRabbit2DutyHigh && o2.duty[kChestLeft] == 0);

  // Gentle "a little right" (partial x or upper +y rim) uses gentler kRabbit2DutyLow (d11),
  // whereas downward -y droop at full x stays full-strength SHARP R with zero left-motor bleed.
  eng.step(baseInput(200));
  in = baseInput(300);
  in.x = 0.42f;
  in.y = 0.0f;
  auto calm = eng.step(in);
  CHECK(calm.hasLabel("GENTLE R"));
  CHECK(calm.duty[kChestLeft] == kRabbit2DutyLow && calm.duty[kChestRight] == 0);

  eng.step(baseInput(480));
  in = baseInput(520);
  in.x = 1.0f;
  in.y = -0.88f;
  auto droop = eng.step(in);
  CHECK(droop.hasLabel("SHARP R"));
  CHECK(droop.duty[kChestRight] == kRabbit2DutyHigh && droop.duty[kChestLeft] == 0);

  // Medium right -> L-R-R (tap 0 = chest_left at 700..725, tap 1 = chest_right at 735..760)
  eng.step(baseInput(650));
  in = baseInput(700);
  in.x = 0.65f;
  in.y = 0.65f;
  auto m0 = eng.step(in);
  CHECK(m0.hasLabel("RIGHT"));
  CHECK(m0.duty[kChestLeft] == kRabbit2DutyHigh && m0.duty[kChestRight] == 0);

  in.now_ms = 740;  // step 1 (35..60 ms)
  auto m1 = eng.step(in);
  CHECK(m1.duty[kChestRight] == kRabbit2DutyHigh && m1.duty[kChestLeft] == 0);
}

static void test_steer2_motion_swipe() {
  EngineConfig cfg;
  cfg.steer_mode = 2;
  PlanEngine eng(cfg);

  auto in = baseInput(0);
  in.x = 0.9f;
  auto o0 = eng.step(in);  // 0 ms: lead on chest_left (d11)
  CHECK(o0.duty[kChestLeft] == kSwipeLeadDuty && o0.duty[kChestRight] == 0);

  in.now_ms = 45;  // overlap (40..50 ms): BOTH on
  auto o1 = eng.step(in);
  CHECK(o1.duty[kChestLeft] == kSwipeLeadDuty && o1.duty[kChestRight] == kSwipeLandDuty);

  in.now_ms = 75;  // land on chest_right (50..100 ms, d13)
  auto o2 = eng.step(in);
  CHECK(o2.duty[kChestLeft] == 0 && o2.duty[kChestRight] == kSwipeLandDuty);
}

static void test_steer3_two_arm() {
  EngineConfig cfg;
  cfg.steer_mode = 3;
  cfg.speed_mode = 2;  // 2-MTR SWIPE -> left steer targets left_arm_2 (wrist)
  PlanEngine eng(cfg);

  auto in = baseInput(0);
  in.x = -0.9f;
  auto oL = eng.step(in);
  CHECK(oL.duty[kLeftArm2] == kTwoArmDuty && oL.duty[kLeftArm] == 0 && oL.hasLabel("LEFT"));

  in = baseInput(20);
  in.x = 0.9f;
  auto oR = eng.step(in);
  CHECK(oR.duty[kRightArm] == kTwoArmDuty && oR.hasLabel("RIGHT"));

  // Up/Down ignored in 2-ARM
  in = baseInput(40);
  in.y = 1.0f;
  auto oU = eng.step(in);
  CHECK(allOff(oU));

  // E-Stop hits BOTH arms at full d15 in 2-ARM (a click buzzes for the 1 s minimum)
  in = baseInput(60);
  in.btn_a = true;
  auto oE = eng.step(in);
  CHECK(oE.duty[kLeftArm] == kDutyStrong && oE.duty[kLeftArm2] == kDutyStrong &&
        oE.duty[kRightArm] == kDutyStrong && oE.hasLabel("E-STOP"));
  auto oE_rel = eng.step(baseInput(80));
  CHECK(oE_rel.hasLabel("E-STOP") && oE_rel.duty[kRightArm] == kDutyStrong);
  auto oE_end = eng.step(baseInput(1060));
  CHECK(allOff(oE_end) && oE_end.hasLabel("READY"));
}

static void test_steer4_phantom_power_law_pan() {
  EngineConfig cfg;
  cfg.steer_mode = 4;
  PlanEngine eng(cfg);

  // Pure vertical push (|x| < deadzone) is ignored — no accidental dual-chest buzz
  auto in = baseInput(100);
  in.y = 1.0f;
  auto c = eng.step(in);
  CHECK(allOff(c) && c.hasLabel("READY"));

  // Upper-left +y ("a little left", u ~ 0.275): left stronger (d13) than right (d11)
  in = baseInput(120);
  in.x = -0.65f;
  in.y = 0.65f;
  auto gl = eng.step(in);
  CHECK(gl.hasLabel("PAN L"));
  CHECK(gl.duty[kChestLeft] > gl.duty[kChestRight]);
  CHECK(gl.duty[kChestLeft] == 13 && gl.duty[kChestRight] == 11);

  // Hard left with downward -y thumb droop (u=0.0): pure chest_left d13, chest_right OFF
  in = baseInput(140);
  in.x = -1.0f;
  in.y = -0.88f;
  auto hl = eng.step(in);
  CHECK(hl.hasLabel("SHARP L"));
  CHECK(hl.duty[kChestLeft] == 13 && hl.duty[kChestRight] == 0);

  // Hard right (u=1.0): pure chest_right d13, chest_left OFF, and pulses OFF in hold gap
  in = baseInput(160);
  in.x = 1.0f;
  in.y = 0.0f;
  auto hr = eng.step(in);
  CHECK(hr.hasLabel("SHARP R"));
  CHECK(hr.duty[kChestLeft] == 0 && hr.duty[kChestRight] == 13);

  in.now_ms = 160 + 260;  // inside 220..380 ms OFF beat
  auto hr_gap = eng.step(in);
  CHECK(hr_gap.hasLabel("SHARP R") && allOff(hr_gap));

  in.now_ms = 160 + 400;  // second ON beat (380..600 ms)
  auto hr_beat2 = eng.step(in);
  CHECK(hr_beat2.duty[kChestLeft] == 0 && hr_beat2.duty[kChestRight] == 13);
}

static void test_steer5_dynamic_between_tactor_pan() {
  EngineConfig cfg;
  cfg.steer_mode = 5;
  PlanEngine eng(cfg);  // defaults: 600 ms period, 60 ms ramp, d10..d13

  // Pure vertical push (|x| < deadzone) is silent
  auto in = baseInput(50);
  in.y = 1.0f;
  CHECK(allOff(eng.step(in)));

  // Hard left (including -y thumb droop): pure chest_left d13 pulsing 220 ON / 160 OFF, chest_right OFF
  in = baseInput(100);
  in.x = -1.0f;
  in.y = -0.85f;
  auto hl = eng.step(in);
  CHECK(hl.hasLabel("SHARP L"));
  CHECK(hl.duty[kChestLeft] == 13 && hl.duty[kChestRight] == 0);
  in.now_ms = 100 + 260;  // OFF gap
  CHECK(allOff(eng.step(in)));
  in.now_ms = 100 + 400;  // next ON beat
  auto hl2 = eng.step(in);
  CHECK(hl2.duty[kChestLeft] == 13 && hl2.duty[kChestRight] == 0);

  // Upper-left +y ("a little left", x=-0.65, y=+0.65 -> u ~ 0.275): dwells ~348 ms on L vs ~132 ms on R
  PlanEngine eng_l(cfg);
  uint32_t t1 = 2000;
  in = baseInput(t1); in.x = -0.65f; in.y = 0.65f;
  auto d0 = eng_l.step(in);
  CHECK(d0.hasLabel("DYN L") && d0.duty[kChestLeft] == 13 && d0.duty[kChestRight] == 0);
  in.now_ms = t1 + 320;  // still dwelling on left (dwell_a = 348 ms)
  auto at320 = eng_l.step(in);
  CHECK(at320.duty[kChestLeft] == 13 && at320.duty[kChestRight] == 0);
  in.now_ms = t1 + 450;  // dwelling on right (348..408 ramp, 408..540 right dwell)
  auto at450 = eng_l.step(in);
  CHECK(at450.duty[kChestLeft] == 0 && at450.duty[kChestRight] == 13);
}

static void test_steer_droop_immunity_soft_pos_y_and_hold_pulsing() {
  // 1. Diagonal -y thumb droop (x=-1.0, y=-0.88, typical Dec-23 ski log left push)
  //    must NEVER activate the opposite-side motor in single-target modes (1, 3, 4, 5, 6),
  //    and every mode (1..6) must pulse into >= 3 distinct beats during a 1200 ms hold.
  for (uint8_t mode = 1; mode <= kNumSteerModes; ++mode) {
    EngineConfig cfg;
    cfg.steer_mode = mode;
    PlanEngine eng(cfg);

    uint32_t on_transitions = 0;
    uint32_t off_samples = 0;
    bool prev_any = false;
    for (uint32_t t = 0; t < 1200; t += 5) {
      StepInput in = baseInput(1000 + t);
      in.x = -1.0f;
      in.y = -0.88f;
      StepOutput out = eng.step(in);
      if (mode != 2) {
        // SWIPE (mode 2) intentionally leads on chest_right before landing on chest_left;
        // all other modes must have ZERO opposite-side bleed on hard down-left pushes!
        CHECK(out.duty[kChestRight] == 0);
        CHECK(out.duty[kRightArm] == 0);
      }
      bool any = false;
      for (uint8_t m = 0; m < kMotorCount; ++m) any = any || (out.duty[m] > 0);
      if (any && !prev_any) on_transitions++;
      if (!any) off_samples++;
      prev_any = any;
    }
    CHECK(on_transitions >= 3);
    CHECK(off_samples >= 20);
  }

  // 2. "+y" upper-rim ("a little left", x=-0.45, y=+0.80) produces gentler / partial cues across modes
  {
    EngineConfig cfg;
    cfg.steer_mode = 3;  // 2-ARM: gentle d10 vs firm d13
    PlanEngine eng(cfg);
    StepInput soft = baseInput(100);
    soft.x = -0.45f;
    soft.y = 0.80f;
    StepOutput o_soft = eng.step(soft);
    CHECK(o_soft.hasLabel("GENTLE L") && o_soft.duty[kLeftArm] == kDutyWeak);

    eng.step(baseInput(200));
    StepInput hard = baseInput(300);
    hard.x = -1.0f;
    hard.y = -0.70f;
    StepOutput o_hard = eng.step(hard);
    CHECK(o_hard.hasLabel("LEFT") && o_hard.duty[kLeftArm] == kTwoArmDuty);
  }
}

static void test_joystick_unwrap_sustained_rail_hold() {
  JoystickUnwrapAxis ax;
  uint32_t wraps = 0;

  // Approach negative (left) rail at 200 Hz (5 ms), then overflow int8 (-145 -> +111) for 2 full seconds
  // (400 consecutive reads). Must stay clamped at -127 the entire hold (no 20 ms give-up flip!).
  CHECK(ax.step(0, true, wraps) == 0);
  CHECK(ax.step(-45, true, wraps) == -45);
  CHECK(ax.step(-90, true, wraps) == -90);
  for (int i = 0; i < 400; ++i) {
    const int8_t wrapped_raw = static_cast<int8_t>(97 + (i % 20));  // +97..+116
    CHECK(ax.step(wrapped_raw, true, wraps) == -127);
  }
  CHECK(wraps == 400);

  // Release back onto normal negative range and through centre to hard right
  CHECK(ax.step(-115, true, wraps) == -115);
  CHECK(ax.step(-40, true, wraps) == -40);
  CHECK(ax.step(5, true, wraps) == 5);
  CHECK(ax.step(95, true, wraps) == 95);
  // Symmetric positive-rail wrap (+145 -> -111) stays clamped at +127 until genuine release
  for (int i = 0; i < 120; ++i) {
    CHECK(ax.step(-111, true, wraps) == 127);
  }
  CHECK(ax.step(0, true, wraps) == 0);
  CHECK(ax.step(80, true, wraps) == 80);

  // After a >60 ms poll gap (recent=false), latch resets and believes fresh reading
  CHECK(ax.step(100, true, wraps) == 100);
  CHECK(ax.step(-105, true, wraps) == 127);
  CHECK(ax.step(-60, false, wraps) == -60);
}

static void test_joystick_unwrap_real_flick_releases_latch() {
  JoystickUnwrapAxis ax;
  uint32_t wraps = 0;
  CHECK(ax.step(-110, true, wraps) == -110);
  CHECK(ax.step(100, true, wraps) == -127);  // genuine overflow: latched
  // Real thumb now at +40 (not an overflow value): must be believed, and stay believed.
  CHECK(ax.step(40, true, wraps) == 40);
  CHECK(ax.step(45, true, wraps) == 45);
  // Backstop: a latch never lasts forever.
  JoystickUnwrapAxis bx;
  CHECK(bx.step(-110, true, wraps) == -110);
  bool released = false;
  for (int i = 0; i < 2100; ++i) {
    if (bx.step(100, true, wraps) == 100) { released = true; break; }
  }
  CHECK(released);
}

static void test_speed4_parking_sensor_accelerando_ritardando() {
  EngineConfig cfg;
  cfg.steer_mode = 1;
  cfg.speed_mode = 4;  // 1-MTR PULSE
  PlanEngine eng(cfg);

  // Tap Faster (Blue = btn_top) at t=0, release at t=20 ms.
  // Verify exact 5 taps with strictly shrinking OFF gaps: 180, 125, 80, 45 ms!
  // Tap windows in phrase 1 (680 ms):
  //   Tap 0:   0..50   (OFF 50..230   -> 180 ms)
  //   Tap 1: 230..280  (OFF 280..405  -> 125 ms)
  //   Tap 2: 405..455  (OFF 455..535  ->  80 ms)
  //   Tap 3: 535..585  (OFF 585..630  ->  45 ms)
  //   Tap 4: 630..680  (REST 680..880 -> 200 ms)
  // Phrase 2 (since Faster tap plays 2x): 880..1560 ms, then silent at >=1560 ms!
  std::vector<uint32_t> tap_starts;
  std::vector<uint32_t> tap_ends;
  bool prev_on = false;
  for (uint32_t t = 0; t <= 1600; t += 5) {
    auto in = baseInput(t);
    in.btn_top = (t < 20);
    auto out = eng.step(in);
    CHECK(out.duty[kLeftArm2] == 0);
    bool on = (out.duty[kLeftArm] == kDutyStrong);
    if (on && !prev_on) tap_starts.push_back(t);
    if (!on && prev_on) tap_ends.push_back(t);
    prev_on = on;
  }
  // 2 complete phrases x 5 taps = 10 crisp taps!
  CHECK(tap_starts.size() == 10);
  CHECK(tap_ends.size() == 10);
  // Check phrase 1 gaps strictly shrink (accelerando!)
  uint32_t g0 = tap_starts[1] - tap_ends[0];
  uint32_t g1 = tap_starts[2] - tap_ends[1];
  uint32_t g2 = tap_starts[3] - tap_ends[2];
  uint32_t g3 = tap_starts[4] - tap_ends[3];
  CHECK(g0 == 180 && g1 == 125 && g2 == 80 && g3 == 45);
  CHECK(g0 > g1 && g1 > g2 && g2 > g3);
  // Rest between phrase 1 and phrase 2 is 200 ms
  CHECK(tap_starts[5] - tap_ends[4] == 200);

  // Now tap Slower (Red = btn_bottom) at t=2000, release at t=2020.
  // Should play 1 complete phrase of 5 taps with strictly widening OFF gaps: 45, 80, 125, 180 ms!
  tap_starts.clear();
  tap_ends.clear();
  prev_on = false;
  for (uint32_t t = 2000; t <= 2900; t += 5) {
    auto in = baseInput(t);
    in.btn_bottom = (t < 2020);
    auto out = eng.step(in);
    bool on = (out.duty[kLeftArm] == kDutyStrong);
    if (on && !prev_on) tap_starts.push_back(t);
    if (!on && prev_on) tap_ends.push_back(t);
    prev_on = on;
  }
  CHECK(tap_starts.size() == 5);
  CHECK(tap_ends.size() == 5);
  uint32_t s0 = tap_starts[1] - tap_ends[0];
  uint32_t s1 = tap_starts[2] - tap_ends[1];
  uint32_t s2 = tap_starts[3] - tap_ends[2];
  uint32_t s3 = tap_starts[4] - tap_ends[3];
  CHECK(s0 == 45 && s1 == 80 && s2 == 125 && s3 == 180);
  CHECK(s0 < s1 && s1 < s2 && s2 < s3);

  // Simultaneous steering on chest works while pulse speed plays on left_arm
  auto sim = baseInput(3000);
  sim.btn_top = true;
  sim.x = 1.0f;
  auto o_sim = eng.step(sim);
  CHECK(o_sim.duty[kLeftArm] == kDutyStrong);
  CHECK(o_sim.duty[kChestRight] == kDutyStrong);
  CHECK(o_sim.hasLabel("FASTER") && o_sim.hasLabel("SHARP R"));

  // Immediate interruption by Stop button
  auto stop_in = baseInput(3050);
  stop_in.click = true;
  auto o_stop = eng.step(stop_in);
  CHECK(o_stop.hasLabel("STOP") && !o_stop.hasLabel("FASTER"));
}

static void test_speed_modes_1_2_3_and_4motor_fallback() {
  // Mode 1: HI/LO
  EngineConfig c1;
  c1.speed_mode = 1;
  PlanEngine e1(c1);
  auto in = baseInput(0);
  in.btn_top = true;
  CHECK(e1.step(in).duty[kLeftArm] == kDutyWeak);
  in.now_ms = 250;
  in.btn_top = false;
  CHECK(e1.step(in).duty[kLeftArm] == 0);  // gap between 200..320 ms
  in.now_ms = 350;
  CHECK(e1.step(in).duty[kLeftArm] == kDutyWeak);  // second pulse
  in.now_ms = 600;
  CHECK(e1.step(in).duty[kLeftArm] == 0);

  // Mode 2: 2-MTR SWIPE (5-motor)
  EngineConfig c2;
  c2.speed_mode = 2;
  PlanEngine e2(c2);
  in = baseInput(0);
  in.btn_top = true;
  auto sw0 = e2.step(in);
  CHECK(sw0.duty[kLeftArm] == kDutySwipeSoft && sw0.duty[kLeftArm2] == 0);
  in.now_ms = 75;
  auto sw1 = e2.step(in);
  CHECK(sw1.duty[kLeftArm] == 0 && sw1.duty[kLeftArm2] == kDutyStrong);

  // Mode 2 with 4-motor wiring (has_left_arm_2 = false) falls back cleanly to 1-MTR RAMP
  EngineConfig c2_4m;
  c2_4m.speed_mode = 2;
  c2_4m.has_left_arm_2 = false;
  PlanEngine e2_4m(c2_4m);
  in = baseInput(0);
  in.btn_top = true;
  CHECK(e2_4m.step(in).duty[kLeftArm] == 0);  // ramp starts at d0
  in.now_ms = 450;
  auto r_hi = e2_4m.step(in);
  CHECK(r_hi.duty[kLeftArm] == 15 && r_hi.duty[kLeftArm2] == 0);

  // Mode 3: 1-MTR RAMP (Slower decrescendo d15 -> d0)
  EngineConfig c3;
  c3.speed_mode = 3;
  PlanEngine e3(c3);
  in = baseInput(0);
  in.btn_bottom = true;
  CHECK(e3.step(in).duty[kLeftArm] == 15);
  in.now_ms = 240;
  CHECK(e3.step(in).duty[kLeftArm] == 7);
}

static void test_alarm_mute() {
  AlarmMute m;
  CHECK(!m.update(0, true, true) && !m.update(100, true, true));  // no effect while connected
  CHECK(!m.update(1000, false, true) && !m.muted());               // one click is not enough
  CHECK(!m.update(2000, false, true) && !m.muted());               // too slow for a double-click
  CHECK(m.update(2400, false, true) && m.muted());                 // double-click mutes
  CHECK(!m.update(60000, false, false) && m.muted());              // stays muted while out of range
  m.update(61000, true, false);
  m.update(65000, false, false);                                   // link flaps back down
  CHECK(m.muted());
  m.update(70000, true, false);
  m.update(70000 + kAlarmRearmMs - 1, true, false);
  CHECK(m.muted());
  m.update(70000 + kAlarmRearmMs, true, false);
  CHECK(!m.muted());                                               // stable link re-arms
}

static void test_estop_modes_default_and_latch_disabled() {
  // Mode 1: BOTH BK ON -> E-Stop on a click buzzes 1 s; a longer hold buzzes until release
  EngineConfig c1;
  c1.estop_mode = 1;
  PlanEngine e1(c1);
  auto in = baseInput(0);
  in.btn_top = true;
  in.btn_bottom = true;
  auto o1 = e1.step(in);
  CHECK(o1.hasLabel("E-STOP") && o1.duty[kRightArm] == kDutyStrong);
  // Still pulsing just short of 1 s after a click (110 ms ON / 50 ms OFF on right_arm only), off at 1 s
  auto o1_rel = e1.step(baseInput(50));
  CHECK(o1_rel.hasLabel("E-STOP") && o1_rel.duty[kRightArm] == kDutyStrong &&
        o1_rel.duty[kChestLeft] == 0 && o1_rel.duty[kLeftArm] == 0);
  auto o1_gap = e1.step(baseInput(120));  // inside 110..160 ms OFF break
  CHECK(o1_gap.hasLabel("E-STOP") && o1_gap.duty[kRightArm] == 0);
  auto o1_on2 = e1.step(baseInput(170));  // second pulse (160..270 ms)
  CHECK(o1_on2.hasLabel("E-STOP") && o1_on2.duty[kRightArm] == kDutyStrong);
  CHECK(e1.step(baseInput(999)).duty[kRightArm] == kDutyStrong);
  auto o1_end = e1.step(baseInput(1000));
  CHECK(allOff(o1_end) && o1_end.hasLabel("READY"));
  // Held past 1 s: stays on until release, then stops at once
  auto held = in;
  CHECK(e1.step(held).hasLabel("E-STOP"));
  held.now_ms = 1500;
  e1.step(held);
  held.now_ms = 2600;
  CHECK(e1.step(held).hasLabel("E-STOP"));
  CHECK(allOff(e1.step(baseInput(3600))));
  // Sustained joystick I2C fault (>= 300 ms) holds E-Stop while faulted, clears on recovery
  auto jf = baseInput(4000); jf.joystick_ok = false;
  CHECK(allOff(e1.step(jf)));  // debouncing
  jf.now_ms = 4350;
  auto jf_on = e1.step(jf);
  CHECK(jf_on.joystick_fault && jf_on.hasLabel("E-STOP") && jf_on.duty[kRightArm] == kDutyStrong);
  auto jf_ok = e1.step(baseInput(5400));
  CHECK(!jf_ok.joystick_fault && allOff(jf_ok));

  // Non-latched LINK LOST! keeps on-wire motor duty at 0 (no spurious 5 ms skier jolt on return hiccup)
  auto disc = e1.step(baseInput(6500, false));
  CHECK(disc.hasLabel("LINK LOST!") && allOff(disc));

  // Mode 2: 1S NO BK -> squeezing both back buttons slows down (Red wins)
  EngineConfig c2;
  c2.estop_mode = 2;
  PlanEngine e2(c2);
  auto o2 = e2.step(in);
  CHECK(o2.hasLabel("SLOWER") && !o2.hasLabel("E-STOP") && o2.duty[kLeftArm] == kDutyStrong);

  // LATCH 5S is disabled (kNumEstopModes == 2): a stale saved/configured 3 falls back to mode 1,
  // so a unit can never latch, lock out steering, or fire the 5 s alarm.
  CHECK(ski_ctl::kNumEstopModes == 2);
  EngineConfig c3;
  c3.estop_mode = 3;
  PlanEngine e3(c3);
  CHECK(e3.estopMode() == 1 && !e3.isLatchedEstopMode());
  in = baseInput(100);
  in.btn_a = true;
  auto l0 = e3.step(in);
  CHECK(!e3.isLatched() && !l0.estop_just_latched && e3.alarmSeq() == 0);
  CHECK(l0.hasLabel("E-STOP") || l0.duty[kRightArm] == kDutyStrong);
  auto l1 = e3.step(baseInput(1200));
  CHECK(allOff(l1) && l1.hasLabel("READY"));  // normal again after the 1 s minimum, no lockout
}

static void test_sleep_check_sweep_and_remote_sync() {
  // 1. Default direct auto-sleep: 2 min (120 s) when connected, 3 min (180 s) when disconnected
  {
    PlanEngine eng;  // default config: sleep_timeout_ms=120000, sleep_disconnected_timeout_ms=180000, prompt=0
    eng.step(baseInput(1000));
    CHECK(!eng.isSleeping());

    // Still awake just before 2 min
    auto pre = eng.step(baseInput(120999));
    CHECK(!pre.just_slept && !eng.isSleeping() && !pre.sleep_prompt_just_started);

    // At 2 min idle (connected) -> auto-sleeps directly (no prompt storm!)
    auto sl = eng.step(baseInput(121000));
    CHECK(sl.just_slept && eng.isSleeping() && eng.sleepSeq() == 1 && allOff(sl));
    CHECK(!sl.sleep_prompt_just_started);

    // Stays asleep on subsequent idle ticks
    auto still = eng.step(baseInput(122000));
    CHECK(eng.isSleeping() && !still.just_slept && !still.just_woke);

    // Any stick deflection wakes immediately
    auto in = baseInput(123000);
    in.x = 0.8f;
    auto wk = eng.step(in);
    CHECK(wk.just_woke && !eng.isSleeping() && eng.wakeSeq() == 1);

    // Disconnected auto-sleep: stays awake at 2 min, sleeps once at 3 min (no 200 Hz storm!)
    eng.step(baseInput(200000, false));
    CHECK(!eng.isSleeping());
    auto d2 = eng.step(baseInput(320000, false));  // +120 s: still awake while disconnected
    CHECK(!eng.isSleeping() && !d2.sleep_prompt_just_started);
    auto d3 = eng.step(baseInput(380000, false));  // +180 s: auto-sleeps cleanly
    CHECK(d3.just_slept && eng.isSleeping() && !d3.sleep_prompt_just_started);
    auto d3b = eng.step(baseInput(380005, false));
    CHECK(eng.isSleeping() && !d3b.just_slept && !d3b.sleep_prompt_just_started);
  }

  // 2. Legacy opt-in prompt mode (when sleep_prompt_ms > 0) + regression checks for Bug #1 & Bug #2
  EngineConfig cfg;
  cfg.sleep_timeout_ms = 5000;
  cfg.sleep_prompt_ms = 2000;
  PlanEngine eng(cfg);

  eng.step(baseInput(0));
  // Bug #1 regression: disconnected idle must NEVER storm sleep prompts
  auto disc_idle = eng.step(baseInput(5000, false));
  CHECK(!disc_idle.sleep_prompt_just_started);

  // Connected idle after 5 s prompts once
  eng.step(baseInput(6000, true));  // reconnect
  auto pr = eng.step(baseInput(11000, true));
  CHECK(pr.sleep_prompt_just_started);
  CHECK(!eng.isSleeping());

  // Double-click Stick Click inside 2 s window confirms opt-in sleep
  auto in = baseInput(11200); in.click = true; eng.step(in);
  in = baseInput(11250); in.click = false; eng.step(in);
  in = baseInput(11400); in.click = true;
  auto sl = eng.step(in);
  CHECK(sl.just_slept && eng.isSleeping() && eng.sleepSeq() == 1 && allOff(sl));

  // Bug #2 regression: holding the confirm button 45 ms later must NOT immediately wake!
  in = baseInput(11445); in.click = true;
  auto held = eng.step(in);
  CHECK(eng.isSleeping() && !held.just_woke);

  // Releasing click and pressing again (or moving the stick) wakes cleanly
  in = baseInput(11500); in.click = false; eng.step(in);
  CHECK(eng.isSleeping());
  in = baseInput(12000); in.x = 0.8f;
  auto wk = eng.step(in);
  CHECK(wk.just_woke && !eng.isSleeping() && eng.wakeSeq() == 1);

  // Remote skier sleep sync (BOOT button)
  CHECK(eng.setRemoteSleep(true, 12100));
  CHECK(eng.isSleeping());
  CHECK(!eng.setRemoteSleep(true, 12120));  // idempotent
  CHECK(eng.setRemoteSleep(false, 12200));
  CHECK(!eng.isSleeping());

  // Double-click outside prompt window runs 5-motor check sweep
  in = baseInput(13000); in.click = true; eng.step(in);
  in = baseInput(13050); in.click = false; eng.step(in);
  in = baseInput(13200); in.click = true;
  auto sw = eng.step(in);
  CHECK(sw.check_result == CheckResult::kOk);
  CHECK(sw.duty[kChestLeft] == kDutyMedium);
  in = baseInput(13200 + 180 * 4 + 10);
  auto sw4 = eng.step(in);
  CHECK(sw4.duty[kRightArm] == kDutyMedium);
}

static void test_setup_mode_5_steps_and_faults() {
  PlanEngine eng;
  eng.enterSetup(1000);
  CHECK(eng.isInSetup() && eng.setupStep() == 1);

  // Left from Step 1 wraps to Step 5 (Fall)
  CHECK(eng.stepSetup(1050, -0.8f, 0.0f, false, false) == SetupAction::kStep);
  CHECK(eng.setupStep() == 5);
  eng.stepSetup(1100, 0.0f, 0.0f, false, false);

  // Left again -> Step 4 (Speed); cycle 3 times to Mode 4 (1-MTR PULSE)
  CHECK(eng.stepSetup(1150, -0.8f, 0.0f, false, false) == SetupAction::kStep);
  CHECK(eng.setupStep() == 4);
  eng.stepSetup(1200, 0.0f, 0.0f, false, false);
  for (int i = 0; i < 3; ++i) {
    CHECK(eng.stepSetup(1250 + i * 100, 0.0f, -0.8f, false, false) == SetupAction::kChanged);
    eng.stepSetup(1300 + i * 100, 0.0f, 0.0f, false, false);
  }
  CHECK(eng.draftSpeed() == 4);

  // Left -> Step 3 (E-Stop mode); only 2 modes now (LATCH 5S disabled), so cycling twice wraps to 1
  CHECK(eng.stepSetup(1600, -0.8f, 0.0f, false, false) == SetupAction::kStep);
  CHECK(eng.setupStep() == 3);
  eng.stepSetup(1650, 0.0f, 0.0f, false, false);
  CHECK(eng.stepSetup(1700, 0.0f, -0.8f, false, false) == SetupAction::kChanged);
  CHECK(eng.draftEstop() == 2);
  eng.stepSetup(1750, 0.0f, 0.0f, false, false);
  CHECK(eng.stepSetup(1800, 0.0f, -0.8f, false, false) == SetupAction::kChanged);
  CHECK(eng.draftEstop() == 1);  // wrapped; 3 (LATCH) is never offered

  // Save with BtnB
  CHECK(eng.stepSetup(1900, 0.0f, 0.0f, false, true) == SetupAction::kSaved);
  CHECK(!eng.isInSetup());
  CHECK(eng.speedMode() == 4 && eng.estopMode() == 1);

  // Dual Button unplugged fault suppresses false Slower/E-Stop
  auto in = baseInput(2000);
  in.buttons_ok = false;
  in.btn_top = true;
  in.btn_bottom = true;
  auto bf = eng.step(in);
  CHECK(bf.buttons_fault && !eng.isLatched() && allOff(bf));
}

static void test_falls_and_battery_and_low_batt_haptic() {
  // Helper: feed sustained skiing chatter/carving (oscillating vertical bumps + yaw turns)
  auto feedSkiMotion = [](FallAlarm& a, uint32_t start_ms, uint32_t dur_ms) {
    for (uint32_t t = start_ms; t < start_ms + dur_ms; t += 100) {
      const float az = ((t / 100) % 2 == 0) ? 1.30f : 0.75f;
      const float gz = ((t / 200) % 2 == 0) ? 90.0f : -90.0f;
      a.update({0.0f, 0.0f, az}, {0.0f, 0.0f, gz}, t);
    }
  };

  // Emergency Full-Body Siren (Fall & Link-Loss): alternates Chest+R <-> L-Arms+R at 2.5 Hz,
  // hitting all 5 motors across two beats while never exceeding 3 simultaneous motors.
  {
    uint8_t b0[kMotorCount], gap[kMotorCount], b1[kMotorCount];
    applyEmergencySiren(b0, 10, true);
    applyEmergencySiren(gap, 170, true);
    applyEmergencySiren(b1, 210, true);
    CHECK(b0[kChestLeft] == kDutyStrong && b0[kChestRight] == kDutyStrong && b0[kRightArm] == kDutyStrong);
    CHECK(b0[kLeftArm] == 0 && b0[kLeftArm2] == 0);
    for (uint8_t i = 0; i < kMotorCount; ++i) CHECK(gap[i] == 0);
    CHECK(b1[kLeftArm] == kDutyStrong && b1[kLeftArm2] == kDutyStrong && b1[kRightArm] == kDutyStrong);
    CHECK(b1[kChestLeft] == 0 && b1[kChestRight] == 0);
  }

  // Moving-Only Gate: standing still and dropping handheld onto strap MUST be ignored!
  {
    FallAlarm ff_still(kFallFreefallImpact);
    for (uint32_t t = 0; t < 4000; t += 100) {
      CHECK(!ff_still.update({0, 0, 1.0f}, {0, 0, 0}, t));
    }
    CHECK(!ff_still.update({0, 0, 0.2f}, {0, 0, 0}, 4100));
    CHECK(!ff_still.update({0, 0, 0.2f}, {0, 0, 0}, 4180));
    CHECK(!ff_still.update({0, 0, 4.0f}, {0, 0, 0}, 4300));  // stationary drop ignored!
  }

  // Moving-Only Gate: skiing motion followed by freefall+impact triggers, and cancel() stops it
  {
    FallAlarm ff_move(kFallFreefallImpact);
    feedSkiMotion(ff_move, 0, 3000);
    CHECK(!ff_move.update({0, 0, 1.0f}, {0, 0, 0}, 3200));
    CHECK(!ff_move.update({0, 0, 0.2f}, {0, 0, 0}, 3500));
    CHECK(!ff_move.update({0, 0, 0.2f}, {0, 0, 0}, 3580));
    CHECK(ff_move.update({0, 0, 3.5f}, {0, 0, 0}, 3700));
    CHECK(ff_move.alarmStartMs() == 3700);
    ff_move.cancel();
    CHECK(!ff_move.update({0, 0, 1.0f}, {0, 0, 0}, 3800));
  }

  // Impact detector (with skiing motion)
  FallAlarm fa(kFallImpact);
  feedSkiMotion(fa, 0, 3000);
  CHECK(!fa.update({0, 0, 1.0f}, {0, 0, 0}, 3200));
  CHECK(fa.update({0, 0, 3.5f}, {0, 0, 0}, 3500));
  CHECK(fa.update({0, 0, 1.0f}, {0, 0, 0}, 8400));
  CHECK(!fa.update({0, 0, 1.0f}, {0, 0, 0}, 8600));

  // Spin + impact (with skiing motion)
  FallAlarm sp(kFallSpinImpact);
  feedSkiMotion(sp, 0, 3000);
  CHECK(!sp.update({0, 0, 1.0f}, {350, 0, 0}, 3500));
  CHECK(sp.update({0, 0, 3.5f}, {0, 0, 0}, 3700));

  // Vertical drop (with skiing motion)
  FallAlarm vd(kFallVerticalDrop);
  feedSkiMotion(vd, 0, 3000);
  CHECK(!vd.update({0, 0, 1.0f}, {0, 0, 0}, 3400));
  bool dropped = false;
  for (uint32_t t = 3420; t <= 3800; t += 20) {
    if (vd.update({0, 0, 0.1f}, {0, 0, 0}, t)) dropped = true;
  }
  CHECK(dropped);

  // Battery monitor
  BatteryMonitor bm(20.0f, 10.0f, 60000, 20000, 30000);
  CHECK(!bm.update(0, 80, false));
  CHECK(!bm.update(5000, 15, true));   // plugged in -> silent
  BatteryMonitor bm2(20.0f, 10.0f, 60000, 20000, 0);
  CHECK(bm2.update(0, 18, false));
  CHECK(!bm2.update(30000, 18, false));
  CHECK(bm2.update(60000, 18, false));
  CHECK(bm2.update(80000, 8, false));  // critical repeats every 20 s

  // Low-battery 3x haptic on left_arm: d15 -> d13 -> d10
  PlanEngine eng;
  eng.step(baseInput(0));
  eng.triggerLowBatteryHaptic(100);
  CHECK(eng.step(baseInput(150)).duty[kLeftArm] == kDutyStrong);
  CHECK(eng.step(baseInput(300)).duty[kLeftArm] == kDutyMedium);
  CHECK(eng.step(baseInput(500)).duty[kLeftArm] == kDutyWeak);
  CHECK(eng.step(baseInput(700)).duty[kLeftArm] == 0);  // gap
  CHECK(eng.step(baseInput(850)).duty[kLeftArm] == kDutyStrong);  // repeat 2
}

static void test_uint32_wraparound() {
  EngineConfig cfg;
  cfg.speed_mode = 4;
  PlanEngine eng(cfg);
  uint32_t t0 = 0xFFFFFF00u;  // 256 ms before uint32 overflow!
  auto in = baseInput(t0);
  in.btn_bottom = true;
  CHECK(eng.step(in).duty[kLeftArm] == kDutyStrong);
  in.now_ms = t0 + 300u;  // wrapped past 0!
  in.btn_bottom = false;
  auto mid = eng.step(in);
  CHECK(mid.hasLabel("SLOWER"));
  in.now_ms = t0 + 800u;
  auto done = eng.step(in);
  CHECK(allOff(done) && done.hasLabel("READY"));
}

// The learning walkthrough: every segment must produce its cue under every Setup combination, and
// leave motors quiet before the next one starts so cues never blur together.
static void test_demo_walkthrough_all_settings() {
  for (uint8_t steer = 1; steer <= 6; ++steer) {
    for (uint8_t speed = 1; speed <= 4; ++speed) {
      for (uint8_t stopBtn = 1; stopBtn <= 2; ++stopBtn) {
        EngineConfig cfg;
        cfg.steer_mode = steer;
        cfg.speed_mode = speed;
        cfg.stop_button = stopBtn;
        cfg.estop_mode = 1;
        cfg.sleep_timeout_ms = 0;
        PlanEngine eng(cfg);
        DemoPlayer demo;
        uint32_t now = 1000;
        demo.begin(now);
        bool saw[kDemoSegmentCount] = {};
        bool checkOk = false;
        uint8_t eventsSeen = 0;
        uint8_t lastIdx = 0;
        uint8_t quietMs[kDemoSegmentCount] = {};
        (void)quietMs;
        uint32_t quietRun = 0;
        uint32_t segQuietAtEnd[kDemoSegmentCount] = {};
        for (uint32_t guard = 0; !demo.done() && guard < 200000; ++guard, now += 5) {
          const uint8_t idx = demo.index();
          if (idx != lastIdx) { quietRun = 0; lastIdx = idx; }
          DemoEvent ev;
          if (demo.takeEvent(ev)) {
            eventsSeen++;
            if (ev == DemoEvent::kLowBattery) eng.triggerLowBatteryHaptic(now);
            if (ev == DemoEvent::kSleep) eng.forceSleep(now);
            if (ev == DemoEvent::kWake) eng.forceWake(now);
          }
          StepOutput out = eng.step(demo.input(now, eng.stopButton()));
          bool any = false;
          for (uint8_t i = 0; i < kMotorCount; ++i) any = any || out.duty[i] != 0;
          if (demo.fallActive(now)) any = true;  // guide forces all strong
          if (any) saw[idx] = true;
          if (out.check_result == CheckResult::kOk) checkOk = true;
          quietRun = any ? 0 : quietRun + 5;
          segQuietAtEnd[idx] = quietRun;
          if (idx == 9) CHECK(demo.txPaused(now) == (demo.elapsed(now) < 2600));
          demo.tick(now);
        }
        CHECK(demo.done());
        CHECK(eventsSeen == 5);
        CHECK(checkOk);
        for (uint8_t i = 0; i < kDemoSegmentCount; ++i) {
          // Cue segments must produce motor output; link loss, sleep and wake are skier-side cues; the guide sends zeros.
          if (i < 9) {
            if (!saw[i]) fprintf(stderr, "seg %d steer %d speed %d stop %d\n", i, steer, speed, stopBtn);
            CHECK(saw[i]);
          }
          // Everything except sleep/wake (which are silent anyway) ends quiet for >= 800 ms.
          CHECK(segQuietAtEnd[i] >= 800);
        }
      }
    }
  }
}

static void test_demo_sleep_wake_counters() {
  EngineConfig cfg;
  PlanEngine eng(cfg);
  CHECK(eng.sleepSeq() == 0 && eng.wakeSeq() == 0);
  eng.forceSleep(100);
  CHECK(eng.isSleeping() && eng.sleepSeq() == 1);
  eng.forceSleep(110);
  CHECK(eng.sleepSeq() == 1);
  eng.forceWake(200);
  CHECK(!eng.isSleeping() && eng.wakeSeq() == 1);
  eng.forceWake(210);
  CHECK(eng.wakeSeq() == 1);
}

static void test_telemetry_commands_and_heartbeat() {
  TelemetryTracker tel;
  tel.begin(7);
  const uint16_t modes = packModes(1, 1, 1, 4, 1);
  tel.logBoot(100, 1, modes, 0x0B, 0);

  EngineConfig cfg;
  cfg.steer_mode = 1;
  cfg.speed_mode = 4;
  cfg.sleep_timeout_ms = 0;
  PlanEngine eng(cfg);

  auto stepAt = [&](uint32_t t, float x, float y, bool blue, bool red, bool click, bool btnA) {
    StepInput in = baseInput(t);
    in.x = x;
    in.y = y;
    in.btn_top = blue;
    in.btn_bottom = red;
    in.click = click;
    in.btn_a = btnA;
    StepOutput out = eng.step(in);
    tel.onControlStep(in, out, eng.steerMode(), eng.stopButton(), eng.estopMode(), eng.speedMode(),
                      eng.fallMode());
  };

  // Steering RIGHT + simultaneous FASTER
  stepAt(1000, 0.0f, 0.0f, false, false, false, false);
  stepAt(1050, 0.6f, 0.3f, false, false, false, false);
  stepAt(1150, 0.9f, -0.2f, true, false, false, false);
  stepAt(1250, 0.0f, 0.0f, false, false, false, false);
  // Let FASTER tap-to-complete finish
  stepAt(2900, 0.0f, 0.0f, false, false, false, false);

  // Non-emergency STOP tap
  stepAt(3000, 0.0f, 0.0f, false, false, true, false);
  stepAt(3100, 0.0f, 0.0f, false, false, false, false);
  stepAt(4200, 0.0f, 0.0f, false, false, false, false);

  // E-Stop START + END
  stepAt(5000, 0.0f, 0.0f, false, false, false, true);
  stepAt(5200, 0.0f, 0.0f, false, false, false, false);
  stepAt(6200, 0.0f, 0.0f, false, false, false, false);

  // Skier reboot detection + link transitions
  tel.onLinkState(1000, true, false, modes);
  tel.onRxStatus(1050, modes, -58, 4, 25000, false);
  tel.onRxStatus(1100, modes, -62, 6, 400, false);  // uptime stepped backward -> skier reboot!
  tel.onLinkState(2000, false, false, modes);
  tel.onLinkState(3500, true, false, modes);

  // Heartbeat with cold temp (-15.5 C) and IMU peak
  tel.onImuSample(4000, {0.0f, 0.0f, 3.1f}, {0.0f, 180.0f, 0.0f}, false, kFallOff, modes);
  HeartbeatInput hb;
  hb.now_ms = 6500;
  hb.connected = true;
  hb.packed_modes = modes;
  hb.batt_pct = 84;
  hb.batt_mv = 4020;
  hb.temp_c = -15.5f;
  hb.loop_max_us = 340;
  CHECK(tel.maybeEmitHeartbeat(hb));
  CHECK(!tel.maybeEmitHeartbeat(hb));  // throttled until +5000 ms

  // Flush deferral while motor active vs idle
  CHECK(!tel.shouldFlush(40000, 0, true));   // deferred during active motor command
  CHECK(tel.shouldFlush(40000, 0, false));   // flushes once idle

  LogRecord recs[64];
  const size_t n = tel.drain(recs, 64);
  CHECK(n >= 10);

  bool sawBoot = false, sawSteerR = false, sawFaster = false, sawStop = false;
  bool sawEstopStart = false, sawEstopEnd = false, sawReboot = false, sawImpact = false, sawHb = false;
  for (size_t i = 0; i < n; ++i) {
    CHECK(recs[i].magic == kLogMagic && recs[i].version == kLogVersion && recs[i].session_id == 7);
    const auto t = static_cast<RecType>(recs[i].type);
    if (t == RecType::kBoot) sawBoot = true;
    if (t == RecType::kSteer && (recs[i].flags & 0x01) && (recs[i].flags & 0x04)) {
      sawSteerR = true;
      CHECK(recs[i].p0 == 200);
      CHECK((recs[i].p1 & 0xFFFF) == 900);  // peak_x = 0.90
    }
    if (t == RecType::kSpeed && !(recs[i].flags & 0x01) && (recs[i].flags & 0x04)) sawFaster = true;
    if (t == RecType::kStop) sawStop = true;
    if (t == RecType::kEstop && !(recs[i].flags & 0x80)) sawEstopStart = true;
    if (t == RecType::kEstop && (recs[i].flags & 0x80)) {
      sawEstopEnd = true;
      CHECK(recs[i].p0 >= 1000);
    }
    if (t == RecType::kLink && recs[i].flags == kLinkSkierReboot) sawReboot = true;
    if (t == RecType::kFault && recs[i].flags == kFaultHighGImpact) sawImpact = true;
    if (t == RecType::kHeartbeat) {
      sawHb = true;
      const uint32_t p0u = static_cast<uint32_t>(recs[i].p0);
      const uint32_t p2u = static_cast<uint32_t>(recs[i].p2);
      CHECK((p0u & 0xFFFFU) == 4020U);
      CHECK(((p0u >> 16) & 0xFFU) == 84U);
      CHECK(fabsf(decodeTempC(static_cast<uint8_t>((p0u >> 24) & 0xFFU)) - (-15.5f)) < 0.01f);
      CHECK((p2u & 0xFFFU) == 310U);  // 3.10 g
    }
  }
  CHECK(sawBoot && sawSteerR && sawFaster && sawStop && sawEstopStart && sawEstopEnd && sawReboot &&
        sawImpact && sawHb);
}

static void test_telemetry_90pct_imu_cutoff() {
  TelemetryTracker tel;
  tel.begin(9);
  const uint16_t modes = packModes(1, 1, 1, 1, kFallImpact);

  // At >=90% flash full, disable passive IMU logging while keeping commands & rest running.
  tel.setImuLoggingEnabled(false);
  tel.onImuSample(1000, {0, 0, 4.0f}, {0, 250.0f, 0}, false, kFallOff, modes);
  // Active Fall Alarm (when user enabled fall detection) still logs!
  tel.onImuSample(1200, {0, 0, 4.0f}, {0, 250.0f, 0}, true, kFallImpact, modes);
  tel.onImuSample(6200, {0, 0, 1.0f}, {0, 0, 0}, false, kFallImpact, modes);
  // Commands and heartbeats still log, with heartbeat IMU fields at 0.
  tel.logCheck(2000, true, modes, -55, 3);
  HeartbeatInput hb;
  hb.now_ms = 6500;
  hb.connected = true;
  hb.packed_modes = modes;
  hb.batt_pct = 50;
  hb.batt_mv = 3800;
  hb.temp_c = 22.0f;
  CHECK(tel.maybeEmitHeartbeat(hb));

  LogRecord recs[32];
  const size_t n = tel.drain(recs, 32);
  bool sawPassiveImpact = false, sawFallStart = false, sawFallEnd = false, sawCheck = false, sawHb = false;
  for (size_t i = 0; i < n; ++i) {
    const auto t = static_cast<RecType>(recs[i].type);
    if (t == RecType::kFault && recs[i].flags == kFaultHighGImpact) sawPassiveImpact = true;
    if (t == RecType::kFault && recs[i].flags == kFaultFallStart) sawFallStart = true;
    if (t == RecType::kFault && recs[i].flags == kFaultFallEnd) sawFallEnd = true;
    if (t == RecType::kCheck) sawCheck = true;
    if (t == RecType::kHeartbeat) {
      sawHb = true;
      const uint32_t p2u = static_cast<uint32_t>(recs[i].p2);
      CHECK((p2u & 0xFFFU) == 0U);           // imu_peak_g zeroed
      CHECK(((p2u >> 12) & 0x3FFU) == 0U);   // imu_peak_dps zeroed
    }
  }
  CHECK(!sawPassiveImpact);
  CHECK(sawFallStart && sawFallEnd && sawCheck && sawHb);
}

int main() {
  printf("Running SkiControl + SkiLink host unit tests...\n");
  RUN_TEST(test_protocol_frames);
  RUN_TEST(test_default_idle_and_optional_pulse);
  RUN_TEST(test_steer1_rabbit_hop);
  RUN_TEST(test_steer2_motion_swipe);
  RUN_TEST(test_steer3_two_arm);
  RUN_TEST(test_steer4_phantom_power_law_pan);
  RUN_TEST(test_steer5_dynamic_between_tactor_pan);
  RUN_TEST(test_steer6_fast_soft_rabbit);
  RUN_TEST(test_steer_droop_immunity_soft_pos_y_and_hold_pulsing);
  RUN_TEST(test_joystick_unwrap_sustained_rail_hold);
  RUN_TEST(test_joystick_unwrap_real_flick_releases_latch);
  RUN_TEST(test_speed4_parking_sensor_accelerando_ritardando);
  RUN_TEST(test_speed_modes_1_2_3_and_4motor_fallback);
  RUN_TEST(test_alarm_mute);
  RUN_TEST(test_estop_modes_default_and_latch_disabled);
  RUN_TEST(test_sleep_check_sweep_and_remote_sync);
  RUN_TEST(test_setup_mode_5_steps_and_faults);
  RUN_TEST(test_falls_and_battery_and_low_batt_haptic);
  RUN_TEST(test_uint32_wraparound);
  RUN_TEST(test_demo_walkthrough_all_settings);
  RUN_TEST(test_demo_sleep_wake_counters);
  RUN_TEST(test_telemetry_commands_and_heartbeat);
  RUN_TEST(test_telemetry_90pct_imu_cutoff);
  printf("\n%d passed, %d failed\n", g_passed, g_failed);
  return g_failed ? 1 : 0;
}
