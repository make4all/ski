// Pure C++17 Ski Guide Control Engine (no Arduino deps — tested natively with clang++).
//
// 5-Step Spoken Setup Mode (Side BtnB to enter/save, Joystick L/R = tabs, U/D or BtnA = pick):
//   Step 1 - Steering Style   (1..7): 1=RABBIT (HaptiX), 2=SWIPE (HaptiX), 3=2-ARM,
//                                     4=PHANTOM (Seiler 2020), 5=DYN-PAN (Eguchi 2022),
//                                     6=RABBIT2 (fast/soft merging rabbit),
//                                     7=1-SIDE (single-side chest pulse: freq + intensity ramp)
//   Step 2 - Stop / E-Stop    (1..2): 1=STICK CLK (2x=Check/Sleep, Front M5=E-Stop)
//                                     2=FRONT M5  (2x=Check/Sleep, Stick Click=E-Stop)
//   Step 3 - E-Stop Behavior  (1..2): 1=BOTH BK ON  (E-Stop button + Blue+Red squeeze, min 1 s buzz)
//                                     2=BOTH BK OFF (E-Stop on dedicated btn only; Blue+Red=Slow)
//                                     (3=LATCH 5S exists in code but is disabled, see kNumEstopModes)
//   Step 4 - Left-Arm Speed   (1..4, Faster = lower arm left_arm_2 ONLY, Slower = upper arm left_arm ONLY):
//                                     1=SPLIT HI/LO (weak d10 lower Faster / strong d15 upper Slower)
//                                     2=2-MTR SPLIT (pure d15 positional pulses: lower Faster / upper Slower)
//                                     3=SPLIT RAMP  (d0->d15 lower Faster / d15->d0 upper Slower)
//                                     4=SPLIT PULSE (accelerando lower Faster / ritardando upper Slower)
//   Step 5 - Fall Detection   (1..6): 1=OFF, 2=IMPACT, 3=FREEFALL, 4=IMP+STILL, 5=SPIN+IMP, 6=VERT DROP
#pragma once

#include <math.h>
#include <stdint.h>
#include <string.h>

#include "ski_config.h"

namespace ski_ctl {

constexpr uint8_t kNumSetupSteps = 5;
constexpr uint8_t kNumSteerModes = 7;
constexpr uint8_t kNumStopButtons = 2;
// LATCH 5S (mode 3) is DISABLED: we are not using it. Setup only offers modes 1-2, a saved or
// configured 3 falls back to 1, and the guide never sends the latched flags. The latch code below
// is kept but unreachable; raise this to 3 to bring it back (also re-check the skier unit).
constexpr uint8_t kNumEstopModes = 2;
constexpr uint8_t kNumSpeedModes = 4;
constexpr uint8_t kNumFallModes = 6;

inline const char* steerLabel(uint8_t m) {
  switch (m) {
    case 1: return "RABBIT";
    case 2: return "SWIPE";
    case 3: return "2-ARM";
    case 4: return "PHANTOM";
    case 5: return "DYN-PAN";
    case 6: return "RABBIT2";
    case 7: return "1-SIDE";
    default: return "RABBIT";
  }
}

inline const char* stopBtnLabel(uint8_t m) {
  return (m == 2) ? "FRONT M5" : "STICK CLK";
}

inline const char* estopModeLabel(uint8_t m) {
  switch (m) {
    case 1: return "BOTH BK: ON";
    case 2: return "BOTH BK: OFF";
    case 3: return "LATCH 5S";
    default: return "BOTH BK: ON";
  }
}

inline const char* speedModeLabel(uint8_t m) {
  switch (m) {
    case 1: return "SPLIT HI/LO";
    case 2: return "2-MTR SPLIT";
    case 3: return "SPLIT RAMP";
    case 4: return "SPLIT PULSE";
    default: return "SPLIT HI/LO";
  }
}

inline const char* fallModeLabel(uint8_t m) {
  switch (m) {
    case 1: return "OFF";
    case 2: return "IMPACT";
    case 3: return "FREEFALL";
    case 4: return "IMP+STILL";
    case 5: return "SPIN+IMP";
    case 6: return "VERT DROP";
    default: return "OFF";
  }
}

enum class SetupAction : uint8_t {
  kNone = 0,
  kStep,
  kChanged,
  kSaved,
  kTimeout,
};

enum class CheckResult : uint8_t {
  kNone = 0,
  kOk,
  kNoLink,
};

struct EngineConfig {
  uint8_t steer_mode = ski_cfg::kDefaultSteerMode;
  uint8_t stop_button = ski_cfg::kDefaultStopButton;
  uint8_t estop_mode = ski_cfg::kDefaultEstopMode;
  uint8_t speed_mode = ski_cfg::kDefaultSpeedMode;
  uint8_t fall_mode = ski_cfg::kDefaultFallMode;
  bool has_left_arm_2 = ski_cfg::kHasLeftArm2;

  bool idle_pulse_enabled = ski_cfg::kIdlePulseEnabled;
  uint8_t idle_pulse_duty = ski_cfg::kDutyWeak;
  uint32_t idle_pulse_on_ms = ski_cfg::kIdlePulseOnMs;
  uint32_t idle_pulse_period_ms = ski_cfg::kIdlePulsePeriodMs;

  uint32_t stop_pulse_on_ms = ski_cfg::kStopPulseOnMs;
  uint32_t stop_pulse_period_ms = ski_cfg::kStopPulsePeriodMs;
  uint32_t stop_hold_ms = ski_cfg::kStopHoldMs;
  uint32_t emergency_hold_ms = ski_cfg::kEmergencyHoldMs;
  uint32_t estop_pulse_on_ms = ski_cfg::kEstopPulseOnMs;
  uint32_t estop_pulse_period_ms = ski_cfg::kEstopPulsePeriodMs;
  uint32_t latched_alarm_ms = ski_cfg::kLatchedAlarmMs;
  uint32_t latched_reset_hold_ms = ski_cfg::kLatchedResetHoldMs;
  uint32_t all_clear_tap_ms = ski_cfg::kAllClearTapMs;
  uint32_t disconnect_buzz_ms = ski_cfg::kDisconnectBuzzMs;
  uint32_t joystick_fault_ms = ski_cfg::kJoystickFaultMs;
  uint32_t double_tap_ms = ski_cfg::kDoubleTapMs;
  uint32_t sweep_step_ms = ski_cfg::kSweepStepMs;
  uint32_t sleep_timeout_ms = ski_cfg::kSleepTimeoutMs;
  uint32_t sleep_disconnected_timeout_ms = ski_cfg::kSleepDisconnectedTimeoutMs;
  uint32_t sleep_prompt_ms = ski_cfg::kSleepPromptMs;
  uint32_t setup_timeout_ms = ski_cfg::kSetupTimeoutMs;

  float rabbit_single_side_amount = ski_cfg::kRabbitSingleSideAmount;
  uint32_t rabbit_tap_on_ms = ski_cfg::kRabbitTapOnMs;
  uint32_t rabbit_gap_ms = ski_cfg::kRabbitGapMs;
  uint32_t rabbit_pause_ms = ski_cfg::kRabbitPauseMs;
  uint8_t rabbit_duty = ski_cfg::kRabbitDuty;

  uint32_t rabbit2_tap_on_ms = ski_cfg::kRabbit2TapOnMs;
  uint32_t rabbit2_gap_ms = ski_cfg::kRabbit2GapMs;
  uint32_t rabbit2_pause_min_ms = ski_cfg::kRabbit2PauseMinMs;
  uint32_t rabbit2_pause_max_ms = ski_cfg::kRabbit2PauseMaxMs;
  float rabbit2_opp_amp_max = ski_cfg::kRabbit2OppAmpMax;
  float rabbit2_opp_amp_min = ski_cfg::kRabbit2OppAmpMin;
  uint8_t rabbit2_duty_low = ski_cfg::kRabbit2DutyLow;
  uint8_t rabbit2_duty_high = ski_cfg::kRabbit2DutyHigh;

  float swipe_single_side_amount = ski_cfg::kSwipeSingleSideAmount;
  uint32_t swipe_dur_min_ms = ski_cfg::kSwipeDurMinMs;
  uint32_t swipe_dur_max_ms = ski_cfg::kSwipeDurMaxMs;
  float swipe_ramp_frac = ski_cfg::kSwipeRampFrac;
  uint32_t swipe_rest_min_ms = ski_cfg::kSwipeRestMinMs;
  uint32_t swipe_rest_max_ms = ski_cfg::kSwipeRestMaxMs;

  uint32_t arm_split_fast_on_ms = ski_cfg::kArmSplitFastOnMs;
  uint32_t arm_split_slow_on_ms = ski_cfg::kArmSplitSlowOnMs;
  uint32_t arm_split_rest_ms = ski_cfg::kArmSplitRestMs;

  uint8_t two_arm_duty = ski_cfg::kTwoArmDuty;
  uint32_t steer_hold_pulse_on_ms = ski_cfg::kSteerHoldPulseOnMs;
  uint32_t steer_hold_pulse_period_ms = ski_cfg::kSteerHoldPulsePeriodMs;
  bool cross_snap = ski_cfg::kCrossSnapEnabled;
  float cross_y_split = ski_cfg::kCrossYSplit;
  float cross_y_hyst = ski_cfg::kCrossYHysteresis;
  float cross_x_split = ski_cfg::kCrossXSplit;
  float cross_x_hyst = ski_cfg::kCrossXHysteresis;
  uint32_t cross_avg_ms = ski_cfg::kCrossAvgMs;

  float spatial_center_max_beta = ski_cfg::kSpatialCenterMaxBeta;
  float phantom_min_intensity = ski_cfg::kPhantomMinIntensity;
  bool phantom_breathing = ski_cfg::kPhantomBreathing;
  uint32_t phantom_breath_period_ms = ski_cfg::kPhantomBreathPeriodMs;
  float phantom_breath_min_scale = ski_cfg::kPhantomBreathMinScale;

  uint32_t dyn_pan_period_ms = ski_cfg::kDynPanPeriodMs;
  uint32_t dyn_pan_ramp_ms = ski_cfg::kDynPanRampMs;
  float dyn_pan_span_deg = ski_cfg::kDynPanSpanDeg;
  float dyn_pan_decay_deg = ski_cfg::kDynPanDecayDeg;
  float dyn_pan_min_beta = ski_cfg::kDynPanMinBeta;
  float dyn_pan_on_tactor_amount = ski_cfg::kDynPanOnTactorAmount;

  uint32_t single_pulse_on_ms = ski_cfg::kSinglePulseOnMs;
  float single_pulse_freq_min_hz = ski_cfg::kSinglePulseFreqMinHz;
  float single_pulse_freq_max_hz = ski_cfg::kSinglePulseFreqMaxHz;
  float single_pulse_amp_min = ski_cfg::kSinglePulseAmpMin;
  float single_pulse_amp_max = ski_cfg::kSinglePulseAmpMax;

  uint32_t speed_hilo_hold_ms = ski_cfg::kSpeedHiloHoldMs;
  uint32_t speed_ramp_step_ms = ski_cfg::kSpeedRampStepMs;
  uint32_t speed_ramp_rest_ms = ski_cfg::kSpeedRampRestMs;

  uint32_t speed_pulse_tap_ms = ski_cfg::kSpeedPulseTapMs;
  uint32_t speed_pulse_gaps_faster[4] = {
      ski_cfg::kSpeedPulseGapsFasterMs[0],
      ski_cfg::kSpeedPulseGapsFasterMs[1],
      ski_cfg::kSpeedPulseGapsFasterMs[2],
      ski_cfg::kSpeedPulseGapsFasterMs[3],
  };
  uint32_t speed_pulse_rest_ms = ski_cfg::kSpeedPulseRestMs;
};

struct StepInput {
  uint32_t now_ms = 0;
  float x = 0.0f;            // [-1, 1], right positive
  float y = 0.0f;            // [-1, 1], up positive
  bool click = false;        // Joystick center click
  bool btn_top = false;      // Back Top (Blue = Faster)
  bool btn_bottom = false;   // Back Bottom (Red = Slower)
  bool btn_a = false;        // Front M5 button
  bool connected = false;    // ESP-NOW link up
  bool joystick_ok = true;   // JoyStick Hat I2C OK
  bool buttons_ok = true;    // Dual Button cable plugged in
  bool remote_latched = false;  // Skier StatusFrame kStatusLatched
};

struct StepOutput {
  uint8_t duty[ski_cfg::kMotorCount] = {};  // 0..15 quantized VibraForge duty per motor
  const char* labels[3] = {nullptr, nullptr, nullptr};
  uint8_t label_count = 0;

  bool just_slept = false;
  bool just_woke = false;
  bool sleep_prompt_just_started = false;
  bool joystick_fault = false;
  bool joystick_fault_just_started = false;
  bool buttons_fault = false;
  bool disconnected_input_alert = false;
  bool estop_just_latched = false;
  bool reset_cleared = false;
  bool reset_refused = false;
  CheckResult check_result = CheckResult::kNone;

  // Inputs as the engine actually used them this step (after the cross-snap layer): telemetry logs
  // these so a vertical speed push is not recorded as a steer. eff_valid is false before step().
  bool eff_valid = false;
  float eff_x = 0.0f;
  float eff_y = 0.0f;
  bool eff_btn_top = false;
  bool eff_btn_bottom = false;

  void addLabel(const char* lbl) {
    if (lbl && label_count < 3) labels[label_count++] = lbl;
  }
  void prependLabel(const char* lbl) {
    if (!lbl) return;
    if (label_count >= 3) label_count = 2;
    for (int i = label_count; i > 0; --i) labels[i] = labels[i - 1];
    labels[0] = lbl;
    label_count++;
  }
  bool hasLabel(const char* lbl) const {
    for (uint8_t i = 0; i < label_count; ++i) {
      if (labels[i] && strcmp(labels[i], lbl) == 0) return true;
    }
    return false;
  }
};

class PlanEngine {
 public:
  explicit PlanEngine(const EngineConfig& cfg = EngineConfig()) : cfg_(cfg) {
    steer_mode_ = clampMode(cfg.steer_mode, kNumSteerModes);
    stop_button_ = clampMode(cfg.stop_button, kNumStopButtons);
    estop_mode_ = clampMode(cfg.estop_mode, kNumEstopModes);
    speed_mode_ = clampMode(cfg.speed_mode, kNumSpeedModes);
    fall_mode_ = clampMode(cfg.fall_mode, kNumFallModes);
  }

  // Active settings
  uint8_t steerMode() const { return steer_mode_; }
  uint8_t stopButton() const { return stop_button_; }
  uint8_t estopMode() const { return estop_mode_; }
  uint8_t speedMode() const { return speed_mode_; }
  uint8_t fallMode() const { return fall_mode_; }
  bool isLatchedEstopMode() const { return estop_mode_ == 3; }
  bool isLatched() const { return estop_latched_; }
  bool isLatchedAlarmActive() const { return estop_latched_ && latched_alarm_active_; }
  bool isSleeping() const { return sleeping_; }
  bool isInSetup() const { return setup_step_ > 0; }
  uint8_t setupStep() const { return setup_step_; }

  // Draft values while in Setup Mode
  uint8_t draftSteer() const { return draft_steer_; }
  uint8_t draftStop() const { return draft_stop_; }
  uint8_t draftEstop() const { return draft_estop_; }
  uint8_t draftSpeed() const { return draft_speed_; }
  uint8_t draftFall() const { return draft_fall_; }

  // Monotonic event counters for ESP-NOW MotorFrame
  uint8_t sleepSeq() const { return sleep_seq_; }
  uint8_t wakeSeq() const { return wake_seq_; }
  uint8_t alarmSeq() const { return alarm_seq_; }
  uint8_t resetSeq() const { return reset_seq_; }

  void enterSetup(uint32_t now_ms) {
    setup_step_ = 1;
    draft_steer_ = steer_mode_;
    draft_stop_ = stop_button_;
    draft_estop_ = estop_mode_;
    draft_speed_ = speed_mode_;
    draft_fall_ = fall_mode_;
    setup_until_ms_ = now_ms + cfg_.setup_timeout_ms;
    setup_btn_a_prev_ = true;  // require fresh press after entering
    setup_joy_prev_ = 0;

    clearActiveCues();
    estop_latched_ = false;
    latched_alarm_active_ = false;
    all_clear_active_ = false;
    sleeping_ = false;
    last_activity_ms_ = now_ms;
    have_activity_ms_ = true;
  }

  SetupAction stepSetup(uint32_t now_ms, float x, float y, bool btn_a, bool btn_b_short) {
    if (setup_step_ == 0) return SetupAction::kNone;

    const bool a_edge = btn_a && !setup_btn_a_prev_;
    setup_btn_a_prev_ = btn_a;

    // 0=none, 1=item+1 (down), -1=item-1 (up), 2=step+1 (right), -2=step-1 (left)
    int8_t joy_cmd = 0;
    if (fabsf(y) >= fabsf(x)) {
      if (y <= -0.55f) joy_cmd = 1;
      else if (y >= 0.55f) joy_cmd = -1;
    } else {
      if (x >= 0.55f) joy_cmd = 2;
      else if (x <= -0.55f) joy_cmd = -2;
    }
    const int8_t joy_edge = (joy_cmd != 0 && setup_joy_prev_ == 0) ? joy_cmd : 0;
    setup_joy_prev_ = joy_cmd;

    if (btn_b_short) {
      steer_mode_ = draft_steer_;
      stop_button_ = draft_stop_;
      estop_mode_ = draft_estop_;
      speed_mode_ = draft_speed_;
      fall_mode_ = draft_fall_;
      setup_step_ = 0;
      last_activity_ms_ = now_ms;
      have_activity_ms_ = true;
      stop_btn_prev_ = false;
      have_last_tap_ = false;
      stop_btn_suppress_ = false;
      clearActiveCues();
      estop_latched_ = false;
      latched_alarm_active_ = false;
      all_clear_active_ = false;
      return SetupAction::kSaved;
    }

    if (joy_edge == 2 || joy_edge == -2) {
      setup_until_ms_ = now_ms + cfg_.setup_timeout_ms;
      const int8_t delta = (joy_edge == 2) ? 1 : -1;
      setup_step_ = wrapMode(setup_step_, delta, kNumSetupSteps);
      return SetupAction::kStep;
    }

    const int8_t item_delta = a_edge ? 1 : ((joy_edge == 1 || joy_edge == -1) ? joy_edge : 0);
    if (item_delta != 0) {
      setup_until_ms_ = now_ms + cfg_.setup_timeout_ms;
      switch (setup_step_) {
        case 1: draft_steer_ = wrapMode(draft_steer_, item_delta, kNumSteerModes); break;
        case 2: draft_stop_ = wrapMode(draft_stop_, item_delta, kNumStopButtons); break;
        case 3: draft_estop_ = wrapMode(draft_estop_, item_delta, kNumEstopModes); break;
        case 4: draft_speed_ = wrapMode(draft_speed_, item_delta, kNumSpeedModes); break;
        default: draft_fall_ = wrapMode(draft_fall_, item_delta, kNumFallModes); break;
      }
      return SetupAction::kChanged;
    }

    if (ticksDiff(now_ms, setup_until_ms_) >= 0) {
      setup_step_ = 0;
      last_activity_ms_ = now_ms;
      have_activity_ms_ = true;
      return SetupAction::kTimeout;
    }

    return SetupAction::kNone;
  }

  // Apply settings from the phone app. The caller has checked the ranges and that both people are
  // stopped; sleep state is left alone.
  void applyModes(uint8_t steer, uint8_t stop, uint8_t estop, uint8_t speed, uint8_t fall) {
    steer_mode_ = clampMode(steer, kNumSteerModes);
    stop_button_ = clampMode(stop, kNumStopButtons);
    estop_mode_ = clampMode(estop, kNumEstopModes);
    speed_mode_ = clampMode(speed, kNumSpeedModes);
    fall_mode_ = clampMode(fall, kNumFallModes);
    stop_btn_prev_ = false;
    have_last_tap_ = false;
    stop_btn_suppress_ = false;
    clearActiveCues();
    estop_latched_ = false;
    latched_alarm_active_ = false;
    all_clear_active_ = false;
  }

  // Guide-side sleep/wake exactly as a confirmed double-click / stick activity would do it
  // (bumps the counters the skier keys its sleep and wake cues on). Used by the demo walkthrough.
  void forceSleep(uint32_t now_ms) {
    if (sleeping_) return;
    clearActiveCues();
    sleep_prompt_active_ = false;
    sleeping_ = true;
    sleep_seq_++;
    last_activity_ms_ = now_ms;
    have_activity_ms_ = true;
  }
  // Treat "now" as fresh activity (cancels any pending idle-sleep prompt).
  void resetIdle(uint32_t now_ms) {
    sleep_prompt_active_ = false;
    last_activity_ms_ = now_ms;
    have_activity_ms_ = true;
  }
  void forceWake(uint32_t now_ms) {
    if (!sleeping_) return;
    sleeping_ = false;
    wake_seq_++;
    last_activity_ms_ = now_ms;
    have_activity_ms_ = true;
  }

  void triggerLowBatteryHaptic(uint32_t now_ms) {
    low_batt_active_ = true;
    low_batt_start_ms_ = now_ms;
  }

  // Silence the 5 s all-motors buzz when the skier presses BOOT on their control unit,
  // while keeping the E-Stop latch active until the guide holds Stop for 1 s to reset.
  // Returns true if an active alarm was silenced.
  bool silenceLatchedAlarm() {
    if (!estop_latched_ || !latched_alarm_active_) return false;
    latched_alarm_active_ = false;
    return true;
  }

  // Sync sleep state when skier long-presses BOOT on the VibraForge Control Unit.
  // Returns true if sleep state actually changed.
  bool setRemoteSleep(bool sleeping, uint32_t now_ms) {
    if (sleeping == sleeping_) return false;
    sleeping_ = sleeping;
    last_activity_ms_ = now_ms;
    have_activity_ms_ = true;
    sleep_prompt_active_ = false;
    if (sleeping_) {
      clearActiveCues();
      estop_latched_ = false;
      latched_alarm_active_ = false;
      all_clear_active_ = false;
    }
    return true;
  }

  StepOutput step(const StepInput& in) {
    StepOutput out;
    const uint32_t now = in.now_ms;

    if (!have_activity_ms_) {
      last_activity_ms_ = now;
      have_activity_ms_ = true;
    }

    float x = in.x;
    float y = in.y;
    bool click = in.click;
    bool btn_top = in.buttons_ok ? in.btn_top : false;
    bool btn_bottom = in.buttons_ok ? in.btn_bottom : false;
    const bool btn_a = in.btn_a;
    out.buttons_fault = !in.buttons_ok;

    // Debounce transient I2C joystick glitches separately from radio link status
    if (in.joystick_ok) {
      joy_bad_active_ = false;
      joystick_fault_ = false;
    } else {
      x = 0.0f;
      y = 0.0f;
      click = false;
      if (!joy_bad_active_) {
        joy_bad_active_ = true;
        joy_bad_since_ms_ = now;
      }
      if (ticksDiff(now, joy_bad_since_ms_) >= static_cast<int32_t>(cfg_.joystick_fault_ms)) {
        if (!joystick_fault_) out.joystick_fault_just_started = true;
        joystick_fault_ = true;
      }
    }
    out.joystick_fault = joystick_fault_;

    // Active Stop / Double-Click Check-Sleep button vs dedicated instant E-Stop button
    const bool stick_is_stop = (stop_button_ == 1);
    const bool stop_btn_raw = stick_is_stop ? click : btn_a;
    const bool dedicated_estop_btn = stick_is_stop ? btn_a : click;
    const bool dedicated_estop_rising = dedicated_estop_btn && !estop_btn_prev_;
    estop_btn_prev_ = dedicated_estop_btn;
    const bool both_back_now = btn_top && btn_bottom;
    const bool both_back_rising = both_back_now && !both_back_prev_;
    both_back_prev_ = both_back_now;

    // Cross-snap input layer under every steering style (see ski_config.h). Runs after the physical
    // both-back E-Stop test so a stick push can never combine with a held Blue/Red into an E-Stop.
    if (cfg_.cross_snap) {
      bool up = false, down = false;
      snapCross(now, x, y, up, down);
      btn_top = btn_top || up;
      btn_bottom = btn_bottom || down;
    } else {
      cross_vertical_ = false;
      avg_valid_ = false;
    }
    out.eff_valid = true;
    out.eff_x = x;
    out.eff_y = y;
    out.eff_btn_top = btn_top;
    out.eff_btn_bottom = btn_bottom;

    const bool stop_rising = stop_btn_raw && !stop_btn_prev_;
    const bool stop_falling = !stop_btn_raw && stop_btn_prev_;
    stop_btn_prev_ = stop_btn_raw;

    bool check_sleep_trigger = false;
    if (!estop_latched_) {
      if (stop_rising) {
        stop_press_start_ms_ = now;
        have_stop_press_ = true;
        if (have_last_tap_ && ticksDiff(now, last_tap_ms_) <= static_cast<int32_t>(cfg_.double_tap_ms)) {
          check_sleep_trigger = true;
          have_last_tap_ = false;
          stop_btn_suppress_ = true;
        } else {
          stop_btn_suppress_ = false;
        }
      } else if (stop_falling) {
        if (!stop_btn_suppress_ && have_stop_press_) {
          const int32_t held_ms = ticksDiff(now, stop_press_start_ms_);
          if (held_ms < 300) {
            last_tap_ms_ = now;
            have_last_tap_ = true;
          } else {
            have_last_tap_ = false;
          }
        }
        have_stop_press_ = false;
        stop_btn_suppress_ = false;
      }
    } else {
      // While latched in LATCH 5S mode, holding the Stop button for 1 s resets the latch.
      if (stop_rising) {
        latch_reset_press_start_ms_ = now;
        latch_reset_holding_ = true;
        latch_reset_handled_ = false;
      } else if (!stop_btn_raw) {
        latch_reset_holding_ = false;
        latch_reset_handled_ = false;
      }
      have_last_tap_ = false;
      have_stop_press_ = false;
      stop_btn_suppress_ = true;
    }

    // Activity tracking & waking from sleep.
    // Any buttons still held when sleep began are ignored until released, so confirming sleep
    // on a button press never wakes the unit back up 45 ms later.
    if (!click) sleep_ignore_click_ = false;
    if (!btn_top) sleep_ignore_top_ = false;
    if (!btn_bottom) sleep_ignore_bottom_ = false;
    if (!btn_a) sleep_ignore_btn_a_ = false;

    const bool cancel_prompt_activity = stick_is_stop
                                            ? hasActivity(x, y, false, btn_top, btn_bottom, btn_a)
                                            : hasActivity(x, y, click, btn_top, btn_bottom, false);
    const bool activity = hasActivity(x, y, click, btn_top, btn_bottom, btn_a);
    const bool wake_activity = hasActivity(x, y, click && !sleep_ignore_click_,
                                           btn_top && !sleep_ignore_top_,
                                           btn_bottom && !sleep_ignore_bottom_,
                                           btn_a && !sleep_ignore_btn_a_);
    if (sleeping_) {
      if (wake_activity) {
        last_activity_ms_ = now;
        sleeping_ = false;
        sleep_ignore_click_ = false;
        sleep_ignore_top_ = false;
        sleep_ignore_bottom_ = false;
        sleep_ignore_btn_a_ = false;
        wake_seq_++;
        out.just_woke = true;
      }
    } else if (activity) {
      last_activity_ms_ = now;
    }
    if (cancel_prompt_activity) {
      sleep_prompt_active_ = false;
    }

    // Track radio link drops
    const bool latch_mode = isLatchedEstopMode();
    if (in.connected) {
      was_connected_ = true;
      disc_buzz_active_ = false;
      disc_alert_active_ = false;
    } else {
      if (was_connected_ && !sleeping_) {
        last_activity_ms_ = now;  // give a fresh full disconnected timeout before auto-sleeping
        if (latch_mode) {
          if (!estop_latched_) {
            latchEmergency(now, false /*link loss: skier alarms on its own*/, out);
          }
        } else {
          disc_buzz_active_ = true;
          disc_until_ms_ = now + cfg_.disconnect_buzz_ms;
        }
        disc_alert_active_ = true;
        disc_alert_until_ms_ = now + cfg_.disconnect_buzz_ms;
      }
      was_connected_ = false;
      sweep_active_ = false;
      low_batt_active_ = false;
      sleep_prompt_active_ = false;
    }

    // In LATCH 5S mode, follow skier's latch (e.g. guide rebooted during outage) after grace window
    if (latch_mode && in.connected && !sleeping_ && in.remote_latched && !estop_latched_) {
      if (!have_last_reset_ || ticksDiff(now, last_reset_ms_) > 1000) {
        latchEmergency(now, false, out);
      }
    }

    // Expire opt-in sleep prompt cleanly (never auto-sleeps!)
    if (sleep_prompt_active_ && ticksDiff(now, sleep_prompt_until_ms_) >= 0) {
      sleep_prompt_active_ = false;
      last_activity_ms_ = now;
    }

    // Double-click Stop button -> confirm sleep (if prompted) or connection check sweep
    if (check_sleep_trigger) {
      stop_latched_active_ = false;
      stop_start_active_ = false;
      clearSpeedLatch();
      resetArmPattern();
      if (sleep_prompt_active_) {
        sleep_prompt_active_ = false;
        clearActiveCues();
        sleeping_ = true;
        sleep_ignore_click_ = click;
        sleep_ignore_top_ = btn_top;
        sleep_ignore_bottom_ = btn_bottom;
        sleep_ignore_btn_a_ = btn_a;
        sleep_seq_++;
        out.just_slept = true;
        out.addLabel("SLEEP");
        return out;
      } else if (in.connected) {
        out.check_result = CheckResult::kOk;
        sweep_active_ = true;
        sweep_start_ms_ = now;
      } else {
        out.check_result = CheckResult::kNoLink;
        sweep_active_ = false;
      }
    }

    // Check active timers
    if (emerg_active_ && ticksDiff(now, emerg_until_ms_) >= 0) emerg_active_ = false;
    if (disc_buzz_active_ && ticksDiff(now, disc_until_ms_) >= 0) disc_buzz_active_ = false;
    if (disc_alert_active_ && ticksDiff(now, disc_alert_until_ms_) >= 0) disc_alert_active_ = false;
    if (latched_alarm_active_ && ticksDiff(now, latched_alarm_until_ms_) >= 0) latched_alarm_active_ = false;
    if (all_clear_active_ && ticksDiff(now, all_clear_start_ms_) >= static_cast<int32_t>(3 * cfg_.all_clear_tap_ms)) {
      all_clear_active_ = false;
    }

    const uint8_t sweep_slots = cfg_.has_left_arm_2 ? 5 : 4;
    if (sweep_active_ &&
        (cfg_.sweep_step_ms == 0 ||
         ticksDiff(now, sweep_start_ms_) >= static_cast<int32_t>(sweep_slots * cfg_.sweep_step_ms))) {
      sweep_active_ = false;
    }

    // Idle sleep:
    //   sleep_prompt_ms == 0 (default): direct auto-sleep after sleep_timeout_ms (connected) or
    //     sleep_disconnected_timeout_ms (disconnected), so chairlift/lodge idle shuts off Wi-Fi.
    //   sleep_prompt_ms > 0 (legacy opt-in): suggest sleep only when connected (never storms
    //     while disconnected, since line 525 clears sleep_prompt_active_ when !in.connected).
    if (!sleeping_ && !estop_latched_ && !emerg_active_ && !sweep_active_ && !all_clear_active_) {
      if (cfg_.sleep_prompt_ms == 0) {
        const uint32_t timeout_ms =
            in.connected ? cfg_.sleep_timeout_ms : cfg_.sleep_disconnected_timeout_ms;
        if (timeout_ms > 0 &&
            ticksDiff(now, last_activity_ms_) >= static_cast<int32_t>(timeout_ms)) {
          sleep_prompt_active_ = false;
          clearActiveCues();
          sleeping_ = true;
          sleep_ignore_click_ = click;
          sleep_ignore_top_ = btn_top;
          sleep_ignore_bottom_ = btn_bottom;
          sleep_ignore_btn_a_ = btn_a;
          sleep_seq_++;
          out.just_slept = true;
          out.addLabel("SLEEP");
          return out;
        }
      } else if (in.connected && !sleep_prompt_active_ && !disc_buzz_active_ &&
                 cfg_.sleep_timeout_ms > 0 &&
                 ticksDiff(now, last_activity_ms_) >= static_cast<int32_t>(cfg_.sleep_timeout_ms)) {
        sleep_prompt_active_ = true;
        sleep_prompt_until_ms_ = now + cfg_.sleep_prompt_ms;
        out.sleep_prompt_just_started = true;
      }
    }

    if (sleeping_) {
      out.addLabel("SLEEP");
      return out;
    }

    // 1. Highest priority in non-latched mode: link lost (keep on-wire duty 0 so a one-way
    //    return hiccup never blasts a spurious d15 spike to the skier; the skier's own 350 ms
    //    watchdog handles skier-side link-loss buzzing on a real dropout).
    if (disc_buzz_active_) {
      out.addLabel("LINK LOST!");
      return out;
    }

    // 2. Latched E-Stop mode (Step 3 == 3: Bingjian Plan 1 latched safety behavior)
    if (latch_mode) {
      const bool button_trigger = dedicated_estop_rising || both_back_rising || out.joystick_fault_just_started;
      if (button_trigger) {
        latchEmergency(now, true /*count emergency -> restarts 5 s alarm*/, out);
      }

      // Check 1 s Stop-button hold to reset latch
      if (estop_latched_ && latch_reset_holding_ && !latch_reset_handled_ &&
          ticksDiff(now, latch_reset_press_start_ms_) >= static_cast<int32_t>(cfg_.latched_reset_hold_ms)) {
        latch_reset_handled_ = true;
        if (!in.connected || dedicated_estop_btn) {
          // STOP-7: refuse reset while link down or E-Stop button held
          out.reset_refused = true;
        } else {
          estop_latched_ = false;
          latched_alarm_active_ = false;
          reset_seq_++;
          last_reset_ms_ = now;
          have_last_reset_ = true;
          all_clear_active_ = true;
          all_clear_start_ms_ = now;
          out.reset_cleared = true;
        }
      }

      if (estop_latched_) {
        clearActiveCues();
        if (latched_alarm_active_) {
          const uint32_t el = static_cast<uint32_t>(ticksDiff(now, latched_alarm_start_ms_));
          ski_cfg::applyEmergencySiren(out.duty, el, cfg_.has_left_arm_2);
          out.addLabel("E-STOP 5S");
        } else {
          out.addLabel("LATCHED");
        }
        if (!in.connected) out.addLabel("NO LINK");
        if (joystick_fault_) out.prependLabel("STICK FAULT");
        return out;
      }
    }

    if (!in.connected) {
      if (activity && out.check_result != CheckResult::kNoLink && !disc_alert_active_) {
        out.disconnected_input_alert = true;
        disc_alert_active_ = true;
        disc_alert_until_ms_ = now + cfg_.disconnect_buzz_ms;
      }
      out.addLabel("NO LINK");
      return out;
    }

    // 2b. E-Stop, no latch (Step 3 == 1: Both Back ON, or Step 3 == 2: Both Back OFF).
    //     Fires on press and buzzes until release, but for at least emergency_hold_ms (default 1 s).
    if (!latch_mode) {
      const bool back_estop_enabled = (estop_mode_ == 1);
      const bool emerg_trigger = dedicated_estop_btn || (back_estop_enabled && both_back_now);
      if ((emerg_trigger || out.joystick_fault_just_started) && cfg_.emergency_hold_ms > 0) {
        emerg_active_ = true;
        emerg_until_ms_ = now + cfg_.emergency_hold_ms;
        emerg_both_arms_ = (steer_mode_ == 3);
      }
      if (emerg_trigger || joystick_fault_ || emerg_active_) {
        const bool keep_min_buzz = emerg_active_;
        const bool was_pulsing = emerg_pulsing_;
        const uint32_t start_ms = was_pulsing ? emerg_start_ms_ : now;
        clearActiveCues();
        emerg_active_ = keep_min_buzz;  // clearActiveCues() would otherwise cancel the minimum buzz
        emerg_pulsing_ = true;
        emerg_start_ms_ = start_ms;
        const bool both_arms =
            (emerg_trigger || joystick_fault_) ? (steer_mode_ == 3) : emerg_both_arms_;
        const uint32_t el = static_cast<uint32_t>(ticksDiff(now, emerg_start_ms_));
        const uint8_t d =
            pulseOn(el, cfg_.estop_pulse_on_ms, cfg_.estop_pulse_period_ms) ? ski_cfg::kDutyStrong : 0;
        out.duty[ski_cfg::kRightArm] = d;
        if (both_arms) {
          out.duty[ski_cfg::kLeftArm] = d;
          if (cfg_.has_left_arm_2) out.duty[ski_cfg::kLeftArm2] = d;
        }
        if (joystick_fault_) out.addLabel("STICK FAULT");
        out.addLabel("E-STOP");
        return out;
      }
      emerg_pulsing_ = false;
    }

    // 3. Normal controls (Joystick = Steering ONLY; Back Top = Faster, Back Bot = Slower ALWAYS)
    bool non_emerg_stop = false;
    bool left_arm_claimed = false;
    const bool stop_btn_hold = stop_btn_raw && !stop_btn_suppress_;
    const bool joy_left_now = (x <= -kSteerDeadzone);
    const bool joy_left_rising = joy_left_now && !joy_left_prev_;
    joy_left_prev_ = joy_left_now;

    // 3a. Steering Style (1=RABBIT, 2=SWIPE, 3=2-ARM, 4=PHANTOM, 5=DYN-PAN, 6=RABBIT2, 7=1-SIDE)
    if (steer_mode_ == 3) {
      float s = 0.0f, amount = 0.0f;
      if (!computeSteer(x, s, amount)) {
        resetPattern();
      } else {
        const bool go_left = (s < 0.0f);
        const uint8_t dir_key = go_left ? 31 : 32;
        const uint32_t el = advancePattern(now, dir_key, cfg_.steer_hold_pulse_period_ms);
        const bool on = pulseOn(el, cfg_.steer_hold_pulse_on_ms, cfg_.steer_hold_pulse_period_ms);
        const uint8_t arm_duty = (amount >= 0.50f) ? cfg_.two_arm_duty : ski_cfg::kDutyWeak;
        if (go_left) {
          const uint8_t target =
              (speed_mode_ == 2 && cfg_.has_left_arm_2) ? ski_cfg::kLeftArm2 : ski_cfg::kLeftArm;
          if (on) out.duty[target] = arm_duty;
          left_arm_claimed = true;
          out.addLabel((amount >= 0.50f) ? "LEFT" : "GENTLE L");
          if (joy_left_rising && !(btn_top || btn_bottom)) {
            clearSpeedLatch();
            resetArmPattern();
          }
        } else {
          if (on) out.duty[ski_cfg::kRightArm] = arm_duty;
          out.addLabel((amount >= 0.50f) ? "RIGHT" : "GENTLE R");
        }
      }
    } else if (steer_mode_ == 1) {
      const char* lbl = applyRabbitHop(out.duty, x, now, false);
      if (lbl) out.addLabel(lbl);
    } else if (steer_mode_ == 2) {
      const char* lbl = applyMotionSwipe(out.duty, x, now);
      if (lbl) out.addLabel(lbl);
    } else if (steer_mode_ == 4) {
      const char* lbl = applyPhantomPan(out.duty, x, now);
      if (lbl) out.addLabel(lbl);
    } else if (steer_mode_ == 5) {
      const char* lbl = applyDynamicPan(out.duty, x, now);
      if (lbl) out.addLabel(lbl);
    } else if (steer_mode_ == 6) {
      const char* lbl = applyRabbitHop(out.duty, x, now, true);
      if (lbl) out.addLabel(lbl);
    } else {
      const char* lbl = applySingleSidePulse(out.duty, x, now);
      if (lbl) out.addLabel(lbl);
    }

    // Chest double-tap all-clear (450 ms after LATCH 5S reset) overrides chest motors cleanly
    if (all_clear_active_) {
      const uint32_t t = now - all_clear_start_ms_;
      const uint8_t d = (t < cfg_.all_clear_tap_ms || t >= 2 * cfg_.all_clear_tap_ms)
                            ? ski_cfg::kDutyRabbitLow
                            : ski_cfg::kDutyOff;
      out.duty[ski_cfg::kChestLeft] = d;
      out.duty[ski_cfg::kChestRight] = d;
      out.prependLabel("ALL CLEAR");
    }

    // 3b. Unified Back Speed triggers + Chosen Stop button across all steering modes
    if (stop_rising && !stop_btn_suppress_ && cfg_.stop_hold_ms > 0) {
      stop_latched_active_ = true;
      stop_until_ms_ = now + cfg_.stop_hold_ms;
    }
    if (btn_top) {
      stop_latched_active_ = false;  // Faster cancels tap-latched Stop immediately
    }
    if (stop_latched_active_ && ticksDiff(now, stop_until_ms_) >= 0) {
      stop_latched_active_ = false;
    }

    if (speed_latch_active_ && ticksDiff(now, speed_latch_until_ms_) >= 0) {
      clearSpeedLatch();
    }

    // 0=none, 1=Faster (Blue), 2=Slower (Red; Red wins over Blue when Both Back E-Stop is OFF)
    const uint8_t held_speed_dir = (btn_bottom || btn_top) ? (btn_bottom ? 2 : 1) : 0;
    const bool speed_btn_rising = (held_speed_dir != 0 && held_speed_dir != speed_btn_prev_);
    speed_btn_prev_ = held_speed_dir;

    if (stop_btn_hold || stop_latched_active_) {
      resetArmPattern();
      clearSpeedLatch();
      non_emerg_stop = true;
    } else if (held_speed_dir != 0 || speed_latch_active_) {
      const bool held_speed = (held_speed_dir != 0);
      const uint8_t dir_tag = held_speed ? held_speed_dir : speed_latch_dir_;
      const bool faster = (dir_tag == 1);
      if (speed_btn_rising) resetArmPattern();

      // Clear any 2-ARM Turn Left on left arm so speed cue plays cleanly (right_arm stays active)
      out.duty[ski_cfg::kLeftArm] = 0;
      out.duty[ski_cfg::kLeftArm2] = 0;

      if (speed_mode_ == 2 || speed_mode_ == 3 || speed_mode_ == 4) {
        SeqTiming seq;
        if (speed_mode_ == 2) {
          seq = applyArmSpeedSplit(out.duty, faster, now);
        } else if (speed_mode_ == 3) {
          seq = applyArmSpeedRamp(out.duty, faster, now);
        } else {
          seq = applyArmSpeedPulse(out.duty, faster, now);
        }

        if (speed_btn_rising) {
          // Faster plays 2 complete sequences on tap; Slower plays 1 complete sequence on tap
          speed_latch_active_ = true;
          speed_latch_dir_ = dir_tag;
          speed_latch_until_ms_ =
              arm_pattern_start_ms_ + (faster ? (seq.cycle_ms + seq.seq_len_ms) : seq.seq_len_ms);
        } else if (held_speed && !speed_latch_active_) {
          // Still holding past tap latch: finish current active phrase cleanly on release
          if (seq.in_active_phrase) {
            speed_latch_active_ = true;
            speed_latch_dir_ = dir_tag;
            speed_latch_until_ms_ = seq.seq_end_ms;
          }
        }
      } else {
        // Speed Mode 1: SPLIT HI/LO (Faster = 2 weak d10 pulses on lower arm; Slower = solid d15 on upper arm)
        const uint8_t target_m = speedTargetMotor(faster);
        if (speed_btn_rising) {
          arm_pattern_active_ = true;
          arm_pattern_start_ms_ = now;
          arm_pattern_dir_ = dir_tag;
          if (cfg_.speed_hilo_hold_ms > 0) {
            speed_latch_active_ = true;
            speed_latch_dir_ = dir_tag;
            speed_latch_until_ms_ = now + (faster ? 520 : cfg_.speed_hilo_hold_ms);
          }
        }
        if (faster && arm_pattern_active_) {
          const int32_t el = ticksDiff(now, arm_pattern_start_ms_);
          out.duty[target_m] = (el >= 200 && el < 320) ? 0 : ski_cfg::kDutyWeak;
        } else {
          out.duty[target_m] = faster ? ski_cfg::kDutyWeak : ski_cfg::kDutyStrong;
        }
      }
      left_arm_claimed = true;
      out.addLabel(faster ? "FASTER" : "SLOWER");
    } else {
      resetArmPattern();
      clearSpeedLatch();
    }

    // Apply Non-Emergency Stop steady 2.5 Hz pulse on BOTH left-arm motors (upper left_arm + lower left_arm_2)
    if (non_emerg_stop) {
      if (!stop_start_active_) {
        stop_start_active_ = true;
        stop_start_ms_ = now;
      }
      const uint32_t el = now - stop_start_ms_;
      const uint8_t stop_d =
          pulseOn(el, cfg_.stop_pulse_on_ms, cfg_.stop_pulse_period_ms) ? ski_cfg::kDutyStrong : 0;
      out.duty[ski_cfg::kLeftArm] = stop_d;
      out.duty[ski_cfg::kLeftArm2] = cfg_.has_left_arm_2 ? stop_d : 0;
      left_arm_claimed = true;
      out.prependLabel("STOP");
    } else {
      stop_start_active_ = false;
    }

    // Any active input immediately cancels check sweep or low-battery haptic
    if (out.label_count > 0) {
      sweep_active_ = false;
      low_batt_active_ = false;
    } else if (sweep_active_) {
      low_batt_active_ = false;
      const uint32_t idx = (now - sweep_start_ms_) / cfg_.sweep_step_ms;
      const uint8_t slot = sweepSlotAt(idx);
      if (slot < ski_cfg::kMotorCount) {
        out.duty[slot] = ski_cfg::kDutyMedium;
        left_arm_claimed = true;
        out.addLabel("CHECK OK");
      }
    } else if (low_batt_active_) {
      // Left arm: strong (d15) -> medium (d13) -> weak (d10), repeated 3x
      const uint32_t pass_ms = 3 * ski_cfg::kLowBattStepMs;
      const uint32_t cycle_ms = pass_ms + ski_cfg::kLowBattGapMs;
      const uint32_t total_ms = (ski_cfg::kLowBattRepeats - 1) * cycle_ms + pass_ms;
      const int32_t el = ticksDiff(now, low_batt_start_ms_);
      if (el < 0 || static_cast<uint32_t>(el) >= total_ms) {
        low_batt_active_ = false;
      } else {
        const uint32_t in_cycle = static_cast<uint32_t>(el) % cycle_ms;
        out.duty[ski_cfg::kLeftArm2] = 0;
        if (in_cycle < pass_ms) {
          static constexpr uint8_t kLevels[3] = {
              ski_cfg::kDutyStrong, ski_cfg::kDutyMedium, ski_cfg::kDutyWeak};
          out.duty[ski_cfg::kLeftArm] = kLevels[in_cycle / ski_cfg::kLowBattStepMs];
        }
        left_arm_claimed = true;
        out.addLabel("LOW BATT");
      }
    }

    // Optional idle pulse on left_arm when nothing else is active
    if (!left_arm_claimed && cfg_.idle_pulse_enabled) {
      if (pulseOn(now, cfg_.idle_pulse_on_ms, cfg_.idle_pulse_period_ms)) {
        out.duty[ski_cfg::kLeftArm] = cfg_.idle_pulse_duty;
      }
      if (out.label_count == 0) out.addLabel("IDLE PULSE");
    }

    if (joystick_fault_) {
      out.prependLabel("STICK FAULT");
    } else if (out.buttons_fault && out.label_count == 0) {
      out.addLabel("BTN FAULT");
    } else if (out.label_count == 0) {
      out.addLabel("READY");
    }

    return out;
  }

 private:
  static constexpr float kHalfPi = 1.57079632679f;
  static constexpr float kPi = 3.14159265359f;
  static constexpr float kSteerDeadzone = ski_cfg::kSteerDeadzone;
  static constexpr float kSharpThreshold = 0.65f;

  // Quarter-sine attack / sustain / decay envelope for Tactile Brush pulses, sampled at discrete
  // bin midpoint (tau_ms + 2.5 ms) so t = 0 ms has immediate non-zero onset at 200 Hz.
  static float swipeEnvelope(uint32_t tau_ms, uint32_t dur_ms, float ramp_frac) {
    if (dur_ms == 0 || tau_ms >= dur_ms) return 0.0f;
    const float d = static_cast<float>(dur_ms);
    float rf = ramp_frac;
    if (rf < 0.0f) rf = 0.0f;
    if (rf > 0.5f) rf = 0.5f;
    const float r = rf * d;
    if (r < 1.0f) return 1.0f;
    float t = static_cast<float>(tau_ms) + 2.5f;
    if (t > d - 2.5f && d > 5.0f) t = d - 2.5f;
    if (t < r) {
      return sinf(kHalfPi * (t / r));
    }
    if (t > d - r) {
      const float rem = d - t;
      return (rem > 0.0f) ? sinf(kHalfPi * (rem / r)) : 0.0f;
    }
    return 1.0f;
  }

  struct SeqTiming {
    bool in_active_phrase = false;
    uint32_t seq_end_ms = 0;
    uint32_t seq_len_ms = 0;
    uint32_t cycle_ms = 0;
  };

  static int32_t ticksDiff(uint32_t a, uint32_t b) {
    return static_cast<int32_t>(a - b);
  }

  static bool pulseOn(uint32_t elapsed_ms, uint32_t on_ms, uint32_t period_ms) {
    if (period_ms == 0) return true;
    return (elapsed_ms % period_ms) < on_ms;
  }

  static uint8_t clampMode(uint8_t val, uint8_t max_val) {
    return (val >= 1 && val <= max_val) ? val : 1;
  }

  static uint8_t wrapMode(uint8_t cur, int8_t delta, uint8_t max_val) {
    int v = static_cast<int>(cur) - 1 + delta;
    while (v < 0) v += max_val;
    return static_cast<uint8_t>((v % max_val) + 1);
  }

  static bool hasActivity(float x, float y, bool click, bool btn_top, bool btn_bottom, bool btn_a) {
    return fabsf(x) >= kSteerDeadzone || fabsf(y) >= kSteerDeadzone ||
           click || btn_top || btn_bottom || btn_a;
  }

  uint8_t sweepSlotAt(uint32_t idx) const {
    if (cfg_.has_left_arm_2) {
      return (idx < ski_cfg::kMotorCount) ? static_cast<uint8_t>(idx) : ski_cfg::kMotorCount;
    }
    static constexpr uint8_t kFourSlots[4] = {
        ski_cfg::kChestLeft, ski_cfg::kChestRight, ski_cfg::kLeftArm, ski_cfg::kRightArm};
    return (idx < 4) ? kFourSlots[idx] : ski_cfg::kMotorCount;
  }

  void latchEmergency(uint32_t now_ms, bool increment_alarm_seq, StepOutput& out) {
    estop_latched_ = true;
    latched_alarm_active_ = true;
    latched_alarm_start_ms_ = now_ms;
    latched_alarm_until_ms_ = now_ms + cfg_.latched_alarm_ms;
    all_clear_active_ = false;
    if (increment_alarm_seq) alarm_seq_++;
    out.estop_just_latched = true;
  }

  void resetPattern() {
    pattern_active_ = false;
    pattern_dir_ = 0;
    rabbit_latched_n_ = 0;
    swipe_latched_dur_ms_ = 0;
    swipe_latched_rest_ms_ = 0;
  }

  void resetArmPattern() {
    arm_pattern_active_ = false;
    arm_pattern_dir_ = 0;
  }

  void clearSpeedLatch() {
    speed_latch_active_ = false;
    speed_latch_dir_ = 0;
  }

  void clearActiveCues() {
    emerg_active_ = false;
    emerg_pulsing_ = false;
    stop_start_active_ = false;
    stop_latched_active_ = false;
    sweep_active_ = false;
    low_batt_active_ = false;
    sleep_prompt_active_ = false;
    resetPattern();
    resetArmPattern();
    clearSpeedLatch();
    speed_btn_prev_ = 0;
    joy_left_prev_ = false;
  }

  uint32_t advancePattern(uint32_t now_ms, uint8_t dir_key, uint32_t cycle_ms) {
    if (!pattern_active_ || pattern_dir_ != dir_key) {
      pattern_active_ = true;
      pattern_start_ms_ = now_ms;
      pattern_dir_ = dir_key;
      return 0;
    }
    const int32_t el = ticksDiff(now_ms, pattern_start_ms_);
    if (el < 0 || static_cast<uint32_t>(el) >= cycle_ms) {
      pattern_start_ms_ = now_ms;
      return 0;
    }
    return static_cast<uint32_t>(el);
  }

  // Cross-snap FIRST, then running average:
  //   1. Snap raw (x, y) onto the cross axes:
  //      - raw radius < kSteerDeadzone -> centred (0, 0), and immediately clear the running average
  //        so letting go of the stick stops output on the very first frame.
  //      - raw |y| > cross_y_split (with hysteresis) -> speed push (0, y); x snaps to 0 BEFORE averaging
  //        so sideways drift during a speed push never charges avg_x_.
  //      - otherwise -> steering band (x, 0); y snaps to 0 and |x| < cross_x_split (with hysteresis)
  //        snaps x to 0 BEFORE averaging so sub-threshold wobble never pre-charges avg_x_.
  //   2. Smooth the snapped (sx, sy) with the time-based EMA (cross_avg_ms; 0 = raw).
  //   3. Emit FASTER/SLOWER only once smoothed |avg_y_| >= 0.5 * cross_y_split (rejecting single-frame
  //      droop blips), or emit smoothed steering avg_x_ once |avg_x_| >= kSteerDeadzone.
  void snapCross(uint32_t now, float& x, float& y, bool& up, bool& down) {
    const float raw_r = sqrtf(x * x + y * y);
    if (raw_r < kSteerDeadzone) {  // centred: clear hysteresis & average immediately
      cross_vertical_ = false;
      cross_horizontal_ = false;
      avg_x_ = 0.0f;
      avg_y_ = 0.0f;
      avg_ms_ = now;
      avg_valid_ = true;
      x = 0.0f;
      y = 0.0f;
      return;
    }

    const float ax = fabsf(x);
    const float ay = fabsf(y);
    float sx = 0.0f;
    float sy = 0.0f;

    cross_vertical_ = cross_vertical_ ? (ay > cfg_.cross_y_split - cfg_.cross_y_hyst)
                                      : (ay > cfg_.cross_y_split);
    if (cross_vertical_) {  // speed push: x snaps to 0 before averaging
      cross_horizontal_ = false;
      sx = 0.0f;
      sy = y;
    } else {  // steering band: y snaps to 0, and small |x| snaps to 0 before averaging
      sy = 0.0f;
      cross_horizontal_ = cross_horizontal_ ? (ax >= cfg_.cross_x_split - cfg_.cross_x_hyst)
                                            : (ax >= cfg_.cross_x_split);
      sx = cross_horizontal_ ? x : 0.0f;
    }

    const uint32_t dt = now - avg_ms_;
    if (cfg_.cross_avg_ms == 0 || !avg_valid_ || dt > 500) {
      avg_x_ = sx;
      avg_y_ = sy;
    } else if (dt > 0) {
      const float a = 1.0f - expf(-static_cast<float>(dt) / static_cast<float>(cfg_.cross_avg_ms));
      avg_x_ += a * (sx - avg_x_);
      avg_y_ += a * (sy - avg_y_);
    }
    avg_ms_ = now;
    avg_valid_ = true;

    //avg_y_ = (avg_y_ < 0) ? (-1 * avg_y_ * avg_y_) : avg_y_ * avg_y_;
    //avg_x_ = (avg_x_ < 0) ? (-1 * avg_x_ * avg_x_) : avg_x_ * avg_x_;
      
    const float y_fire = 0.5f * cfg_.cross_y_split;
    if (cross_vertical_ && fabsf(avg_y_) >= y_fire) {
      if (avg_y_ > 0.0f) up = true; else down = true;
      x = 0.0f;
      y = 0.0f;
      return;
    }
    y = 0.0f;
    x = (fabsf(avg_x_) >= kSteerDeadzone) ? avg_x_ : 0.0f;
  }

  // 1D horizontal steering vector (droop handled upstream by snapCross()):
  //   - Requires |x| >= kSteerDeadzone (0.20) so centred/vertical pushes never fire chest motors.
  //   - Maps |x| in [kSteerDeadzone..1.0] linearly to amount in (0..1], with s = +-amount.
  bool computeSteer(float x, float& s, float& amount) const {
    if (x < -1.0f) x = -1.0f;
    if (x > 1.0f) x = 1.0f;
    const float ax = fabsf(x);
    if (ax < kSteerDeadzone) return false;
    amount = (ax - kSteerDeadzone) / (1.0f - kSteerDeadzone);
    if (amount <= 0.0f) return false;
    if (amount > 1.0f) amount = 1.0f;
    s = (x < 0.0f) ? -amount : amount;
    return true;
  }

  // Paper 1 — HaptiX Cutaneous Rabbit (Pascher et al., CHI EA 2023, arXiv:2303.16805 — Option A):
  //   - variant2=false (Step 1 = 1 RABBIT):  40 ms ON / 40 ms gap (80 ms SOA), uniform full d15 (100%):
  //     partial 1+1 / 2+2 cross-chest hop, full rail pure target-side 3-tap burst.
  //   - variant2=true  (Step 1 = 6 RABBIT2, Fast Rabbit Hop): 25 ms ON / 10 ms gap (35 ms SOA):
  //     opposite side fires at most 1 short lead tap that FADES DOWN (35% d11 -> 16% d8 -> 0%) as you
  //     push further toward the target side, while target side grows stronger, denser, and faster
  //     (1 tap -> 2 rapid taps [1+2] -> 3 rapid target-only taps, with pause shrinking 160 -> 80 ms).
  const char* applyRabbitHop(uint8_t duty[ski_cfg::kMotorCount], float x, uint32_t now_ms,
                             bool variant2) {
    float s = 0.0f, amount = 0.0f;
    if (!computeSteer(x, s, amount)) {
      resetPattern();
      return nullptr;
    }

    const uint32_t tap_on_ms = variant2 ? cfg_.rabbit2_tap_on_ms : cfg_.rabbit_tap_on_ms;
    const uint32_t gap_ms = variant2 ? cfg_.rabbit2_gap_ms : cfg_.rabbit_gap_ms;
    const uint32_t step_ms = (tap_on_ms + gap_ms > 0) ? (tap_on_ms + gap_ms) : 1;
    const uint32_t p2_min = cfg_.rabbit2_pause_min_ms;
    const uint32_t p2_max = (cfg_.rabbit2_pause_max_ms >= p2_min) ? cfg_.rabbit2_pause_max_ms : p2_min;
    const uint32_t want_pause =
        variant2 ? static_cast<uint32_t>(
                       lroundf(static_cast<float>(p2_max) - static_cast<float>(p2_max - p2_min) * amount))
                 : cfg_.rabbit_pause_ms;

    const bool going_left = (s < 0.0f);
    const uint8_t target_m = going_left ? ski_cfg::kChestLeft : ski_cfg::kChestRight;
    const uint8_t start_m = going_left ? ski_cfg::kChestRight : ski_cfg::kChestLeft;
    const float single_thresh =
        (cfg_.rabbit_single_side_amount > 0.2f && cfg_.rabbit_single_side_amount <= 1.0f)
            ? cfg_.rabbit_single_side_amount
            : 0.85f;

    if (amount >= single_thresh) {
      // Option A hard rail: pure 3-tap burst on target chest motor ONLY (zero opposite-side buzz).
      constexpr uint32_t kSharpTaps = 3;
      const uint8_t dir_key = variant2 ? (going_left ? 63 : 64) : (going_left ? 13 : 14);
      const uint32_t cycle_ms = kSharpTaps * step_ms + want_pause;
      const uint32_t elapsed = advancePattern(now_ms, dir_key, cycle_ms);
      rabbit_latched_n_ = 0;

      const uint32_t step_idx = elapsed / step_ms;
      const uint32_t step_offset = elapsed % step_ms;
      if (step_idx < kSharpTaps && step_offset < tap_on_ms) {
        uint8_t tap_d = cfg_.rabbit_duty;
        if (variant2) {
          const float frac = static_cast<float>(step_idx) / static_cast<float>(kSharpTaps - 1);
          const float d_lo = static_cast<float>(cfg_.rabbit2_duty_low);
          const float d_hi = static_cast<float>(cfg_.rabbit2_duty_high);
          const long d = lroundf(d_lo + (d_hi - d_lo) * frac);
          tap_d = (d <= 0) ? 0 : ((d >= 15) ? 15 : static_cast<uint8_t>(d));
        }
        duty[target_m] = tap_d;
      }
      return going_left ? "SHARP L" : "SHARP R";
    }

    // Partial deflection:
    //   - RABBIT  (variant2=false): 1+1 (gentle) or 2+2 (medium) cross-chest hop, uniform d15.
    //   - RABBIT2 (variant2=true):  1+1 (gentle) or 1+2 (medium) asymmetric hop — opposite side fires
    //     at most 1 tap fading weaker with norm, while target side gets stronger & faster!
    const float norm = amount / single_thresh;
    const uint8_t want_n = (norm >= 0.45f) ? 2 : 1;
    const uint8_t dir_key = variant2 ? (going_left ? 61 : 62) : (going_left ? 11 : 12);

    uint32_t elapsed = 0;
    if (!pattern_active_ || pattern_dir_ != dir_key || rabbit_latched_n_ == 0) {
      pattern_active_ = true;
      pattern_dir_ = dir_key;
      pattern_start_ms_ = now_ms;
      rabbit_latched_n_ = want_n;
      rabbit_latched_pause_ms_ = want_pause;
    } else {
      const uint32_t opp_taps_cur = variant2 ? 1U : rabbit_latched_n_;
      const uint32_t cur_cycle = (opp_taps_cur + rabbit_latched_n_) * step_ms + rabbit_latched_pause_ms_;
      const int32_t el = ticksDiff(now_ms, pattern_start_ms_);
      if (el < 0 || static_cast<uint32_t>(el) >= cur_cycle) {
        pattern_start_ms_ = now_ms;
        rabbit_latched_n_ = want_n;
        rabbit_latched_pause_ms_ = want_pause;
        elapsed = 0;
      } else {
        elapsed = static_cast<uint32_t>(el);
        if (want_n > rabbit_latched_n_ && (elapsed / step_ms) < (opp_taps_cur + rabbit_latched_n_)) {
          rabbit_latched_n_ = want_n;
        }
        if (want_pause < rabbit_latched_pause_ms_) {
          rabbit_latched_pause_ms_ = want_pause;
        }
      }
    }

    const uint8_t n = rabbit_latched_n_;
    const uint32_t opp_taps = variant2 ? 1U : n;
    const uint32_t total_taps = opp_taps + n;
    const uint32_t step_idx = elapsed / step_ms;
    const uint32_t step_offset = elapsed % step_ms;
    if (step_idx < total_taps && step_offset < tap_on_ms) {
      const bool is_opp = (step_idx < opp_taps);
      const uint8_t m = is_opp ? start_m : target_m;
      uint8_t tap_d = cfg_.rabbit_duty;
      if (variant2) {
        if (is_opp) {
          // Opposite chest fades weaker as you push further toward the target side (35% -> 16%)
          const float opp_hi = cfg_.rabbit2_opp_amp_max;
          const float opp_lo = (cfg_.rabbit2_opp_amp_min <= opp_hi) ? cfg_.rabbit2_opp_amp_min : opp_hi;
          const float opp_amp = opp_hi - (opp_hi - opp_lo) * norm;
          tap_d = ski_cfg::pctToDuty(opp_amp);
        } else if (n == 1) {
          // Slight deflection landing tap: 77% (d14) -> 100% (d15)
          const float sub = (norm < 0.45f) ? (norm / 0.45f) : 1.0f;
          tap_d = ski_cfg::pctToDuty(0.77f + 0.23f * sub);
        } else {
          // Medium deflection (1+2): 2 rapid strong target taps ramping d14 (77%) -> d15 (100%)
          const uint32_t tgt_idx = step_idx - opp_taps;
          tap_d = (tgt_idx == 0) ? ski_cfg::kDutyRabbitLow : cfg_.rabbit2_duty_high;
        }
      }
      duty[m] = tap_d;
    }

    if (going_left) {
      return (n == 2) ? "LEFT" : "GENTLE L";
    }
    return (n == 2) ? "RIGHT" : "GENTLE R";
  }

  // Paper 2 — Tactile Brush Apparent Motion (Israr & Poupyrev, CHI 2011 — Option A):
  //   - Partial pushes (amount < swipe_single_side_amount): cross-chest Tactile Brush swipe
  //     (opposite -> target) with equal pulse duration d in [swipe_dur_min_ms..swipe_dur_max_ms],
  //     SOA(d) = round(0.32 * d + 47.3 ms), quarter-sine envelopes peaking at d15, and energy overlap.
  //   - Hard rail pushes (amount >= swipe_single_side_amount): pure target-side Tactile Brush swell
  //     pulse (zero opposite-side buzz) at top stroke cadence (d_min + SOA(d_min) = 120 ms + rest_min).
  const char* applyMotionSwipe(uint8_t duty[ski_cfg::kMotorCount], float x, uint32_t now_ms) {
    float s = 0.0f, amount = 0.0f;
    if (!computeSteer(x, s, amount)) {
      resetPattern();
      return nullptr;
    }

    const uint32_t d_min = (cfg_.swipe_dur_min_ms >= 20) ? cfg_.swipe_dur_min_ms : 20;
    const uint32_t d_max = (cfg_.swipe_dur_max_ms >= d_min) ? cfg_.swipe_dur_max_ms : d_min;
    const float single_thresh =
        (cfg_.swipe_single_side_amount > 0.2f && cfg_.swipe_single_side_amount <= 1.0f)
            ? cfg_.swipe_single_side_amount
            : 0.85f;

    const bool going_right = (s > 0.0f);
    const uint8_t first_m = going_right ? ski_cfg::kChestLeft : ski_cfg::kChestRight;
    const uint8_t last_m = going_right ? ski_cfg::kChestRight : ski_cfg::kChestLeft;

    if (amount >= single_thresh) {
      // Option A hard rail: pure target-side Tactile Brush swell pulse ONLY (zero opposite-side buzz).
      const uint8_t dir_key = going_right ? 24 : 23;
      const uint32_t stroke_ms = d_min + ski_cfg::tactileBrushSoaMs(d_min);
      const uint32_t cycle_ms = stroke_ms + cfg_.swipe_rest_min_ms;
      const uint32_t elapsed = advancePattern(now_ms, dir_key, cycle_ms);
      swipe_latched_dur_ms_ = 0;

      const float a_target = swipeEnvelope(elapsed, stroke_ms, cfg_.swipe_ramp_frac);
      duty[last_m] = ski_cfg::pctToDuty(a_target);
      return going_right ? "SHARP R" : "SHARP L";
    }

    // Partial deflection: cross-chest swipe velocity-scaled across [0..single_thresh).
    const float norm = amount / single_thresh;
    const uint32_t want_dur = static_cast<uint32_t>(
        lroundf(static_cast<float>(d_max) - static_cast<float>(d_max - d_min) * norm));
    const uint32_t want_rest = static_cast<uint32_t>(lroundf(
        static_cast<float>(cfg_.swipe_rest_max_ms) -
        static_cast<float>(cfg_.swipe_rest_max_ms - cfg_.swipe_rest_min_ms) * norm));

    const uint8_t dir_key = going_right ? 22 : 21;

    uint32_t elapsed = 0;
    if (!pattern_active_ || pattern_dir_ != dir_key || swipe_latched_dur_ms_ == 0) {
      pattern_active_ = true;
      pattern_dir_ = dir_key;
      pattern_start_ms_ = now_ms;
      swipe_latched_dur_ms_ = want_dur;
      swipe_latched_rest_ms_ = want_rest;
    } else {
      const uint32_t cur_soa = ski_cfg::tactileBrushSoaMs(swipe_latched_dur_ms_);
      const uint32_t cur_cycle = cur_soa + swipe_latched_dur_ms_ + swipe_latched_rest_ms_;
      const int32_t el = ticksDiff(now_ms, pattern_start_ms_);
      if (el < 0 || static_cast<uint32_t>(el) >= cur_cycle) {
        pattern_start_ms_ = now_ms;
        swipe_latched_dur_ms_ = want_dur;
        swipe_latched_rest_ms_ = want_rest;
        elapsed = 0;
      } else {
        elapsed = static_cast<uint32_t>(el);
        // Allow upward speed ratchet during the first 20 ms as the thumb finishes pushing outward.
        if (elapsed <= 20 && want_dur < swipe_latched_dur_ms_) {
          swipe_latched_dur_ms_ = want_dur;
          swipe_latched_rest_ms_ = want_rest;
        }
      }
    }

    const uint32_t dur_ms = swipe_latched_dur_ms_;
    const uint32_t soa_ms = ski_cfg::tactileBrushSoaMs(dur_ms);

    float a1 = swipeEnvelope(elapsed, dur_ms, cfg_.swipe_ramp_frac);
    float a2 = (elapsed >= soa_ms)
                   ? swipeEnvelope(elapsed - soa_ms, dur_ms, cfg_.swipe_ramp_frac)
                   : 0.0f;
    const float energy = sqrtf(a1 * a1 + a2 * a2);
    if (energy > 1.0f) {
      a1 /= energy;
      a2 /= energy;
    }
    duty[first_m] = ski_cfg::pctToDuty(a1);
    duty[last_m] = ski_cfg::pctToDuty(a2);

    return going_right ? "SWIPE R" : "SWIPE L";
  }

  // Paper 3 — Phantom Tactile Sensation (Seiler et al., EuroHaptics 2020 — Option 3C):
  //   Continuous steady constant-energy power law A_L = A_v * sqrt(1 - beta), A_R = A_v * sqrt(beta)
  //   mapped via true physical amplitude (pctToDuty) across all 16 steps up to d15 (100%).
  const char* applyPhantomPan(uint8_t duty[ski_cfg::kMotorCount], float x, uint32_t now_ms) {
    float s = 0.0f, amount = 0.0f;
    if (!computeSteer(x, s, amount)) {
      resetPattern();
      return nullptr;
    }

    float max_b = cfg_.spatial_center_max_beta;
    if (max_b < 0.05f) max_b = 0.05f;
    if (max_b > 0.49f) max_b = 0.49f;
    const float edge_dist = max_b * (1.0f - amount);
    const float beta = (s < 0.0f) ? edge_dist : (1.0f - edge_dist);

    float min_int = cfg_.phantom_min_intensity;
    if (min_int < 0.27f) min_int = 0.27f;
    if (min_int > 1.0f) min_int = 1.0f;
    float a_v = min_int + (1.0f - min_int) * amount;

    if (cfg_.phantom_breathing && cfg_.phantom_breath_period_ms >= 100) {
      const uint8_t dir_key = (s < 0.0f) ? 41 : 42;
      const uint32_t el = advancePattern(now_ms, dir_key, cfg_.phantom_breath_period_ms);
      const float phase = 2.0f * kPi * static_cast<float>(el) /
                          static_cast<float>(cfg_.phantom_breath_period_ms);
      float min_s = cfg_.phantom_breath_min_scale;
      if (min_s < 0.0f) min_s = 0.0f;
      if (min_s > 1.0f) min_s = 1.0f;
      a_v *= min_s + (1.0f - min_s) * 0.5f * (1.0f + cosf(phase));
    } else {
      resetPattern();
    }

    const float a_l = a_v * sqrtf((1.0f - beta) > 0.0f ? (1.0f - beta) : 0.0f);
    const float a_r = a_v * sqrtf(beta > 0.0f ? beta : 0.0f);
    duty[ski_cfg::kChestLeft] = ski_cfg::pctToDuty(a_l);
    duty[ski_cfg::kChestRight] = ski_cfg::pctToDuty(a_r);

    if (s < 0.0f) return (amount >= kSharpThreshold) ? "SHARP L" : "PAN L";
    return (amount >= kSharpThreshold) ? "SHARP R" : "PAN R";
  }

  // Paper 4 — Dynamic Between-Tactor Display (Eguchi et al., EuroHaptics 2022, arXiv:2207.07120):
  //   - On-tactor extremes (amount >= dyn_pan_on_tactor_amount): steady single-tactor d15 (100%).
  //   - Between-tactor angles: 1000 ms (1 Hz) trapezoidal virtual-angle perturbation with 100 ms
  //     sweeps across the 60-deg tactor span, passed through Eguchi's overlapping exponential
  //     spatial kernel y(theta) = max(0, 1 - exp(-(60 - |theta - d|) / 15)) across d0..d15.
  const char* applyDynamicPan(uint8_t duty[ski_cfg::kMotorCount], float x, uint32_t now_ms) {
    float s = 0.0f, amount = 0.0f;
    if (!computeSteer(x, s, amount)) {
      resetPattern();
      return nullptr;
    }

    const bool going_right = (s > 0.0f);
    const float on_thresh = (cfg_.dyn_pan_on_tactor_amount > 0.1f && cfg_.dyn_pan_on_tactor_amount <= 1.0f)
                                ? cfg_.dyn_pan_on_tactor_amount
                                : 0.92f;

    if (amount >= on_thresh) {
      resetPattern();
      duty[going_right ? ski_cfg::kChestRight : ski_cfg::kChestLeft] = ski_cfg::kDutyStrong;
    } else {
      float max_b = cfg_.spatial_center_max_beta;
      if (max_b < 0.15f) max_b = 0.15f;
      if (max_b > 0.49f) max_b = 0.49f;
      float min_b = cfg_.dyn_pan_min_beta;
      if (min_b < 0.02f) min_b = 0.02f;
      if (min_b > max_b) min_b = max_b;

      const float norm = amount / on_thresh;
      const float near_dist = max_b - (max_b - min_b) * norm;  // fractional distance from target tactor

      const uint32_t period_ms = (cfg_.dyn_pan_period_ms >= 200) ? cfg_.dyn_pan_period_ms : 200;
      uint32_t ramp_ms = cfg_.dyn_pan_ramp_ms;
      if (ramp_ms > period_ms / 4) ramp_ms = period_ms / 4;
      if (ramp_ms < 20) ramp_ms = 20;
      const uint32_t dwell_total = period_ms - 2U * ramp_ms;
      const uint32_t dwell_near =
          static_cast<uint32_t>(lroundf((1.0f - near_dist) * static_cast<float>(dwell_total)));
      const uint32_t dwell_far = dwell_total - dwell_near;

      // Start trapezoid phase on the target (nearer) tactor so onset immediately cues the right side.
      const uint8_t dir_key = going_right ? 52 : 51;
      const uint32_t elapsed = advancePattern(now_ms, dir_key, period_ms);

      float u_near_to_far = 0.0f;
      if (elapsed < dwell_near) {
        u_near_to_far = 0.0f;
      } else if (elapsed < dwell_near + ramp_ms) {
        u_near_to_far = static_cast<float>(elapsed - dwell_near) / static_cast<float>(ramp_ms);
      } else if (elapsed < dwell_near + ramp_ms + dwell_far) {
        u_near_to_far = 1.0f;
      } else {
        u_near_to_far = 1.0f - static_cast<float>(elapsed - (dwell_near + ramp_ms + dwell_far)) /
                                   static_cast<float>(ramp_ms);
      }

      const float span = (cfg_.dyn_pan_span_deg > 1.0f) ? cfg_.dyn_pan_span_deg : 60.0f;
      const float decay = (cfg_.dyn_pan_decay_deg > 0.1f) ? cfg_.dyn_pan_decay_deg : 15.0f;
      const float theta = going_right ? (span * (1.0f - u_near_to_far)) : (span * u_near_to_far);

      const float y_l = (theta >= span) ? 0.0f : (1.0f - expf(-(span - theta) / decay));
      const float y_r = (theta <= 0.0f) ? 0.0f : (1.0f - expf(-theta / decay));
      duty[ski_cfg::kChestLeft] = ski_cfg::pctToDuty(y_l > 0.0f ? y_l : 0.0f);
      duty[ski_cfg::kChestRight] = ski_cfg::pctToDuty(y_r > 0.0f ? y_r : 0.0f);
    }

    if (!going_right) return (amount >= kSharpThreshold) ? "SHARP L" : "DYN L";
    return (amount >= kSharpThreshold) ? "SHARP R" : "DYN R";
  }

  // Step 1 = 7 (1-SIDE, Single-Side Chest Pulse):
  //   Pulses ONLY the target chest motor (zero opposite-motor vibration at any deflection), scaling
  //   BOTH pulse frequency (single_pulse_freq_min_hz -> single_pulse_freq_max_hz) and physical
  //   amplitude (single_pulse_amp_min -> single_pulse_amp_max via pctToDuty) linearly with amount.
  const char* applySingleSidePulse(uint8_t duty[ski_cfg::kMotorCount], float x, uint32_t now_ms) {
    float s = 0.0f, amount = 0.0f;
    if (!computeSteer(x, s, amount)) {
      resetPattern();
      return nullptr;
    }

    const bool going_right = (s > 0.0f);
    const uint8_t target_m = going_right ? ski_cfg::kChestRight : ski_cfg::kChestLeft;
    const uint8_t dir_key = going_right ? 72 : 71;

    const uint32_t on_ms = (cfg_.single_pulse_on_ms >= 15) ? cfg_.single_pulse_on_ms : 15;
    const float f_min = (cfg_.single_pulse_freq_min_hz > 0.5f) ? cfg_.single_pulse_freq_min_hz : 0.5f;
    const float f_max = (cfg_.single_pulse_freq_max_hz >= f_min) ? cfg_.single_pulse_freq_max_hz : f_min;
    const float freq_hz = f_min + (f_max - f_min) * amount;
    uint32_t period_ms = static_cast<uint32_t>(lroundf(1000.0f / freq_hz));
    if (period_ms < on_ms + 15) period_ms = on_ms + 15;

    float a_min = cfg_.single_pulse_amp_min;
    if (a_min < 0.05f) a_min = 0.05f;
    if (a_min > 1.0f) a_min = 1.0f;
    float a_max = (cfg_.single_pulse_amp_max >= a_min) ? cfg_.single_pulse_amp_max : a_min;
    if (a_max > 1.0f) a_max = 1.0f;
    const float amp = a_min + (a_max - a_min) * amount;
    const uint8_t pulse_d = ski_cfg::pctToDuty(amp);

    const uint32_t elapsed = advancePattern(now_ms, dir_key, period_ms);
    if (elapsed < on_ms) {
      duty[target_m] = pulse_d;
    }

    if (going_right) return (amount >= kSharpThreshold) ? "SHARP R" : "PULSE R";
    return (amount >= kSharpThreshold) ? "SHARP L" : "PULSE L";
  }

  // Spatial motor assignment for ALL left-arm speed modes:
  //   - Faster -> lower arm / wrist ONLY (kLeftArm2, falling back to kLeftArm in 4-motor bench mode)
  //   - Slower -> upper arm / elbow ONLY (kLeftArm)
  uint8_t speedTargetMotor(bool faster) const {
    return (faster && cfg_.has_left_arm_2) ? ski_cfg::kLeftArm2 : ski_cfg::kLeftArm;
  }

  // Speed Mode 3: SPLIT RAMP — fast intensity ramp (d0->d15 on lower arm Faster, d15->d0 on upper arm Slower)
  SeqTiming applyArmSpeedRamp(uint8_t duty[ski_cfg::kMotorCount], bool faster, uint32_t now_ms) {
    const uint8_t dir_key = faster ? 31 : 32;
    const uint32_t step_ms = (cfg_.speed_ramp_step_ms > 0) ? cfg_.speed_ramp_step_ms : 1;
    const uint32_t ramp_ms = 16 * step_ms;
    const uint32_t cycle_ms = ramp_ms + cfg_.speed_ramp_rest_ms;
    const uint32_t elapsed = advanceArmPattern(now_ms, dir_key, cycle_ms);

    duty[ski_cfg::kLeftArm] = 0;
    duty[ski_cfg::kLeftArm2] = 0;
    const uint8_t target_m = speedTargetMotor(faster);
    if (elapsed < ramp_ms) {
      const uint8_t idx = static_cast<uint8_t>(elapsed / step_ms);
      duty[target_m] = faster ? idx : static_cast<uint8_t>(15 - idx);
    }
    return {elapsed < ramp_ms, arm_pattern_start_ms_ + ramp_ms, ramp_ms, cycle_ms};
  }

  // Speed Mode 2: 2-MTR SPLIT — pure d15 positional pulses (lower arm Faster ONLY, upper arm Slower ONLY;
  // falls back to single-motor RAMP if has_left_arm_2 is false).
  SeqTiming applyArmSpeedSplit(uint8_t duty[ski_cfg::kMotorCount], bool faster, uint32_t now_ms) {
    if (!cfg_.has_left_arm_2) return applyArmSpeedRamp(duty, faster, now_ms);
    const uint8_t dir_key = faster ? 21 : 22;
    const uint32_t on_ms = faster ? cfg_.arm_split_fast_on_ms : cfg_.arm_split_slow_on_ms;
    const uint32_t cycle_ms = on_ms + cfg_.arm_split_rest_ms;
    const uint32_t elapsed = advanceArmPattern(now_ms, dir_key, cycle_ms);

    duty[ski_cfg::kLeftArm] = 0;
    duty[ski_cfg::kLeftArm2] = 0;
    const uint8_t target_m = faster ? ski_cfg::kLeftArm2 : ski_cfg::kLeftArm;
    if (elapsed < on_ms) {
      duty[target_m] = ski_cfg::kDutyStrong;
    }
    return {elapsed < on_ms, arm_pattern_start_ms_ + on_ms, on_ms, cycle_ms};
  }

  // Speed Mode 4: SPLIT PULSE — parking-sensor pulse rate (Accelerando on lower arm Faster /
  //               Ritardando on upper arm Slower)
  //   Faster (kLeftArm2): 5 crisp 50 ms taps at d15 with shrinking OFF gaps {180, 125, 80, 45} ms
  //   Slower (kLeftArm):  5 crisp 50 ms taps at d15 with widening OFF gaps  {45, 80, 125, 180} ms
  SeqTiming applyArmSpeedPulse(uint8_t duty[ski_cfg::kMotorCount], bool faster, uint32_t now_ms) {
    const uint8_t dir_key = faster ? 41 : 42;
    const uint32_t tap_ms = cfg_.speed_pulse_tap_ms;
    uint32_t phrase_ms = tap_ms * ski_cfg::kSpeedPulseNumTaps;
    for (int i = 0; i < 4; ++i) phrase_ms += cfg_.speed_pulse_gaps_faster[i];
    const uint32_t cycle_ms = phrase_ms + cfg_.speed_pulse_rest_ms;
    const uint32_t elapsed = advanceArmPattern(now_ms, dir_key, cycle_ms);

    duty[ski_cfg::kLeftArm] = 0;
    duty[ski_cfg::kLeftArm2] = 0;
    bool on = false;
    if (elapsed < phrase_ms) {
      uint32_t cursor = 0;
      for (int i = 0; i < ski_cfg::kSpeedPulseNumTaps; ++i) {
        if (elapsed >= cursor && elapsed < cursor + tap_ms) {
          on = true;
          break;
        }
        cursor += tap_ms;
        if (i < 4) {
          const int gap_idx = faster ? i : (3 - i);
          cursor += cfg_.speed_pulse_gaps_faster[gap_idx];
        }
      }
    }
    const uint8_t target_m = speedTargetMotor(faster);
    duty[target_m] = on ? ski_cfg::kDutyStrong : 0;
    return {elapsed < phrase_ms, arm_pattern_start_ms_ + phrase_ms, phrase_ms, cycle_ms};
  }

  uint32_t advanceArmPattern(uint32_t now_ms, uint8_t dir_key, uint32_t cycle_ms) {
    if (!arm_pattern_active_ || arm_pattern_dir_ != dir_key) {
      arm_pattern_active_ = true;
      arm_pattern_start_ms_ = now_ms;
      arm_pattern_dir_ = dir_key;
      return 0;
    }
    const int32_t el = ticksDiff(now_ms, arm_pattern_start_ms_);
    if (el < 0 || static_cast<uint32_t>(el) >= cycle_ms) {
      arm_pattern_start_ms_ = now_ms;
      return 0;
    }
    return static_cast<uint32_t>(el);
  }

  EngineConfig cfg_;
  uint8_t steer_mode_ = 1;
  bool cross_vertical_ = false;    // cross-snap hysteresis state (speed push)
  bool cross_horizontal_ = false;  // cross-snap hysteresis state (x beyond the x split)
  float avg_x_ = 0.0f, avg_y_ = 0.0f;  // cross-snap running average of the stick
  uint32_t avg_ms_ = 0;
  bool avg_valid_ = false;
  uint8_t stop_button_ = 1;
  uint8_t estop_mode_ = 1;
  uint8_t speed_mode_ = 1;
  uint8_t fall_mode_ = 1;

  // Setup Mode state
  uint8_t setup_step_ = 0;
  uint8_t draft_steer_ = 1;
  uint8_t draft_stop_ = 1;
  uint8_t draft_estop_ = 1;
  uint8_t draft_speed_ = 1;
  uint8_t draft_fall_ = 1;
  uint32_t setup_until_ms_ = 0;
  bool setup_btn_a_prev_ = false;
  int8_t setup_joy_prev_ = 0;

  // Runtime state
  bool sleeping_ = false;
  bool sleep_ignore_click_ = false;
  bool sleep_ignore_top_ = false;
  bool sleep_ignore_bottom_ = false;
  bool sleep_ignore_btn_a_ = false;
  bool was_connected_ = false;
  bool emerg_active_ = false;
  bool emerg_pulsing_ = false;
  uint32_t emerg_start_ms_ = 0;
  uint32_t emerg_until_ms_ = 0;
  bool emerg_both_arms_ = false;

  // Latched E-Stop state (Step 3 == 3)
  bool estop_latched_ = false;
  bool latched_alarm_active_ = false;
  uint32_t latched_alarm_start_ms_ = 0;
  uint32_t latched_alarm_until_ms_ = 0;
  bool latch_reset_holding_ = false;
  bool latch_reset_handled_ = false;
  uint32_t latch_reset_press_start_ms_ = 0;
  bool have_last_reset_ = false;
  uint32_t last_reset_ms_ = 0;
  bool all_clear_active_ = false;
  uint32_t all_clear_start_ms_ = 0;
  bool estop_btn_prev_ = false;
  bool both_back_prev_ = false;

  // Event counters for ESP-NOW
  uint8_t sleep_seq_ = 0;
  uint8_t wake_seq_ = 0;
  uint8_t alarm_seq_ = 0;
  uint8_t reset_seq_ = 0;

  // Stop / double-tap / sleep prompt / sweep / low-batt timers
  bool stop_btn_prev_ = false;
  bool have_stop_press_ = false;
  uint32_t stop_press_start_ms_ = 0;
  bool have_last_tap_ = false;
  uint32_t last_tap_ms_ = 0;
  bool stop_btn_suppress_ = false;
  bool stop_start_active_ = false;
  uint32_t stop_start_ms_ = 0;
  bool stop_latched_active_ = false;
  uint32_t stop_until_ms_ = 0;

  bool pattern_active_ = false;
  uint32_t pattern_start_ms_ = 0;
  uint8_t pattern_dir_ = 0;
  uint8_t rabbit_latched_n_ = 0;
  uint32_t rabbit_latched_pause_ms_ = 0;
  uint32_t swipe_latched_dur_ms_ = 0;
  uint32_t swipe_latched_rest_ms_ = 0;

  bool arm_pattern_active_ = false;
  uint32_t arm_pattern_start_ms_ = 0;
  uint8_t arm_pattern_dir_ = 0;

  bool speed_latch_active_ = false;
  uint8_t speed_latch_dir_ = 0;
  uint32_t speed_latch_until_ms_ = 0;
  uint8_t speed_btn_prev_ = 0;
  bool joy_left_prev_ = false;

  bool disc_buzz_active_ = false;
  uint32_t disc_until_ms_ = 0;
  bool disc_alert_active_ = false;
  uint32_t disc_alert_until_ms_ = 0;

  bool joy_bad_active_ = false;
  uint32_t joy_bad_since_ms_ = 0;
  bool joystick_fault_ = false;

  bool have_activity_ms_ = false;
  uint32_t last_activity_ms_ = 0;
  bool sleep_prompt_active_ = false;
  uint32_t sleep_prompt_until_ms_ = 0;

  bool sweep_active_ = false;
  uint32_t sweep_start_ms_ = 0;
  bool low_batt_active_ = false;
  uint32_t low_batt_start_ms_ = 0;
};

}  // namespace ski_ctl
