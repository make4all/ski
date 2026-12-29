// Merged Ski Guide Unit Firmware (M5StickS3 + JoyStick Hat + Dual Button + ESP-NOW)
//
// Combines:
//   - huangbj16/ski_guide: ESP-NOW radio (100 m range, ~3 ms RTT, instant reconnect, MAC pairing
//     with bench auto-learn), 200 Hz JoyStick Hat with int8 wrap-around fix (unwrap) & boot
//     centring, Dual Button open-wire unplug detection, strip-pushed display, and STATS/TRACE logs.
//   - make4all/ski: 5-Step Spoken Setup Mode (hold side BtnB at power-on; embedded WAVs + NVS save),
//     HaptiX steering (RABBIT, SWIPE, 2-ARM), 4 left-arm speed modes (HI/LO, 2-MTR SWIPE,
//     1-MTR RAMP, and NEW 1-MTR PULSE parking-sensor accelerando/ritardando), configurable
//     Stop/E-Stop buttons + optional Bingjian LATCH 5S E-Stop, bidirectional opt-in Sleep,
//     IMU fall detection, smoothed low-battery warnings, and 10 s auto-screen-off.
//   - Phone link (phone_link.h): side BtnB turns Bluetooth on for the iPhone app, only while stopped.
//
// Build & flash: make -C firmware flash T=guide

#include <LittleFS.h>
#include <M5Unified.h>
#include <Preferences.h>
#include <dual_button.h>
#include <algorithm>
#include <esp_mac.h>
#include <esp_sleep.h>
#include <esp_system.h>
#include <esp_task_wdt.h>
#include <guide_pins.h>
#include <joystick_hat.h>
#include <ski_alarm_mute.h>
#include <ski_battery.h>
#include <ski_config.h>
#include <ski_demo.h>
#include <ski_falls.h>
#include <ski_link.h>
#include <ski_phone.h>
#include <ski_plan_engine.h>
#include <ski_telemetry.h>
#include <stick_shaper.h>

#include "voice_clips.h"

using namespace ski_cfg;
using namespace ski_ctl;

// ---------------------------------------------------------------------
// Non-blocking Audio Cue Queue (tones + embedded Flash WAV clips)
// ---------------------------------------------------------------------
class SpeakerCue {
 public:
  void begin() {
    if (!kSpeakerEnabled) return;
    M5.Speaker.setVolume(kSpeakerVolume);
  }

  bool isBusy() const {
    return tone_head_ < tone_tail_ || wav_head_ < wav_tail_ || M5.Speaker.isPlaying();
  }

  void stop() {
    tone_head_ = tone_tail_ = 0;
    wav_head_ = wav_tail_ = 0;
    M5.Speaker.stop();
  }

  void playVoice(const char* clip1, const char* clip2 = nullptr) {
    if (!kSpeakerEnabled || !clip1) return;
    stop();
    M5.Speaker.setVolume(kSpeakerVolume);
    const voice::Clip* c1 = voice::find(clip1);
    const voice::Clip* c2 = clip2 ? voice::find(clip2) : nullptr;
    if (c1) {
      wav_queue_[wav_tail_++] = c1;
      if (c2) wav_queue_[wav_tail_++] = c2;
      startNextWav();
    } else {
      playConnectedChime(millis());
    }
  }

  void playConnectedChime(uint32_t now) {
    const ToneStep steps[] = {{2200, 90, 40}, {3100, 120, 0}};
    scheduleTones(now, steps, 2);
  }

  void playDisconnectAlarm(uint32_t now) {
    const ToneStep steps[] = {
        {3400, 200, 40}, {2600, 200, 40}, {3400, 200, 40}, {2600, 200, 40},
        {3400, 200, 40}, {2600, 200, 40}, {3400, 200, 40}, {2600, 200, 40},
    };
    scheduleTones(now, steps, 8, /*alarm=*/true);
  }

  void playDisconnectWarble(uint32_t now) {
    const ToneStep steps[] = {{3400, 80, 20}, {2600, 80, 0}};
    scheduleTones(now, steps, 2, /*alarm=*/true);
  }

  void playMuteAck(uint32_t now) {
    const ToneStep steps[] = {{1800, 70, 40}, {1200, 120, 0}};
    scheduleTones(now, steps, 2);  // also cuts off the siren that is playing
  }

  void playFallAlarm(uint32_t now) {
    const ToneStep steps[] = {
        {3000, 100, 30}, {2200, 100, 30}, {3000, 100, 30}, {2200, 100, 30},
        {3000, 100, 30}, {2200, 100, 30}, {3000, 100, 30}, {2200, 100, 30},
        {3000, 100, 30}, {2200, 100, 30}, {3000, 100, 30}, {2200, 100, 30},
    };
    scheduleTones(now, steps, 12, /*alarm=*/true);
  }

  void playLowBattery(uint32_t now) {
    const ToneStep steps[] = {{2400, 150, 80}, {1900, 150, 80}, {1500, 250, 40}};
    scheduleTones(now, steps, 3, /*alarm=*/true);  // the battery_low voice clip below inherits this volume
    const voice::Clip* c = voice::find("battery_low");
    if (c) {
      wav_head_ = 0;
      wav_tail_ = 1;
      wav_queue_[0] = c;
    }
  }

  void playSleepPromptChime(uint32_t now) {
    const ToneStep steps[] = {{2000, 70, 40}, {2600, 70, 40}, {2000, 80, 0}};
    scheduleTones(now, steps, 3);
  }

  void playSleepChime(uint32_t now) {
    const ToneStep steps[] = {{2600, 80, 40}, {1800, 110, 0}};
    scheduleTones(now, steps, 2);
  }

  void playWakeTick(uint32_t now) {
    const ToneStep steps[] = {{3000, 60, 0}};
    scheduleTones(now, steps, 1);
  }

  void playNoLinkBonk(uint32_t now) {
    const ToneStep steps[] = {{450, 140, 80}, {450, 180, 0}};
    scheduleTones(now, steps, 2);
  }

  void playLatchBeep(uint32_t now) {
    const ToneStep steps[] = {{2000, 80, 0}};
    scheduleTones(now, steps, 1);
  }

  void playResetBeep(uint32_t now) {
    const ToneStep steps[] = {{1200, 80, 0}};
    scheduleTones(now, steps, 1);
  }

  void playResetRefused(uint32_t now) {
    const ToneStep steps[] = {{300, 300, 0}};
    scheduleTones(now, steps, 1);
  }

  void playInputFaultBeep(uint32_t now) {
    const ToneStep steps[] = {{440, 100, 0}};
    scheduleTones(now, steps, 1);
  }

  void poll(uint32_t now) {
    if (!kSpeakerEnabled) return;
    if (tone_head_ < tone_tail_) {
      if (static_cast<int32_t>(now - tone_queue_[tone_head_].at_ms) >= 0) {
        const QueuedTone t = tone_queue_[tone_head_++];
        M5.Speaker.tone(t.freq, t.dur_ms);
      }
      return;
    }
    if (wav_head_ < wav_tail_ && !M5.Speaker.isPlaying()) {
      startNextWav();
    }
  }

 private:
  struct ToneStep {
    uint16_t freq;
    uint16_t dur_ms;
    uint16_t gap_ms;
  };
  struct QueuedTone {
    uint32_t at_ms;
    uint16_t freq;
    uint16_t dur_ms;
  };

  // Alarms and the low-battery cue play at kAlarmVolume (200); every other cue resets to the normal kSpeakerVolume.
  void scheduleTones(uint32_t now, const ToneStep* steps, size_t count, bool alarm = false) {
    if (!kSpeakerEnabled) return;
    stop();
    M5.Speaker.setVolume(alarm ? kAlarmVolume : kSpeakerVolume);
    uint32_t t = now;
    for (size_t i = 0; i < count && tone_tail_ < kMaxTones; ++i) {
      tone_queue_[tone_tail_++] = {t, steps[i].freq, steps[i].dur_ms};
      t += steps[i].dur_ms + steps[i].gap_ms;
    }
  }

  void startNextWav() {
    if (wav_head_ >= wav_tail_) return;
    const voice::Clip* c = wav_queue_[wav_head_++];
    if (c && !M5.Speaker.playWav(c->data, c->len)) {
      playConnectedChime(millis());
    }
  }

  static constexpr size_t kMaxTones = 16;
  static constexpr size_t kMaxWavs = 4;
  QueuedTone tone_queue_[kMaxTones] = {};
  size_t tone_head_ = 0, tone_tail_ = 0;
  const voice::Clip* wav_queue_[kMaxWavs] = {};
  size_t wav_head_ = 0, wav_tail_ = 0;
};

// ---------------------------------------------------------------------
// Globals & Hardware Instances
// ---------------------------------------------------------------------
constexpr uint32_t kStickPeriodMs = 5;        // 200 Hz stick poll (STOP-4)
constexpr uint32_t kImuPeriodMs = 20;         // 50 Hz IMU poll when fall detection is active
constexpr uint32_t kImuPassivePeriodMs = 50;  // 20 Hz passive IMU summary poll when fall detection is OFF
constexpr uint32_t kWiringCheckMs = 500;      // Dual Button open-wire check interval
constexpr uint32_t kDrawMs = 80;              // Display sprite refresh (~12.5 Hz when screen is on)
constexpr uint32_t kStatsMs = 10000;          // Serial STATS interval
constexpr uint32_t kPairingHintMs = 5000;     // Serial PAIRING hint repeat while unpaired
constexpr int kDrawStrips = 4;                // Strip push keeps loop < 10 ms

ski::Link radio;
JoystickHat joy;
StickShaper shaper;
DualButton buttons;
Preferences prefs;
M5Canvas canvas(&M5.Display);
SpeakerCue speaker;

PlanEngine engine;
FallAlarm fallAlarm(kFallOff);
BatteryMonitor battMon(kBatteryLowPercent, kBatteryCriticalPercent, kBatteryWarnRepeatMs,
                       kBatteryCriticalRepeatMs, kBatterySmoothingMs);
SleepPowerOffTimer sleepPowerOff(kSleepAutoPowerOffMs);
TelemetryTracker telemetry;

// Forward declarations for telemetry persistence (defined below)
uint16_t activeModes();
namespace telem {
void begin(uint32_t now, uint8_t resetReason, bool demoAtBoot);
void flush(uint32_t now, bool force = false);
void maybeFlush(uint32_t now, bool motorActive);
void pollSerial(uint32_t now);
uint8_t usedPercent();
bool isFull();
bool isReady();
uint32_t takeFlushMaxUs();
void applyLogSettings();
}  // namespace telem

// Phone link (phone_link.h, included below). ESP-NOW must stay off until bt::isOff().
namespace bt {
bool isOff();
void requestStop(PhoneOff why);
uint16_t busyFile();
}  // namespace bt

// Input & radio state
bool joyOk = false;
int8_t rawJoyX = 0, rawJoyY = 0;
bool stickClick = false;
bool lineLow[2] = {}, lineOpen[2] = {};
uint32_t lastWiringCheckMs[2] = {};

uint16_t txSeq = 0;
uint8_t lastSentDuty[kMotorCount] = {};
uint8_t lastSentFlags = 0xFF;
uint8_t lastSentSleepSeq = 0, lastSentWakeSeq = 0, lastSentAlarmSeq = 0, lastSentResetSeq = 0;
uint32_t lastTxMs = 0;

bool haveStatus = false;
bool linkEstablished = false;
uint8_t rxStreak = 0;
uint32_t lastStatusMs = 0, rttMs = 0;
uint32_t radioStartMs = 0;
int8_t rssi = 0;
bool remoteLatched = false;

bool screenOn = true;
uint32_t screenOffAtMs = 0;
bool btnBDown = false;
uint32_t btnBDownMs = 0;
bool wasConnected = false;
bool wasLinkLost = false;
bool wasFalling = false;
bool streamStick = false;

StepOutput latestOut;

// Learning walkthrough: started by holding the front M5 button at power-on, or by an extra-long
// hold of the skier's BOOT button. Ended by any guide control, the skier's BOOT long hold, or by
// finishing. See runDemo().
bool demoMode = false;
ski_ctl::DemoPlayer demo;
uint8_t demoPhase = 0;  // 0 = waiting (skier link + start delay), 1 = playing, 2 = finished
uint32_t demoStartAtMs = 0, demoFinishedMs = 0;
uint8_t demoLastIdx = 255;
bool demoWasPaused = false;
bool demoArmed = false;  // guide controls seen released, so a press now means "exit"
uint8_t prevStatusFlags = 0;
uint32_t lastGuideActivityMs = 0;
uint32_t demoEnterMs = 0;
uint32_t setupEnterMs = 0;
bool fakeDiscActive = false;
uint32_t fakeDiscStartMs = 0;
int32_t cachedBattPct = -1;
int32_t cachedBattMv = 0;
int32_t cachedVbusMv = 0;
bool cachedCharging = false;
bool remoteSleeping = false;
bool sleepRadioPending = false;
bool sleepWasConnected = false;
uint32_t sleepEnteredMs = 0;
uint32_t lastSleepTxMs = 0;
bool speakerSuspended = false;
uint32_t nextDiscWarbleMs = 0;
phone::PhoneButton phoneButton;
phone::Config logSettings;  // only the logging and lock fields are used; control modes live in the engine
uint32_t lastSkiControlMs = 0;
// "Simulate link loss" from the app: wait for the skier link, then stop sending for kFakeLinkLossMs.
enum class FakeLoss : uint8_t { kNone, kWaiting, kActive };
FakeLoss fakeLoss = FakeLoss::kNone;
uint32_t fakeLossMs = 0;

uint16_t activeModes() {
  return packModes(engine.steerMode(), engine.stopButton(), engine.estopMode(),
                   engine.speedMode(), engine.fallMode());
}

// ---------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------
// Requires 2 consecutive status frames within kLinkTimeoutMs to declare link up (prevents
// fringe-range 1-packet chatter from repeatedly tripping reconnect chimes and sirens).
bool linkUp(uint32_t now) {
  if (haveStatus && (ski::elapsedMs(now, lastStatusMs) <= static_cast<int32_t>(ski::kLinkTimeoutMs))) {
    return linkEstablished;
  }
  linkEstablished = false;
  rxStreak = 0;
  return false;
}

bool buttonsFault() {
  return lineOpen[DualButton::kRed] || lineOpen[DualButton::kBlue];
}

void setScreenAwake(bool awake) {
  screenOn = awake;
  if (awake) {
    M5.Display.wakeup();
    M5.Display.setBrightness(200);
  } else {
    M5.Display.setBrightness(0);
    M5.Display.sleep();
  }
}

void ensureSpeakerAwake() {
  if (!speakerSuspended) return;
  if (kSpeakerEnabled) {
    M5.Speaker.begin();
    M5.Speaker.setVolume(kSpeakerVolume);
  }
  speakerSuspended = false;
}

void beginSleepRadioHandshake(uint32_t now, bool wasConn) {
  sleepRadioPending = true;
  sleepWasConnected = wasConn;
  sleepEnteredMs = now;
  lastSleepTxMs = now;
}

// Times the return of the skier link, from the loop pass that noticed the control. Printed over USB.
bool linkBackTiming = false;
bool linkBackFromBt = false;
uint32_t linkBackStartMs = 0;

void wakeHardwareFromSleep(uint32_t now) {
  static uint32_t nextResumeTryMs = 0;
  static uint16_t resumeFailures = 0;
  sleepPowerOff.reset();
  sleepRadioPending = false;
  sleepWasConnected = false;
  remoteSleeping = false;
  ensureSpeakerAwake();
  if (radio.isSuspended() && !linkBackTiming) {
    linkBackTiming = true;
    linkBackFromBt = !bt::isOff();
    linkBackStartMs = now;
  }
  bt::requestStop(kPhoneOffSkiing);  // no effect if Bluetooth is off
  if (radio.isSuspended()) {
    if (!bt::isOff()) {  // Wi-Fi may not start until Bluetooth has let go of the radio; loop() calls again
      wasConnected = false;
      nextDiscWarbleMs = now + 1500;
      return;
    }
    if (resumeFailures > 0 && static_cast<int32_t>(now - nextResumeTryMs) < 0) return;  // back off
    if (radio.resume()) {
      resumeFailures = 0;
      // Give the skier 1.5 s to reply after radio restart before any link-lost warble can fire.
      wasConnected = false;
      linkEstablished = false;
      rxStreak = 0;
      lastStatusMs = now;
      nextDiscWarbleMs = now + 1500;
      Serial.println("WAKE: Wi-Fi radio resumed");
    } else {
      resumeFailures++;
      nextResumeTryMs = now + 250;  // Link::resume() rolled back, so the retry starts clean
      if (resumeFailures == 1 || resumeFailures % 20 == 0) {
        telemetry.logFault(now, kFaultRadioResumeFail, activeModes(), resumeFailures);
      }
      Serial.printf("WAKE: Wi-Fi resume FAILED (attempt %u), retrying\n",
                    static_cast<unsigned>(resumeFailures));
    }
  }
}

void loadSettings(EngineConfig& cfg) {
  if (!prefs.begin("ski", false)) return;
  if (prefs.getUChar("cfg_ver", 0) < kSettingsVersion) {
    // Once per unit: take the 2026-12-26 control settings. Fall mode keeps its saved value.
    prefs.putUChar("steer", kDefaultSteerMode);
    prefs.putUChar("stopbtn", kDefaultStopButton);
    prefs.putUChar("estop", kDefaultEstopMode);
    prefs.putUChar("speed", kDefaultSpeedMode);
    prefs.putUChar("cfg_ver", kSettingsVersion);
    Serial.println("SETTINGS: control modes set to the 2026-12-26 defaults");
  }
  uint8_t v;
  v = prefs.getUChar("steer", cfg.steer_mode);
  if (v >= 1 && v <= kNumSteerModes) cfg.steer_mode = v;
  v = prefs.getUChar("stopbtn", cfg.stop_button);
  if (v >= 1 && v <= kNumStopButtons) cfg.stop_button = v;
  v = prefs.getUChar("estop", cfg.estop_mode);
  if (v >= 1 && v <= kNumEstopModes) cfg.estop_mode = v;
  v = prefs.getUChar("speed", cfg.speed_mode);
  if (v >= 1 && v <= kNumSpeedModes) cfg.speed_mode = v;
  v = prefs.getUChar("fall", cfg.fall_mode);
  if (v >= 1 && v <= kNumFallModes) cfg.fall_mode = v;
  v = prefs.getUChar("log_mode", logSettings.log_mode);
  if (phone::validLogMode(v)) logSettings.log_mode = v;
  v = prefs.getUChar("log_flags", logSettings.streams);
  if ((v & ~phone::kStreamsAll) == 0) logSettings.streams = v;
  v = prefs.getUChar("hb_s", logSettings.heartbeat_s);
  if (phone::validHeartbeat(v)) logSettings.heartbeat_s = v;
  logSettings.auto_clear = prefs.getUChar("auto_clear", 1) != 0;
  logSettings.locked = prefs.getUChar("locked", 0) != 0;
  prefs.end();
}

bool saveSettings() {
  if (!prefs.begin("ski", false)) return false;
  bool ok = true;
  const auto put = [&ok](const char* key, uint8_t v) { ok = prefs.putUChar(key, v) == 1 && ok; };
  put("steer", engine.steerMode());
  put("stopbtn", engine.stopButton());
  put("estop", engine.estopMode());
  put("speed", engine.speedMode());
  put("fall", engine.fallMode());
  put("log_mode", logSettings.log_mode);
  put("log_flags", logSettings.streams);
  put("hb_s", logSettings.heartbeat_s);
  put("auto_clear", logSettings.auto_clear ? 1 : 0);
  put("locked", logSettings.locked ? 1 : 0);
  prefs.end();
  return ok;
}

void speakSetupStep(uint8_t step, bool includeHeader) {
  char valName[24];
  const char* hdr = nullptr;
  switch (step) {
    case 1:
      hdr = "setup_steer";
      snprintf(valName, sizeof(valName), "steer_%u", engine.draftSteer());
      break;
    case 2:
      hdr = "setup_stop";
      snprintf(valName, sizeof(valName), "stop_%u", engine.draftStop());
      break;
    case 3:
      hdr = "setup_back_estop";
      snprintf(valName, sizeof(valName), "back_estop_%u", engine.draftEstop());
      break;
    case 4:
      hdr = "setup_speed";
      snprintf(valName, sizeof(valName), "speed_%u", engine.draftSpeed());
      break;
    default:
      hdr = "setup_fall";
      snprintf(valName, sizeof(valName), "fall_%u", engine.draftFall());
      break;
  }
  if (includeHeader) {
    speaker.playVoice(hdr, valName);
  } else {
    speaker.playVoice(valName);
  }
}

void printPairingLine() {
  uint8_t mac[6];
  ski::Link::ownMac(mac);
  Serial.printf("PAIRING: copy into firmware/libraries/SkiLink/src/ski_pairing.h:\n"
                "  constexpr uint8_t kGuideMac[6] = %s;\n",
                ski::Link::macToInitializer(mac).c_str());
}

// ---------------------------------------------------------------------
// Hardware Polling
// ---------------------------------------------------------------------
void readStick(uint32_t now) {
  int8_t x = 0, y = 0;
  bool click = false;
  const bool ok = joy.read(x, y, click) || (joy.present() && joy.read(x, y, click));
  if (ok != joyOk) {
    Serial.println(ok ? "Stick back" : "Stick FAULT: JoyStick Hat not answering");
  }
  joyOk = ok;
  if (ok) {
    rawJoyX = x;
    rawJoyY = y;
    stickClick = click;
    shaper.update(x, y);
  } else {
    rawJoyX = rawJoyY = 0;
    stickClick = false;
  }

  static uint8_t streamDiv = 0;
  if (streamStick && ++streamDiv >= 4) {  // 50 Hz
    streamDiv = 0;
    Serial.printf("STICK t=%lu x=%4d y=%4d sx=%+0.2f sy=%+0.2f click=%d ok=%d blue=%d red=%d a=%d b=%d\n",
                  (unsigned long)now, rawJoyX, rawJoyY, shaper.x(), shaper.y(), stickClick ? 1 : 0,
                  joyOk ? 1 : 0, lineLow[DualButton::kBlue] ? 1 : 0,
                  lineLow[DualButton::kRed] ? 1 : 0, M5.BtnA.isPressed() ? 1 : 0,
                  M5.BtnB.isPressed() ? 1 : 0);
  }
}

void readButtons(uint32_t now) {
  for (int i = 0; i < 2; ++i) {
    const auto b = static_cast<DualButton::Button>(i);
    const bool low = buttons.pressed(b);
    if (low && (!lineLow[i] || now - lastWiringCheckMs[i] >= kWiringCheckMs)) {
      lastWiringCheckMs[i] = now;
      const bool open = (buttons.check(b) == DualButton::Wiring::kOpen);
      if (open != lineOpen[i]) {
        Serial.printf("%s button %s\n", i == DualButton::kRed ? "Red" : "Blue",
                      open ? "UNPLUGGED: both buttons ignored" : "back");
      }
      lineOpen[i] = open;
    } else if (!low && lineOpen[i]) {
      Serial.printf("%s button back\n", i == DualButton::kRed ? "Red" : "Blue");
      lineOpen[i] = false;
    }
    lineLow[i] = low;
  }
}

void sendMotorFrame(uint32_t now, const uint8_t duty[kMotorCount], bool force) {
  uint8_t flags = 0;
  if (engine.isSleeping()) flags |= ski::kMotorFlagSleeping;
  if (engine.isLatched()) flags |= ski::kMotorFlagLatched;
  if (!joyOk || buttonsFault()) flags |= ski::kMotorFlagInputFault;
  if (engine.isLatchedEstopMode()) flags |= ski::kMotorFlagLatchEnabled;
  if (demoMode) flags |= ski::kMotorFlagDemo;

  const uint8_t sl_seq = engine.sleepSeq();
  const uint8_t wk_seq = engine.wakeSeq();
  const uint8_t al_seq = engine.alarmSeq();
  const uint8_t rs_seq = engine.resetSeq();

  const bool changed = force || (flags != lastSentFlags) ||
                       (memcmp(duty, lastSentDuty, kMotorCount) != 0) ||
                       (sl_seq != lastSentSleepSeq) || (wk_seq != lastSentWakeSeq) ||
                       (al_seq != lastSentAlarmSeq) || (rs_seq != lastSentResetSeq);

  bool anyMotorOn = false;
  for (uint8_t i = 0; i < kMotorCount; ++i) {
    if (duty[i] > 0) {
      anyMotorOn = true;
      break;
    }
  }
  const uint32_t period = engine.isSleeping() ? kSleepResendMs
                          : anyMotorOn        ? ski::kStatePeriodMs
                                              : ski::kIdleStatePeriodMs;
  if (!changed && (now - lastTxMs < period)) return;

  ski::MotorFrame f = {};
  f.hdr = ski::makeHeader(ski::kMsgMotors, flags);
  f.seq = txSeq++;
  memcpy(f.duty, duty, kMotorCount);
  f.freq = kVibraFreqIndex;
  f.sleep_seq = sl_seq;
  f.wake_seq = wk_seq;
  f.alarm_seq = al_seq;
  f.reset_seq = rs_seq;
  f.guide_ms = now;

  radio.send(&f, sizeof(f));
  telemetry.onTxFrame();
  memcpy(lastSentDuty, duty, kMotorCount);
  lastSentFlags = flags;
  lastSentSleepSeq = sl_seq;
  lastSentWakeSeq = wk_seq;
  lastSentAlarmSeq = al_seq;
  lastSentResetSeq = rs_seq;
  lastTxMs = now;
}

// True while the guide is touching any control (stick off-centre, click, Blue/Red, front, side B).
bool guideControlActive() {
  return fabsf(shaper.x()) > 0.3f || fabsf(shaper.y()) > 0.3f || stickClick ||
         lineLow[DualButton::kRed] || lineLow[DualButton::kBlue] || M5.BtnA.isPressed() ||
         M5.BtnB.isPressed();
}

// The same test the engine uses to wake from sleep. The side button is not a skiing control.
bool skiControlActive() {
  return fabsf(shaper.x()) >= kSteerDeadzone || fabsf(shaper.y()) >= kSteerDeadzone || stickClick ||
         lineLow[DualButton::kRed] || lineLow[DualButton::kBlue] || M5.BtnA.isPressed();
}

void startDemo(uint32_t now, DemoLogEvent startSource = kDemoStartBoot) {
  telemetry.flushOpenGestures(now, activeModes());
  if (engine.isSleeping()) engine.forceWake(now);
  engine.resetIdle(now);
  demo = ski_ctl::DemoPlayer();
  demoMode = true;
  demoPhase = 0;
  demoEnterMs = now;
  demoStartAtMs = now + 1200;  // let any skier-side acknowledgement cue finish first
  demoLastIdx = 255;
  demoWasPaused = false;
  demoArmed = false;
  setScreenAwake(true);
  screenOffAtMs = now + kScreenTimeoutMs;
  telemetry.logDemo(now, startSource, activeModes(), 0, 0);
  Serial.println("DEMO: started");
}

void exitDemo(uint32_t now, DemoLogEvent exitReason = kDemoExitGuide) {
  demoMode = false;
  const uint32_t segs = (demoLastIdx == 255) ? 0 : static_cast<uint32_t>(demoLastIdx + 1);
  telemetry.logDemo(now, exitReason, activeModes(), segs, now - demoEnterMs);
  if (engine.isSleeping()) engine.forceWake(now);
  engine.resetIdle(now);
  const uint8_t off[kMotorCount] = {};
  sendMotorFrame(now, off, true);  // flags drop the demo bit, so the skier gets its own buttons back
  screenOffAtMs = now + kScreenTimeoutMs;
  if (M5.BtnB.isPressed()) phoneButton.ignoreUntilUp();  // don't let this press start Bluetooth
  speaker.playWakeTick(now);
  Serial.println("DEMO: ended");
}

void handleRx(uint32_t now) {
  ski::RxPacket p;
  while (radio.receive(p)) {
    ski::StatusFrame s;
    if (!ski::parseFrame(p.data, p.len, ski::kMsgStatus, s)) continue;

    if (!radio.hasPeer()) {
      radio.setPeer(p.src);
      const int32_t macHi = static_cast<int32_t>((static_cast<uint32_t>(p.src[0]) << 8) | p.src[1]);
      const int32_t macLo = static_cast<int32_t>(
          (static_cast<uint32_t>(p.src[2]) << 24) | (static_cast<uint32_t>(p.src[3]) << 16) |
          (static_cast<uint32_t>(p.src[4]) << 8) | p.src[5]);
      telemetry.logLink(now, kLinkPeerLearned, activeModes(), macLo, macHi, 0);
      Serial.printf("Learned skier MAC %s. For fixed pairing put this in ski_pairing.h:\n"
                    "  constexpr uint8_t kSkierMac[6] = %s;\n",
                    ski::Link::macToString(p.src).c_str(),
                    ski::Link::macToInitializer(p.src).c_str());
    }

    const int32_t rtt = ski::elapsedMs(p.rx_ms, s.echo_guide_ms);
    rttMs = (rtt > 0) ? static_cast<uint32_t>(rtt) : 0;
    rssi = p.rssi;
    telemetry.onRxStatus(now, activeModes(), rssi, rttMs, s.uptime_ms,
                         (s.hdr.flags & ski::kStatusLinkLost) != 0);
    if (haveStatus &&
        ski::elapsedMs(p.rx_ms, lastStatusMs) <= static_cast<int32_t>(ski::kLinkTimeoutMs)) {
      if (rxStreak < 2) rxStreak++;
    } else {
      rxStreak = 1;
    }
    haveStatus = true;
    lastStatusMs = p.rx_ms;
    if (rxStreak >= 2) linkEstablished = true;
    remoteLatched = (s.hdr.flags & ski::kStatusLatched) != 0;
    remoteSleeping = (s.hdr.flags & ski::kStatusSleeping) != 0;

    // Skier BOOT demo requests (edges, so a request held for a few frames acts once)
    const uint8_t newFlags = s.hdr.flags & static_cast<uint8_t>(~prevStatusFlags);
    prevStatusFlags = s.hdr.flags;
    if ((newFlags & ski::kStatusDemoToggle) && kSkierDemoEnabled) {
      if (demoMode) {
        exitDemo(now, kDemoExitSkier);
      } else if (!engine.isInSetup() && !logSettings.locked &&
                 ski::elapsedMs(now, lastGuideActivityMs) >= static_cast<int32_t>(kDemoMinIdleMs)) {
        startDemo(now, kDemoStartSkier);
      } else {
        telemetry.logDemo(now, kDemoRefusedBusy, activeModes(), 0, 0);
        Serial.println("DEMO request from skier ignored (guide busy or settings locked)");
        speaker.playResetRefused(now);
      }
    }
    if ((newFlags & ski::kStatusDemoNext) && demoMode && demoPhase == 1) demo.next(now);

    // Skier pressed BOOT to silence the 5 s latched E-Stop buzz (latch stays set until guide resets)
    if ((s.hdr.flags & ski::kStatusAlarmSilenced) && engine.silenceLatchedAlarm()) {
      Serial.println("SKIER BOOT -> SILENCED ALARM (still latched until 1 s Stop hold)");
      const uint8_t off[kMotorCount] = {};
      sendMotorFrame(now, off, true);
    }

    // Handle skier BOOT long-press Sleep / Wake requests
    if (!engine.isInSetup()) {
      if ((s.hdr.flags & ski::kStatusSkierSleepReq) && !engine.isSleeping()) {
        if (engine.setRemoteSleep(true, now)) {
          telemetry.onRemoteSleep(now, true, activeModes());
          telem::flush(now, true);
          Serial.println("SKIER BOOT -> SLEEP");
          ensureSpeakerAwake();
          speaker.playSleepChime(now);
          if (screenOn && !kScreenAlwaysOn) setScreenAwake(false);
          beginSleepRadioHandshake(now, true);
          const uint8_t off[kMotorCount] = {};
          sendMotorFrame(now, off, true);
        }
      } else if ((s.hdr.flags & ski::kStatusSkierWakeReq) && engine.isSleeping()) {
        if (engine.setRemoteSleep(false, now)) {
          wakeHardwareFromSleep(now);
          telemetry.onRemoteSleep(now, false, activeModes());
          Serial.println("SKIER BOOT -> WAKE");
          speaker.playWakeTick(now);
          const uint8_t off[kMotorCount] = {};
          sendMotorFrame(now, off, true);
        }
      }
    }
  }
}

// ---------------------------------------------------------------------
// Display Rendering (Portrait 135x240, pushed in 4 non-blocking strips)
// ---------------------------------------------------------------------
uint16_t motorColor565(uint8_t duty) {
  if (duty == 0) return canvas.color565(32, 32, 32);
  const uint8_t r = static_cast<uint8_t>(32 + (223 * duty) / 15);
  const uint8_t g = static_cast<uint8_t>(32 - (16 * duty) / 15);
  return canvas.color565(r, g, 16);
}

void renderSetup() {
  canvas.fillSprite(canvas.color565(10, 16, 36));
  canvas.fillRect(0, 0, 135, 26, canvas.color565(30, 58, 138));
  canvas.setFont(&fonts::Font2);
  canvas.setTextColor(TFT_WHITE);

  const uint8_t step = engine.setupStep();
  const char* titles[6] = {
      "", "SETUP 1/5: STEER", "SETUP 2/5: STOP", "SETUP 3/5: ESTOP",
      "SETUP 4/5: SPEED", "SETUP 5/5: FALL"};
  canvas.drawString(titles[step], 4, 5);

  int y = 34;
  if (step == 1) {
    y = 28;
    for (uint8_t i = 1; i <= kNumSteerModes; ++i) {
      const bool sel = (i == engine.draftSteer());
      canvas.setTextColor(sel ? TFT_GREEN : TFT_LIGHTGREY);
      canvas.setCursor(6, y);
      canvas.printf("%s%s", sel ? "> " : "  ", steerLabel(i));
      y += 18;
    }
    canvas.setTextColor(TFT_CYAN);
    if (engine.draftSteer() == 1) {
      canvas.drawString("1-2x hop / 3x 1sd", 6, 158);
      canvas.drawString("80ms SOA d15", 6, 175);
    } else if (engine.draftSteer() == 2) {
      canvas.drawString("Brush / 1sd rail", 6, 158);
      canvas.drawString("55-120ms d15", 6, 175);
    } else if (engine.draftSteer() == 3) {
      canvas.drawString("L/R wrists d13", 6, 158);
      canvas.drawString("E-Stop = both d15", 6, 175);
    } else if (engine.draftSteer() == 4) {
      canvas.drawString("Steady phantom", 6, 158);
      canvas.drawString("Power-law d0-15", 6, 175);
    } else if (engine.draftSteer() == 5) {
      canvas.drawString("Dyn pan 1Hz d15", 6, 158);
      canvas.drawString("100ms exp L<->R", 6, 175);
    } else if (engine.draftSteer() == 6) {
      canvas.drawString("Cresc / 3x 1sd", 6, 158);
      canvas.drawString("35ms SOA d12-15", 6, 175);
    } else {
      canvas.drawString("1-side freq+amp", 6, 158);
      canvas.drawString("2.2-10Hz d10-15", 6, 175);
    }
  } else if (step == 2) {
    for (uint8_t i = 1; i <= kNumStopButtons; ++i) {
      const bool sel = (i == engine.draftStop());
      canvas.setTextColor(sel ? TFT_GREEN : TFT_LIGHTGREY);
      canvas.setCursor(6, y);
      canvas.printf("%s%s", sel ? "> " : "  ", stopBtnLabel(i));
      y += 22;
    }
    canvas.setTextColor(TFT_YELLOW);
    if (engine.draftStop() == 1) {
      canvas.drawString("Stop: StickClk", 6, 100);
      canvas.drawString("2xClk: Chk/Slp", 6, 118);
      canvas.drawString("E-Stop: FrontM5", 6, 136);
      canvas.drawString("Blue=Fst Red=Slw", 6, 154);
    } else {
      canvas.drawString("Stop: FrontM5", 6, 100);
      canvas.drawString("2xM5: Chk/Slp", 6, 118);
      canvas.drawString("E-Stop: StickClk", 6, 136);
      canvas.drawString("Blue=Fst Red=Slw", 6, 154);
    }
  } else if (step == 3) {
    for (uint8_t i = 1; i <= kNumEstopModes; ++i) {
      const bool sel = (i == engine.draftEstop());
      canvas.setTextColor(sel ? TFT_GREEN : TFT_LIGHTGREY);
      canvas.setCursor(6, y);
      canvas.printf("%s%s", sel ? "> " : "  ", estopModeLabel(i));
      y += 22;
    }
    canvas.setTextColor(TFT_YELLOW);
    if (engine.draftEstop() == 1) {
      canvas.drawString("Hold to E-Stop +", 6, 120);
      canvas.drawString("Blue+Red squeeze", 6, 138);
    } else if (engine.draftEstop() == 2) {
      canvas.drawString("Hold E-Stop only;", 6, 120);
      canvas.drawString("Blue+Red = Slow", 6, 138);
    } else {
      canvas.drawString("5s all-mtr latch", 6, 120);
      canvas.drawString("Hold Stop 1s rst", 6, 138);
    }
  } else if (step == 4) {
    for (uint8_t i = 1; i <= kNumSpeedModes; ++i) {
      const bool sel = (i == engine.draftSpeed());
      canvas.setTextColor(sel ? TFT_GREEN : TFT_LIGHTGREY);
      canvas.setCursor(6, y);
      canvas.printf("%s%s", sel ? "> " : "  ", speedModeLabel(i));
      y += 22;
    }
    canvas.setTextColor(TFT_YELLOW);
    if (engine.draftSpeed() == 1) {
      canvas.drawString("Fast: Low d10", 6, 134);
      canvas.drawString("Slow: Upp d15", 6, 152);
    } else if (engine.draftSpeed() == 2) {
      canvas.drawString("Fast: Low 2x d15", 6, 134);
      canvas.drawString("Slow: Upp 1x d15", 6, 152);
    } else if (engine.draftSpeed() == 3) {
      canvas.drawString("Fast: Low d0->15", 6, 134);
      canvas.drawString("Slow: Upp d15->0", 6, 152);
    } else {
      canvas.drawString("Fast: Low accel", 6, 134);
      canvas.drawString("Slow: Upp decel", 6, 152);
    }
  } else {
    for (uint8_t i = 1; i <= kNumFallModes; ++i) {
      const bool sel = (i == engine.draftFall());
      canvas.setTextColor(sel ? TFT_GREEN : TFT_LIGHTGREY);
      canvas.setCursor(6, y);
      canvas.printf("%s%s", sel ? "> " : "  ", fallModeLabel(i));
      y += 22;
    }
  }

  canvas.fillRect(0, 196, 135, 44, canvas.color565(22, 33, 62));
  canvas.setTextColor(TFT_WHITE);
  canvas.drawString("U/D:Pick L/R:Tab", 4, 202);
  canvas.drawString("Side B: Save/Exit", 4, 220);
}

void renderNormal(uint32_t now, bool connected) {
  const bool latched = engine.isLatched();
  canvas.fillSprite(latched ? canvas.color565(80, 0, 0) : TFT_BLACK);

  // Top status bar
  uint16_t barColor = engine.isSleeping() ? canvas.color565(30, 30, 110)
                      : connected         ? canvas.color565(0, 90, 0)
                                          : canvas.color565(120, 0, 0);
  canvas.fillRect(0, 0, 135, 34, barColor);
  canvas.setFont(&fonts::Font2);
  canvas.setTextColor(TFT_WHITE);
  canvas.setCursor(4, 1);
  if (engine.isSleeping()) {
    canvas.printf("%s SLEEP", steerLabel(engine.steerMode()));
  } else if (connected) {
    canvas.printf("%s %ddBm", steerLabel(engine.steerMode()), rssi);
  } else {
    canvas.printf("%s NO LNK", steerLabel(engine.steerMode()));
  }
  canvas.setCursor(4, 17);
  canvas.setTextColor(canvas.color565(180, 220, 255));
  const char* spTag = (engine.speedMode() == 4) ? "PLS"
                      : (engine.speedMode() == 3) ? "RMP"
                      : (engine.speedMode() == 2) ? "SWP"
                                                  : "H/L";
  const char* esTag = (engine.estopMode() == 3) ? "LTC"
                      : (engine.estopMode() == 2) ? "MOM"
                                                  : "+BK";
  canvas.printf("%s %s %lums", spTag, esTag, (unsigned long)(connected ? rttMs : 0));

  // Skier body diagram (viewed from behind)
  const uint16_t outline = canvas.color565(90, 90, 90);
  canvas.drawCircle(67, 50, 13, outline);
  canvas.drawRoundRect(28, 67, 79, 98, 10, outline);
  canvas.drawLine(28, 73, 12, 136, outline);
  canvas.drawLine(106, 73, 122, 136, outline);

  static constexpr int kMotorXY[kMotorCount][2] = {
      {42, 95}, {92, 95}, {14, 122}, {14, 148}, {120, 148}};
  const bool showAllAlert = latestOut.hasLabel("LINK LOST!");
  for (uint8_t i = 0; i < kMotorCount; ++i) {
    if (i == kLeftArm2 && !kHasLeftArm2) continue;
    const uint8_t d = showAllAlert ? kDutyStrong : latestOut.duty[i];
    canvas.fillCircle(kMotorXY[i][0], kMotorXY[i][1], 10, motorColor565(d));
    canvas.drawCircle(kMotorXY[i][0], kMotorXY[i][1], 10, outline);
  }

  // Bottom cue labels
  canvas.setFont(&fonts::Font2);
  canvas.setTextColor(TFT_WHITE);
  int y = 174;
  for (uint8_t i = 0; i < latestOut.label_count; ++i) {
    if (latestOut.labels[i]) {
      canvas.drawString(latestOut.labels[i], 4, y);
      y += 20;
    }
  }
  if (latched) {
    canvas.setTextColor(TFT_YELLOW);
    canvas.drawString("Hold Stop 1s rst", 4, 220);
  } else if (kTelemetryEnabled) {
    canvas.setCursor(74, 222);
    if (!telem::isReady()) {
      canvas.setTextColor(TFT_RED);
      canvas.print("LOG ERR");
    } else if (telem::isFull()) {
      canvas.setTextColor(TFT_RED);
      canvas.print("LOG FULL");
    } else {
      canvas.setTextColor(telemetry.imuLoggingEnabled() ? canvas.color565(110, 140, 170)
                                                        : TFT_YELLOW);
      canvas.printf("LOG %2u%%", static_cast<unsigned>(telem::usedPercent()));
    }
  }
  (void)now;
}

// ---------------------------------------------------------------------
// Learning Walkthrough: plays every signal the skier can receive, in order
// ---------------------------------------------------------------------
// Start: hold the FRONT M5 button while powering the guide on, or hold the skier's BOOT ~5 s.
// Needs the skier unit powered and linked. Skier BOOT tap = next cue, BOOT hold = exit. ANY guide
// control (stick, click, Blue, Red, front, side B) ends the demo at once, so E-Stop and steering
// are never locked out by a demo started by mistake. Patterns come from the normal engine with
// your saved Setup choices.
void drawDemoMotors(const uint8_t duty[kMotorCount]) {
  const uint16_t outline = canvas.color565(90, 90, 90);
  canvas.drawCircle(67, 120, 13, outline);
  canvas.drawRoundRect(28, 137, 79, 80, 10, outline);
  canvas.drawLine(28, 143, 12, 190, outline);
  canvas.drawLine(106, 143, 122, 190, outline);
  static constexpr int kXY[kMotorCount][2] = {{42, 165}, {92, 165}, {14, 185}, {14, 205}, {120, 205}};
  for (uint8_t i = 0; i < kMotorCount; ++i) {
    if (i == kLeftArm2 && !kHasLeftArm2) continue;
    canvas.fillCircle(kXY[i][0], kXY[i][1], 9, motorColor565(duty[i]));
    canvas.drawCircle(kXY[i][0], kXY[i][1], 9, outline);
  }
}

void renderDemo(const char* head, const char* title, const char* note, const uint8_t duty[kMotorCount]) {
  canvas.fillSprite(TFT_BLACK);
  canvas.fillRect(0, 0, 135, 20, canvas.color565(90, 60, 0));
  canvas.setFont(&fonts::Font2);
  canvas.setTextColor(TFT_WHITE);
  canvas.setCursor(4, 2);
  canvas.print(head);
  canvas.setTextColor(TFT_YELLOW);
  canvas.setCursor(4, 28);
  canvas.setTextWrap(true);
  canvas.print(title);
  canvas.setTextColor(canvas.color565(180, 220, 255));
  canvas.setCursor(4, 64);
  canvas.print(note);
  drawDemoMotors(duty);
  canvas.setTextColor(canvas.color565(140, 140, 140));
  canvas.drawString("Skier BOOT: tap=next", 4, 212);
  canvas.drawString("hold=exit  any key=exit", 4, 226);
}

void runDemo(uint32_t now) {
  static int strip = -1;
  static uint32_t lastDraw = 0;
  if (radio.isSuspended()) wakeHardwareFromSleep(now);  // demo started from the app
  const uint8_t off[kMotorCount] = {};
  uint8_t duty[kMotorCount] = {};
  const char* head = "DEMO";
  const char* title = "";
  const char* note = "";

  // Any real guide control ends the demo (after they have all been seen released once).
  const bool touched = guideControlActive();
  if (!demoArmed) {
    if (!touched) demoArmed = true;
  } else if (touched) {
    Serial.println("DEMO: guide control pressed -> exit");
    exitDemo(now, kDemoExitGuide);
    return;
  }

  if (demoPhase == 0) {
    title = "Starting...";
    note = "Waiting for skier link";
    sendMotorFrame(now, off, false);
    if (linkUp(now) && ski::elapsedMs(now, demoStartAtMs) >= 0) {
      demo.begin(now);
      demoPhase = 1;
      Serial.println("DEMO: playing");
    }
  } else if (demoPhase == 1) {
    demo.tick(now);
    if (demo.done()) {
      demoPhase = 2;
      demoFinishedMs = now;
      Serial.println("DEMO: complete");
    } else {
      const ski_ctl::DemoSegment& seg = demo.segment();
      title = seg.title;
      note = seg.note;
      static char headBuf[24];
      snprintf(headBuf, sizeof(headBuf), "DEMO %u/%u", static_cast<unsigned>(demo.index() + 1),
               static_cast<unsigned>(ski_ctl::kDemoSegmentCount));
      head = headBuf;
      if (demo.index() != demoLastIdx) {
        demoLastIdx = demo.index();
        Serial.printf("DEMO %u/%u: %s - %s\n", static_cast<unsigned>(demoLastIdx + 1),
                      static_cast<unsigned>(ski_ctl::kDemoSegmentCount), seg.title, seg.note);
        speaker.playWakeTick(now);  // tick marks the start of each cue
      }

      ski_ctl::DemoEvent ev;
      bool force = false;
      if (demo.takeEvent(ev)) {
        force = true;
        if (ev == ski_ctl::DemoEvent::kLowBattery) engine.triggerLowBatteryHaptic(now);
        if (ev == ski_ctl::DemoEvent::kSleep) engine.forceSleep(now);
        if (ev == ski_ctl::DemoEvent::kWake) engine.forceWake(now);
      }

      const StepOutput out = engine.step(demo.input(now, engine.stopButton()));
      memcpy(duty, out.duty, kMotorCount);
      if (demo.fallActive(now)) {
        ski_cfg::applyEmergencySiren(duty, now, kHasLeftArm2);
      }
      latestOut = out;

      const bool paused = demo.txPaused(now);
      if (!paused) sendMotorFrame(now, duty, force || demoWasPaused);  // paused = silence, so the skier's own watchdog fires
      demoWasPaused = paused;
      if (paused) memset(duty, 0, sizeof(duty));
    }
  } else {
    title = "Demo complete";
    note = "Back to normal";
    sendMotorFrame(now, off, false);
    if (now - demoFinishedMs >= 2000) {
      exitDemo(now, kDemoCompleted);
      return;
    }
  }

  if (strip < 0 && now - lastDraw >= kDrawMs * 2) {
    lastDraw = now;
    renderDemo(head, title, note, duty);
    strip = 0;
  }
  if (strip >= 0) {
    const int h = (canvas.height() + kDrawStrips - 1) / kDrawStrips;
    M5.Display.setClipRect(0, strip * h, canvas.width(), h);
    canvas.pushSprite(0, 0);
    M5.Display.clearClipRect();
    if (++strip == kDrawStrips) strip = -1;
  } else {
    delay(2);
  }
}

// ---------------------------------------------------------------------
// Power button (handled by the M5PM1 power chip): boot / power-off / program-mode sounds
// ---------------------------------------------------------------------
namespace pwrbtn {

constexpr uint8_t kPmicAddr = 0x6E;
constexpr uint8_t kRegIrqButton = 0x42;  // bit 2 = double click, write 0 to clear
constexpr uint8_t kRegStatus = 0x48;     // bit 0 = button is down
constexpr uint8_t kRegConfig1 = 0x49;    // bit 0 = disable the chip's single-click reset
constexpr uint8_t kRegConfig2 = 0x4A;    // bit 0 = disable the chip's own double-click power-off
constexpr uint32_t kI2cHz = 100000;

bool owned = false;               // firmware handles the power button
volatile bool taken = false;      // chip's own single-click reset + double-click off are disabled
volatile uint32_t lastLoopMs = 0; // 0 until loop() is running

// While taken, a single click does nothing (no accidental reboot mid-run) and a double click is ours.
bool take() {
  taken = M5.In_I2C.bitOn(kPmicAddr, kRegConfig2, 0x01, kI2cHz) &&
          M5.In_I2C.bitOn(kPmicAddr, kRegConfig1, 0x01, kI2cHz);
  return taken;
}

void release() {
  if (M5.getBoard() != m5::board_t::board_M5StickS3) return;
  const bool a = M5.In_I2C.bitOff(kPmicAddr, kRegConfig1, 0x01, kI2cHz);
  const bool b = M5.In_I2C.bitOff(kPmicAddr, kRegConfig2, 0x01, kI2cHz);
  taken = !(a && b);
}

// If loop() hangs, give the button back to the chip so the guide can still be restarted or turned off.
void hangGuard(void*) {
  for (;;) {
    vTaskDelay(pdMS_TO_TICKS(500));
    const uint32_t last = lastLoopMs;
    if (taken && last != 0 && static_cast<int32_t>(millis() - last) > 3000) release();
  }
}

// Blocking: only used at boot and on the way to power-off.
void playTune(const uint16_t* notes, size_t count, uint8_t volume) {
  if (!kSpeakerEnabled) return;
  speaker.stop();
  M5.Speaker.setVolume(volume);
  for (size_t i = 0; i < count; ++i) {
    M5.Speaker.tone(notes[i], 130);
    delay(160);
  }
  M5.Speaker.setVolume(kSpeakerVolume);
}

void begin() {
  const uint16_t boot[] = {1300, 1750, 2300, 3100};
  playTune(boot, 4, kSpeakerVolume);
  if (!kPowerButtonSounds || M5.getBoard() != m5::board_t::board_M5StickS3) return;
  M5.In_I2C.writeRegister8(kPmicAddr, kRegIrqButton, 0x00, kI2cHz);  // drop clicks from before boot
  owned = take();
  if (owned) {
    xTaskCreate(hangGuard, "pwrguard", 3072, nullptr, 2, nullptr);
  } else {
    release();  // never leave it half taken
  }
  Serial.printf("Power button sounds %s\n", owned ? "on" : "unavailable (hardware power-off unchanged)");
}

void powerOff(bool autoFromSleep = false) {
  const uint32_t now = millis();
  Serial.println(autoFromSleep ? "SLEEP: unplugged auto power-off timeout -> powering off"
                               : "Power button double-click -> powering off");
  cachedBattPct = M5.Power.getBatteryLevel();
  cachedBattMv = M5.Power.getBatteryVoltage();
  telemetry.logPowerOff(now, activeModes(), cachedBattPct >= 0 ? cachedBattPct * 10 : -10,
                        cachedBattMv, temperatureRead(),
                        autoFromSleep ? kPowerOffAutoSleep : kPowerOffClean);
  telem::flush(now, true);
  if (!autoFromSleep) {
    ensureSpeakerAwake();
    setScreenAwake(true);
    const uint16_t bye[] = {3100, 2300, 1750, 1300, 900};
    playTune(bye, 5, kAlarmVolume);
  }
  M5.Power.setExtOutput(false);
  release();  // the chip gets its normal button behavior back for the next power-on
  M5.Power.powerOff();
}

void poll(uint32_t now) {
  if (!owned) return;
  lastLoopMs = now ? now : 1;
  static uint32_t nextPoll = 0, downMs = 0, lastPressMs = 0, nextBeepMs = 0;
  static bool wasDown = false, havePress = false;
  if (static_cast<int32_t>(now - nextPoll) < 0) return;
  nextPoll = now + 20;

  bool doubleClick = false;
  const uint8_t irq = M5.In_I2C.readRegister8(kPmicAddr, kRegIrqButton, kI2cHz);
  if (irq != 0xFF && (irq & 0x07)) {
    M5.In_I2C.writeRegister8(kPmicAddr, kRegIrqButton, 0x00, kI2cHz);
    if (irq & 0x04) doubleClick = true;
  }

  const uint8_t status = M5.In_I2C.readRegister8(kPmicAddr, kRegStatus, kI2cHz);
  if (status == 0xFF) return;
  const bool down = status & 0x01;
  if (down && !wasDown) {
    if (havePress && now - lastPressMs <= kPowerDoubleClickMs) doubleClick = true;
    havePress = true;
    lastPressMs = now;
    downMs = now;
    nextBeepMs = now + kPowerHoldWarnMs;
  }
  wasDown = down;

  // A long hold is a request for program mode: let the chip behave normally, take over again after release.
  if (down && now - downMs >= kPowerHoldWarnMs) {
    if (taken) release();
  } else if (!down && !taken && now - downMs >= 1500) {
    take();
  }

  if (doubleClick) {
    powerOff();
    return;
  }
  if (down && static_cast<int32_t>(now - nextBeepMs) >= 0 && now - downMs >= kPowerHoldWarnMs) {
    nextBeepMs = now + 300;
    if (kSpeakerEnabled) {
      speaker.stop();
      M5.Speaker.setVolume(kAlarmVolume);
      M5.Speaker.tone(3800, 90);
    }
  }
}

}  // namespace pwrbtn

// ---------------------------------------------------------------------
// On-Device LittleFS Telemetry Storage & USB Serial Download Protocol
// ---------------------------------------------------------------------
namespace telem {

// Records are appended to kLogPath. It is closed (renamed) into /logs/<number>_<who has it>.bin when it
// reaches kLogFileBytes or when a phone asks for the logs. Closed files never change.
constexpr const char* kLogPath = "/ski_log.bin";
constexpr const char* kLogDir = "/logs";
constexpr size_t kMaxFiles = 120;
constexpr uint32_t kDefaultMaxBytes = 1400000;  // fallback if LittleFS.totalBytes() is 0

bool ready = false;
bool full = false;
size_t activeBytes = 0;  // kLogPath
size_t fsUsed = 0;       // whole partition, measured in refreshSpace() plus what was appended since
phone::LogFile files[kMaxFiles];  // closed files, oldest first
size_t fileCount = 0;
size_t totalFsBytes = kDefaultMaxBytes;
size_t imuCutoffBytes = (kDefaultMaxBytes * 90U) / 100U;
size_t maxBytes = (kDefaultMaxBytes * 96U) / 100U;
uint32_t lastFlushMs = 0;
int32_t syncedEpoch = 0;
int32_t syncedTz = 0;
uint32_t syncedAtMs = 0;
char cmdBuf[64] = {};
size_t cmdLen = 0;
uint32_t flushMaxUs = 0;
constexpr uint32_t kSlowFlushUs = 100000;  // log a fault for any flush >= 100 ms

void encodeBase64(const uint8_t* in, size_t len, char* out) {
  static constexpr char kTbl[] =
      "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
  size_t o = 0;
  for (size_t i = 0; i < len; i += 3) {
    const uint32_t a = in[i];
    const uint32_t b = (i + 1 < len) ? in[i + 1] : 0;
    const uint32_t c = (i + 2 < len) ? in[i + 2] : 0;
    const uint32_t v = (a << 16) | (b << 8) | c;
    out[o++] = kTbl[(v >> 18) & 0x3F];
    out[o++] = kTbl[(v >> 12) & 0x3F];
    out[o++] = (i + 1 < len) ? kTbl[(v >> 6) & 0x3F] : '=';
    out[o++] = (i + 2 < len) ? kTbl[v & 0x3F] : '=';
  }
  out[o] = '\0';
}

int32_t currentEpoch(uint32_t now) {
  if (syncedEpoch <= 0) return 0;
  const uint32_t dt_s = (now - syncedAtMs) / 1000U;
  return syncedEpoch + static_cast<int32_t>(dt_s);
}

uint16_t nextSessionId() {
  uint16_t sid = 1;
  if (prefs.begin("ski", false)) {
    sid = static_cast<uint16_t>(prefs.getUShort("log_sid", 0) + 1);
    if (sid == 0) sid = 1;
    prefs.putUShort("log_sid", sid);
    prefs.end();
  }
  return sid;
}

bool isReady() { return ready; }
bool isFull() { return full; }

uint8_t usedPercent() {
  if (!ready || totalFsBytes == 0) return 0;
  const size_t total = fsUsed + telemetry.queuedCount() * sizeof(LogRecord);
  const size_t pct = (total * 100U) / totalFsBytes;
  return (pct > 100U) ? 100U : static_cast<uint8_t>(pct);
}

void updateThresholds() {
  const bool wantImu = (fsUsed < imuCutoffBytes) && (logSettings.streams & phone::kStreamImu);
  if (telemetry.imuLoggingEnabled() && !wantImu) {
    Serial.println("TELEM: passive IMU data paused (90% full, or switched off)");
  }
  telemetry.setImuLoggingEnabled(wantImu);
}

void applyLogSettings() {
  telemetry.setEnabled(logSettings.log_mode != phone::kLogOff);
  telemetry.setStreams((logSettings.streams & phone::kStreamCommands) != 0,
                       (logSettings.streams & phone::kStreamHeartbeats) != 0,
                       logSettings.heartbeat_s * 1000U);
  updateThresholds();
}

// Uses the running total: measuring reads the whole partition, too slow while the skier is linked.
void updateSpace() {
  full = (fsUsed + sizeof(LogRecord) >= maxBytes);
  telemetry.setPaused(full);
  updateThresholds();
}

// Measure. Only at boot, after a clear, and when Bluetooth starts.
void refreshSpace() {
  fsUsed = LittleFS.usedBytes();
  updateSpace();
}

int fileIndex(uint16_t id) {
  for (size_t i = 0; i < fileCount; ++i) {
    if (files[i].id == id) return static_cast<int>(i);
  }
  return -1;
}

void deleteFile(size_t i) {
  char name[phone::kLogNameBytes];
  phone::formatLogName(name, files[i].id, files[i].has);
  if (!LittleFS.remove(name)) {
    Serial.printf("TELEM: could not delete %s\n", name);
    if (LittleFS.exists(name)) return;
  }
  fsUsed -= std::min<size_t>(fsUsed, files[i].size);
  for (size_t k = i + 1; k < fileCount; ++k) files[k - 1] = files[k];
  fileCount--;
}

// Flash nearly full: delete closed files, the ones a phone already has first.
void makeRoom() {
  const size_t limit = (totalFsBytes / 100U) * kLogDeletePercent;
  while (fsUsed > limit) {
    const int i = phone::pickFileToDelete(files, fileCount, 4 * kLogFileBytes, bt::busyFile());
    if (i < 0) break;
    Serial.printf("TELEM: nearly full -> deleting log file %u (saved by: %s)\n",
                  static_cast<unsigned>(files[i].id),
                  (files[i].has & phone::kSkierHas)   ? "skier's phone"
                  : (files[i].has & phone::kGuideHas) ? "guide's phone"
                                                      : "nobody");
    const size_t before = fileCount;
    deleteFile(static_cast<size_t>(i));
    if (fileCount == before) break;
    updateSpace();
  }
}

// File numbers are never reused, not even after the log is cleared: the app knows a file by its number.
uint16_t nextFileId() {
  uint16_t id = 0;
  const bool ok = prefs.begin("ski", false);
  if (ok) id = prefs.getUShort("file_id", 0);
  if (fileCount > 0 && files[fileCount - 1].id > id) id = files[fileCount - 1].id;
  id++;
  if (id == 0) id = 1;
  if (ok) {
    prefs.putUShort("file_id", id);
    prefs.end();
  }
  return id;
}

// Close the active log into a numbered file. The caller has already flushed.
bool closeActive() {
  if (!ready || fileCount >= kMaxFiles || activeBytes < sizeof(LogRecord)) return false;
  const uint16_t id = nextFileId();
  if (fileIndex(id) >= 0) return false;
  char name[phone::kLogNameBytes];
  phone::formatLogName(name, id, 0);
  if (!LittleFS.rename(kLogPath, name)) {
    Serial.println("TELEM: could not close the log file");
    return false;
  }
  phone::LogFile& f = files[fileCount++];
  f.id = id;
  f.size = static_cast<uint32_t>(activeBytes - activeBytes % sizeof(LogRecord));
  f.has = 0;
  activeBytes = 0;
  return true;
}

// A phone has checked and saved this file. The mark is part of the name, so it survives a power cut.
bool markSaved(uint16_t id, uint8_t bit) {
  const int i = fileIndex(id);
  if (i < 0) return false;
  if ((files[i].has & bit) == bit) return true;
  char from[phone::kLogNameBytes], to[phone::kLogNameBytes];
  phone::formatLogName(from, id, files[i].has);
  phone::formatLogName(to, id, files[i].has | bit);
  if (!LittleFS.rename(from, to)) return false;
  files[i].has |= bit;
  return true;
}

void scanFiles() {
  fileCount = 0;
  if (!LittleFS.exists(kLogDir)) LittleFS.mkdir(kLogDir);
  File dir = LittleFS.open(kLogDir);
  if (!dir) return;
  for (File f = dir.openNextFile(); f; f = dir.openNextFile()) {
    phone::LogFile e;
    if (fileCount < kMaxFiles && phone::parseLogName(f.name(), e.id, e.has)) {
      e.size = static_cast<uint32_t>(f.size() - f.size() % sizeof(LogRecord));
      files[fileCount++] = e;
    }
    f.close();
  }
  dir.close();
  std::sort(files, files + fileCount,
            [](const phone::LogFile& a, const phone::LogFile& b) { return a.id < b.id; });
}

void afterMount(uint32_t now) {
  ready = true;
  const size_t total = LittleFS.totalBytes();
  totalFsBytes = (total > 65536U) ? total : kDefaultMaxBytes;
  imuCutoffBytes = (totalFsBytes * 90U) / 100U;
  maxBytes = (totalFsBytes * 96U) / 100U;
  activeBytes = 0;
  if (LittleFS.exists(kLogPath)) {
    File f = LittleFS.open(kLogPath, FILE_READ);
    if (f) {
      activeBytes = f.size();
      f.close();
    }
  }
  scanFiles();
  refreshSpace();
  lastFlushMs = now;
}

void begin(uint32_t now, uint8_t resetReason, bool demoAtBoot) {
  if (!kTelemetryEnabled) return;
  const uint16_t sid = nextSessionId();
  telemetry.begin(sid);

  // Never auto-format: a mount failure must not silently erase a ski day of logs.
  // If this is a blank board, run "LOG FORMAT" over USB serial once.
  if (!LittleFS.begin(false)) {
    Serial.println("TELEM: LittleFS mount failed (logging disabled). Logs NOT erased. "
                   "If the board is new/blank, send \"LOG FORMAT\" over serial.");
    ready = false;
    telemetry.setPaused(true);
    return;
  }
  afterMount(now);

  const uint8_t bflags = static_cast<uint8_t>((joyOk ? 0x01 : 0) |
                                              (radio.hasPeer() ? 0x02 : 0) |
                                              (demoAtBoot ? 0x04 : 0) |
                                              (kWatchdogEnabled ? 0x08 : 0));
  telemetry.logBoot(now, resetReason, activeModes(), bflags, currentEpoch(now));
  flush(now, true);
  Serial.printf("TELEM: session=%u used=%lu/%luB (%u%%)%s\n", static_cast<unsigned>(sid),
                (unsigned long)fsUsed, (unsigned long)maxBytes,
                static_cast<unsigned>(usedPercent()), full ? " [FULL]" : "");
}

void flushImpl(uint32_t now) {
  if (!kTelemetryEnabled || !ready) return;
  if (telemetry.queuedCount() == 0) {
    lastFlushMs = now;
    return;
  }
  if (kWatchdogEnabled) esp_task_wdt_reset();
  makeRoom();
  if (full) {
    telemetry.setPaused(true);
    return;
  }

  File f = LittleFS.open(kLogPath, FILE_APPEND);
  if (!f) {
    Serial.println("TELEM: open append failed");
    return;
  }
  LogRecord batch[32];
  while (telemetry.queuedCount() > 0) {
    const size_t n = telemetry.drain(batch, 32);
    if (n == 0) break;
    const size_t bytes = n * sizeof(LogRecord);
    if (fsUsed + bytes > maxBytes) {
      const size_t room = (maxBytes > fsUsed) ? (maxBytes - fsUsed) / sizeof(LogRecord) : 0;
      if (room > 0) {
        const size_t w = f.write(reinterpret_cast<const uint8_t*>(batch), room * sizeof(LogRecord));
        activeBytes += w;
        fsUsed += w;
      }
      full = true;
      telemetry.setPaused(true);
      Serial.println("TELEM: storage full (96% cap reached; logging paused)");
      break;
    }
    const size_t w = f.write(reinterpret_cast<const uint8_t*>(batch), bytes);
    activeBytes += w;
    fsUsed += w;
    if (w < bytes) {
      full = true;
      telemetry.setPaused(true);
      break;
    }
  }
  f.close();
  updateThresholds();
  if (activeBytes >= kLogFileBytes) closeActive();
  lastFlushMs = now;
  if (kWatchdogEnabled) esp_task_wdt_reset();
}

// Times every flush: flash erases can stall this loop, and the skier declares link loss after 350 ms.
void flush(uint32_t now, bool force) {
  const uint32_t t0 = micros();
  flushImpl(now);
  const uint32_t dt = micros() - t0;
  if (dt > flushMaxUs) flushMaxUs = dt;
  if (dt >= kSlowFlushUs) {
    telemetry.logFault(now, kFaultFlushSlow, activeModes(), static_cast<int32_t>(dt / 1000U),
                       force ? 1 : 0, static_cast<int32_t>(telemetry.queuedCount()));
    Serial.printf("TELEM: slow flush %lu ms%s\n", (unsigned long)(dt / 1000U), force ? " (forced)" : "");
  }
}

uint32_t takeFlushMaxUs() {
  const uint32_t v = flushMaxUs;
  flushMaxUs = 0;
  return v;
}

void maybeFlush(uint32_t now, bool motorActive) {
  if (!kTelemetryEnabled || !ready) return;
  if (telemetry.shouldFlush(now, lastFlushMs, motorActive)) {
    flush(now, false);
  }
}

// Sends every closed file and then the active one, as one log.
void dumpToSerial(uint32_t now) {
  flush(now, true);
  const size_t activeWhole = activeBytes - activeBytes % sizeof(LogRecord);
  size_t total = ready ? activeWhole : 0;
  for (size_t i = 0; ready && i < fileCount; ++i) total += files[i].size;
  Serial.printf("LOGDUMP_BEGIN bytes=%lu uptime=%lu epoch=%ld tz=%ld session=%u\n",
                (unsigned long)total, (unsigned long)now, (long)currentEpoch(now), (long)syncedTz,
                static_cast<unsigned>(telemetry.sessionId()));
  uint8_t raw[72];  // multiple of 3 (base64) and 24 (LogRecord) -> 96-char lines
  char b64[100];
  uint32_t crc = 0;
  size_t sent = 0;
  uint32_t lines = 0;
  const auto sendFile = [&](const char* path, size_t bytes) {
    File f = LittleFS.open(path, FILE_READ);
    if (!f) {
      Serial.printf("LOGDUMP_ERR could not open %s\n", path);
      return;
    }
    while (bytes > 0) {
      const size_t n = f.read(raw, bytes < sizeof(raw) ? bytes : sizeof(raw));
      if (n == 0) break;
      bytes -= n;
      crc = phone::crc32Update(crc, raw, n);
      encodeBase64(raw, n, b64);
      Serial.print("LD:");
      Serial.println(b64);
      sent += n;
      if ((++lines & 0x0F) == 0) {
        if (kWatchdogEnabled) esp_task_wdt_reset();
        delay(1);  // keep USB-CDC TX buffer drained smoothly
      }
    }
    f.close();
  };
  for (size_t i = 0; ready && i < fileCount; ++i) {
    char name[phone::kLogNameBytes];
    phone::formatLogName(name, files[i].id, files[i].has);
    sendFile(name, files[i].size);
  }
  if (ready && activeWhole > 0) sendFile(kLogPath, activeWhole);
  Serial.printf("LOGDUMP_END bytes=%lu crc32=%08lx\n", (unsigned long)sent, (unsigned long)crc);
  if (kWatchdogEnabled) esp_task_wdt_reset();
}

void clearLog(uint32_t now) {
  if (!ready) {
    Serial.println("LOGCLEAR_ERR not_ready");
    return;
  }
  if (kWatchdogEnabled) esp_task_wdt_reset();
  if (!bt::isOff()) {
    Serial.println("LOGCLEAR_ERR a phone is using the logs");
    return;
  }
  while (fileCount > 0) {
    const size_t before = fileCount;
    deleteFile(fileCount - 1);
    if (fileCount == before) break;
    if (kWatchdogEnabled) esp_task_wdt_reset();
  }
  if (LittleFS.exists(kLogPath)) LittleFS.remove(kLogPath);
  activeBytes = 0;
  telemetry.begin(telemetry.sessionId());
  refreshSpace();
  const uint8_t bflags = static_cast<uint8_t>((joyOk ? 0x01 : 0) |
                                              (radio.hasPeer() ? 0x02 : 0) |
                                              (kWatchdogEnabled ? 0x08 : 0));
  telemetry.logBoot(now, static_cast<uint8_t>(esp_reset_reason()), activeModes(), bflags,
                    currentEpoch(now));
  flush(now, true);
  Serial.println("LOGCLEAR_OK");
}

#ifdef SKI_BENCH_TOOLS
// Bench builds only: add made-up steering records until the flash is `pct` full, to test long downloads.
// It blocks loop() for many seconds, so both units must be asleep. LOG CLEAR removes the records.
void fillLog(uint32_t now, int pct) {
  if (!ready || pct < 1 || pct > 80) {
    Serial.println("LOGFILL_ERR usage: LOG FILL <1-80>");
    return;
  }
  if (!engine.isSleeping() || !radio.isSuspended() || !bt::isOff()) {
    Serial.println("LOGFILL_ERR let the guide fall asleep first, with Bluetooth off");
    return;
  }
  flush(now, true);
  const size_t target = (totalFsBytes / 100U) * static_cast<size_t>(pct);
  uint32_t n = 0;
  bool ok = true;
  while (ok && fsUsed < target && fileCount < kMaxFiles) {
    File f = LittleFS.open(kLogPath, FILE_APPEND);
    if (!f) break;
    while (ok && fsUsed < target && activeBytes < kLogFileBytes) {
      LogRecord batch[32] = {};
      for (LogRecord& r : batch) {
        r.magic = ski_ctl::kLogMagic;
        r.version = ski_ctl::kLogVersion;
        r.type = static_cast<uint8_t>(ski_ctl::RecType::kSteer);
        r.flags = n & 1U;
        r.session_id = telemetry.sessionId();
        r.aux = activeModes();
        r.ts_ms = now;
        r.p0 = static_cast<int32_t>(n++);
      }
      const size_t w = f.write(reinterpret_cast<const uint8_t*>(batch), sizeof(batch));
      activeBytes += w;
      fsUsed += w;
      ok = w == sizeof(batch);
      if (kWatchdogEnabled) esp_task_wdt_reset();
    }
    f.close();
    if (activeBytes >= kLogFileBytes && !closeActive()) break;
  }
  refreshSpace();
  Serial.printf("LOGFILL_%s records=%lu files=%u pct=%u\n", ok ? "OK" : "ERR", (unsigned long)n,
                static_cast<unsigned>(fileCount), static_cast<unsigned>(usedPercent()));
}
#endif

// `ms` = milliseconds past the second, when the phone sends them.
bool phoneSerialCommand(const char* line);  // below phone_link.h

bool syncTime(uint32_t now, int32_t epoch, int32_t tz, uint16_t ms = 0) {
  if (epoch <= 1700000000L || ms > 999) return false;
  syncedEpoch = epoch;
  syncedTz = tz;
  syncedAtMs = now - ms;
  telemetry.logTimeSync(now, epoch, tz, ms);
  return true;
}

void handleCommand(uint32_t now, const char* line) {
  if (strcmp(line, "s") == 0) {
    streamStick = !streamStick;
    Serial.printf("Stick stream %s\n", streamStick ? "ON" : "OFF");
  } else if (strcmp(line, "LOG INFO") == 0) {
    flush(now, true);
    size_t logBytes = activeBytes;
    for (size_t i = 0; i < fileCount; ++i) logBytes += files[i].size;
    Serial.printf("LOGINFO sessions=%u bytes=%lu files=%u max=%lu pct=%u imu=%d full=%d dropped=%lu queued=%lu "
                  "epoch=%ld tz=%ld uptime=%lu\n",
                  static_cast<unsigned>(telemetry.sessionId()), (unsigned long)logBytes,
                  static_cast<unsigned>(fileCount + (activeBytes > 0 ? 1 : 0)),
                  (unsigned long)maxBytes, static_cast<unsigned>(usedPercent()),
                  telemetry.imuLoggingEnabled() ? 1 : 0, full ? 1 : 0,
                  (unsigned long)telemetry.droppedCount(), (unsigned long)telemetry.queuedCount(),
                  (long)currentEpoch(now), (long)syncedTz, (unsigned long)now);
  } else if (strcmp(line, "LOG FORMAT") == 0) {
    if (ready) {
      Serial.println("LOGFORMAT_ERR already mounted (use LOG CLEAR to erase the log)");
    } else if (!LittleFS.format() || !LittleFS.begin(false)) {
      Serial.println("LOGFORMAT_ERR format failed");
    } else {
      afterMount(now);
      clearLog(now);
      Serial.println("LOGFORMAT_OK");
    }
#ifdef SKI_BENCH_TOOLS
  } else if (strncmp(line, "LOG FILL ", 9) == 0) {
    fillLog(now, atoi(line + 9));
  } else if (strcmp(line, "RESTART") == 0) {
    Serial.printf("RESTART: Bluetooth is %s\n", bt::isOff() ? "off" : "on");
    ESP.restart();
#endif
  } else if (strcmp(line, "LOG DUMP") == 0) {
    dumpToSerial(now);
  } else if (phoneSerialCommand(line)) {
    // handled
  } else if (strcmp(line, "LOG CLEAR") == 0) {
    clearLog(now);
  } else if (strncmp(line, "LOG SYNC ", 9) == 0) {
    long ep = 0, tz = 0;
    if (sscanf(line + 9, "%ld %ld", &ep, &tz) >= 1 &&
        syncTime(now, static_cast<int32_t>(ep), static_cast<int32_t>(tz))) {
      flush(now, true);
      Serial.printf("LOGSYNC_OK epoch=%ld tz=%ld uptime=%lu\n", (long)syncedEpoch, (long)syncedTz,
                    (unsigned long)now);
    } else {
      Serial.println("LOGSYNC_ERR usage: LOG SYNC <unix_epoch_s> <tz_offset_s>");
    }
  }
}

void pollSerial(uint32_t now) {
  while (Serial.available()) {
    const char c = static_cast<char>(Serial.read());
    if (cmdLen == 0 && c == 's') {
      // Preserve instant single-key 's' toggle in interactive serial monitor
      handleCommand(now, "s");
      continue;
    }
    if (c == '\r' || c == '\n') {
      if (cmdLen > 0) {
        cmdBuf[cmdLen] = '\0';
        handleCommand(now, cmdBuf);
        cmdLen = 0;
      }
    } else if (cmdLen + 1 < sizeof(cmdBuf)) {
      cmdBuf[cmdLen++] = c;
    }
  }
}

}  // namespace telem

#include "phone_link.h"

bool telem::phoneSerialCommand(const char* line) { return bt::serialCommand(line); }

// ---------------------------------------------------------------------
// Setup & Main Loop
// ---------------------------------------------------------------------
// 5-Step Spoken Setup Mode: hold side BtnB at power-on. Kept until the app has replaced it.
void beginSetup(uint32_t now) {
  phoneButton.ignoreUntilUp();
  btnBDown = false;
  setupEnterMs = now;
  engine.enterSetup(now);
  telemetry.logConfig(now, kCfgEnter, activeModes(), 1, 0);
  setScreenAwake(true);
  screenOffAtMs = now + kScreenTimeoutMs;
  speakSetupStep(1, true);
}

void handlePhoneButton(uint32_t now) {
  using phone::ButtonEvent;
  const ButtonEvent ev = phoneButton.update(now, M5.BtnB.isPressed(), engine.isSleeping(), !bt::isOff(),
                                            now - lastSkiControlMs);
  if (ev == ButtonEvent::kNone) return;
  if (!screenOn) setScreenAwake(true);
  screenOffAtMs = now + kScreenTimeoutMs;
  switch (ev) {
    case ButtonEvent::kAskAgain:
      bt::say(now, "Both stopped?", "Press again");
      speaker.playSleepPromptChime(now);
      break;
    case ButtonEvent::kConnect:
      bt::start(now, false);
      break;
    case ButtonEvent::kPair:
      bt::start(now, true);
      break;
    case ButtonEvent::kStop:
      ensureSpeakerAwake();
      speaker.playSleepChime(now);
      bt::requestStop(kPhoneOffButton);
      break;
    case ButtonEvent::kRefused:
      bt::say(now, "Controls in use", "Wait 10 s");
      speaker.playResetRefused(now);
      break;
    default:
      break;
  }
}

void setup() {
  // 80 MHz is the official ESP32-S3 minimum for Wi-Fi/ESP-NOW and cuts CPU heat ~50-60%.
  setCpuFrequencyMhz(80);
  auto cfg = M5.config();
  cfg.serial_baudrate = 115200;
  cfg.pmic_button = !kPowerButtonSounds;  // pwrbtn:: reads the power button itself
  M5.begin(cfg);
#if ARDUINO_USB_CDC_ON_BOOT && ARDUINO_USB_MODE
  Serial.setTxTimeoutMs(0);  // never stall loop when running on battery
#endif
  M5.Power.setExtOutput(true);  // Grove 5 V powers Dual Button voltage divider
  M5.Display.setRotation(0);    // Portrait 135x240
  canvas.createSprite(M5.Display.width(), M5.Display.height());
  speaker.begin();
  delay(800);  // speaker & USB settle; keep hands off stick during boot centring
  M5.update();
  const bool demoAtBoot = M5.BtnA.isPressed();  // hold the front button at power-on for the learning walkthrough
  const bool setupAtBoot = M5.BtnB.isPressed() && !demoAtBoot;  // hold the side button at power-on for Setup Mode
  pwrbtn::begin();

  // Load persisted 5-step settings from NVS
  EngineConfig ecfg;
  loadSettings(ecfg);
  engine = PlanEngine(ecfg);
  fallAlarm.setMode(engine.fallMode());
  bt::begin();

  // JoyStick Hat with 32-sample boot centring + StickShaper (fullScale=100, deadZone=0.08)
  StickConfig sc;
  sc.invertX = kJoystickFlipX;
  sc.invertY = kJoystickFlipY;
  shaper = StickShaper(sc);

  joyOk = joy.begin(Wire, guide_pins::kHatSda, guide_pins::kHatScl);
  if (joyOk) {
    float sx = 0, sy = 0;
    int n = 0;
    for (int i = 0; i < 32; ++i) {
      int8_t x, y;
      bool p;
      if (joy.read(x, y, p)) {
        sx += x;
        sy += y;
        n++;
      }
      delay(10);
    }
    if (n && !shaper.setCenter(sx / n, sy / n)) {
      Serial.println("Stick centre rejected, using nominal");
    }
  } else {
    Serial.println("JoyStick Hat not found on Hat2-Bus (SDA G8, SCL G0)");
  }

  buttons.begin(guide_pins::kBtnRed, guide_pins::kBtnBlue);
  delay(20);

  uint8_t mac[6];
  ski::Link::ownMac(mac);
  Serial.printf("Merged Ski Guide Unit (M5StickS3). Guide MAC %s\n",
                ski::Link::macToString(mac).c_str());
  printPairingLine();
  if (!radio.begin(ski::kChannel, ski::kSkierMac)) Serial.println("ESP-NOW init failed!");
  radioStartMs = millis();
  Serial.printf("Peer: %s\n", radio.hasPeer() ? ski::Link::macToString(radio.peer()).c_str()
                                              : "auto-learning first skier that answers");

  setScreenAwake(true);
  screenOffAtMs = millis() + kScreenTimeoutMs;

  // Read initial battery state and start on-device LittleFS telemetry logger
  cachedBattPct = M5.Power.getBatteryLevel();
  cachedBattMv = M5.Power.getBatteryVoltage();
  cachedVbusMv = M5.Power.getVBUSVoltage();
  cachedCharging = M5.Power.isCharging() != m5::Power_Class::is_discharging;
  telem::applyLogSettings();
  telem::begin(millis(), static_cast<uint8_t>(esp_reset_reason()), demoAtBoot);

  if (demoAtBoot) {
    Serial.println("DEMO MODE: learning walkthrough (front button was held at power-on)");
    startDemo(millis(), kDemoStartBoot);
  } else if (setupAtBoot && (kSetupLocked || logSettings.locked)) {
    phoneButton.ignoreUntilUp();
    bt::say(millis(), "Settings locked", "Unlock in the app");
    speaker.playResetRefused(millis());
  } else if (setupAtBoot) {
    beginSetup(millis());
  }

  if (kWatchdogEnabled) {
    esp_task_wdt_config_t wdt_cfg = {};
    wdt_cfg.timeout_ms = kWatchdogTimeoutS * 1000;
    wdt_cfg.idle_core_mask = 0;
    wdt_cfg.trigger_panic = true;
    esp_task_wdt_reconfigure(&wdt_cfg);
    esp_task_wdt_add(nullptr);
  }
}

void loop() {
  static uint32_t nextStick = 0, nextImu = 0, nextBatt = 0;
  static uint32_t lastRender = 0, lastStats = 0, lastPairingHint = 0, lastFaultBeep = 0;
  static uint32_t maxPassUs = 0, hbMaxPassUs = 0;
  static bool prevAlarmMuted = false;
  static int strip = -1;

  if (kWatchdogEnabled) esp_task_wdt_reset();
  const uint32_t loopStartUs = micros();

  M5.update();
  const uint32_t now = millis();
  speaker.poll(now);
  pwrbtn::poll(now);  // before any early return, so power-off works in Setup and the demo too
  handleRx(now);

  // If the paired skier MAC isn't heard within 5 s of boot (e.g. spare XIAO swapped in on the slope),
  // fall back to open discovery and lock onto the first valid skier that answers.
  if (!haveStatus && radio.hasPeer() &&
      ski::elapsedMs(now, radioStartMs) >= static_cast<int32_t>(ski::kPairFallbackMs)) {
    Serial.println("Paired skier not heard after 5 s -> falling back to open discovery");
    telemetry.logLink(now, kLinkPairFallback, activeModes());
    radio.clearPeer();
  }

  if (now - lastStats >= kStatsMs) {
    lastStats = now;
    Serial.printf("STATS loopMax=%luus stickErr=%lu stickWraps=%lu link=%d rtt=%lums rssi=%d temp=%.1fC log=%u%% flushMax=%lums\n",
                  (unsigned long)maxPassUs, (unsigned long)joy.errorCount(),
                  (unsigned long)joy.wrapCount(), linkUp(now) ? 1 : 0, (unsigned long)rttMs, rssi,
                  temperatureRead(), static_cast<unsigned>(telem::usedPercent()),
                  (unsigned long)(telem::takeFlushMaxUs() / 1000U));
    maxPassUs = 0;
  }
  if (ski::Link::isZeroMac(ski::kSkierMac) && now - lastPairingHint >= kPairingHintMs) {
    lastPairingHint = now;
    printPairingLine();
  }
  telem::pollSerial(now);

  // Poll JoyStick Hat at 200 Hz (5 ms) & Dual Button continuously
  const bool stickTick = (static_cast<int32_t>(now - nextStick) >= 0);
  if (stickTick) {
    nextStick = now + kStickPeriodMs;
    readStick(now);
    telemetry.onStickCounters(now, joy.errorCount(), joy.wrapCount(), activeModes());
  }
  readButtons(now);
  if (guideControlActive()) lastGuideActivityMs = now;
  if (skiControlActive()) lastSkiControlMs = now;

  if (demoMode) {
    sleepPowerOff.reset();
    runDemo(now);
    return;
  }

  const bool btnA = M5.BtnA.isPressed();
  bool btnBShortRelease = false;  // Setup Mode: save and exit
  if (engine.isInSetup()) {
    // The press that opened Setup at power-on is not a "save": phoneButton swallows it until released.
    const phone::ButtonEvent ev = phoneButton.update(now, M5.BtnB.isPressed(), false, false, 0);
    if (ev == phone::ButtonEvent::kPressed) {
      btnBDown = true;
      btnBDownMs = now;
    } else if (btnBDown && !M5.BtnB.isPressed()) {
      btnBDown = false;
      btnBShortRelease = now - btnBDownMs < kLongPressMs;
    }
  } else {
    handlePhoneButton(now);
    bt::poll(now);
    if (demoMode) return;  // the app asked for the demo
    if (bt::keepsScreenOn(now) && screenOn) screenOffAtMs = now + kScreenTimeoutMs;
  }

  // "Simulate link loss" from the app: stop sending, so the skier unit's own 350 ms watchdog is tested.
  if (fakeLoss != FakeLoss::kNone) {
    if (skiControlActive() || engine.isSleeping()) {
      fakeLoss = FakeLoss::kNone;
    } else if (fakeLoss == FakeLoss::kWaiting) {
      if (linkUp(now) && now - fakeLossMs >= 1500) {
        fakeLoss = FakeLoss::kActive;
        fakeLossMs = now;
      } else if (now - fakeLossMs >= kFakeLinkWaitMs) {
        fakeLoss = FakeLoss::kNone;
      }
    } else if (now - fakeLossMs >= kFakeLinkLossMs) {
      fakeLoss = FakeLoss::kNone;
    }
  }
  const bool fakeDisconnect = fakeLoss == FakeLoss::kActive;
  if (fakeDisconnect && !fakeDiscActive) {
    fakeDiscActive = true;
    fakeDiscStartMs = now;
  } else if (!fakeDisconnect && fakeDiscActive) {
    fakeDiscActive = false;
    telemetry.logLink(now, kLinkFakeDisconnect, activeModes(),
                      static_cast<int32_t>(now - fakeDiscStartMs));
  }

  // Inside 5-Step Spoken Setup Mode: motors OFF, speak & draw choices
  if (engine.isInSetup()) {
    sleepPowerOff.reset();
    screenOffAtMs = now + kScreenTimeoutMs;
    if (stickTick || btnBShortRelease || M5.BtnA.wasPressed()) {
      const SetupAction act =
          engine.stepSetup(now, shaper.x(), shaper.y(), btnA, btnBShortRelease);
      if (act == SetupAction::kStep) {
        speakSetupStep(engine.setupStep(), true);
      } else if (act == SetupAction::kChanged) {
        const uint16_t draftModes = packModes(engine.draftSteer(), engine.draftStop(),
                                              engine.draftEstop(), engine.draftSpeed(),
                                              engine.draftFall());
        telemetry.logConfig(now, kCfgChange, draftModes, engine.setupStep(), 0);
        speakSetupStep(engine.setupStep(), false);
      } else if (act == SetupAction::kSaved) {
        saveSettings();
        fallAlarm.setMode(engine.fallMode());
        wasFalling = false;
        telemetry.logConfig(now, kCfgSaved, activeModes(), 0, now - setupEnterMs);
        telem::flush(now, true);
        speaker.playVoice("saved");
      } else if (act == SetupAction::kTimeout) {
        telemetry.logConfig(now, kCfgTimeout, activeModes(), 0, now - setupEnterMs);
        speaker.playVoice("cancelled");
      }
    }
    const uint8_t off[kMotorCount] = {};
    sendMotorFrame(now, off, false);
    if (strip < 0 && now - lastRender >= kDrawMs) {
      lastRender = now;
      if (engine.isInSetup()) renderSetup();
      strip = 0;
    }
    if (strip >= 0) {
      const int h = (canvas.height() + kDrawStrips - 1) / kDrawStrips;
      M5.Display.setClipRect(0, strip * h, canvas.width(), h);
      canvas.pushSprite(0, 0);
      M5.Display.clearClipRect();
      if (++strip == kDrawStrips) strip = -1;
    } else {
      delay(2);
    }
    return;
  }

  // Normal skiing mode: evaluate PlanEngine at 200 Hz (or immediately on BtnA press)
  const bool connected = linkUp(now) && !fakeDisconnect;
  const bool justDisconnected = wasConnected && !connected;
  if (linkBackTiming && (connected || engine.isSleeping())) {
    linkBackTiming = false;
    if (connected) {
      Serial.printf("WAKE: skier link back in %lu ms (Bluetooth was %s)\n",
                    (unsigned long)(millis() - linkBackStartMs), linkBackFromBt ? "on" : "off");
    }
  }
  if (connected && !wasConnected && !engine.isSleeping()) {
    speaker.playConnectedChime(now);
  }
  wasConnected = connected;
  telemetry.onLinkState(now, connected, engine.isSleeping(), activeModes());

  // Front M5 double-click while disconnected silences the link-lost siren until the link is stable again.
  static ski_ctl::AlarmMute alarmMute;
  if (alarmMute.update(now, connected, M5.BtnA.wasPressed() && !engine.isSleeping())) {
    Serial.println("LINK LOST alarm silenced by guide");
    telemetry.logLink(now, kLinkAlarmMuted, activeModes());
    speaker.playMuteAck(now);
  }
  if (prevAlarmMuted && !alarmMute.muted()) {
    telemetry.logLink(now, kLinkAlarmRearmed, activeModes());
  }
  prevAlarmMuted = alarmMute.muted();

  if (justDisconnected && !engine.isSleeping() && !alarmMute.muted()) {
    speaker.playDisconnectAlarm(now);
    nextDiscWarbleMs = now + kDisconnectBuzzMs;
  } else if (!connected && !alarmMute.muted() && haveStatus && !engine.isSleeping() && !speaker.isBusy() &&
             ski::elapsedMs(now, nextDiscWarbleMs) >= 0) {
    speaker.playDisconnectWarble(now);
    nextDiscWarbleMs = now + 500;
  }

  if (stickTick || M5.BtnA.wasPressed() || M5.BtnA.wasReleased()) {
    StepInput in;
    in.now_ms = now;
    in.x = shaper.x();
    in.y = shaper.y();
    in.click = stickClick;
    // Bingjian t03 verified: G10 (Blue) = Faster (btn_top), G9 (Red) = Slower (btn_bottom)
    const bool rawBlue = lineLow[DualButton::kBlue];
    const bool rawRed = lineLow[DualButton::kRed];
    in.btn_top = kDualBtnSwap ? rawRed : rawBlue;
    in.btn_bottom = kDualBtnSwap ? rawBlue : rawRed;
    in.btn_a = btnA;
    in.connected = connected;
    in.joystick_ok = joyOk;
    in.buttons_ok = !buttonsFault();
    in.remote_latched = remoteLatched;

    latestOut = engine.step(in);
    telemetry.onControlStep(in, latestOut, engine.steerMode(), engine.stopButton(),
                            engine.estopMode(), engine.speedMode(), engine.fallMode());

    // IMU polling: 50 Hz when fall detection is active, 20 Hz passive when OFF (stopped at >=90%
    // flash so commands/radio/battery keep logging). Skipped while sleeping to save battery.
    bool falling = false;
    const bool fallEnabled = (engine.fallMode() != kFallOff);
    if (!engine.isSleeping() && (fallEnabled || telemetry.imuLoggingEnabled()) &&
        static_cast<int32_t>(now - nextImu) >= 0) {
      nextImu = now + (fallEnabled ? kImuPeriodMs : kImuPassivePeriodMs);
      float ax, ay, az, gx, gy, gz;
      if (M5.Imu.getAccel(&ax, &ay, &az) && M5.Imu.getGyro(&gx, &gy, &gz)) {
        const Vec3 acc{ax, ay, az};
        const Vec3 gyr{gx, gy, gz};
        if (fallEnabled) falling = fallAlarm.update(acc, gyr, now);
        telemetry.onImuSample(now, acc, gyr, falling, engine.fallMode(), activeModes());
      }
    } else if (wasFalling && engine.fallMode() != kFallOff && !engine.isSleeping()) {
      falling = true;
    }
    // Clicking Stop while a fall alarm is active cancels it immediately (e.g. caught a dropped handheld).
    static bool stopPrevForFall = false;
    const bool stopNowForFall = (engine.stopButton() == 1) ? stickClick : btnA;
    const bool stopRisingForFall = stopNowForFall && !stopPrevForFall;
    stopPrevForFall = stopNowForFall;
    if (falling && stopRisingForFall) {
      fallAlarm.cancel();
      falling = false;
      speaker.stop();
    }
    if (falling && connected && !engine.isSleeping() && !latestOut.hasLabel("LINK LOST!")) {
      ski_cfg::applyEmergencySiren(latestOut.duty, now - fallAlarm.alarmStartMs(), kHasLeftArm2);
      latestOut.label_count = 0;
      latestOut.addLabel("FALL");
      if (!wasFalling) speaker.playFallAlarm(now);
    }
    wasFalling = falling;

    // Battery read & low-battery check every 5 s (also feeds periodic telemetry heartbeat)
    if (static_cast<int32_t>(now - nextBatt) >= 0) {
      nextBatt = now + kBatteryCheckMs;
      cachedBattPct = M5.Power.getBatteryLevel();
      cachedBattMv = M5.Power.getBatteryVoltage();
      cachedVbusMv = M5.Power.getVBUSVoltage();
      cachedCharging = M5.Power.isCharging() != m5::Power_Class::is_discharging;
      if (kBatteryWarnEnabled && cachedBattPct >= 0 &&
          battMon.update(now, static_cast<float>(cachedBattPct), cachedCharging)) {
        if (!speaker.isBusy() && latestOut.hasLabel("READY") && !engine.isSleeping()) {
          telemetry.logFault(now, kFaultLowBatt, activeModes(),
                             static_cast<int32_t>(battMon.percent() * 10.0f), cachedBattMv, 0);
          speaker.playLowBattery(now);
          if (connected) engine.triggerLowBatteryHaptic(now);
        }
      }
    }

    // Audio event cues
    const bool isLinkLost = latestOut.hasLabel("LINK LOST!");
    const bool linkAlarm = (isLinkLost && !wasLinkLost && !justDisconnected) || latestOut.disconnected_input_alert;
    if ((linkAlarm && !alarmMute.muted()) || latestOut.joystick_fault_just_started) {
      speaker.playDisconnectAlarm(now);
      nextDiscWarbleMs = now + kDisconnectBuzzMs;
    }
    wasLinkLost = isLinkLost;

    if (latestOut.estop_just_latched && !justDisconnected) speaker.playLatchBeep(now);
    if (latestOut.reset_cleared) speaker.playResetBeep(now);
    if (latestOut.reset_refused) speaker.playResetRefused(now);

    if (latestOut.check_result == CheckResult::kOk) {
      speaker.playConnectedChime(now);
    } else if (latestOut.check_result == CheckResult::kNoLink && !alarmMute.muted()) {
      speaker.playNoLinkBonk(now);
    }

    if (latestOut.sleep_prompt_just_started) speaker.playSleepPromptChime(now);

    if (latestOut.just_slept) {
      telem::flush(now, true);
      ensureSpeakerAwake();
      speaker.playSleepChime(now);
      if (screenOn && !kScreenAlwaysOn) setScreenAwake(false);
      beginSleepRadioHandshake(now, connected);
    } else if (latestOut.just_woke) {
      wakeHardwareFromSleep(now);
      if (!latestOut.disconnected_input_alert) speaker.playWakeTick(now);
    }

    if ((latestOut.buttons_fault || latestOut.joystick_fault) && !speaker.isBusy() &&
        (now - lastFaultBeep >= 2000)) {
      lastFaultBeep = now;
      speaker.playInputFaultBeep(now);
    }

    // Send immediately on any duty/state change, or at 50 Hz (suspended once skier ACKs sleep).
    // During a simulated link loss, pause TX so the real 350 ms skier watchdog is tested end-to-end.
    if (!fakeDisconnect) {
      if (engine.isSleeping()) {
        if (sleepRadioPending) {
          if (latestOut.just_slept ||
              ski::elapsedMs(now, lastSleepTxMs) >= static_cast<int32_t>(kSleepRadioRetryMs)) {
            lastSleepTxMs = now;
            sendMotorFrame(now, latestOut.duty, true);
          }
          if (remoteSleeping) {
            sleepRadioPending = false;
            radio.suspend();
            Serial.println("SLEEP: Wi-Fi radio stopped (0 mA RX)");
          } else if (ski::elapsedMs(now, sleepEnteredMs) >= static_cast<int32_t>(kSleepRadioAckMs)) {
            sleepRadioPending = false;
            if (!sleepWasConnected) {
              // Already disconnected (e.g. skier off at lunch/lodge): suspend immediately to save battery.
              radio.suspend();
              Serial.println("SLEEP (disconnected): Wi-Fi radio stopped (0 mA RX)");
            } else {
              // Skier was connected and missed the first frames: keep nudging up to kSleepRadioMaxWaitMs
              // so a brief chairlift packet loss won't cause a siren, without draining forever if skier turns off.
              telemetry.logFault(now, kFaultSleepNoAck, activeModes());
              Serial.println("SLEEP: skier did not ACK -> retrying up to 10 s");
            }
          }
        } else if (remoteSleeping || !sleepWasConnected ||
                   ski::elapsedMs(now, sleepEnteredMs) >= static_cast<int32_t>(kSleepRadioMaxWaitMs)) {
          if (!radio.isSuspended()) {
            radio.suspend();
            Serial.println(remoteSleeping ? "SLEEP: skier ACKed -> Wi-Fi radio stopped"
                                          : "SLEEP: skier unreachable after 10 s -> Wi-Fi radio stopped");
          }
        } else {
          sendMotorFrame(now, latestOut.duty, false);  // paced at kSleepResendMs while waiting for ACK
        }
      } else {
        if (radio.isSuspended() || speakerSuspended) wakeHardwareFromSleep(now);
        sendMotorFrame(now, latestOut.duty, latestOut.just_woke ||
                                                latestOut.estop_just_latched || latestOut.reset_cleared);
      }
    }
  }

  // Auto-power-off screen after kScreenTimeoutMs
  if (screenOn && !kScreenAlwaysOn && static_cast<int32_t>(now - screenOffAtMs) >= 0) {
    setScreenAwake(false);
  }

  // Only draw/push display strips while screen is awake
  if (screenOn) {
    if (strip < 0 && now - lastRender >= kDrawMs) {
      lastRender = now;
      if (bt::wantsScreen(now)) {
        bt::render(now);
      } else {
        renderNormal(now, connected);
      }
      strip = 0;
    }
    if (strip >= 0) {
      const int h = (canvas.height() + kDrawStrips - 1) / kDrawStrips;
      M5.Display.setClipRect(0, strip * h, canvas.width(), h);
      canvas.pushSprite(0, 0);
      M5.Display.clearClipRect();
      if (++strip == kDrawStrips) strip = -1;
    }
  } else {
    strip = -1;
  }

  const uint32_t workUs = micros() - loopStartUs;
  if (workUs > maxPassUs) maxPassUs = workUs;
  if (workUs > hbMaxPassUs) hbMaxPassUs = workUs;

  // Periodic 5 s (awake) / 30 s (sleeping) telemetry heartbeat + safe deferred LittleFS flush
  {
    HeartbeatInput hb;
    hb.now_ms = now;
    hb.connected = connected;
    hb.sleeping = engine.isSleeping();
    hb.charging = cachedCharging;
    hb.screen_on = screenOn;
    hb.joy_ok = joyOk;
    hb.buttons_ok = !buttonsFault();
    hb.alarm_muted = alarmMute.muted();
    hb.demo_active = demoMode;
    hb.packed_modes = activeModes();
    hb.batt_pct = cachedBattPct;
    hb.batt_mv = cachedBattMv;
    hb.temp_c = temperatureRead();
    hb.loop_max_us = hbMaxPassUs;
    if (telemetry.maybeEmitHeartbeat(hb)) hbMaxPassUs = 0;

    bool anyMotorOn = false;
    for (uint8_t i = 0; i < kMotorCount; ++i) {
      if (latestOut.duty[i] > 0) {
        anyMotorOn = true;
        break;
      }
    }
    telem::maybeFlush(now, anyMotorOn);
  }

  // Yield CPU to FreeRTOS idle while awake, or enter true ESP32-S3 Light Sleep (50 ms hops)
  // while sleeping on battery with Wi-Fi + speaker codec powered down (~10x lower power draw).
  // When USB VBUS is present (charging or Mac log pull), skip Light Sleep so USB-CDC stays alive.
  if (strip < 0) {
    if (engine.isSleeping() && !sleepRadioPending && radio.isSuspended() && !speaker.isBusy() &&
        !screenOn && bt::isOff()) {
      static uint32_t nextVbusCheckMs = 0;
      if (static_cast<int32_t>(now - nextVbusCheckMs) >= 0) {
        nextVbusCheckMs = now + 500;
        cachedVbusMv = M5.Power.getVBUSVoltage();
        cachedCharging = M5.Power.isCharging() != m5::Power_Class::is_discharging;
      }
      if (!speakerSuspended && kSpeakerEnabled) {
        M5.Speaker.end();
        speakerSuspended = true;
      }
      const bool usbPresent = cachedCharging || (cachedVbusMv > 4000);
      if (sleepPowerOff.update(now, !usbPresent)) {
        sleepPowerOff.reset();
        pwrbtn::powerOff(/*autoFromSleep=*/true);
        return;
      }
      if (!usbPresent) {
        esp_sleep_enable_timer_wakeup(static_cast<uint64_t>(kSleepLightSleepMs) * 1000ULL);
        esp_light_sleep_start();
      } else {
        delay(25);
      }
    } else {
      sleepPowerOff.reset();
      delay(2);
    }
  }
}
