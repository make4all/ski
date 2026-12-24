// Ski Guide Controller — Settings & Wiring Configuration (pure C++17, shared by guide, skier & tests).
#pragma once

#include <stdint.h>

namespace ski_cfg {

// ---------------------------------------------------------------------
// 1. MOTOR SLOTS & WIRING TOPOLOGY
//    Default (0): 5 motors on 3 chains (our ski shirt layout):
//      CN1 (D0 / GPIO1): chest_left (addr 0) -> chest_right (addr 1)
//      CN2 (D1 / GPIO2): left_arm elbow (addr 0) -> left_arm_2 wrist (addr 1)
//      CN3 (D2 / GPIO3) or CN4 (D3 / GPIO4): right_arm (addr 0, mirrored to both ports)
//
//    Set SKI_WIRING_4MOTOR_PER_CHAIN = 1 for Bingjian's 4-motor 1-per-port bench layout:
//      D0 (chain 0, addr 0): left_arm
//      D1 (chain 1, addr 0): chest_left
//      D2 (chain 2, addr 0): right_arm
//      D3 (chain 3, addr 0): chest_right
//      (left_arm_2 absent; 2-MTR SWIPE falls back cleanly to 1-MTR RAMP)
// ---------------------------------------------------------------------
#ifndef SKI_WIRING_4MOTOR_PER_CHAIN
#define SKI_WIRING_4MOTOR_PER_CHAIN 0
#endif

enum MotorSlot : uint8_t {
  kChestLeft = 0,
  kChestRight = 1,
  kLeftArm = 2,
  kLeftArm2 = 3,
  kRightArm = 4,
  kMotorCount = 5,
};

struct MotorAddr {
  uint8_t chain;    // VibraForge sub-chain 0..3 (XIAO D0..D3 = GPIO 1..4)
  uint8_t addr;     // position along chain 0..15
  bool present;     // false when a slot has no physical motor (e.g. left_arm_2 in 4-motor mode)
  const char* name;
};

#if SKI_WIRING_4MOTOR_PER_CHAIN
constexpr MotorAddr kMotorMap[kMotorCount] = {
    {1, 0, true,  "chest_left"},
    {3, 0, true,  "chest_right"},
    {0, 0, true,  "left_arm"},
    {0, 1, false, "left_arm_2"},
    {2, 0, true,  "right_arm"},
};
constexpr bool kHasLeftArm2 = false;
#else
constexpr MotorAddr kMotorMap[kMotorCount] = {
    {0, 0, true, "chest_left"},
    {0, 1, true, "chest_right"},
    {1, 0, true, "left_arm"},
    {1, 1, true, "left_arm_2"},
    {2, 0, true, "right_arm"},
};
constexpr bool kHasLeftArm2 = true;
#endif

// VibraForge carrier frequency index (0..7 -> {123, 145, 170, 200, 235, 275, 322, 384} Hz).
// Index 2 (170 Hz) is the resonant peak of the round LRA-X pucks.
constexpr uint8_t kVibraFreqIndex = 2;

// Calibrated VibraForge duty levels (0..15). Duties 1-8 are too faint through ski layers.
constexpr uint8_t kDutyOff = 0;
constexpr uint8_t kDutyWeak = 10;       // 27% amplitude (solid Faster in 1-MTR HI/LO)
constexpr uint8_t kDutySwipeSoft = 11;  // 35% amplitude (lead end of 2-MTR SWIPE)
constexpr uint8_t kDutyMedium = 13;     // 59% amplitude (check sweep, sleep/low-batt mid step)
constexpr uint8_t kDutyRabbitLow = 14;  // 77% amplitude (calm Rabbit / Swipe lead)
constexpr uint8_t kDutyStrong = 15;     // 100% amplitude (Slower, Stop, E-Stop, Pulse speed, Alarm)

// ---------------------------------------------------------------------
// 2. SETUP MODE DEFAULTS (all editable on StickS3 via side BtnB & saved in NVS)
// ---------------------------------------------------------------------
// Step 1 — Steering Style:   1=RABBIT (HaptiX), 2=SWIPE, 3=2-ARM, 4=PHANTOM (Seiler),
//                            5=DYN-PAN (Eguchi), 6=RABBIT2 (fast/soft merging rabbit)
constexpr uint8_t kDefaultSteerMode = 1;
// Step 2 — Stop/E-Stop Btn:  1=STICK CLK (2x=Check/Sleep, Front M5=E-Stop)
//                            2=FRONT M5  (2x=Check/Sleep, Stick Click=E-Stop)
constexpr uint8_t kDefaultStopButton = 1;
// Step 3 — E-Stop Behavior:  1=BOTH BK ON  (E-Stop button or Blue+Red; min 1 s buzz)
//                            2=BOTH BK OFF (E-Stop on dedicated btn only; Blue+Red -> Slower)
//                            (LATCH 5S is disabled: kNumEstopModes = 2 in ski_plan_engine.h)
constexpr uint8_t kDefaultEstopMode = 1;
// Step 4 — Left-Arm Speed:   1=1-MTR HI/LO
//                            2=2-MTR SWIPE (elbow <-> wrist)
//                            3=1-MTR RAMP  (d0 <-> d15 crescendo/decrescendo)
//                            4=1-MTR PULSE (parking-sensor accelerando Faster / ritardando Slower)
constexpr uint8_t kDefaultSpeedMode = 1;
// Step 5 — Fall Detection:   1=OFF, 2=IMPACT, 3=FREEFALL, 4=IMP+STILL, 5=SPIN+IMP, 6=VERT DROP
constexpr uint8_t kDefaultFallMode = 1;

// Set true before skiing to lock out Setup Mode on the mountain.
constexpr bool kSetupLocked = false;
constexpr uint32_t kSetupTimeoutMs = 20000;

// ---------------------------------------------------------------------
// 3. HARDWARE & UI SETTINGS (StickS3 Guide Unit)
// ---------------------------------------------------------------------
// Dual Button (U025) on Grove: Bingjian t03 verified G9 (yellow) = Red (Slower), G10 (white) = Blue (Faster).
// Flip kDualBtnSwap = true if your unit's physical orientation puts Red on top / Blue on bottom.
constexpr bool kDualBtnSwap = false;
constexpr bool kJoystickFlipX = false;
constexpr bool kJoystickFlipY = false;

// Screen auto-off inside the ski case (press BtnB anytime to wake for 10 s).
// Set kScreenAlwaysOn = true for bench testing.
constexpr bool kScreenAlwaysOn = false;
constexpr uint32_t kScreenTimeoutMs = 10000;

// Speaker: StickS3 docs warn keeping volume <= 75% (<= 191) on battery to avoid brownout resets.
constexpr bool kSpeakerEnabled = true;
constexpr uint8_t kSpeakerVolume = 180;
// Loud cues (link-lost siren, fall warble, low-battery chirp + voice) play at this volume so the
// guide can't miss them. 200 is ~78%, just above the 75% battery guidance above (trying 255 first
// risked brownout resets); bench-test on battery (no USB) before relying on it.
constexpr uint8_t kAlarmVolume = 200;

// Hardware watchdog (enabled for ski day; set false only if pausing in a debugger).
constexpr bool kWatchdogEnabled = true;
constexpr uint32_t kWatchdogTimeoutS = 10;
// Skier unit: always-on loop watchdog. If its main loop hangs, motors would otherwise stay in
// their last state and the link-loss alarm could never fire, so it reboots itself (motors off,
// then the power-on sweep plays). Not tied to kWatchdogEnabled, which is the guide's USB-debug switch.
constexpr uint32_t kSkierWatchdogTimeoutS = 5;

// Learning walkthrough (every skier cue in order). Guide: hold the front button at power-on.
// Skier: hold BOOT for kSkierDemoHoldMs; then BOOT tap = next cue, BOOT hold 1.5 s = exit.
// The guide ignores a skier request unless its own controls have been untouched for kDemoMinIdleMs,
// so a pocketed/bumped BOOT button can't hijack the guide mid-run. Any guide control ends the demo.
constexpr bool kSkierDemoEnabled = true;
constexpr uint32_t kSkierDemoHoldMs = 5000;
constexpr uint32_t kDemoMinIdleMs = 10000;
constexpr uint32_t kDemoReqHoldMs = 300;  // skier repeats a demo request this long so the guide sees it

// On-device all-day telemetry logging to StickS3 LittleFS (1.5 MB flash partition).
// Pull in the evening via `make -C firmware logs-pull`.
constexpr bool kTelemetryEnabled = true;

// Optional gentle idle pulse on left_arm when hands are off (default false = silent).
constexpr bool kIdlePulseEnabled = false;
constexpr uint32_t kIdlePulseOnMs = 250;
constexpr uint32_t kIdlePulsePeriodMs = 1500;

// ---------------------------------------------------------------------
// 4. HAPTIC TIMINGS (milliseconds)
// ---------------------------------------------------------------------
constexpr uint32_t kStopPulseOnMs = 200;       // non-emergency stop ON time (left_arm, d15)
constexpr uint32_t kStopPulsePeriodMs = 400;   // 2.5 Hz steady pulse
constexpr uint32_t kStopHoldMs = 1050;         // 3 pulses on tap (0-200, 400-600, 800-1000 ms)
constexpr uint32_t kEmergencyHoldMs = 1000;    // E-Stop minimum buzz: a click buzzes this long; a longer hold buzzes until release
constexpr uint32_t kEstopPulseOnMs = 110;      // rapid urgent right-arm E-Stop pulse ON time (d15)
constexpr uint32_t kEstopPulsePeriodMs = 160;  // 50 ms crisp OFF break (~6.25 Hz — distinct from 2.5 Hz left-arm Stop)
constexpr uint32_t kSirenBeatOnMs = 160;       // full-body Fall / Link-Loss siren beat ON time (d15)
constexpr uint32_t kSirenBeatPeriodMs = 200;   // 40 ms gap; alternates Chest+R <-> L-Arms+R at 2.5 Hz (max 3 motors)
constexpr uint32_t kLatchedAlarmMs = 5000;     // 5 s all-motors alarm (mode 3 LATCH 5S)
constexpr uint32_t kLatchedResetHoldMs = 1000; // hold chosen Stop button 1 s to clear LATCH 5S
constexpr uint32_t kAllClearTapMs = 150;       // chest double-tap: 150 ON / 150 OFF / 150 ON = 450 ms
constexpr uint32_t kAlarmMuteDoubleClickMs = 700;  // front M5 double-click window to silence the link-lost siren
constexpr uint32_t kAlarmRearmMs = 10000;          // link must stay up this long before a silenced siren re-arms
// Guide power-button sounds. When true the firmware takes over the double-click from the StickS3's power
// chip so it can play a tune before shutting down. Set false for plain (silent) hardware power-off.
constexpr bool kPowerButtonSounds = true;
constexpr uint32_t kPowerDoubleClickMs = 700;  // two presses this close together = power off
constexpr uint32_t kPowerHoldWarnMs = 600;     // power button held this long = program-mode warning beeps
constexpr uint32_t kDisconnectBuzzMs = 2000;   // 2 s all-motors buzz on link loss (modes 1 & 2)
constexpr uint32_t kJoystickFaultMs = 300;     // debounce I2C joystick errors before faulting
constexpr uint32_t kLongPressMs = 1500;        // hold side BtnB to simulate link loss
constexpr uint32_t kDoubleTapMs = 600;         // max gap between two Stop-button taps
constexpr uint32_t kSweepStepMs = 180;         // buzz per motor during check sweep
constexpr uint32_t kSleepTimeoutMs = 120000;              // 2 min idle (connected) -> auto-sleep guide + skier
constexpr uint32_t kSleepDisconnectedTimeoutMs = 180000;  // 3 min idle (disconnected) -> auto-sleep so forgotten unit stops draining
constexpr uint32_t kSleepPromptMs = 0;                    // 0 = direct auto-sleep (set >0 for legacy opt-in double-click prompt)
constexpr uint32_t kSleepResendMs = 1500;                 // fallback resend interval while asleep if radio stays up
constexpr uint32_t kSleepRadioAckMs = 300;                // fast-retry sleep handshake window before logging no-ACK
constexpr uint32_t kSleepRadioMaxWaitMs = 10000;          // max time to hold radio up waiting for skier sleep ACK if connected
constexpr uint32_t kSleepRadioRetryMs = 60;               // repeat sleep frame until skier ACKs or kSleepRadioAckMs elapses
constexpr uint32_t kSleepLightSleepMs = 50;               // ESP32-S3 Light Sleep hop duration when unplugged (20 Hz stick/btn poll)

// HaptiX Cutaneous Rabbit (Step 1 = 1: RABBIT — original strong 80 ms SOA)
constexpr uint32_t kRabbitTapOnMs = 40;
constexpr uint32_t kRabbitGapMs = 40;          // 80 ms SOA
constexpr uint32_t kRabbitPauseMinMs = 100;
constexpr uint32_t kRabbitPauseMaxMs = 220;

// Fast/Soft Cutaneous Rabbit (Step 1 = 6: RABBIT2 — tuned for cross-chest merging)
constexpr uint32_t kRabbit2TapOnMs = 25;
constexpr uint32_t kRabbit2GapMs = 10;         // 35 ms SOA (tight gap for LRA decay overlap)
constexpr uint32_t kRabbit2PauseMinMs = 90;
constexpr uint32_t kRabbit2PauseMaxMs = 170;
constexpr uint8_t kRabbit2DutyLow = kDutySwipeSoft;  // d11 (35% amplitude, calm)
constexpr uint8_t kRabbit2DutyHigh = kDutyMedium;    // d13 (59% amplitude, urgent)

// HaptiX Apparent Motion Swipe (Step 1 = 2: SWIPE — faster & lighter)
constexpr uint32_t kSwipeLeadMs = 50;
constexpr uint32_t kSwipeSoaMs = 40;           // 10 ms overlap into landing motor
constexpr uint32_t kSwipeLandMs = 60;
constexpr uint32_t kSwipeRestMinMs = 70;
constexpr uint32_t kSwipeRestMaxMs = 160;
constexpr uint8_t kSwipeLeadDuty = kDutySwipeSoft;   // d11 (35% amplitude)
constexpr uint8_t kSwipeLandDuty = kDutyMedium;      // d13 (59% amplitude)
constexpr uint8_t kSwipeStraightDuty = 12;           // d12 (46% amplitude, both chest)

// 2-Arm Wrist Steering (Step 1 = 3: 2-ARM — lighter steering, E-Stop stays full d15)
constexpr uint8_t kTwoArmDuty = kDutyMedium;         // d13 (59% amplitude)

// Upper-half-plane steering vector & long-hold pulsing (shared across steering modes):
//   - Downward (-y) thumb droop is ignored; +y above kSteerPosYDeadband (or partial |x|) softens "a little L/R".
//   - Held steering pulses countable beats (220 ms ON / 160 ms OFF = ~2.6 Hz) instead of a flat continuous hum.
constexpr float kSteerPosYDeadband = 0.15f;
constexpr uint32_t kSteerHoldPulseOnMs = 220;
constexpr uint32_t kSteerHoldPulsePeriodMs = 380;

// Dynamic Between-Tactor Perturbation (Step 1 = 5: DYN-PAN, Eguchi et al. EuroHaptics 2022)
constexpr uint32_t kDynPanPeriodMs = 600;      // ~1.67 Hz trapezoidal perturbation cycle
constexpr uint32_t kDynPanRampMs = 60;         // 60 ms power-law crossfade ramp between chest motors
constexpr uint8_t kSteerMinDuty = kDutyWeak;   // duty 10 floor for PHANTOM / DYN-PAN crossfades
constexpr uint8_t kSteerMaxDuty = kDutyMedium; // duty 13 ceiling for PHANTOM / DYN-PAN (lighter)

// Speed Mode 1 (1-MTR HI/LO) & Mode 3 (1-MTR RAMP)
constexpr uint32_t kSpeedHiloHoldMs = 400;
constexpr uint32_t kSpeedRampStepMs = 30;      // 16 * 30 = 480 ms sweep
constexpr uint32_t kSpeedRampRestMs = 120;     // 600 ms cycle

// Speed Mode 4 (1-MTR PULSE — parking-sensor Accelerando Faster / Ritardando Slower)
// 5 crisp 50 ms taps at d15; OFF gaps shrink 180 -> 125 -> 80 -> 45 ms (4 Hz -> 10.5 Hz) for Faster,
// and widen 45 -> 80 -> 125 -> 180 ms (10.5 Hz -> 4 Hz) for Slower. Phrase = 680 ms, rest = 200 ms.
constexpr uint32_t kSpeedPulseTapMs = 50;
constexpr uint8_t kSpeedPulseNumTaps = 5;
constexpr uint32_t kSpeedPulseGapsFasterMs[4] = {180, 125, 80, 45};
constexpr uint32_t kSpeedPulseRestMs = 200;

// Low-battery haptic on left_arm: strong (d15) -> medium (d13) -> weak (d10) x 3
constexpr uint32_t kLowBattStepMs = 180;
constexpr uint32_t kLowBattGapMs = 160;
constexpr uint8_t kLowBattRepeats = 3;

// ---------------------------------------------------------------------
// 5. FALL DETECTION & BATTERY MONITOR DEFAULTS
// ---------------------------------------------------------------------
constexpr uint32_t kFallAlarmMs = 5000;
constexpr bool kFallRequireMoving = true;      // ignore stationary drops (e.g. letting go on wrist strap while stopped)
constexpr uint32_t kFallMoveBucketMs = 250;    // 250 ms motion history buckets
constexpr uint8_t kFallMoveSkipBuckets = 2;    // exclude the 0.5 s immediately before drop so the drop itself doesn't count
constexpr uint8_t kFallMoveWindowBuckets = 12; // 3.0 s pre-drop window (-3.5 s .. -0.5 s)
constexpr uint8_t kFallMoveMinActiveBuckets = 6;  // require >= 1.5 s of skiing motion inside that 3.0 s window
constexpr float kFallMoveAccelDeltaG = 0.22f;  // |mag(accel) - 1g| threshold for skiing vibration
constexpr float kFallMoveGyroDps = 50.0f;      // gyro magnitude threshold for skiing turns/motion
constexpr float kFallImpactG = 3.0f;
constexpr float kFallFreefallG = 0.4f;
constexpr uint32_t kFallFreefallMs = 60;
constexpr float kFallSpinDps = 300.0f;
constexpr uint32_t kFallLeadUpMs = 1000;
constexpr float kFallStillToleranceG = 0.15f;
constexpr uint32_t kFallStillMs = 1500;
constexpr uint32_t kFallStillWithinMs = 4000;
constexpr float kFallDropSpeed = 1.3f;
constexpr uint32_t kFallDropForgetMs = 1000;
constexpr uint32_t kFallUpSmoothingMs = 2000;

constexpr bool kBatteryWarnEnabled = true;
constexpr float kBatteryLowPercent = 20.0f;
constexpr float kBatteryCriticalPercent = 10.0f;
constexpr uint32_t kBatteryWarnRepeatMs = 60000;
constexpr uint32_t kBatteryCriticalRepeatMs = 20000;
constexpr uint32_t kBatterySmoothingMs = 30000;
constexpr uint32_t kBatteryCheckMs = 5000;

// Shared brownout-safe Emergency Full-Body Siren for Fall (Guide, 5 s) & Link-Loss (Skier, 2 s).
// Alternates Beat 0 (chest L+R + right_arm) and Beat 1 (left_arm 1+2 + right_arm) at 2.5 Hz
// (160 ms ON / 40 ms OFF, d15): hits every motor while capping peak load at 3 simultaneous motors.
inline void applyEmergencySiren(uint8_t duty[kMotorCount], uint32_t elapsed_ms, bool has_left_arm_2) {
  for (uint8_t i = 0; i < kMotorCount; ++i) duty[i] = 0;
  if (kSirenBeatPeriodMs == 0) return;
  if ((elapsed_ms % kSirenBeatPeriodMs) >= kSirenBeatOnMs) return;
  const bool chest_beat = ((elapsed_ms / kSirenBeatPeriodMs) % 2U) == 0U;
  duty[kRightArm] = kDutyStrong;
  if (chest_beat) {
    duty[kChestLeft] = kDutyStrong;
    duty[kChestRight] = kDutyStrong;
  } else {
    duty[kLeftArm] = kDutyStrong;
    if (has_left_arm_2) duty[kLeftArm2] = kDutyStrong;
  }
}

}  // namespace ski_cfg
