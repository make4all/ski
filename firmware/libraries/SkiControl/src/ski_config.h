// Ski Guide Controller — Settings & Wiring Configuration (pure C++17, shared by guide, skier & tests).
#pragma once

#include <stdint.h>

namespace ski_cfg {

// ---------------------------------------------------------------------
// 1. MOTOR SLOTS & WIRING TOPOLOGY
//    Default (0): 5 motors on 3 chains (our ski shirt layout):
//      CN1 (D0 / GPIO1): chest_left (addr 0) -> chest_right (addr 1)
//      CN2 (D1 / GPIO2): right_arm (addr 0)
//      CN3 (D2 / GPIO3): left_arm elbow (addr 0) -> left_arm_2 wrist (addr 1)
//      CN4 (D3 / GPIO4): spare (addr 0 and 1); buzzes only in the power-on self-check
//
//    Set SKI_WIRING_4MOTOR_PER_CHAIN = 1 for Bingjian's 4-motor 1-per-port bench layout:
//      D0 (chain 0, addr 0): left_arm
//      D1 (chain 1, addr 0): chest_left
//      D2 (chain 2, addr 0): right_arm
//      D3 (chain 3, addr 0): chest_right
//      (left_arm_2 absent; 2-MTR SPLIT falls back cleanly to single-motor RAMP)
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
    {2, 0, true, "left_arm"},
    {2, 1, true, "left_arm_2"},
    {1, 0, true, "right_arm"},
};
constexpr bool kHasLeftArm2 = true;
#endif

// Physical 8-position grid: 4 ports (XIAO D0..D3) x 2 addresses. Any port can carry one motor (addr 0)
// or two (addr 0 and 1). The VibraForge chain is write-only, so the skier cannot detect what is plugged
// in: the power-on self-check buzzes ALL 8 positions and whatever is connected will buzz. kMotorMap
// above maps the 5 logical control slots onto positions; unassigned positions are spares that only
// buzz during the self-check.
// Optional right_arm mirror onto a second port (chain index), or -1 for none. Off: right_arm lives on D1 only.
constexpr int8_t kRightArmMirrorChain = -1;

constexpr uint8_t kChainCount = 4;
constexpr uint8_t kAddrsPerChain = 2;
constexpr uint8_t kPhysPositionCount = kChainCount * kAddrsPerChain;
constexpr bool positionAssigned(uint8_t chain, uint8_t addr) {
  for (uint8_t i = 0; i < kMotorCount; ++i) {
    if (kMotorMap[i].present && kMotorMap[i].chain == chain && kMotorMap[i].addr == addr) return true;
  }
  return false;
}

// VibraForge carrier frequency index (0..7 -> {123, 145, 170, 200, 235, 275, 322, 384} Hz).
// Index 2 (170 Hz) is the resonant peak of the round LRA-X pucks.
constexpr uint8_t kVibraFreqIndex = 2;

// Calibrated VibraForge duty levels (0..15).
// Peak physical sine amplitude (%) for each duty 0..15 (from Vibration_Unit.c).
constexpr uint8_t kAmplitudePct[16] = {
    0, 1, 2, 3, 5, 6, 9, 12, 16, 21, 27, 35, 46, 59, 77, 100};

// Map normalized physical amplitude [0.0..1.0] (1.0 = 100% = d15) to the nearest VibraForge duty 0..15.
// Unlocks all 16 hardware steps so dual-motor chest illusions (SWIPE, PHANTOM, DYN-PAN) reach full d15
// at their peak while allowing the secondary motor to fade smoothly down to 0% without a cliff.
inline uint8_t pctToDuty(float amp) {
  if (amp <= 0.005f) return 0;
  if (amp >= 1.0f) return 15;
  const float pct = amp * 100.0f;
  uint8_t best_idx = 0;
  float best_err = pct;  // distance to kAmplitudePct[0] == 0
  for (uint8_t idx = 1; idx < 16; ++idx) {
    const float diff = static_cast<float>(kAmplitudePct[idx]) - pct;
    const float err = (diff < 0.0f) ? -diff : diff;
    if (err < best_err) {
      best_err = err;
      best_idx = idx;
    }
  }
  return best_idx;
}

constexpr uint8_t kDutyOff = 0;
constexpr uint8_t kDutyWeak = 10;       // 27% amplitude (solid Faster in 1-MTR HI/LO, gentle 2-ARM)
constexpr uint8_t kDutySwipeSoft = 11;  // 35% amplitude (lead end of arm 2-MTR SWIPE)
constexpr uint8_t kDutyMedium = 13;     // 59% amplitude (2-ARM wrist steer, check sweep, sleep/low-batt mid)
constexpr uint8_t kDutyRabbitLow = 14;  // 77% amplitude (all-clear chest double-tap)
constexpr uint8_t kDutyStrong = 15;     // 100% amplitude (chest steering peak, Slower, Stop, E-Stop, Alarm)

// ---------------------------------------------------------------------
// 2. SETUP MODE DEFAULTS (editable in the phone app, or in Setup Mode; saved in NVS)
// ---------------------------------------------------------------------
// These are the settings in use at the end of 2026-12-26. Raising kSettingsVersion makes every guide
// unit take the four control defaults below once, on its next start (fall mode is left alone).
constexpr uint8_t kSettingsVersion = 2;
// Step 1 — Steering Style:   1=RABBIT (HaptiX), 2=SWIPE, 3=2-ARM, 4=PHANTOM (Seiler),
//                            5=DYN-PAN (Eguchi), 6=RABBIT2 (fast/soft merging rabbit),
//                            7=1-SIDE (pure single-side chest pulse: freq + intensity ramp)
constexpr uint8_t kDefaultSteerMode = 6;
// Step 2 — Stop/E-Stop Btn:  1=STICK CLK (2x=Check/Sleep, Front M5=E-Stop)
//                            2=FRONT M5  (2x=Check/Sleep, Stick Click=E-Stop)
constexpr uint8_t kDefaultStopButton = 2;
// Step 3 — E-Stop Behavior:  1=BOTH BK ON  (E-Stop button or Blue+Red; min 1 s buzz)
//                            2=BOTH BK OFF (E-Stop on dedicated btn only; Blue+Red -> Slower)
//                            (LATCH 5S is disabled: kNumEstopModes = 2 in ski_plan_engine.h)
constexpr uint8_t kDefaultEstopMode = 1;
// Step 4 — Left-Arm Speed (all modes split Faster = lower arm left_arm_2 ONLY, Slower = upper arm left_arm ONLY):
//                            1=SPLIT HI/LO (weak d10 lower Faster / strong d15 upper Slower)
//                            2=2-MTR SPLIT (pure d15 positional pulses: 2x lower Faster / 1x upper Slower)
//                            3=SPLIT RAMP  (d0 -> d15 lower Faster / d15 -> d0 upper Slower)
//                            4=SPLIT PULSE (accelerando lower Faster / ritardando upper Slower)
constexpr uint8_t kDefaultSpeedMode = 2;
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

// Phone link (Bluetooth). Runs only while stopped, with the skier unit asleep and ESP-NOW off.
constexpr uint32_t kPhoneWindowMs = 60000;       // how long a side-button press waits for phones
constexpr uint32_t kPhoneSignInMs = 10000;       // a phone that has not proved it is paired by then is dropped
constexpr uint32_t kPhoneIdleMs = 600000;        // connected but unused for this long = finished
constexpr uint32_t kPhoneStatusMs = 5000;        // STATUS repeat, so iOS keeps the app running
constexpr uint32_t kFakeLinkLossMs = 4000;       // "Simulate link loss" from the app: guide stops sending this long
constexpr uint32_t kFakeLinkWaitMs = 10000;      // ... and gives up if the skier is not linked by then

// Log files. The active log is closed into a numbered file at this size, so old files can be deleted
// one at a time when flash is nearly full.
constexpr uint32_t kLogFileBytes = 131040;       // 5460 records
constexpr uint32_t kLogDeletePercent = 85;       // delete old files above this; IMU logging stops at 90%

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
constexpr uint32_t kStopPulseOnMs = 200;       // non-emergency stop ON time (both left_arm + left_arm_2, d15)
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
constexpr uint32_t kLongPressMs = 1500;        // Setup Mode: a side BtnB press longer than this is not "save"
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
constexpr uint32_t kSleepAutoPowerOffMs = 3600000;        // 60 min continuous unplugged sleep -> auto power-off (0 = disabled)

// Paper 1 — HaptiX Cutaneous Rabbit (Pascher et al., CHI EA 2023, arXiv:2303.16805 — Option A):
//   - Partial pushes (amount < kRabbitSingleSideAmount): cross-chest rabbit hop (opposite -> target)
//     with pulse-count gradient 1+1 (gentle) and 2+2 (medium).
//   - Full pushes to rail (amount >= kRabbitSingleSideAmount): pure single-side 3-tap burst (L-L-L or R-R-R)
//     on the target chest motor only (zero opposite-motor buzz).
//   Step 1 = 1 (RABBIT, Variant 1):  40 ms ON / 40 ms gap (80 ms SOA), uniform full d15 (100%).
//   Step 1 = 6 (RABBIT2, Fast Rabbit Hop): 25 ms ON / 10 ms gap (35 ms SOA):
//     - Opposite side fires at most 1 short lead tap whose amplitude FADES DOWN as you push further
//       toward the target side (35% d11 near center -> 16% d8 near rail -> 0% at rail).
//     - Target side grows stronger, denser, and faster: 1 tap (d14..d15) -> 2 rapid taps (1+2 hop,
//       d14->d15) -> 3 rapid target-only taps (d13->d14->d15), while pause shrinks 160 -> 80 ms.
constexpr float kRabbitSingleSideAmount = 0.85f;  // |x| >= 0.88 -> pure target-side 3-tap burst
constexpr uint32_t kRabbitTapOnMs = 40;
constexpr uint32_t kRabbitGapMs = 40;          // 80 ms SOA
constexpr uint32_t kRabbitPauseMs = 150;       // inter-phrase rest between rabbit hops
constexpr uint8_t kRabbitDuty = kDutyStrong;   // uniform d15 (100%)

constexpr uint32_t kRabbit2TapOnMs = 25;
constexpr uint32_t kRabbit2GapMs = 10;         // 35 ms SOA (tight gap for LRA decay merging)
constexpr uint32_t kRabbit2PauseMinMs = 80;    // fastest inter-phrase rest at full deflection
constexpr uint32_t kRabbit2PauseMaxMs = 160;   // calmer inter-phrase rest at slight deflection
constexpr float kRabbit2OppAmpMax = 0.35f;     // d11 (35%) soft opposite lead at slight deflection
constexpr float kRabbit2OppAmpMin = 0.16f;     // d8  (16%) faint opposite lead just before rail cutover
constexpr uint8_t kRabbit2DutyLow = 13;        // d13 (59%) start of full-rail 3-tap crescendo (d13->d14->d15)
constexpr uint8_t kRabbit2DutyHigh = kDutyStrong;  // d15 (100% amplitude, landing peak)

// Paper 2 — Tactile Brush Apparent Motion (Israr & Poupyrev, CHI 2011 — Option A):
//   - Partial pushes (amount < kSwipeSingleSideAmount): cross-chest Tactile Brush swipe (opposite -> target)
//     with equal pulse duration d in [kSwipeDurMinMs..kSwipeDurMaxMs], velocity-scaled via optimal linear
//     law SOA(d) = round(0.32 * d + 47.3 ms), quarter-sine envelopes peaking at d15, and energy overlap.
//   - Full pushes to rail (amount >= kSwipeSingleSideAmount): pure target-side Tactile Brush swell pulse
//     (zero opposite-motor buzz) at top stroke cadence (120 ms quarter-sine swell + 90 ms rest).
constexpr float kSwipeSingleSideAmount = 0.85f;  // |x| >= 0.88 -> pure target-side brush pulse
constexpr uint32_t kSwipeDurMinMs = 55;        // fast partial push: d=55 ms -> SOA=65 ms (120 ms stroke)
constexpr uint32_t kSwipeDurMaxMs = 120;       // gentle push:       d=120 ms -> SOA=86 ms (206 ms stroke)
constexpr float kSwipeRampFrac = 0.25f;        // 25% quarter-sine attack & 25% decay envelope
constexpr uint32_t kSwipeRestMinMs = 90;
constexpr uint32_t kSwipeRestMaxMs = 180;
inline uint32_t tactileBrushSoaMs(uint32_t dur_ms) {
  const float soa = 0.32f * static_cast<float>(dur_ms) + 47.3f;
  return static_cast<uint32_t>(soa + 0.5f);
}

// Left-Arm 2-MTR SPLIT (Step 4 = 2: pure d15 positional pulses — lower arm Faster, upper arm Slower)
constexpr uint32_t kArmSplitFastOnMs = 160;    // 2x 160 ms d15 pulses on lower arm (left_arm_2) on tap
constexpr uint32_t kArmSplitSlowOnMs = 320;    // 1x 320 ms d15 pulse on upper arm (left_arm) on tap
constexpr uint32_t kArmSplitRestMs = 140;      // rest gap between pulses

// 2-Arm Wrist Steering (Step 1 = 3: 2-ARM — d13 on wrist so arm Stop/E-Stop at d15 stay distinct)
constexpr uint8_t kTwoArmDuty = kDutyMedium;         // d13 (59% amplitude)

// Stick deadzone (fraction of full deflection), the single source for engine AND telemetry:
//   - radius below this = stick centred, send nothing (cross-snap layer below)
//   - steering needs |x| >= this; the steering amount ramps (|x| - dz) / (1 - dz) from 0 to 1
//   - telemetry starts/ends a logged STEER gesture at the same threshold
constexpr float kSteerDeadzone = 0.20f;

// Cross-snap input layer (underlies EVERY steering style): the stick is read as a cross, not a disc.
//   - Radius below the steering deadzone: centred, send nothing.
//   - |y| up to kCrossYSplit (75%): y is snapped to 0, so x ALONE decides steering (side + amount).
//   - |y| beyond kCrossYSplit: x is snapped to 0 and the push is a speed command
//     (+y = FASTER, -y = SLOWER, same cues as the Blue/Red back buttons); no steering is sent.
// kCrossYHysteresis keeps a thumb resting near the split line from flickering between the two.
constexpr bool kCrossSnapEnabled = true;
constexpr float kCrossYSplit = 0.99f;  // was 0.60; 75% leaves room for normal thumb droop on hard pushes
constexpr float kCrossYHysteresis = 0.05f;
constexpr float kCrossXSplit = 0.25f;  // |x| must pass this (with hysteresis) to count as a steer; keep >= kSteerDeadzone
constexpr float kCrossXHysteresis = 0.05f;
// Raw (x, y) is snapped onto the cross axes FIRST (x -> 0 during a speed push or below kCrossXSplit;
// y -> 0 inside the steering band), and the snapped vector is then smoothed by a running average
// (time constant SKI_CROSS_AVG_MS in ms, 0 = off) so brief thumb wobbles or single-frame droop blips
// never flip axes or pre-charge the other axis. Letting go (raw radius < kSteerDeadzone) clears the
// average immediately so release stays instant.
#ifndef SKI_CROSS_AVG_MS
#define SKI_CROSS_AVG_MS 0  // 0 = averaging off (set e.g. 100 or 200 to enable EMA smoothing in ms)
#endif
constexpr uint32_t kCrossAvgMs = SKI_CROSS_AVG_MS;
constexpr uint32_t kSteerHoldPulseOnMs = 220;      // 2-ARM wrist hold-pulsing ON time
constexpr uint32_t kSteerHoldPulsePeriodMs = 380;  // 2-ARM wrist hold-pulsing period (~2.6 Hz)

// Shared 1D spatial center gap for PHANTOM & DYN-PAN:
//   Gentle left starts at beta = 0.35 (clearly left of 0.50 sternum) -> 0.0 at hard left;
//   Gentle right starts at beta = 0.65 (clearly right of 0.50 sternum) -> 1.0 at hard right.
constexpr float kSpatialCenterMaxBeta = 0.35f;

// Paper 3 — Static Phantom Tactile Sensation (Seiler et al., EuroHaptics 2020):
//   Continuous steady constant-energy power law A_L = A_v * sqrt(1 - beta), A_R = A_v * sqrt(beta)
//   mapped across all 16 physical amplitude steps up to d15 (100%).
constexpr float kPhantomMinIntensity = 0.75f;      // virtual intensity A_v scales 0.75 -> 1.00 with amount
constexpr bool kPhantomBreathing = false;          // false = pure continuous Seiler (Option 3C)
constexpr uint32_t kPhantomBreathPeriodMs = 450;   // optional ~2.2 Hz breathing wave if enabled
constexpr float kPhantomBreathMinScale = 0.35f;

// Paper 4 — Dynamic Between-Tactor Display (Eguchi et al., EuroHaptics 2022, arXiv:2207.07120):
//   1000 ms (1 Hz) trapezoidal virtual-angle perturbation with 100 ms sweeps across a 60-deg tactor
//   span using Eguchi's overlapping exponential spatial kernel y(theta) = max(0, 1 - exp(-(60 - |theta - d|)/15));
//   on-tactor extremes (amount >= 0.92) output steady single-tactor d15 (100%).
constexpr uint32_t kDynPanPeriodMs = 1000;         // 1 Hz trapezoidal perturbation cycle (paper exact)
constexpr uint32_t kDynPanRampMs = 100;            // 100 ms virtual-angle sweep transition (paper exact)
constexpr float kDynPanSpanDeg = 60.0f;            // virtual angular span between the two chest tactors
constexpr float kDynPanDecayDeg = 15.0f;           // exponential spatial constant T = 15 (paper exact)
constexpr float kDynPanMinBeta = 0.12f;            // inner between-tactor bound before snapping on-tactor
constexpr float kDynPanOnTactorAmount = 0.92f;     // full push >= 0.92 -> steady single-tactor d15

// Step 1 = 7 (1-SIDE, Single-Side Chest Pulse):
//   Pulses ONLY the target chest motor (zero opposite-motor vibration at any deflection), scaling
//   BOTH pulse frequency (2.2 -> 10.0 Hz) and physical intensity (27% d10 -> 100% d15) linearly
//   as the stick moves outward from center.
constexpr uint32_t kSinglePulseOnMs = 55;          // crisp 55 ms LRA tap ON duration
constexpr float kSinglePulseFreqMinHz = 2.2f;      // ~455 ms period (55 ON / 400 OFF) near center
constexpr float kSinglePulseFreqMaxHz = 10.0f;     // 100 ms period (55 ON / 45 OFF) at full rail
constexpr float kSinglePulseAmpMin = 0.27f;        // d10 (27% physical amplitude) near center
constexpr float kSinglePulseAmpMax = 1.00f;        // d15 (100% physical amplitude) at full rail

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
