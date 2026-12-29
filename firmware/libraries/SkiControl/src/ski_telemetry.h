// Pure C++17 on-device telemetry & metrics collector for the Ski Guide unit.
//
// Captures every steering/speed/stop/E-Stop/utility command (as compact gesture records with
// duration and peak intensity), link transitions, skier reboots, hardware faults, passive IMU
// motion summaries + high-G impacts, and 5 s radio/battery/thermal heartbeats.
//
// Zero Arduino dependencies — tested natively with clang++ in tests/host/test_ski_control.cpp.
// The sketch (guide.ino) owns LittleFS flushing and USB-serial download.
#pragma once

#include <math.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#include "ski_config.h"
#include "ski_falls.h"
#include "ski_plan_engine.h"

namespace ski_ctl {

constexpr uint8_t kLogMagic = 0x53;    // 'S'
constexpr uint8_t kLogVersion = 1;
constexpr uint32_t kLogFwTag = 20261228;

enum class RecType : uint8_t {
  kBoot = 1,
  kTimeSync = 2,
  kConfig = 3,
  kSteer = 4,
  kSpeed = 5,
  kStop = 6,
  kEstop = 7,
  kCheck = 8,
  kSleep = 9,
  kLink = 10,
  kFault = 11,
  kDemo = 12,
  kPowerOff = 13,
  kHeartbeat = 14,
};

// Subtypes stored in LogRecord::flags for multi-event record types.
enum ConfigEvent : uint8_t {
  kCfgEnter = 0,
  kCfgChange = 1,
  kCfgSaved = 2,
  kCfgTimeout = 3,
};

enum SleepEvent : uint8_t {
  kSleepPrompt = 0,
  kSleepGuide = 1,
  kSleepSkierBoot = 2,
  kWakeGuide = 3,
  kWakeSkierBoot = 4,
};

enum LinkEvent : uint8_t {
  kLinkUp = 0,
  kLinkLost = 1,
  kLinkAlarmMuted = 2,
  kLinkAlarmRearmed = 3,
  kLinkFakeDisconnect = 4,
  kLinkInputWhileDown = 5,
  kLinkSkierReboot = 6,
  kLinkPairFallback = 7,
  kLinkPeerLearned = 8,
  kLinkPhoneOn = 9,   // Bluetooth on: p0 = 1 if a new phone may pair
  kLinkPhoneOff = 10,  // Bluetooth off: p0 = ms on, p1 = why (PhoneOff), p2 = ms it took to stop
};

// p1 of kLinkPhoneOff.
enum PhoneOff : uint8_t {
  kPhoneOffSkiing = 0,   // a skiing control was used
  kPhoneOffDone = 1,     // every phone finished
  kPhoneOffTimeout = 2,  // nobody connected in time
  kPhoneOffButton = 3,   // side button; not used any more
  kPhoneOffCommand = 4,  // demo or simulated link loss asked for by the app
  kPhoneOffFailed = 5,   // Bluetooth did not start
};

enum FaultEvent : uint8_t {
  kFaultJoyStart = 0,
  kFaultJoyClear = 1,
  kFaultBtnStart = 2,
  kFaultBtnClear = 3,
  kFaultLowBatt = 4,
  kFaultHighGImpact = 5,
  kFaultFallStart = 6,
  kFaultFallEnd = 7,
  kFaultStickGlitch = 8,
  kFaultFlushSlow = 9,         // p0 = flush duration ms, p1 = forced(1)/routine(0), p2 = records queued after
  kFaultRadioResumeFail = 10,  // p0 = consecutive failed attempts
  kFaultSleepNoAck = 11,       // guide slept but skier never ACKed; radio left up
};

enum DemoLogEvent : uint8_t {
  kDemoStartBoot = 0,
  kDemoStartSkier = 1,
  kDemoExitGuide = 2,
  kDemoExitSkier = 3,
  kDemoCompleted = 4,
  kDemoRefusedBusy = 5,
  kDemoStartApp = 6,
};

enum EstopSource : uint8_t {
  kEstopSrcDedicated = 0,
  kEstopSrcBothBack = 1,
  kEstopSrcStickFault = 2,
};

enum PowerOffEvent : uint8_t {
  kPowerOffClean = 0,      // manual double-click on power button
  kPowerOffAutoSleep = 1,  // automatic shutdown after extended unplugged sleep
};

struct __attribute__((packed)) LogRecord {
  uint8_t magic;
  uint8_t version;
  uint8_t type;
  uint8_t flags;
  uint16_t session_id;
  uint16_t aux;
  uint32_t ts_ms;
  int32_t p0;
  int32_t p1;
  int32_t p2;
};

static_assert(sizeof(LogRecord) == 24, "LogRecord must stay 24 bytes");

inline uint16_t packModes(uint8_t steer, uint8_t stop_btn, uint8_t estop, uint8_t speed, uint8_t fall) {
  return static_cast<uint16_t>((steer & 0x07U) | ((stop_btn & 0x03U) << 3) |
                               ((estop & 0x03U) << 5) | ((speed & 0x07U) << 7) |
                               ((fall & 0x07U) << 10));
}

inline uint8_t encodeTempC(float temp_c) {
  float v = (temp_c + 40.0f) * 2.0f;
  if (v < 0.0f) v = 0.0f;
  if (v > 255.0f) v = 255.0f;
  return static_cast<uint8_t>(v + 0.5f);
}

inline float decodeTempC(uint8_t encoded) {
  return (static_cast<float>(encoded) * 0.5f) - 40.0f;
}

inline int16_t clampS16(int32_t v) {
  if (v < -32768) return -32768;
  if (v > 32767) return 32767;
  return static_cast<int16_t>(v);
}

inline uint16_t clampU16(int32_t v) {
  if (v < 0) return 0;
  if (v > 65535) return 65535;
  return static_cast<uint16_t>(v);
}

// Inputs for periodic heartbeat emission.
struct HeartbeatInput {
  uint32_t now_ms = 0;
  bool connected = false;
  bool sleeping = false;
  bool charging = false;
  bool screen_on = false;
  bool joy_ok = true;
  bool buttons_ok = true;
  bool alarm_muted = false;
  bool demo_active = false;
  uint16_t packed_modes = 0;
  int32_t batt_pct = -1;     // 0..100, or <0 unknown
  int32_t batt_mv = 0;       // millivolts
  float temp_c = 0.0f;       // ESP32 die temperature
  uint32_t loop_max_us = 0;  // max loop pass time over window
};

// Fixed-capacity RAM queue + gesture/metrics tracker.
// Capacity 192 records = 4,608 bytes of RAM (~90 s of heavy skiing without a single flash write).
class TelemetryTracker {
 public:
  static constexpr size_t kQueueCapacity = 192;
  static constexpr uint32_t kHeartbeatAwakeMs = 5000;
  static constexpr uint32_t kHeartbeatSleepMs = 30000;
  static constexpr float kPassiveImpactG = 2.5f;
  static constexpr uint32_t kImpactCooldownMs = 1000;
  static constexpr uint32_t kGlitchThrottleMs = 5000;
  static constexpr float kSteerDeadzone = ski_cfg::kSteerDeadzone;

  void begin(uint16_t session_id) {
    session_id_ = session_id;
    head_ = 0;
    count_ = 0;
    dropped_ = 0;
    paused_ = false;
    resetTrackers();
  }

  void setSessionId(uint16_t session_id) { session_id_ = session_id; }
  uint16_t sessionId() const { return session_id_; }

  // When flash hits its safety cap (~96%), pause new appends without stalling the control loop.
  void setPaused(bool paused) { paused_ = paused; }
  bool isPaused() const { return paused_; }

  // At 90% flash full, disable passive IMU logging (high-G impacts + heartbeat IMU peaks) while
  // continuing to record all commands, radio/link events, faults, and non-IMU heartbeats.
  void setImuLoggingEnabled(bool enabled) { imu_logging_enabled_ = enabled; }
  bool imuLoggingEnabled() const { return imu_logging_enabled_; }

  // Log settings from the phone app. Off = record nothing at all. The three streams can be switched
  // off one by one; boot, time sync, settings, link, sleep, fault, E-Stop and power-off always stay.
  void setEnabled(bool enabled) { enabled_ = enabled; }
  bool isEnabled() const { return enabled_; }
  void setStreams(bool commands, bool heartbeats, uint32_t heartbeat_ms) {
    log_commands_ = commands;
    log_heartbeats_ = heartbeats;
    heartbeat_ms_ = heartbeat_ms;
  }

  size_t queuedCount() const { return count_; }
  uint32_t droppedCount() const { return dropped_; }
  uint32_t totalLogged() const { return total_logged_; }
  bool shouldFlush(uint32_t now_ms, uint32_t last_flush_ms, bool motor_active) const {
    if (count_ == 0 || paused_) return false;
    if (count_ >= (kQueueCapacity * 7) / 8) return true;  // emergency flush before overflow
    if (motor_active) return false;                       // never write flash mid-command
    if (count_ >= (kQueueCapacity * 3) / 4) return true;
    return static_cast<int32_t>(now_ms - last_flush_ms) >= 30000;
  }

  // Pops up to `max_out` records in FIFO order into `out` for batch persistence.
  size_t drain(LogRecord* out, size_t max_out) {
    size_t n = 0;
    while (n < max_out && count_ > 0) {
      out[n++] = queue_[head_];
      head_ = (head_ + 1) % kQueueCapacity;
      count_--;
    }
    return n;
  }

  // Push a raw record into the RAM ring buffer.
  bool push(RecType type, uint8_t flags, uint16_t aux, uint32_t ts_ms,
            int32_t p0 = 0, int32_t p1 = 0, int32_t p2 = 0) {
    if (paused_ || !enabled_) return false;
    if (!log_commands_ && (type == RecType::kSteer || type == RecType::kSpeed ||
                           type == RecType::kStop || type == RecType::kCheck)) {
      return false;
    }
    if (count_ >= kQueueCapacity) {
      dropped_++;
      return false;
    }
    const size_t tail = (head_ + count_) % kQueueCapacity;
    LogRecord& r = queue_[tail];
    r.magic = kLogMagic;
    r.version = kLogVersion;
    r.type = static_cast<uint8_t>(type);
    r.flags = flags;
    r.session_id = session_id_;
    r.aux = aux;
    r.ts_ms = ts_ms;
    r.p0 = p0;
    r.p1 = p1;
    r.p2 = p2;
    count_++;
    total_logged_++;
    return true;
  }

  // --- Direct lifecycle / discrete event helpers ---
  void logBoot(uint32_t now_ms, uint8_t reset_reason, uint16_t modes, uint8_t boot_flags,
               int32_t epoch_s = 0) {
    push(RecType::kBoot, reset_reason, modes, now_ms, epoch_s, boot_flags,
         static_cast<int32_t>(kLogFwTag));
  }

  void logTimeSync(uint32_t now_ms, int32_t epoch_s, int32_t tz_offset_s, uint16_t epoch_ms = 0) {
    push(RecType::kTimeSync, 0, 0, now_ms, epoch_s, tz_offset_s, epoch_ms);
  }

  void logConfig(uint32_t now_ms, ConfigEvent ev, uint16_t modes, uint8_t step,
                 uint32_t duration_ms = 0) {
    push(RecType::kConfig, static_cast<uint8_t>(ev), modes, now_ms, step,
         static_cast<int32_t>(duration_ms), 0);
  }

  void logCheck(uint32_t now_ms, bool ok, uint16_t modes, int8_t rssi, uint32_t rtt_ms) {
    push(RecType::kCheck, ok ? 1 : 0, modes, now_ms, rssi, static_cast<int32_t>(rtt_ms), 0);
  }

  void logSleep(uint32_t now_ms, SleepEvent ev, uint16_t modes, uint32_t sleep_dur_ms,
                int32_t batt_pct_x10) {
    push(RecType::kSleep, static_cast<uint8_t>(ev), modes, now_ms,
         static_cast<int32_t>(sleep_dur_ms), batt_pct_x10, 0);
  }

  void logLink(uint32_t now_ms, LinkEvent ev, uint16_t modes, int32_t p0 = 0, int32_t p1 = 0,
               int32_t p2 = 0) {
    push(RecType::kLink, static_cast<uint8_t>(ev), modes, now_ms, p0, p1, p2);
  }

  void logFault(uint32_t now_ms, FaultEvent ev, uint16_t modes, int32_t p0 = 0, int32_t p1 = 0,
                int32_t p2 = 0) {
    push(RecType::kFault, static_cast<uint8_t>(ev), modes, now_ms, p0, p1, p2);
  }

  void logDemo(uint32_t now_ms, DemoLogEvent ev, uint16_t modes, uint32_t segs, uint32_t dur_ms) {
    push(RecType::kDemo, static_cast<uint8_t>(ev), modes, now_ms, static_cast<int32_t>(segs),
         static_cast<int32_t>(dur_ms), 0);
  }

  void logPowerOff(uint32_t now_ms, uint16_t modes, int32_t batt_pct_x10, int32_t batt_mv,
                   float temp_c, PowerOffEvent reason = kPowerOffClean) {
    flushOpenGestures(now_ms, modes);
    push(RecType::kPowerOff, static_cast<uint8_t>(reason), modes, now_ms, batt_pct_x10, batt_mv,
         static_cast<int32_t>(temp_c * 10.0f));
  }

  // --- Radio & skier health counters ---
  void onTxFrame() { hb_tx_count_++; }

  // Feed every valid StatusFrame received from the skier.
  // Detects skier reboots automatically when skier_uptime_ms steps backward.
  void onRxStatus(uint32_t now_ms, uint16_t modes, int8_t rssi, uint32_t rtt_ms,
                  uint32_t skier_uptime_ms, bool skier_link_lost_flag) {
    hb_rx_count_++;
    hb_rssi_sum_ += rssi;
    if (!hb_have_rssi_ || rssi < hb_rssi_min_) hb_rssi_min_ = rssi;
    hb_have_rssi_ = true;
    hb_rtt_sum_ += rtt_ms;
    if (rtt_ms > hb_rtt_max_) hb_rtt_max_ = rtt_ms;
    last_rssi_ = rssi;
    last_rtt_ms_ = rtt_ms;
    if (skier_link_lost_flag) skier_reported_lost_ = true;

    if (have_skier_uptime_ && skier_uptime_ms + 500 < last_skier_uptime_ms_) {
      logLink(now_ms, kLinkSkierReboot, modes, static_cast<int32_t>(last_skier_uptime_ms_),
              static_cast<int32_t>(skier_uptime_ms), rssi);
    }
    last_skier_uptime_ms_ = skier_uptime_ms;
    have_skier_uptime_ = true;
  }

  // Track connected <-> disconnected transitions with outage/uptime durations.
  void onLinkState(uint32_t now_ms, bool connected, bool sleeping, uint16_t modes) {
    if (!have_link_state_) {
      have_link_state_ = true;
      link_up_ = connected;
      link_state_since_ms_ = now_ms;
      if (connected) {
        logLink(now_ms, kLinkUp, modes, 0, last_rssi_, static_cast<int32_t>(last_rtt_ms_));
      }
      return;
    }
    if (connected == link_up_) return;

    const uint32_t dur = now_ms - link_state_since_ms_;
    link_up_ = connected;
    link_state_since_ms_ = now_ms;
    if (connected) {
      logLink(now_ms, kLinkUp, modes, static_cast<int32_t>(dur), last_rssi_,
              static_cast<int32_t>(last_rtt_ms_));
      skier_reported_lost_ = false;
    } else if (!sleeping) {
      const int32_t p2 = static_cast<int32_t>(last_rtt_ms_ & 0xFFFFU) |
                         (skier_reported_lost_ ? (1 << 16) : 0);
      logLink(now_ms, kLinkLost, modes, static_cast<int32_t>(dur), last_rssi_, p2);
      skier_reported_lost_ = false;
    }
  }

  // --- Passive & active IMU tracking ---
  void onImuSample(uint32_t now_ms, const Vec3& accel, const Vec3& gyro, bool fall_alarm_active,
                   uint8_t fall_mode, uint16_t modes) {
    const float g = vecMag(accel);
    const float dps = vecMag(gyro);
    if (imu_logging_enabled_) {
      if (g > hb_imu_peak_g_) hb_imu_peak_g_ = g;
      if (dps > hb_imu_peak_dps_) hb_imu_peak_dps_ = dps;

      if (g >= kPassiveImpactG &&
          (!have_impact_log_ || static_cast<int32_t>(now_ms - last_impact_log_ms_) >=
                                    static_cast<int32_t>(kImpactCooldownMs))) {
        have_impact_log_ = true;
        last_impact_log_ms_ = now_ms;
        logFault(now_ms, kFaultHighGImpact, modes, static_cast<int32_t>(g * 1000.0f),
                 static_cast<int32_t>(dps * 10.0f), fall_alarm_active ? 1 : 0);
      }
    }

    if (fall_alarm_active && !fall_active_) {
      fall_active_ = true;
      fall_start_ms_ = now_ms;
      fall_peak_g_ = g;
      logFault(now_ms, kFaultFallStart, modes, static_cast<int32_t>(g * 1000.0f),
               static_cast<int32_t>(dps * 10.0f), fall_mode);
    } else if (fall_alarm_active && fall_active_) {
      if (g > fall_peak_g_) fall_peak_g_ = g;
    } else if (!fall_alarm_active && fall_active_) {
      fall_active_ = false;
      logFault(now_ms, kFaultFallEnd, modes, static_cast<int32_t>(now_ms - fall_start_ms_),
               static_cast<int32_t>(fall_peak_g_ * 1000.0f), fall_mode);
    }
  }

  // --- Stick I2C error/wrap glitch throttling ---
  void onStickCounters(uint32_t now_ms, uint32_t err_total, uint32_t wrap_total, uint16_t modes) {
    if (!have_stick_counters_) {
      have_stick_counters_ = true;
      last_stick_err_ = err_total;
      last_stick_wrap_ = wrap_total;
      return;
    }
    const uint32_t de = err_total - last_stick_err_;
    const uint32_t dw = wrap_total - last_stick_wrap_;
    if ((de > 0 || dw > 0) &&
        (!have_glitch_log_ || static_cast<int32_t>(now_ms - last_glitch_log_ms_) >=
                                  static_cast<int32_t>(kGlitchThrottleMs))) {
      have_glitch_log_ = true;
      last_glitch_log_ms_ = now_ms;
      last_stick_err_ = err_total;
      last_stick_wrap_ = wrap_total;
      logFault(now_ms, kFaultStickGlitch, modes, static_cast<int32_t>(de),
               static_cast<int32_t>(dw), 0);
    }
  }

  // --- Per-tick command & gesture tracker (called right after PlanEngine::step) ---
  void onControlStep(const StepInput& in, const StepOutput& out, uint8_t steer_mode,
                     uint8_t stop_button, uint8_t estop_mode, uint8_t speed_mode,
                     uint8_t fall_mode) {
    const uint32_t now = in.now_ms;
    const uint16_t modes = packModes(steer_mode, stop_button, estop_mode, speed_mode, fall_mode);

    // 1. Hardware fault edges
    if (out.joystick_fault != prev_joy_fault_) {
      prev_joy_fault_ = out.joystick_fault;
      logFault(now, out.joystick_fault ? kFaultJoyStart : kFaultJoyClear, modes);
    }
    if (out.buttons_fault != prev_btn_fault_) {
      prev_btn_fault_ = out.buttons_fault;
      logFault(now, out.buttons_fault ? kFaultBtnStart : kFaultBtnClear, modes);
    }

    // 2. Disconnected input alert & connection check
    if (out.disconnected_input_alert) {
      logLink(now, kLinkInputWhileDown, modes);
    }
    if (out.check_result == CheckResult::kOk) {
      logCheck(now, true, modes, last_rssi_, last_rtt_ms_);
    } else if (out.check_result == CheckResult::kNoLink) {
      logCheck(now, false, modes, last_rssi_, last_rtt_ms_);
    }

    // 3. Sleep prompt / guide-initiated sleep & wake
    if (out.sleep_prompt_just_started) {
      logSleep(now, kSleepPrompt, modes, 0, last_batt_pct_x10_);
    }
    if (out.just_slept) {
      flushOpenGestures(now, modes);
      sleep_started_ms_ = now;
      have_sleep_start_ = true;
      logSleep(now, kSleepGuide, modes, 0, last_batt_pct_x10_);
    } else if (out.just_woke) {
      const uint32_t sd = have_sleep_start_ ? (now - sleep_started_ms_) : 0;
      have_sleep_start_ = false;
      logSleep(now, kWakeGuide, modes, sd, last_batt_pct_x10_);
    }

    // 4. E-Stop (logged on BOTH start and end so power loss never drops an E-Stop)
    const bool estop_now = out.hasLabel("E-STOP") || out.hasLabel("E-STOP 5S");
    const bool stick_is_stop = (stop_button == 1);
    const bool ded_estop_btn = stick_is_stop ? in.btn_a : in.click;
    const bool both_back = in.buttons_ok && in.btn_top && in.btn_bottom;
    if (estop_now && !estop_active_) {
      estop_active_ = true;
      estop_start_ms_ = now;
      estop_src_ = out.joystick_fault ? kEstopSrcStickFault
                   : ded_estop_btn    ? kEstopSrcDedicated
                   : both_back        ? kEstopSrcBothBack
                                      : kEstopSrcDedicated;
      estop_flags_ = static_cast<uint8_t>((estop_src_ & 0x03U) | (in.connected ? 0x04U : 0) |
                                          (steer_mode == 3 ? 0x08U : 0));
      push(RecType::kEstop, estop_flags_, modes, now, 0, last_rssi_,
           static_cast<int32_t>(last_rtt_ms_));
    } else if (!estop_now && estop_active_) {
      estop_active_ = false;
      push(RecType::kEstop, static_cast<uint8_t>(estop_flags_ | 0x80U), modes, estop_start_ms_,
           static_cast<int32_t>(now - estop_start_ms_), last_rssi_,
           static_cast<int32_t>(last_rtt_ms_));
    }

    // 5. Steering gestures (LEFT vs RIGHT, collapsed into 1 record per continuous deflection)
    // Use the inputs as the engine used them (cross-snapped), not the raw stick.
    const float ex = out.eff_valid ? out.eff_x : in.x;
    const float ey = out.eff_valid ? out.eff_y : in.y;
    const bool e_top = out.eff_valid ? out.eff_btn_top : in.btn_top;
    const bool e_bottom = out.eff_valid ? out.eff_btn_bottom : in.btn_bottom;
    const int8_t steer_dir = (!estop_now && in.connected && in.joystick_ok && fabsf(ex) >= kSteerDeadzone)
                                 ? (ex > 0.0f ? 1 : -1)
                                 : 0;
    const bool speed_now = out.hasLabel("FASTER") || out.hasLabel("SLOWER");
    if (steer_dir != steer_dir_) {
      if (steer_dir_ != 0) emitSteer(now, modes);
      if (steer_dir != 0) {
        steer_dir_ = steer_dir;
        steer_start_ms_ = now;
        steer_samples_ = 0;
        steer_peak_x_ = 0.0f;
        steer_sum_x_ = 0.0f;
        steer_peak_y_ = 0.0f;
        steer_sum_y_ = 0.0f;
        steer_connected_ = in.connected;
        steer_had_speed_ = speed_now;
      }
    }
    if (steer_dir_ != 0) {
      const float ax = fabsf(ex);
      if (ax > steer_peak_x_) steer_peak_x_ = ax;
      steer_sum_x_ += ax;
      if (fabsf(ey) > fabsf(steer_peak_y_)) steer_peak_y_ = ey;
      steer_sum_y_ += ey;
      steer_samples_++;
      if (speed_now) steer_had_speed_ = true;
    }

    // 6. Speed gestures (FASTER / SLOWER)
    const int8_t speed_dir = out.hasLabel("FASTER") ? 1 : (out.hasLabel("SLOWER") ? -1 : 0);
    const bool speed_btn_held = (speed_dir > 0 && e_top) || (speed_dir < 0 && e_bottom);
    if (speed_dir != speed_dir_) {
      if (speed_dir_ != 0) emitSpeed(now, modes);
      if (speed_dir != 0) {
        speed_dir_ = speed_dir;
        speed_start_ms_ = now;
        speed_btn_hold_ms_ = 0;
        speed_last_tick_ms_ = now;
        speed_connected_ = in.connected;
        speed_had_steer_ = (steer_dir != 0);
      }
    }
    if (speed_dir_ != 0) {
      const int32_t dt = static_cast<int32_t>(now - speed_last_tick_ms_);
      if (dt > 0 && speed_btn_held) speed_btn_hold_ms_ += static_cast<uint32_t>(dt);
      speed_last_tick_ms_ = now;
      if (steer_dir != 0) speed_had_steer_ = true;
    }

    // 7. Non-Emergency Stop gestures
    const bool stop_now = out.hasLabel("STOP");
    const bool stop_btn_held = stick_is_stop ? in.click : in.btn_a;
    if (stop_now && !stop_active_) {
      stop_active_ = true;
      stop_start_ms_ = now;
      stop_btn_hold_ms_ = 0;
      stop_last_tick_ms_ = now;
      stop_connected_ = in.connected;
      stop_btn_cfg_ = stop_button;
    } else if (stop_now && stop_active_) {
      const int32_t dt = static_cast<int32_t>(now - stop_last_tick_ms_);
      if (dt > 0 && stop_btn_held) stop_btn_hold_ms_ += static_cast<uint32_t>(dt);
      stop_last_tick_ms_ = now;
    } else if (!stop_now && stop_active_) {
      emitStop(now, modes);
    }
  }

  // Close any in-flight gestures cleanly (e.g. when entering Setup, Sleep, Demo, or Power-Off).
  void flushOpenGestures(uint32_t now_ms, uint16_t modes) {
    if (steer_dir_ != 0) emitSteer(now_ms, modes);
    if (speed_dir_ != 0) emitSpeed(now_ms, modes);
    if (stop_active_) emitStop(now_ms, modes);
    if (estop_active_) {
      estop_active_ = false;
      push(RecType::kEstop, static_cast<uint8_t>(estop_flags_ | 0x80U), modes, estop_start_ms_,
           static_cast<int32_t>(now_ms - estop_start_ms_), last_rssi_,
           static_cast<int32_t>(last_rtt_ms_));
    }
  }

  // Notify skier-initiated remote sleep/wake so sleep duration stays accurate.
  void onRemoteSleep(uint32_t now_ms, bool sleeping, uint16_t modes) {
    if (sleeping) {
      flushOpenGestures(now_ms, modes);
      sleep_started_ms_ = now_ms;
      have_sleep_start_ = true;
      logSleep(now_ms, kSleepSkierBoot, modes, 0, last_batt_pct_x10_);
    } else {
      const uint32_t sd = have_sleep_start_ ? (now_ms - sleep_started_ms_) : 0;
      have_sleep_start_ = false;
      logSleep(now_ms, kWakeSkierBoot, modes, sd, last_batt_pct_x10_);
    }
  }

  // The guide put both units to sleep to turn Bluetooth on.
  void onPhoneSleep(uint32_t now_ms, uint16_t modes) {
    flushOpenGestures(now_ms, modes);
    sleep_started_ms_ = now_ms;
    have_sleep_start_ = true;
    logSleep(now_ms, kSleepGuide, modes, 0, last_batt_pct_x10_);
  }

  // Emit periodic 5 s (awake) / 30 s (sleeping) heartbeat if due. Returns true when emitted.
  bool maybeEmitHeartbeat(const HeartbeatInput& hb) {
    if (hb.batt_pct >= 0) last_batt_pct_x10_ = hb.batt_pct * 10;
    if (!log_heartbeats_) return false;
    const uint32_t period = hb.sleeping ? kHeartbeatSleepMs : heartbeat_ms_;
    if (have_hb_ && static_cast<int32_t>(hb.now_ms - last_hb_ms_) < static_cast<int32_t>(period)) {
      return false;
    }
    const uint32_t win_ms = have_hb_ ? (hb.now_ms - last_hb_ms_) : period;
    have_hb_ = true;
    last_hb_ms_ = hb.now_ms;

    uint8_t flags = 0;
    if (hb.connected) flags |= 0x01;
    if (hb.sleeping) flags |= 0x02;
    if (hb.charging) flags |= 0x04;
    if (hb.screen_on) flags |= 0x08;
    if (hb.joy_ok) flags |= 0x10;
    if (hb.buttons_ok) flags |= 0x20;
    if (hb.alarm_muted) flags |= 0x40;
    if (hb.demo_active) flags |= 0x80;

    const uint16_t mv = clampU16(hb.batt_mv);
    const uint8_t pct = (hb.batt_pct < 0) ? 255U
                        : (hb.batt_pct > 100) ? 100U
                                              : static_cast<uint8_t>(hb.batt_pct);
    const uint8_t temp_enc = encodeTempC(hb.temp_c);
    const int32_t p0 = static_cast<int32_t>(static_cast<uint32_t>(mv) |
                                            (static_cast<uint32_t>(pct) << 16) |
                                            (static_cast<uint32_t>(temp_enc) << 24));

    int8_t rssi_avg = 0;
    int8_t rssi_min = 0;
    uint8_t rtt_avg = 0;
    uint8_t rx_pct = 0;
    if (hb_rx_count_ > 0) {
      rssi_avg = static_cast<int8_t>(hb_rssi_sum_ / static_cast<int32_t>(hb_rx_count_));
      rssi_min = hb_rssi_min_;
      const uint32_t avg_rtt = hb_rtt_sum_ / hb_rx_count_;
      rtt_avg = (avg_rtt > 255U) ? 255U : static_cast<uint8_t>(avg_rtt);
      // Expected status frames over window: awake = ~20 Hz (50 ms), sleeping = ~0.67 Hz (1500 ms).
      const uint32_t exp_period = hb.sleeping ? ski_cfg::kSleepResendMs : 50U;
      const uint32_t expected = (win_ms >= exp_period) ? (win_ms / exp_period) : 1U;
      const uint32_t pct_rx = (hb_rx_count_ * 100U) / expected;
      rx_pct = (pct_rx > 100U) ? 100U : static_cast<uint8_t>(pct_rx);
    }
    const int32_t p1 = static_cast<int32_t>(
        static_cast<uint32_t>(static_cast<uint8_t>(rssi_avg)) |
        (static_cast<uint32_t>(static_cast<uint8_t>(rssi_min)) << 8) |
        (static_cast<uint32_t>(rtt_avg) << 16) |
        (static_cast<uint32_t>(rx_pct) << 24));

    uint32_t g_x100 = static_cast<uint32_t>(hb_imu_peak_g_ * 100.0f + 0.5f);
    if (g_x100 > 4095U) g_x100 = 4095U;
    uint32_t dps = static_cast<uint32_t>(hb_imu_peak_dps_ + 0.5f);
    if (dps > 1023U) dps = 1023U;
    uint32_t loop_div10 = hb.loop_max_us / 10U;
    if (loop_div10 > 1023U) loop_div10 = 1023U;
    const int32_t p2 = static_cast<int32_t>(g_x100 | (dps << 12) | (loop_div10 << 22));

    push(RecType::kHeartbeat, flags, hb.packed_modes, hb.now_ms, p0, p1, p2);

    // Reset per-window accumulators
    hb_tx_count_ = 0;
    hb_rx_count_ = 0;
    hb_rssi_sum_ = 0;
    hb_rssi_min_ = 0;
    hb_have_rssi_ = false;
    hb_rtt_sum_ = 0;
    hb_rtt_max_ = 0;
    hb_imu_peak_g_ = 0.0f;
    hb_imu_peak_dps_ = 0.0f;
    return true;
  }

 private:
  void resetTrackers() {
    total_logged_ = 0;
    steer_dir_ = 0;
    speed_dir_ = 0;
    stop_active_ = false;
    estop_active_ = false;
    prev_joy_fault_ = false;
    prev_btn_fault_ = false;
    have_link_state_ = false;
    link_up_ = false;
    skier_reported_lost_ = false;
    have_skier_uptime_ = false;
    last_skier_uptime_ms_ = 0;
    last_rssi_ = 0;
    last_rtt_ms_ = 0;
    have_hb_ = false;
    last_hb_ms_ = 0;
    hb_tx_count_ = 0;
    hb_rx_count_ = 0;
    hb_rssi_sum_ = 0;
    hb_rssi_min_ = 0;
    hb_have_rssi_ = false;
    hb_rtt_sum_ = 0;
    hb_rtt_max_ = 0;
    hb_imu_peak_g_ = 0.0f;
    hb_imu_peak_dps_ = 0.0f;
    have_impact_log_ = false;
    fall_active_ = false;
    have_stick_counters_ = false;
    have_glitch_log_ = false;
    have_sleep_start_ = false;
    last_batt_pct_x10_ = -10;
  }

  void emitSteer(uint32_t now_ms, uint16_t modes) {
    const uint32_t dur = now_ms - steer_start_ms_;
    const float mean_x = (steer_samples_ > 0) ? (steer_sum_x_ / steer_samples_) : steer_peak_x_;
    const float mean_y = (steer_samples_ > 0) ? (steer_sum_y_ / steer_samples_) : steer_peak_y_;
    const uint8_t flags = static_cast<uint8_t>((steer_dir_ > 0 ? 0x01U : 0x00U) |
                                               (steer_connected_ ? 0x02U : 0x00U) |
                                               (steer_had_speed_ ? 0x04U : 0x00U));
    const uint16_t pk_x = clampU16(static_cast<int32_t>(steer_peak_x_ * 1000.0f + 0.5f));
    const uint16_t mn_x = clampU16(static_cast<int32_t>(mean_x * 1000.0f + 0.5f));
    const int16_t pk_y = clampS16(static_cast<int32_t>(steer_peak_y_ * 1000.0f));
    const int16_t mn_y = clampS16(static_cast<int32_t>(mean_y * 1000.0f));
    const int32_t p1 = static_cast<int32_t>(static_cast<uint32_t>(pk_x) |
                                            (static_cast<uint32_t>(mn_x) << 16));
    const int32_t p2 = static_cast<int32_t>(
        static_cast<uint32_t>(static_cast<uint16_t>(pk_y)) |
        (static_cast<uint32_t>(static_cast<uint16_t>(mn_y)) << 16));
    push(RecType::kSteer, flags, modes, steer_start_ms_, static_cast<int32_t>(dur), p1, p2);
    steer_dir_ = 0;
  }

  void emitSpeed(uint32_t now_ms, uint16_t modes) {
    const uint32_t cue_dur = now_ms - speed_start_ms_;
    const uint8_t flags = static_cast<uint8_t>((speed_dir_ < 0 ? 0x01U : 0x00U) |
                                               (speed_connected_ ? 0x02U : 0x00U) |
                                               (speed_had_steer_ ? 0x04U : 0x00U) |
                                               (speed_btn_hold_ms_ > 300 ? 0x08U : 0x00U));
    push(RecType::kSpeed, flags, modes, speed_start_ms_, static_cast<int32_t>(speed_btn_hold_ms_),
         static_cast<int32_t>(cue_dur), 0);
    speed_dir_ = 0;
  }

  void emitStop(uint32_t now_ms, uint16_t modes) {
    const uint32_t cue_dur = now_ms - stop_start_ms_;
    const uint8_t flags = static_cast<uint8_t>((stop_connected_ ? 0x01U : 0x00U) |
                                               (stop_btn_cfg_ == 2 ? 0x02U : 0x00U));
    push(RecType::kStop, flags, modes, stop_start_ms_, static_cast<int32_t>(stop_btn_hold_ms_),
         static_cast<int32_t>(cue_dur), 0);
    stop_active_ = false;
  }

  LogRecord queue_[kQueueCapacity] = {};
  size_t head_ = 0;
  size_t count_ = 0;
  uint32_t dropped_ = 0;
  uint32_t total_logged_ = 0;
  uint16_t session_id_ = 0;
  bool paused_ = false;
  bool imu_logging_enabled_ = true;
  bool enabled_ = true;
  bool log_commands_ = true;
  bool log_heartbeats_ = true;
  uint32_t heartbeat_ms_ = kHeartbeatAwakeMs;

  // Steering gesture state
  int8_t steer_dir_ = 0;
  uint32_t steer_start_ms_ = 0;
  uint32_t steer_samples_ = 0;
  float steer_peak_x_ = 0.0f;
  float steer_sum_x_ = 0.0f;
  float steer_peak_y_ = 0.0f;
  float steer_sum_y_ = 0.0f;
  bool steer_connected_ = false;
  bool steer_had_speed_ = false;

  // Speed gesture state
  int8_t speed_dir_ = 0;
  uint32_t speed_start_ms_ = 0;
  uint32_t speed_btn_hold_ms_ = 0;
  uint32_t speed_last_tick_ms_ = 0;
  bool speed_connected_ = false;
  bool speed_had_steer_ = false;

  // Stop & E-Stop gesture state
  bool stop_active_ = false;
  uint32_t stop_start_ms_ = 0;
  uint32_t stop_btn_hold_ms_ = 0;
  uint32_t stop_last_tick_ms_ = 0;
  bool stop_connected_ = false;
  uint8_t stop_btn_cfg_ = 1;

  bool estop_active_ = false;
  uint32_t estop_start_ms_ = 0;
  uint8_t estop_src_ = kEstopSrcDedicated;
  uint8_t estop_flags_ = 0;

  // Fault & link state
  bool prev_joy_fault_ = false;
  bool prev_btn_fault_ = false;
  bool have_link_state_ = false;
  bool link_up_ = false;
  uint32_t link_state_since_ms_ = 0;
  bool skier_reported_lost_ = false;
  bool have_skier_uptime_ = false;
  uint32_t last_skier_uptime_ms_ = 0;
  int8_t last_rssi_ = 0;
  uint32_t last_rtt_ms_ = 0;

  // Heartbeat window accumulators
  bool have_hb_ = false;
  uint32_t last_hb_ms_ = 0;
  uint32_t hb_tx_count_ = 0;
  uint32_t hb_rx_count_ = 0;
  int32_t hb_rssi_sum_ = 0;
  int8_t hb_rssi_min_ = 0;
  bool hb_have_rssi_ = false;
  uint32_t hb_rtt_sum_ = 0;
  uint32_t hb_rtt_max_ = 0;
  float hb_imu_peak_g_ = 0.0f;
  float hb_imu_peak_dps_ = 0.0f;

  // Passive high-G / fall & stick glitch tracking
  bool have_impact_log_ = false;
  uint32_t last_impact_log_ms_ = 0;
  bool fall_active_ = false;
  uint32_t fall_start_ms_ = 0;
  float fall_peak_g_ = 0.0f;
  bool have_stick_counters_ = false;
  uint32_t last_stick_err_ = 0;
  uint32_t last_stick_wrap_ = 0;
  bool have_glitch_log_ = false;
  uint32_t last_glitch_log_ms_ = 0;

  // Sleep & battery cache
  bool have_sleep_start_ = false;
  uint32_t sleep_started_ms_ = 0;
  int32_t last_batt_pct_x10_ = -10;
};

}  // namespace ski_ctl
