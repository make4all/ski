// Native Mac/Linux C++17 unit tests for SkiControl + SkiLink protocol.
// Run via: make -C firmware test
// The per-style tests below step the stick instantly between positions; the cross-snap running average
// is switched off for them and tested explicitly (test_cross_snap_running_average sets it per engine).
#define SKI_CROSS_AVG_MS 0
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <vector>

#include "joystick_unwrap.h"
#include "stick_shaper.h"
#include "ski_alarm_mute.h"
#include "ski_battery.h"
#include "ski_config.h"
#include "ski_demo.h"
#include "ski_falls.h"
#include "ski_phone.h"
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

// The modes these tests were written for (all 1), from before the defaults moved to the 2026-12-26 settings.
static EngineConfig originalModes() {
  EngineConfig c;
  c.steer_mode = c.stop_button = c.estop_mode = c.speed_mode = c.fall_mode = 1;
  return c;
}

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
  // Paper 1 (Pascher et al. 2023, HaptiX Variant 1 — Option A):
  //   - Partial pushes (amount < 0.85): cross-chest rabbit hop (opposite -> target), 1+1 gentle / 2+2 medium
  //   - Full pushes (amount >= 0.85): pure target-side 3-tap burst (R-R-R / L-L-L, zero opposite-motor buzz!)
  //   - 40 ms ON / 40 ms OFF (80 ms SOA), uniform full d15 (100%), 150 ms inter-phrase pause
  CHECK(pctToDuty(0.0f) == 0 && pctToDuty(0.21f) == 9 && pctToDuty(0.27f) == 10 &&
        pctToDuty(0.707f) == 14 && pctToDuty(0.865f) == 14 && pctToDuty(1.0f) == 15);

  EngineConfig cfg;
  cfg.steer_mode = 1;
  PlanEngine eng(cfg);

  // 1. Gentle right (x = 0.35 -> amount = 0.1875 -> N = 1: 1 tap L [0..40], 1 tap R [80..120], pause [160..310])
  auto in = baseInput(0);
  in.x = 0.35f;
  auto g0 = eng.step(in);
  CHECK(g0.hasLabel("GENTLE R"));
  CHECK(g0.duty[kChestLeft] == kDutyStrong && g0.duty[kChestRight] == 0);
  in.now_ms = 50;  // gap 40..80
  CHECK(allOff(eng.step(in)));
  in.now_ms = 90;  // landing tap on chest_right 80..120
  auto g1 = eng.step(in);
  CHECK(g1.duty[kChestLeft] == 0 && g1.duty[kChestRight] == kDutyStrong);
  in.now_ms = 200;  // inter-phrase pause (160..310 ms)
  CHECK(allOff(eng.step(in)));

  // 2. Medium right (x = 0.65 -> amount = 0.5625 -> N = 2: 2 taps L [0..160], 2 taps R [160..320], pause [320..470])
  eng.step(baseInput(400));
  in = baseInput(500);
  in.x = 0.65f;
  CHECK(eng.step(in).hasLabel("RIGHT"));
  CHECK(eng.step(in).duty[kChestLeft] == kDutyStrong);
  in.now_ms = 590;  // tap 1 still on chest_left (80..120 ms)
  CHECK(eng.step(in).duty[kChestLeft] == kDutyStrong && eng.step(in).duty[kChestRight] == 0);
  in.now_ms = 670;  // tap 2 hopped to chest_right (160..200 ms)
  CHECK(eng.step(in).duty[kChestRight] == kDutyStrong && eng.step(in).duty[kChestLeft] == 0);
  in.now_ms = 750;  // tap 3 on chest_right (240..280 ms)
  CHECK(eng.step(in).duty[kChestRight] == kDutyStrong && eng.step(in).duty[kChestLeft] == 0);
  in.now_ms = 860;  // pause (320..470 ms)
  CHECK(allOff(eng.step(in)));

  // 3. All-right / full push (x = 1.0 -> amount = 1.0 >= 0.85): pure R-R-R on chest_right ONLY,
  //    chest_left stays 0 at EVERY tick across the entire hold!
  eng.step(baseInput(1000));
  for (uint32_t t = 1100; t < 2000; t += 5) {
    in = baseInput(t);
    in.x = 1.0f;
    auto out = eng.step(in);
    CHECK(out.hasLabel("SHARP R"));
    CHECK(out.duty[kChestLeft] == 0);
  }
  in = baseInput(1100);
  in.x = 1.0f;
  eng.step(baseInput(1090));  // reset
  auto s0 = eng.step(in);     // tap 0 (0..40 ms) on chest_right
  CHECK(s0.duty[kChestRight] == kDutyStrong && s0.duty[kChestLeft] == 0);
  in.now_ms = 1190;           // tap 1 (80..120 ms) on chest_right
  CHECK(eng.step(in).duty[kChestRight] == kDutyStrong && eng.step(in).duty[kChestLeft] == 0);
  in.now_ms = 1270;           // tap 2 (160..200 ms) on chest_right
  CHECK(eng.step(in).duty[kChestRight] == kDutyStrong && eng.step(in).duty[kChestLeft] == 0);
  in.now_ms = 1360;           // pause (240..390 ms)
  CHECK(allOff(eng.step(in)));
}

static void test_steer6_fast_soft_rabbit() {
  // Paper 1 (Pascher et al. 2023, Fast Rabbit Hop — Option A + fading opposite lead & faster target taps):
  //   - 25 ms ON / 10 ms OFF (35 ms SOA), pause shrinks 160 -> 80 ms with amount
  //   - Slight push (1+1): 1 soft opposite tap (d11 ~35%) -> 1 strong target tap (d14..d15)
  //   - Medium push (1+2): 1 WEAKER opposite tap (d8..d10, fading down!) -> 2 rapid strong target taps (d14->d15)
  //   - Full rail (amount >= 0.85): pure single-side 3-tap crescendo d13 -> d14 -> d15 (zero opposite buzz)
  EngineConfig cfg;
  cfg.steer_mode = 6;
  PlanEngine eng(cfg);
  CHECK(strcmp(steerLabel(6), "RABBIT2") == 0);

  // 1. Slight right (x = 0.30 -> amount = 0.125): 1+1 hop, soft left lead (d11 = 35%), strong right landing (>= d14)
  auto in = baseInput(0);
  in.x = 0.30f;
  auto g0 = eng.step(in);  // tap 0 (0..25 ms): soft opposite lead on chest_left
  CHECK(g0.hasLabel("GENTLE R") && g0.duty[kChestLeft] == 11 && g0.duty[kChestRight] == 0);
  const uint8_t opp_gentle = g0.duty[kChestLeft];
  in.now_ms = 40;  // tap 1 (35..60 ms): strong target landing on chest_right
  auto g1 = eng.step(in);
  CHECK(g1.duty[kChestLeft] == 0 && g1.duty[kChestRight] >= kDutyRabbitLow);

  // 2. Partly/medium right (x = 0.72 -> amount = 0.65): 1+2 asymmetric hop!
  //    Opposite chest_left is WEAKER than slight right (fades down to d9 = 21%) and fires ONLY ONCE,
  //    followed by TWO rapid strong taps (d14 -> d15) on chest_right, with a shorter cycle pause!
  eng.step(baseInput(350));
  in = baseInput(400);
  in.x = 0.72f;
  auto m0 = eng.step(in);  // tap 0 (0..25 ms): faint opposite lead on chest_left
  CHECK(m0.hasLabel("RIGHT") && m0.duty[kChestLeft] > 0 && m0.duty[kChestLeft] < opp_gentle &&
        m0.duty[kChestRight] == 0);
  in.now_ms = 400 + 40;   // tap 1 (35..60 ms): 1st strong target tap on chest_right (d14)! (NOT chest_left!)
  auto m1 = eng.step(in);
  CHECK(m1.duty[kChestLeft] == 0 && m1.duty[kChestRight] == kDutyRabbitLow);
  in.now_ms = 400 + 75;   // tap 2 (70..95 ms): 2nd strong target tap on chest_right (d15)!
  auto m2 = eng.step(in);
  CHECK(m2.duty[kChestLeft] == 0 && m2.duty[kChestRight] == kDutyStrong);

  // 3. Full right (x = 1.0): pure R-R-R crescendo d13 -> d14 -> d15 on chest_right ONLY (chest_left == 0),
  //    repeating faster (3 * 35 + 80 = 185 ms cycle)!
  eng.step(baseInput(700));
  in = baseInput(800);
  in.x = 1.0f;
  auto o0 = eng.step(in);  // tap 0 (0..25 ms): d13 on chest_right
  CHECK(o0.hasLabel("SHARP R"));
  CHECK(o0.duty[kChestRight] == kRabbit2DutyLow && o0.duty[kChestLeft] == 0);
  in.now_ms = 830;  // gap 25..35 ms
  CHECK(allOff(eng.step(in)));
  in.now_ms = 840;  // tap 1 (35..60 ms): d14 on chest_right
  auto o1 = eng.step(in);
  CHECK(o1.duty[kChestRight] > kRabbit2DutyLow && o1.duty[kChestLeft] == 0);
  in.now_ms = 875;  // tap 2 (70..95 ms): full d15 on chest_right
  auto o2 = eng.step(in);
  CHECK(o2.duty[kChestRight] == kDutyStrong && o2.duty[kChestLeft] == 0);
  in.now_ms = 800 + 185 + 5;  // next fast phrase already repeating at 185 ms!
  CHECK(eng.step(in).duty[kChestRight] == kRabbit2DutyLow && eng.step(in).duty[kChestLeft] == 0);

  // 4. Thumb ramping from partial (x=0.30 at t=1200) to full rail (x=1.0 at t=1215) immediately switches
  //    to single-side target motor (chest_left shut off at once)
  eng.step(baseInput(1150));
  in = baseInput(1200);
  in.x = 0.30f;
  CHECK(eng.step(in).hasLabel("GENTLE R") && eng.step(in).duty[kChestLeft] > 0);
  in.now_ms = 1215;
  in.x = 1.0f;
  auto switched = eng.step(in);
  CHECK(switched.hasLabel("SHARP R") && switched.duty[kChestLeft] == 0 && switched.duty[kChestRight] > 0);
}

static void test_steer7_single_side_freq_and_intensity_pulse() {
  EngineConfig cfg;
  cfg.steer_mode = 7;
  PlanEngine eng(cfg);
  CHECK(strcmp(steerLabel(7), "1-SIDE") == 0);

  // Measure pulse count and peak duty over 1000 ms across 3 increasing right deflections:
  //   x = 0.30 (slight) -> x = 0.65 (medium) -> x = 1.00 (full rail).
  //   1) Opposite chest_left must be 0 at EVERY tick for EVERY deflection.
  //   2) Both pulse frequency (rising edges) and pulse duty must strictly increase outward!
  auto measureRight = [](float xv, int& edges_out, uint8_t& peak_duty_out) {
    EngineConfig c;
    c.steer_mode = 7;
    PlanEngine e(c);
    edges_out = 0;
    peak_duty_out = 0;
    bool prev_on = false;
    for (uint32_t t = 0; t < 1000; t += 5) {
      StepInput in = baseInput(100 + t);
      in.x = xv;
      StepOutput out = e.step(in);
      if (out.duty[kChestLeft] != 0) return false;  // opposite chest must NEVER buzz!
      const uint8_t d = out.duty[kChestRight];
      if (d > peak_duty_out) peak_duty_out = d;
      const bool on = (d > 0);
      if (on && !prev_on) ++edges_out;
      prev_on = on;
    }
    return true;
  };

  int edges_lo = 0, edges_mid = 0, edges_hi = 0;
  uint8_t duty_lo = 0, duty_mid = 0, duty_hi = 0;
  CHECK(measureRight(0.30f, edges_lo, duty_lo));
  CHECK(measureRight(0.65f, edges_mid, duty_mid));
  CHECK(measureRight(1.00f, edges_hi, duty_hi));

  // Frequency strictly increases outward (~3 pulses/s -> ~6 pulses/s -> 10 pulses/s)
  CHECK(edges_lo >= 2 && edges_lo < edges_mid && edges_mid < edges_hi && edges_hi >= 9);
  // Intensity strictly increases outward (d11 -> d13 -> d15)
  CHECK(duty_lo >= kDutyWeak && duty_lo < duty_mid && duty_mid < duty_hi && duty_hi == kDutyStrong);

  // Symmetric on the left: chest_right stays 0 always!
  for (uint32_t t = 0; t < 500; t += 5) {
    StepInput in = baseInput(2000 + t);
    in.x = -0.80f;
    StepOutput out = eng.step(in);
    CHECK(out.duty[kChestRight] == 0);
    CHECK(out.hasLabel("SHARP L") || out.hasLabel("PULSE L"));
  }
}

static void test_steer2_motion_swipe() {
  // Paper 2 (Israr & Poupyrev 2011, Tactile Brush):
  //   Equal pulse duration d on both chest actuators, velocity-scaled via SOA(d) = round(0.32*d + 47.3 ms),
  //   with quarter-sine attack/decay ramps peaking at equal d15 (100%) and constant-energy overlap.
  CHECK(tactileBrushSoaMs(80) == 73);   // 0.32*80 + 47.3 = 72.9 -> 73 ms
  CHECK(tactileBrushSoaMs(55) == 65);   // 0.32*55 + 47.3 = 64.9 -> 65 ms
  CHECK(tactileBrushSoaMs(120) == 86);  // 0.32*120 + 47.3 = 85.7 -> 86 ms

  EngineConfig cfg;
  cfg.steer_mode = 2;
  PlanEngine eng(cfg);

  // 1. Gentle right (x = 0.25 -> amount ~ 0.0625 -> d = 115 ms, SOA = 84 ms, overlap 84..115 ms)
  auto in = baseInput(0);
  in.x = 0.25f;
  auto g_onset = eng.step(in);  // t=0: attack ramp on chest_left (>0, <d15)
  CHECK(g_onset.hasLabel("SWIPE R"));
  CHECK(g_onset.duty[kChestLeft] > 0 && g_onset.duty[kChestLeft] < kDutyStrong && g_onset.duty[kChestRight] == 0);

  in.now_ms = 50;  // sustain plateau on chest_left -> full d15 (100%)
  auto g_mid1 = eng.step(in);
  CHECK(g_mid1.duty[kChestLeft] == kDutyStrong && g_mid1.duty[kChestRight] == 0);

  in.now_ms = 98;  // inside 84..115 ms overlap: BOTH chest motors active, energy-normalized!
  auto g_ov = eng.step(in);
  CHECK(g_ov.duty[kChestLeft] > 0 && g_ov.duty[kChestRight] > 0);

  in.now_ms = 140;  // sustain plateau on chest_right -> equal peak d15 (100%)!
  auto g_mid2 = eng.step(in);
  CHECK(g_mid2.duty[kChestLeft] == 0 && g_mid2.duty[kChestRight] == kDutyStrong);

  // 2. Fast partial right (x = 0.80 -> amount = 0.75 < 0.85 -> d = 63 ms, SOA = 67 ms, stroke ends at 130 ms)
  eng.step(baseInput(500));
  in = baseInput(600);
  in.x = 0.80f;
  CHECK(eng.step(in).hasLabel("SWIPE R"));
  in.now_ms = 625;  // plateau on chest_left -> d15
  CHECK(eng.step(in).duty[kChestLeft] == kDutyStrong && eng.step(in).duty[kChestRight] == 0);
  in.now_ms = 695;  // plateau on chest_right (67..130 ms) -> d15
  CHECK(eng.step(in).duty[kChestLeft] == 0 && eng.step(in).duty[kChestRight] == kDutyStrong);
  in.now_ms = 740;  // rest gap (130..231 ms) -> faster stroke already finished!
  CHECK(allOff(eng.step(in)));

  // 3. Option A full rail right (x = 1.0 -> amount = 1.0 >= 0.85): pure target-side brush swell
  //    (120 ms quarter-sine swell + 90 ms rest = 210 ms cycle) on chest_right ONLY; chest_left == 0 always!
  eng.step(baseInput(900));
  for (uint32_t t = 1000; t < 1800; t += 5) {
    in = baseInput(t);
    in.x = 1.0f;
    auto out = eng.step(in);
    CHECK(out.hasLabel("SHARP R"));
    CHECK(out.duty[kChestLeft] == 0);
  }
  eng.step(baseInput(1900));  // reset
  in = baseInput(2000);
  in.x = 1.0f;
  auto r_onset = eng.step(in);  // t=0: quarter-sine attack on chest_right (>0, <d15)
  CHECK(r_onset.duty[kChestRight] > 0 && r_onset.duty[kChestRight] < kDutyStrong && r_onset.duty[kChestLeft] == 0);
  in.now_ms = 2050;             // t=50 ms: full d15 plateau on chest_right
  CHECK(eng.step(in).duty[kChestRight] == kDutyStrong && eng.step(in).duty[kChestLeft] == 0);
  in.now_ms = 2150;             // t=150 ms: inside 120..210 ms rest gap -> allOff
  CHECK(allOff(eng.step(in)));

  // Mid-swipe ramp to rail immediately silences opposite chest_left!
  eng.step(baseInput(2400));
  in = baseInput(2500);
  in.x = 0.50f;
  in.now_ms = 2530;  // mid-lead pulse on chest_left
  CHECK(eng.step(in).duty[kChestLeft] > 0);
  in.now_ms = 2535;
  in.x = 1.0f;       // slam to rail -> immediate cutover to chest_right only
  auto cut = eng.step(in);
  CHECK(cut.duty[kChestLeft] == 0 && cut.duty[kChestRight] > 0);
}

static void test_steer3_two_arm() {
  EngineConfig cfg = originalModes();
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

  // Straight up is a speed push (cross-snap), never steering: FASTER cue, no right arm / chest
  in = baseInput(40);
  in.y = 1.0f;
  auto oU = eng.step(in);
  CHECK(oU.hasLabel("FASTER") && oU.duty[kRightArm] == 0);
  CHECK(oU.duty[kChestLeft] == 0 && oU.duty[kChestRight] == 0);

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
  // Paper 3 (Seiler et al. 2020, Option 3C):
  //   Continuous steady constant-energy phantom sensation A_L = A_v*sqrt(1-beta), A_R = A_v*sqrt(beta)
  //   mapped via pctToDuty across all 16 duties up to d15 (100%).
  EngineConfig cfg;
  cfg.steer_mode = 4;
  PlanEngine eng(cfg);

  // Pure vertical push is a speed command now: no dual-chest buzz, no steering
  {
    PlanEngine eng_v(cfg);
    auto vin = baseInput(100);
    vin.y = 1.0f;
    auto c = eng_v.step(vin);
    CHECK(c.hasLabel("FASTER") && c.duty[kChestLeft] == 0 && c.duty[kChestRight] == 0);
  }

  // Lightest left nudge (x = -0.25) never collapses to 50/50 sternum: left strictly stronger than right
  auto in = baseInput(110);
  in.x = -0.25f;
  auto nudge = eng.step(in);
  CHECK(nudge.hasLabel("PAN L"));
  CHECK(nudge.duty[kChestLeft] > nudge.duty[kChestRight] && nudge.duty[kChestRight] > 0);

  // Medium left (x = -0.65): smooth constant-energy balance (d14 on left, d11 on right)
  in = baseInput(120);
  in.x = -0.65f;
  auto gl = eng.step(in);
  CHECK(gl.hasLabel("PAN L"));
  CHECK(gl.duty[kChestLeft] == 14 && gl.duty[kChestRight] == 11);

  // Near-rail left (x = -0.95): unlocks sub-d10 smooth fade on opposite motor (d15 left, d8 right)
  in = baseInput(130);
  in.x = -0.95f;
  auto nr = eng.step(in);
  CHECK(nr.hasLabel("SHARP L"));
  CHECK(nr.duty[kChestLeft] == 15 && nr.duty[kChestRight] == 8);

  // Hard left with in-band -y thumb droop: pure chest_left d15 (100%), chest_right OFF
  in = baseInput(140);
  in.x = -1.0f;
  in.y = -0.30f;
  auto hl = eng.step(in);
  CHECK(hl.hasLabel("SHARP L"));
  CHECK(hl.duty[kChestLeft] == 15 && hl.duty[kChestRight] == 0);

  // Option 3C continuous activation: stays steady ON continuously across 260 ms & 400 ms (zero gaps!)
  in = baseInput(160);
  in.x = 1.0f;
  auto hr = eng.step(in);
  CHECK(hr.hasLabel("SHARP R") && hr.duty[kChestLeft] == 0 && hr.duty[kChestRight] == 15);
  in.now_ms = 160 + 260;
  auto hr_steady1 = eng.step(in);
  CHECK(hr_steady1.duty[kChestLeft] == 0 && hr_steady1.duty[kChestRight] == 15);
  in.now_ms = 160 + 400;
  auto hr_steady2 = eng.step(in);
  CHECK(hr_steady2.duty[kChestLeft] == 0 && hr_steady2.duty[kChestRight] == 15);
}

static void test_steer5_dynamic_between_tactor_pan() {
  // Paper 4 (Eguchi et al. 2022):
  //   1000 ms (1 Hz) trapezoidal virtual-angle perturbation, 100 ms sweeps, 800 ms total dwell,
  //   exponential spatial kernel y(theta) = max(0, 1 - exp(-(60 - |theta - d|)/15)),
  //   and steady single-tactor d15 on on-tactor extremes (amount >= 0.92).
  EngineConfig cfg;
  cfg.steer_mode = 5;
  PlanEngine eng(cfg);
  CHECK(kDynPanPeriodMs == 1000 && kDynPanRampMs == 100);

  // Pure vertical push is a speed command: no chest steering
  {
    PlanEngine eng_v(cfg);
    auto vin = baseInput(50);
    vin.y = 1.0f;
    auto v = eng_v.step(vin);
    CHECK(v.hasLabel("FASTER") && v.duty[kChestLeft] == 0 && v.duty[kChestRight] == 0);
  }

  // On-tactor hard left (including in-band -y thumb droop): steady continuous d15 on chest_left
  auto in = baseInput(100);
  in.x = -1.0f;
  in.y = -0.30f;
  auto hl = eng.step(in);
  CHECK(hl.hasLabel("SHARP L") && hl.duty[kChestLeft] == 15 && hl.duty[kChestRight] == 0);
  in.now_ms = 100 + 260;  // continuous on-tactor (no off-gap chopping)
  auto hl_mid = eng.step(in);
  CHECK(hl_mid.duty[kChestLeft] == 15 && hl_mid.duty[kChestRight] == 0);

  // Between-tactor left (x = -0.65 -> amount = 0.5625 -> norm = 0.6114 -> near_dist = 0.2094):
  //   dwell_near (Left) = round((1 - 0.2094) * 800) = 632 ms, ramp = 100 ms, dwell_far (Right) = 168 ms
  PlanEngine eng_l(cfg);
  const uint32_t t1 = 2000;
  in = baseInput(t1);
  in.x = -0.65f;
  auto d0 = eng_l.step(in);
  CHECK(d0.hasLabel("DYN L") && d0.duty[kChestLeft] == 15 && d0.duty[kChestRight] == 0);

  // Mid-dwell on nearer (left) tactor
  in.now_ms = t1 + 500;
  auto at500 = eng_l.step(in);
  CHECK(at500.duty[kChestLeft] == 15 && at500.duty[kChestRight] == 0);

  // Midpoint of 100 ms sweep (t1 + 632 + 50 = 2682 ms -> theta = 30 deg):
  //   Eguchi exponential kernel y(30) = 1 - exp(-2) = 86.5% -> BOTH chest motors active at d14 (77%)!
  in.now_ms = t1 + 682;
  auto mid_ramp = eng_l.step(in);
  CHECK(mid_ramp.duty[kChestLeft] == 14 && mid_ramp.duty[kChestRight] == 14);

  // Dwelling on farther (right) tactor (732..900 ms -> theta = 60 deg)
  in.now_ms = t1 + 800;
  auto at800 = eng_l.step(in);
  CHECK(at800.duty[kChestLeft] == 0 && at800.duty[kChestRight] == 15);

  // Between-tactor right (x = +0.65) starts phase immediately on chest_right (no wrong-way left onset!)
  PlanEngine eng_r(cfg);
  in = baseInput(4000);
  in.x = 0.65f;
  auto r0 = eng_r.step(in);
  CHECK(r0.hasLabel("DYN R") && r0.duty[kChestRight] == 15 && r0.duty[kChestLeft] == 0);
}

static void test_steer_droop_immunity_soft_pos_y_and_hold_pulsing() {
  // 1. Cross-snap droop immunity across ALL 6 steering modes:
  //    In-band downward thumb droop (y = -0.30 or -0.70) must produce the EXACT same motor duties
  //    and labels at every 5 ms tick over 1500 ms as a flat horizontal push (y = 0.0).
  for (uint8_t mode = 1; mode <= kNumSteerModes; ++mode) {
    EngineConfig cfg = originalModes();
    cfg.steer_mode = mode;
    PlanEngine eng_flat(cfg);
    PlanEngine eng_droop(cfg);

    for (uint32_t t = 0; t < 1500; t += 5) {
      StepInput in_flat = baseInput(1000 + t);
      in_flat.x = -0.85f;
      in_flat.y = 0.0f;

      StepInput in_droop = baseInput(1000 + t);
      in_droop.x = -0.85f;
      in_droop.y = -0.55f;  // heavy downward thumb droop inside kCrossYSplit

      StepOutput o_flat = eng_flat.step(in_flat);
      StepOutput o_droop = eng_droop.step(in_droop);
      for (uint8_t m = 0; m < kMotorCount; ++m) {
        CHECK(o_flat.duty[m] == o_droop.duty[m]);
      }
      CHECK(o_flat.label_count == o_droop.label_count);
    }
  }

  // 2. "a little left" (x=-0.45 alone, y snapped to 0) produces gentler / partial cues in 2-ARM
  {
    EngineConfig cfg = originalModes();
    cfg.steer_mode = 3;  // 2-ARM: gentle d10 vs firm d13, pulsing at 220 ON / 160 OFF
    PlanEngine eng(cfg);
    StepInput soft = baseInput(100);
    soft.x = -0.45f;
    soft.y = 0.0f;
    StepOutput o_soft = eng.step(soft);
    CHECK(o_soft.hasLabel("GENTLE L") && o_soft.duty[kLeftArm] == kDutyWeak);

    eng.step(baseInput(200));
    StepInput hard = baseInput(300);
    hard.x = -1.0f;
    hard.y = -0.30f;
    StepOutput o_hard = eng.step(hard);
    CHECK(o_hard.hasLabel("LEFT") && o_hard.duty[kLeftArm] == kTwoArmDuty);
  }
}

static void test_cross_snap_input_layer() {
  const float y_over = (kCrossYSplit + 0.05f <= 1.0f) ? (kCrossYSplit + 0.05f) : 1.0f;
  // Applies under every steering style.
  for (uint8_t mode = 1; mode <= kNumSteerModes; ++mode) {
    EngineConfig cfg;
    cfg.steer_mode = mode;
    auto fresh = [&](float x, float y) {  // one engine per case: speed taps latch a cue for a while
      PlanEngine eng(cfg);
      StepInput in = baseInput(100);
      in.x = x;
      in.y = y;
      return eng.step(in);
    };
    // Centred: nothing at all
    auto c = fresh(0.1f, 0.1f);
    CHECK(allOff(c) && c.hasLabel("READY"));
    // Up beyond the split: FASTER, even with sideways drift; no steering labels
    auto up = fresh(0.5f, y_over);
    CHECK(up.hasLabel("FASTER") && !up.hasLabel("LEFT") && !up.hasLabel("RIGHT"));
    CHECK(up.eff_x == 0.0f && up.eff_btn_top && !up.eff_btn_bottom);
    // Down beyond the split: SLOWER
    auto dn = fresh(-0.4f, -y_over);
    CHECK(dn.hasLabel("SLOWER") && dn.eff_btn_bottom && dn.eff_x == 0.0f);
    // Inside the split band the stick is snapped onto the x axis: y never matters
    auto side = fresh(0.9f, kCrossYSplit - 0.05f);
    CHECK(!side.hasLabel("FASTER") && !side.hasLabel("SLOWER"));
    CHECK(side.eff_y == 0.0f && side.eff_x == 0.9f && !side.eff_btn_top);
  }
  // Hysteresis: once vertical, stays vertical until |y| < split - hysteresis
  {
    EngineConfig cfg;
    cfg.steer_mode = 3;
    PlanEngine eng(cfg);
    uint32_t t = 0;
    auto step = [&](float x, float y) {
      StepInput in = baseInput(t);
      in.x = x;
      in.y = y;
      t += 5;
      return eng.step(in);
    };
    const float sp = kCrossYSplit, hy = kCrossYHysteresis;
    CHECK(!step(0.8f, sp - 0.02f).eff_btn_top);        // just below the split: still horizontal
    CHECK(step(0.8f, y_over).eff_btn_top);             // crosses the split: vertical
    CHECK(step(0.8f, sp - 0.5f * hy).eff_btn_top);     // inside the hysteresis band: held vertical
    CHECK(!step(0.8f, sp - hy - 0.05f).eff_btn_top);   // below it: horizontal again
  }
  // Heavy droop (-0.88) stays a steer when inside kCrossYSplit (e.g. 0.99), while droop past kCrossYSplit triggers SLOWER
  {
    EngineConfig cfg;
    cfg.steer_mode = 3;
    if (0.88f < kCrossYSplit) {
      PlanEngine eng_in(cfg);
      StepInput in = baseInput(100);
      in.x = 1.0f;
      in.y = -0.88f;
      auto o_in = eng_in.step(in);
      CHECK(o_in.hasLabel("RIGHT") && !o_in.hasLabel("SLOWER") && o_in.duty[kRightArm] == kTwoArmDuty);
    }
    PlanEngine eng_over(cfg);
    StepInput over = baseInput(100);
    over.x = 1.0f;
    over.y = -y_over;
    auto o_over = eng_over.step(over);
    CHECK(o_over.hasLabel("SLOWER") && o_over.duty[kRightArm] == 0);
  }
  // A held Blue button plus stick-down must not combine into a both-back E-Stop
  {
    EngineConfig cfg;
    cfg.steer_mode = 3;
    PlanEngine eng(cfg);
    StepInput in = baseInput(100);
    in.btn_top = true;
    in.y = -1.0f;
    auto o = eng.step(in);
    CHECK(!o.hasLabel("E-STOP"));
  }
  // Disabling the layer restores the raw disc behaviour
  {
    EngineConfig cfg;
    cfg.steer_mode = 3;
    cfg.cross_snap = false;
    PlanEngine eng(cfg);
    StepInput in = baseInput(100);
    in.y = 1.0f;
    auto o = eng.step(in);
    CHECK(allOff(o));
  }
}

static void test_cross_snap_running_average() {
  const float y_over = (kCrossYSplit + 0.05f <= 1.0f) ? (kCrossYSplit + 0.05f) : 1.0f;
  EngineConfig cfg;
  cfg.steer_mode = 3;
  cfg.cross_avg_ms = 200;  // matches shipped SKI_CROSS_AVG_MS = 200; suite-wide compile define is 0
  auto stepAt = [](PlanEngine& eng, uint32_t t, float x, float y) {
    StepInput in = baseInput(t);
    in.x = x;
    in.y = y;
    return eng.step(in);
  };
  // A steady full-left push with ONE thumb-droop blip past kCrossYSplit must stay a steer (no SLOWER).
  {
    PlanEngine eng(cfg);
    bool slower = false, left = false;
    for (uint32_t t = 0; t < 600; t += 20) {
      const float y = (t == 300) ? -y_over : -0.10f;  // single 20 ms blip past kCrossYSplit
      auto o = stepAt(eng, 1000 + t, -1.0f, y);
      slower = slower || o.hasLabel("SLOWER") || o.eff_btn_bottom;
      left = left || o.hasLabel("LEFT");
    }
    CHECK(!slower && left);
  }
  // A steady up push with a sideways wobble blip (even if y briefly dips below split) must stay FASTER, never LEFT/RIGHT.
  {
    PlanEngine eng(cfg);
    bool steered = false, faster = false;
    for (uint32_t t = 0; t < 600; t += 20) {
      const float x = (t == 300) ? 0.9f : 0.45f;
      const float y = (t == 300) ? 0.5f : y_over;
      auto o = stepAt(eng, 1000 + t, x, y);
      steered = steered || (o.eff_x != 0.0f);
      faster = faster || o.eff_btn_top;
    }
    CHECK(!steered && faster);
  }
  // Snap-BEFORE-average proof:
  //   1) Holding sideways drift (x = 0.60) during a FASTER push (y = y_over) snaps x -> 0 BEFORE averaging,
  //      so dropping out of FASTER into sub-split x = 0.22 never fires a phantom RIGHT steer from pre-charged avg_x_!
  {
    PlanEngine eng(cfg);
    for (uint32_t t = 0; t < 400; t += 20) {
      auto o = stepAt(eng, 1000 + t, 0.60f, y_over);
      CHECK(o.eff_x == 0.0f && o.eff_btn_top);
    }
    auto after = stepAt(eng, 1400, kCrossXSplit - 0.02f, 0.0f);
    CHECK(after.eff_x == 0.0f && !after.eff_btn_top);
  }
  //   2) Holding sub-threshold x = kCrossXSplit - 0.02f snaps x -> 0 BEFORE averaging, so stepping just over
  //      kCrossXSplit ramps avg_x_ smoothly from 0 instead of jumping immediately from pre-charged 0.23f!
  {
    PlanEngine eng(cfg);
    stepAt(eng, 1000, 0.0f, 0.0f);
    for (uint32_t t = 20; t <= 400; t += 20) {
      CHECK(stepAt(eng, 1000 + t, kCrossXSplit - 0.02f, 0.0f).eff_x == 0.0f);
    }
    // First 20 ms step at x = kCrossXSplit + 0.05f (0.30): since avg_x_ started at 0 (not 0.23),
    // 0.095 * 0.30 = 0.0285 < kSteerDeadzone, proving avg_x_ was NOT pre-charged!
    CHECK(stepAt(eng, 1420, kCrossXSplit + 0.05f, 0.0f).eff_x == 0.0f);
  }
  // Releasing the stick is instant: first step back inside the deadzone sends nothing.
  {
    PlanEngine eng(cfg);
    for (uint32_t t = 0; t < 400; t += 20) stepAt(eng, 1000 + t, -1.0f, 0.0f);
    auto o = stepAt(eng, 1400, 0.0f, 0.0f);
    CHECK(o.eff_x == 0.0f && !o.eff_btn_top && !o.eff_btn_bottom);
  }
  // Average off (0) behaves as raw: one blip past kCrossYSplit fires immediately.
  {
    cfg.cross_avg_ms = 0;
    PlanEngine eng(cfg);
    stepAt(eng, 1000, -1.0f, -0.1f);
    auto o = stepAt(eng, 1020, -1.0f, -y_over);
    CHECK(o.eff_btn_bottom);
  }
}

static void test_cross_snap_x_split() {
  EngineConfig cfg;
  cfg.steer_mode = 3;
  cfg.cross_avg_ms = 0;
  auto at = [&](uint32_t t, PlanEngine& eng, float xv) {
    StepInput in = baseInput(t);
    in.x = xv;
    return eng.step(in);
  };
  PlanEngine eng(cfg);
  const float sp = kCrossXSplit, hy = kCrossXHysteresis;
  CHECK(at(100, eng, sp - 0.02f).eff_x == 0.0f);          // below the x split: not a steer yet
  CHECK(at(120, eng, sp + 0.05f).eff_x > 0.0f);           // past it: steers
  CHECK(at(140, eng, sp - 0.5f * hy).eff_x > 0.0f);       // inside the hysteresis band: held
  CHECK(at(160, eng, sp - hy - 0.02f).eff_x == 0.0f);     // below it: released
  PlanEngine engL(cfg);
  CHECK(at(100, engL, -(sp + 0.05f)).eff_x < 0.0f);       // symmetric on the left
  CHECK(at(120, engL, -(sp - 0.02f)).eff_x < 0.0f);       // left side also holds through the hysteresis band
}

static void test_physical_position_grid() {
  using namespace ski_cfg;
  CHECK(kPhysPositionCount == 8);
  int assigned = 0;
  for (uint8_t ch = 0; ch < kChainCount; ++ch)
    for (uint8_t ad = 0; ad < kAddrsPerChain; ++ad)
      if (positionAssigned(ch, ad)) ++assigned;
  int present = 0;
  for (uint8_t i = 0; i < kMotorCount; ++i) if (kMotorMap[i].present) ++present;
  CHECK(assigned == present);  // every present logical slot lands on a distinct physical position
  for (uint8_t i = 0; i < kMotorCount; ++i)
    CHECK(kMotorMap[i].chain < kChainCount && kMotorMap[i].addr < kAddrsPerChain);

  // StickShaper default deadZone = 8% (0.08 of fullScale = 100 counts)
  StickShaper shaper;
  shaper.update(8.0f, -8.0f);
  CHECK(shaper.x() == 0.0f && shaper.y() == 0.0f);
  shaper.update(12.0f, -12.0f);  // 12% raw deflection is now live (was swallowed by old 15% cutout)
  CHECK(shaper.x() > 0.0f && shaper.y() < 0.0f);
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
  EngineConfig cfg = originalModes();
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
    CHECK(out.duty[kLeftArm] == 0);  // Faster buzzes lower arm (kLeftArm2) ONLY!
    bool on = (out.duty[kLeftArm2] == kDutyStrong);
    if (on && !prev_on) tap_starts.push_back(t);
    if (!on && prev_on) tap_ends.push_back(t);
    prev_on = on;
  }
  // 2 complete phrases x 5 taps = 10 crisp taps on lower arm!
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
  // Should play 1 complete phrase of 5 taps on UPPER arm (kLeftArm) ONLY with widening OFF gaps: 45, 80, 125, 180 ms!
  tap_starts.clear();
  tap_ends.clear();
  prev_on = false;
  for (uint32_t t = 2000; t <= 2900; t += 5) {
    auto in = baseInput(t);
    in.btn_bottom = (t < 2020);
    auto out = eng.step(in);
    CHECK(out.duty[kLeftArm2] == 0);  // Slower buzzes upper arm (kLeftArm) ONLY!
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

  // Simultaneous steering on chest works while pulse speed plays on lower arm (kLeftArm2)
  auto sim = baseInput(3000);
  sim.btn_top = true;
  sim.x = 1.0f;
  auto o_sim = eng.step(sim);
  CHECK(o_sim.duty[kLeftArm2] == kDutyStrong && o_sim.duty[kLeftArm] == 0);
  CHECK(o_sim.duty[kChestRight] == kDutyStrong && o_sim.duty[kChestLeft] == 0);
  CHECK(o_sim.hasLabel("FASTER") && o_sim.hasLabel("SHARP R"));

  // Immediate interruption by Stop button: buzzes BOTH upper (kLeftArm) and lower (kLeftArm2) left-arm motors!
  auto stop_in = baseInput(3050);
  stop_in.click = true;
  auto o_stop = eng.step(stop_in);
  CHECK(o_stop.hasLabel("STOP") && !o_stop.hasLabel("FASTER"));
  CHECK(o_stop.duty[kLeftArm] == kDutyStrong && o_stop.duty[kLeftArm2] == kDutyStrong);
  // Gap between pulse 1 (0..200 ms) and pulse 2 (400..600 ms): both left-arm motors pulse off together
  auto o_stop_gap = eng.step(baseInput(3300));
  CHECK(o_stop_gap.hasLabel("STOP") && o_stop_gap.duty[kLeftArm] == 0 && o_stop_gap.duty[kLeftArm2] == 0);
  // Pulse 2 (400..600 ms): both left-arm motors pulse back on together
  auto o_stop_p2 = eng.step(baseInput(3500));
  CHECK(o_stop_p2.hasLabel("STOP") &&
        o_stop_p2.duty[kLeftArm] == kDutyStrong && o_stop_p2.duty[kLeftArm2] == kDutyStrong);
}

static void test_speed_modes_1_2_3_and_4motor_fallback() {
  // Mode 1: SPLIT HI/LO — Faster buzzes lower arm (kLeftArm2) ONLY; Slower buzzes upper arm (kLeftArm) ONLY
  EngineConfig c1;
  c1.speed_mode = 1;
  PlanEngine e1(c1);
  auto in = baseInput(0);
  in.btn_top = true;
  auto m1_f0 = e1.step(in);
  CHECK(m1_f0.duty[kLeftArm2] == kDutyWeak && m1_f0.duty[kLeftArm] == 0);
  in.now_ms = 250;
  in.btn_top = false;
  CHECK(allOff(e1.step(in)));  // gap between 200..320 ms
  in.now_ms = 350;
  auto m1_f1 = e1.step(in);
  CHECK(m1_f1.duty[kLeftArm2] == kDutyWeak && m1_f1.duty[kLeftArm] == 0);  // second pulse
  in.now_ms = 600;
  CHECK(allOff(e1.step(in)));
  in.now_ms = 700;
  in.btn_bottom = true;
  auto m1_s0 = e1.step(in);
  CHECK(m1_s0.duty[kLeftArm] == kDutyStrong && m1_s0.duty[kLeftArm2] == 0);

  // Mode 2: 2-MTR SPLIT — pure d15 positional pulses (Faster = 2x 160 ms on lower arm kLeftArm2 ONLY;
  //         Slower = 1x 320 ms on upper arm kLeftArm ONLY; zero opposite-arm-motor buzz!)
  EngineConfig c2;
  c2.speed_mode = 2;
  PlanEngine e2(c2);
  for (uint32_t t = 0; t <= 550; t += 10) {
    in = baseInput(t);
    in.btn_top = (t < 20);  // quick Faster tap -> 0..160 ms ON, 160..300 ms OFF, 300..460 ms ON
    auto out = e2.step(in);
    CHECK(out.duty[kLeftArm] == 0);  // upper arm NEVER buzzes on Faster!
    if (t < 160 || (t >= 300 && t < 460)) {
      CHECK(out.duty[kLeftArm2] == kDutyStrong);
    } else {
      CHECK(out.duty[kLeftArm2] == 0);
    }
  }
  for (uint32_t t = 1000; t <= 1450; t += 10) {
    in = baseInput(t);
    in.btn_bottom = (t < 1020);  // quick Slower tap -> 0..320 ms ON on upper arm ONLY
    auto out = e2.step(in);
    CHECK(out.duty[kLeftArm2] == 0);  // lower arm NEVER buzzes on Slower!
    if (t - 1000 < 320) {
      CHECK(out.duty[kLeftArm] == kDutyStrong);
    } else {
      CHECK(out.duty[kLeftArm] == 0);
    }
  }

  // Mode 2 with 4-motor wiring (has_left_arm_2 = false) falls back cleanly to single-motor RAMP on kLeftArm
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

  // Mode 3: SPLIT RAMP — Faster crescendo d0 -> d15 on lower arm ONLY; Slower decrescendo d15 -> d0 on upper arm ONLY
  EngineConfig c3;
  c3.speed_mode = 3;
  PlanEngine e3(c3);
  in = baseInput(0);
  in.btn_top = true;
  in.now_ms = 450;
  auto m3_f = e3.step(baseInput(0));
  (void)m3_f;
  in = baseInput(0);
  in.btn_top = true;
  PlanEngine e3f(c3);
  CHECK(e3f.step(in).duty[kLeftArm] == 0 && e3f.step(in).duty[kLeftArm2] == 0);  // starts d0
  in.now_ms = 450;
  auto m3_fhi = e3f.step(in);
  CHECK(m3_fhi.duty[kLeftArm2] == 15 && m3_fhi.duty[kLeftArm] == 0);

  in = baseInput(0);
  in.btn_bottom = true;
  auto m3_s0 = e3.step(in);
  CHECK(m3_s0.duty[kLeftArm] == 15 && m3_s0.duty[kLeftArm2] == 0);
  in.now_ms = 240;
  auto m3_smid = e3.step(in);
  CHECK(m3_smid.duty[kLeftArm] == 7 && m3_smid.duty[kLeftArm2] == 0);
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
  EngineConfig c1 = originalModes();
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
  EngineConfig c2 = originalModes();
  c2.estop_mode = 2;
  PlanEngine e2(c2);
  auto o2 = e2.step(in);
  CHECK(o2.hasLabel("SLOWER") && !o2.hasLabel("E-STOP") && o2.duty[kLeftArm] == kDutyStrong);

  // LATCH 5S is disabled (kNumEstopModes == 2): a stale saved/configured 3 falls back to mode 1,
  // so a unit can never latch, lock out steering, or fire the 5 s alarm.
  CHECK(ski_ctl::kNumEstopModes == 2);
  EngineConfig c3 = originalModes();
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
    PlanEngine eng(originalModes());  // default config: sleep_timeout_ms=120000, sleep_disconnected_timeout_ms=180000, prompt=0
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
  EngineConfig cfg = originalModes();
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
  PlanEngine eng(originalModes());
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
  for (uint8_t steer = 1; steer <= kNumSteerModes; ++steer) {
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

static void test_sleep_auto_power_off_timer_and_telemetry() {
  // 1. Default 60-min (3,600,000 ms) continuous unplugged sleep timeout
  SleepPowerOffTimer timer(kSleepAutoPowerOffMs);
  CHECK(!timer.isTracking() && timer.elapsedMs(1000) == 0);

  // Awake or plugged into USB/power-bank -> never tracks or fires
  CHECK(!timer.update(1000, false));
  CHECK(!timer.isTracking());
  CHECK(!timer.update(5000000, false));
  CHECK(!timer.isTracking());

  // Enters unplugged sleep at t = 10,000 ms
  CHECK(!timer.update(10000, true));
  CHECK(timer.isTracking() && timer.elapsedMs(10000) == 0);
  CHECK(!timer.update(10000 + kSleepAutoPowerOffMs - 1, true));
  CHECK(timer.elapsedMs(10000 + 600000) == 600000);

  // Plugging into USB (or waking briefly) at 59m59.999s resets the 60-min window
  CHECK(!timer.update(10000 + kSleepAutoPowerOffMs, false));
  CHECK(!timer.isTracking());

  // Unplugging USB (or power bank auto-sleeping) starts a fresh 60-min countdown from that moment
  const uint32_t unplug_ms = 5000000;
  CHECK(!timer.update(unplug_ms, true));
  CHECK(!timer.update(unplug_ms + kSleepAutoPowerOffMs - 50, true));
  CHECK(timer.update(unplug_ms + kSleepAutoPowerOffMs, true));

  // Explicit reset() clears tracking immediately
  timer.reset();
  CHECK(!timer.isTracking());

  // 2. uint32_t millis() wraparound across 0xFFFFFFFF -> 0x00000000
  const uint32_t near_wrap = 0xFFFFFFFFU - 600000U;  // 10 min before wrap
  CHECK(!timer.update(near_wrap, true));
  CHECK(!timer.update(near_wrap + kSleepAutoPowerOffMs - 1U, true));
  CHECK(timer.update(near_wrap + kSleepAutoPowerOffMs, true));

  // 3. Disabled when timeout_ms == 0
  SleepPowerOffTimer disabled(0);
  CHECK(!disabled.update(1000, true));
  CHECK(!disabled.isTracking());
  CHECK(!disabled.update(99999999, true));

  // 4. Telemetry distinguishes manual CLEAN (flags=0) from AUTO_SLEEP (flags=1) power-off
  TelemetryTracker tel;
  tel.begin(85);
  const uint16_t modes = packModes(6, 2, 1, 2, kFallOff);
  tel.logPowerOff(1000, modes, 1000, 4210, 33.4f);
  tel.logPowerOff(3601000, modes, 640, 3825, 22.0f, kPowerOffAutoSleep);
  LogRecord recs[4];
  CHECK(tel.drain(recs, 4) == 2);
  CHECK(static_cast<RecType>(recs[0].type) == RecType::kPowerOff && recs[0].flags == kPowerOffClean);
  CHECK(static_cast<RecType>(recs[1].type) == RecType::kPowerOff && recs[1].flags == kPowerOffAutoSleep);
  CHECK(recs[1].p0 == 640 && recs[1].p1 == 3825 && recs[1].p2 == 220);
}

static void test_dec26_defaults_and_apply_modes() {
  PlanEngine eng;
  CHECK(eng.steerMode() == 6 && eng.stopButton() == 2 && eng.estopMode() == 1);
  CHECK(eng.speedMode() == 2 && eng.fallMode() == 1);

  // Settings from the phone arrive while both units are asleep, and must not wake them.
  eng.forceSleep(1000);
  eng.applyModes(2, 1, 2, 4, 3);
  CHECK(eng.isSleeping());
  CHECK(eng.steerMode() == 2 && eng.stopButton() == 1 && eng.estopMode() == 2);
  CHECK(eng.speedMode() == 4 && eng.fallMode() == 3);
}

static void test_phone_layouts() {
  const uint8_t check[] = {'1', '2', '3', '4', '5', '6', '7', '8', '9'};
  CHECK(phone::crc32Update(0, check, 9) == 0xCBF43926U);
  CHECK(phone::crc32Update(phone::crc32Update(0, check, 4), check + 4, 5) == 0xCBF43926U);

  phone::Status st;
  st.sleeping = st.stopped = true;
  st.fw_tag = 0x01352904;
  st.session = 0x1234;
  st.batt_pct = 84;
  st.batt_mv = 3980;
  st.temp_enc = encodeTempC(26.0f);
  st.flash_used = 0x00012345;
  st.flash_total = 1500000;
  st.pending_records = 1420;
  uint8_t b[phone::kStatusBytes];
  phone::encodeStatus(st, b);
  CHECK(b[0] == 1 && b[1] == 0x0A);
  CHECK(phone::get32(b + 2) == 0x01352904U && b[2] == 0x04);  // little-endian
  CHECK(phone::get16(b + 6) == 0x1234 && b[8] == 84 && phone::get16(b + 9) == 3980 && b[11] == 132);
  CHECK(phone::get32(b + 12) == 0x12345U && phone::get32(b + 16) == 1500000U && phone::get32(b + 20) == 1420U);
  st = phone::Status();
  st.skier_linked = st.locked = st.skiing_resumed = true;
  phone::encodeStatus(st, b);
  CHECK(b[1] == 0x15 && b[8] == 255);

  phone::Config c;
  uint8_t cb[phone::kConfigBytes];
  phone::encodeConfig(c, cb);
  const uint8_t want[] = {1, 6, 2, 1, 2, 1, 1, 7, 5, 1, 0, 6};
  CHECK(memcmp(cb, want, sizeof(want)) == 0);
  phone::Config back;
  cb[11] = 99;  // read-only byte is ignored
  cb[8] = 30;
  CHECK(phone::parseConfig(cb, sizeof(cb), back) && back.heartbeat_s == 30 && back.steer == 6);
  CHECK(!phone::parseConfig(cb, 11, back));
  const struct { int at; uint8_t v; } bad[] = {{0, 2}, {1, 0}, {1, 8}, {2, 3}, {3, 3}, {4, 5}, {5, 7},
                                               {6, 2}, {7, 8}, {8, 10}, {9, 2}, {10, 2}};
  for (const auto& x : bad) {
    phone::encodeConfig(c, cb);
    cb[x.at] = x.v;
    CHECK(!phone::parseConfig(cb, sizeof(cb), back));
  }

  // MTU: 247 -> 10 records, 185 -> 7, before the phone agrees a size -> none.
  CHECK(phone::recordsPerFrame(247) == 10 && phone::recordsPerFrame(185) == 7);
  CHECK(phone::recordsPerFrame(23) == 0 && phone::recordsPerFrame(31) == 1 && phone::recordsPerFrame(512) == 10);
  uint8_t end[phone::kDumpEndBytes];
  phone::encodeDumpEnd(end, 0x0102, 48, 0xAABBCCDD);
  const uint8_t wantEnd[] = {3, 2, 1, 48, 0, 0, 0, 0xDD, 0xCC, 0xBB, 0xAA};
  CHECK(memcmp(end, wantEnd, sizeof(wantEnd)) == 0);
}

static void test_phone_lock_rules() {
  phone::Config now, next;
  next.steer = 2;
  CHECK(phone::checkConfigWrite(now, next, true) == phone::kOk);
  CHECK(phone::checkConfigWrite(now, next, false) == phone::kNotStopped);
  now.locked = true;
  CHECK(phone::checkConfigWrite(now, next, true) == phone::kLocked);  // unlock + change in one write
  next = now;
  next.locked = false;
  CHECK(phone::checkConfigWrite(now, next, true) == phone::kOk);
  next.auto_clear = false;
  CHECK(phone::checkConfigWrite(now, next, true) == phone::kLocked);
}

static void test_phone_finished() {
  phone::FinishedPhones f;
  f.finish(0, true);
  f.finish(1, false);
  CHECK(f.done == 3 && f.incomplete == 2);
  CHECK(f.isDone(1) && f.isIncomplete(1) && !f.isIncomplete(0));
  f.remove(0);  // the phone in slot 1 moves to slot 0
  CHECK(f.done == 1 && f.isIncomplete(0));
  f.finish(0, true);  // a later complete sync clears it
  CHECK(f.isDone(0) && !f.isIncomplete(0));
  f.finish(1, false);
  f.back(1);
  CHECK(!f.isDone(1) && !f.isIncomplete(1) && f.isDone(0));
  f.finish(1, false);
  f.remove(1);
  CHECK(f.done == 1 && f.incomplete == 0);
}

static void test_phone_log_files() {
  char name[phone::kLogNameBytes];
  uint16_t id = 0;
  uint8_t has = 0;
  phone::formatLogName(name, 12, phone::kSkierHas);
  CHECK(strcmp(name, "/logs/00012_1.bin") == 0);
  CHECK(phone::parseLogName(name, id, has) && id == 12 && has == phone::kSkierHas);
  phone::formatLogName(name, 65535, 3);
  CHECK(phone::parseLogName(name + 6, id, has) && id == 65535 && has == 3);
  CHECK(!phone::parseLogName("/logs/00000_0.bin", id, has));
  CHECK(!phone::parseLogName("/logs/70000_0.bin", id, has));
  CHECK(!phone::parseLogName("/logs/00012_4.bin", id, has));
  CHECK(!phone::parseLogName("/ski_log.bin", id, has));

  // Skier's copy goes first, then the guide's, then the oldest nobody has.
  phone::LogFile f[4];
  for (uint16_t i = 0; i < 4; ++i) {
    f[i].id = static_cast<uint16_t>(10 + i);
    f[i].size = 1000;
  }
  CHECK(phone::pickFileToDelete(f, 4, 5000) == 0);
  CHECK(phone::pickFileToDelete(f, 4, 5000, 10) == 1);  // 10 is being downloaded
  f[2].has = phone::kGuideHas;
  CHECK(phone::pickFileToDelete(f, 4, 5000) == 2);
  f[3].has = phone::kSkierHas;
  CHECK(phone::pickFileToDelete(f, 4, 5000) == 3);
  // A whole pre-update log nobody has saved is never deleted.
  f[0].size = 900000;
  CHECK(phone::pickFileToDelete(f, 1, 5000) == -1);
  f[0].has = phone::kGuideHas;
  CHECK(phone::pickFileToDelete(f, 1, 5000) == 0);
  CHECK(phone::pickFileToDelete(f, 0, 5000) == -1);
}

static void test_phone_button() {
  using phone::ButtonEvent;
  const uint32_t quiet = 60000;
  auto tap = [](phone::PhoneButton& b, uint32_t t, bool asleep, bool on, uint32_t q) {
    if (b.update(t, true, asleep, on, q) != ButtonEvent::kPressed) return ButtonEvent::kNone;
    b.update(t + 100, true, asleep, on, q);
    return b.update(t + 200, false, asleep, on, q);
  };
  {  // Asleep: one press connects. More presses do nothing, however late, but a 5 s hold still pairs.
    phone::PhoneButton b;
    CHECK(tap(b, 1000, true, false, 0) == ButtonEvent::kConnect);
    CHECK(tap(b, 3000, true, true, 0) == ButtonEvent::kNone);
    CHECK(tap(b, 5500, true, true, 0) == ButtonEvent::kNone);
    CHECK(tap(b, 40000, true, true, 0) == ButtonEvent::kNone);
    CHECK(b.update(50000, true, true, true, quiet) == ButtonEvent::kPressed);
    CHECK(b.update(55000, true, true, true, quiet) == ButtonEvent::kPair);
  }
  {  // Awake: needs a second press within 5 s.
    phone::PhoneButton b;
    CHECK(tap(b, 1000, false, false, quiet) == ButtonEvent::kAskAgain);
    CHECK(b.waitingForConfirm(3000));
    CHECK(tap(b, 3000, false, false, quiet) == ButtonEvent::kConnect);
    CHECK(tap(b, 20000, false, false, quiet) == ButtonEvent::kAskAgain);
    CHECK(tap(b, 26000, false, false, quiet) == ButtonEvent::kAskAgain);  // too late: asks again
  }
  {  // Awake with a control used in the last 10 s: refused, and it cancels a waiting confirmation.
    phone::PhoneButton b;
    CHECK(tap(b, 1000, false, false, 9999) == ButtonEvent::kRefused);
    CHECK(tap(b, 20000, false, false, 10000) == ButtonEvent::kAskAgain);
    b.update(21000, false, false, false, 0);
    CHECK(tap(b, 22000, false, false, quiet) == ButtonEvent::kAskAgain);
  }
  {  // Holding 5 s pairs once; letting go does nothing more. Letting go early does nothing.
    phone::PhoneButton b;
    CHECK(b.update(1000, true, false, false, quiet) == ButtonEvent::kPressed);
    CHECK(b.update(5999, true, false, false, quiet) == ButtonEvent::kNone);
    CHECK(b.update(6000, true, false, false, quiet) == ButtonEvent::kPair);
    CHECK(b.update(9000, true, true, true, quiet) == ButtonEvent::kNone);
    CHECK(b.update(9100, false, true, true, quiet) == ButtonEvent::kNone);
    b.update(20000, true, true, false, quiet);
    CHECK(b.update(23000, false, true, false, quiet) == ButtonEvent::kNone);
    b.update(30000, true, false, false, 500);
    CHECK(b.update(35000, true, false, false, 500) == ButtonEvent::kRefused);
  }
  {  // The press that started Setup or ended the demo is ignored, and so is its release.
    phone::PhoneButton b;
    b.ignoreUntilUp();
    CHECK(b.update(100, true, true, false, quiet) == ButtonEvent::kNone);
    CHECK(b.update(8000, true, true, false, quiet) == ButtonEvent::kNone);
    CHECK(b.update(8100, false, true, false, quiet) == ButtonEvent::kNone);
    CHECK(tap(b, 9000, true, false, quiet) == ButtonEvent::kConnect);
  }
  {  // Across the 49.7-day clock wrap.
    phone::PhoneButton b;
    CHECK(tap(b, 0xFFFFFF00U, false, false, quiet) == ButtonEvent::kAskAgain);
    CHECK(tap(b, 0x00000400U, false, false, quiet) == ButtonEvent::kConnect);
  }
}

static void test_telemetry_phone_log_settings() {
  TelemetryTracker tel;
  tel.begin(90);
  LogRecord recs[8];
  tel.logTimeSync(1000, 1798501234, -25200, 437);
  CHECK(tel.drain(recs, 8) == 1 && recs[0].p2 == 437);

  // Commands off: gestures and checks go, E-Stop and faults stay.
  tel.setStreams(false, true, 15000);
  CHECK(!tel.push(RecType::kSteer, 0, 0, 1) && !tel.push(RecType::kSpeed, 0, 0, 1));
  CHECK(!tel.push(RecType::kStop, 0, 0, 1) && !tel.push(RecType::kCheck, 0, 0, 1));
  CHECK(tel.push(RecType::kEstop, 0, 0, 1) && tel.push(RecType::kFault, 0, 0, 1));
  CHECK(tel.droppedCount() == 0 && tel.drain(recs, 8) == 2);

  HeartbeatInput hb;
  hb.now_ms = 1000;
  CHECK(tel.maybeEmitHeartbeat(hb));
  hb.now_ms = 15999;
  CHECK(!tel.maybeEmitHeartbeat(hb));
  hb.now_ms = 16000;
  CHECK(tel.maybeEmitHeartbeat(hb));
  tel.setStreams(true, false, 5000);
  hb.now_ms = 60000;
  CHECK(!tel.maybeEmitHeartbeat(hb));
  tel.drain(recs, 8);

  // Off records nothing at all, and these settings survive a log clear.
  tel.setEnabled(false);
  tel.begin(90);
  CHECK(!tel.push(RecType::kEstop, 0, 0, 1) && tel.queuedCount() == 0);
  tel.setEnabled(true);
  CHECK(tel.push(RecType::kSteer, 0, 0, 1) && !tel.maybeEmitHeartbeat(hb));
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
  RUN_TEST(test_steer7_single_side_freq_and_intensity_pulse);
  RUN_TEST(test_steer_droop_immunity_soft_pos_y_and_hold_pulsing);
  RUN_TEST(test_cross_snap_input_layer);
  RUN_TEST(test_cross_snap_running_average);
  RUN_TEST(test_cross_snap_x_split);
  RUN_TEST(test_physical_position_grid);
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
  RUN_TEST(test_sleep_auto_power_off_timer_and_telemetry);
  RUN_TEST(test_dec26_defaults_and_apply_modes);
  RUN_TEST(test_phone_layouts);
  RUN_TEST(test_phone_lock_rules);
  RUN_TEST(test_phone_finished);
  RUN_TEST(test_phone_log_files);
  RUN_TEST(test_phone_button);
  RUN_TEST(test_telemetry_phone_log_settings);
  printf("\n%d passed, %d failed\n", g_passed, g_failed);
  return g_failed ? 1 : 0;
}
