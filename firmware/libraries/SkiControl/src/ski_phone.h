// Pure C++17 logic for the phone link: byte layouts, settings checks, the side-button rules and
// which saved log files may be deleted. No Arduino or Bluetooth here, so all of it is tested on a
// laptop (tests/host/test_ski_control.cpp). The Bluetooth side is guide/phone_link.h.
//
// Byte layouts: docs/ble-protocol.md. Change that file, the app and this file together.
#pragma once

#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "ski_plan_engine.h"

namespace ski_ctl {
namespace phone {

constexpr uint8_t kProtocolVersion = 1;
constexpr size_t kMaxPhones = 2;
constexpr size_t kMaxNameBytes = 20;
constexpr size_t kRecordBytes = 24;  // sizeof(LogRecord)

constexpr const char* kServiceUuid = "5d1a0001-7c3e-4b8f-9a52-3f6c2e8b1d70";
constexpr const char* kStatusUuid = "5d1a0002-7c3e-4b8f-9a52-3f6c2e8b1d70";
constexpr const char* kConfigUuid = "5d1a0003-7c3e-4b8f-9a52-3f6c2e8b1d70";
constexpr const char* kCommandUuid = "5d1a0004-7c3e-4b8f-9a52-3f6c2e8b1d70";
constexpr const char* kLogDataUuid = "5d1a0005-7c3e-4b8f-9a52-3f6c2e8b1d70";

enum Cmd : uint8_t {
  kCmdSyncTime = 0x01,
  kCmdListFiles = 0x02,
  kCmdDumpStart = 0x03,
  kCmdDumpAbort = 0x04,
  kCmdClearLogs = 0x05,
  kCmdStartDemo = 0x06,
  kCmdSimulateLinkLoss = 0x07,
  kCmdSetName = 0x08,
  kCmdSetRole = 0x09,
  kCmdGetInfo = 0x0A,
  kCmdForgetPhone = 0x0B,
  kCmdDone = 0x0C,
  kCmdConfigWrite = 0x20,  // answers a CONFIG write; never sent by the phone
};
constexpr uint8_t kAnswerBit = 0x80;

enum Result : uint8_t {
  kOk = 0,
  kNotStopped = 1,
  kLocked = 2,
  kBadRequest = 3,
  kNotFound = 4,
  kQueued = 5,
  kCrcMismatch = 6,
  kNotAllowed = 7,
  kFailed = 8,
};

enum Role : uint8_t { kRoleUnset = 0, kRoleSkier = 1, kRoleGuide = 2 };

// Bits in a saved log file's name and in LIST_FILES.
constexpr uint8_t kSkierHas = 0x01;
constexpr uint8_t kGuideHas = 0x02;
inline uint8_t roleBit(uint8_t role) {
  return role == kRoleSkier ? kSkierHas : role == kRoleGuide ? kGuideHas : 0;
}

// --- Little-endian helpers ---
inline void put16(uint8_t* p, uint16_t v) {
  p[0] = static_cast<uint8_t>(v);
  p[1] = static_cast<uint8_t>(v >> 8);
}
inline void put32(uint8_t* p, uint32_t v) {
  put16(p, static_cast<uint16_t>(v));
  put16(p + 2, static_cast<uint16_t>(v >> 16));
}
inline uint16_t get16(const uint8_t* p) {
  return static_cast<uint16_t>(p[0] | (static_cast<uint16_t>(p[1]) << 8));
}
inline uint32_t get32(const uint8_t* p) {
  return get16(p) | (static_cast<uint32_t>(get16(p + 2)) << 16);
}

// Standard CRC-32 (the same as Python's zlib.crc32). Start with crc = 0 and feed any number of parts.
inline uint32_t crc32Update(uint32_t crc, const uint8_t* data, size_t len) {
  static constexpr uint32_t kNibble[16] = {
      0x00000000, 0x1DB71064, 0x3B6E20C8, 0x26D930AC, 0x76DC4190, 0x6B6B51F4, 0x4DB26158, 0x5005713C,
      0xEDB88320, 0xF00F9344, 0xD6D6A3E8, 0xCB61B38C, 0x9B64C2B0, 0x86D3D2D4, 0xA00AE278, 0xBDBDF21C};
  crc = ~crc;
  for (size_t i = 0; i < len; ++i) {
    crc ^= data[i];
    crc = (crc >> 4) ^ kNibble[crc & 0x0F];
    crc = (crc >> 4) ^ kNibble[crc & 0x0F];
  }
  return ~crc;
}

// --- STATUS ---
struct Status {
  bool skier_linked = false;
  bool sleeping = false;
  bool locked = false;
  bool stopped = false;
  bool skiing_resumed = false;
  uint32_t fw_tag = 0;
  uint16_t session = 0;
  int32_t batt_pct = -1;  // <0 = unknown
  int32_t batt_mv = 0;
  uint8_t temp_enc = 0;  // encodeTempC()
  uint32_t flash_used = 0;
  uint32_t flash_total = 0;
  uint32_t pending_records = 0;
};
constexpr size_t kStatusBytes = 24;
constexpr size_t kStatusPendingAt = 20;

inline void encodeStatus(const Status& s, uint8_t out[kStatusBytes]) {
  out[0] = kProtocolVersion;
  out[1] = static_cast<uint8_t>((s.skier_linked ? 0x01 : 0) | (s.sleeping ? 0x02 : 0) |
                                (s.locked ? 0x04 : 0) | (s.stopped ? 0x08 : 0) |
                                (s.skiing_resumed ? 0x10 : 0));
  put32(out + 2, s.fw_tag);
  put16(out + 6, s.session);
  out[8] = s.batt_pct < 0 ? 255 : s.batt_pct > 100 ? 100 : static_cast<uint8_t>(s.batt_pct);
  put16(out + 9, s.batt_mv < 0 ? 0 : s.batt_mv > 65535 ? 65535 : static_cast<uint16_t>(s.batt_mv));
  out[11] = s.temp_enc;
  put32(out + 12, s.flash_used);
  put32(out + 16, s.flash_total);
  put32(out + kStatusPendingAt, s.pending_records);
}

// --- CONFIG ---
constexpr uint8_t kLogOff = 0;
constexpr uint8_t kLogOnCommand = 1;  // 2 and 3 are kept for v2
constexpr uint8_t kStreamImu = 0x01;
constexpr uint8_t kStreamCommands = 0x02;
constexpr uint8_t kStreamHeartbeats = 0x04;
constexpr uint8_t kStreamsAll = 0x07;

struct Config {
  uint8_t steer = ski_cfg::kDefaultSteerMode;
  uint8_t stop = ski_cfg::kDefaultStopButton;
  uint8_t estop = ski_cfg::kDefaultEstopMode;
  uint8_t speed = ski_cfg::kDefaultSpeedMode;
  uint8_t fall = ski_cfg::kDefaultFallMode;
  uint8_t log_mode = kLogOnCommand;
  uint8_t streams = kStreamsAll;
  uint8_t heartbeat_s = 5;
  bool auto_clear = true;
  bool locked = false;

  bool sameExceptLock(const Config& o) const {
    return steer == o.steer && stop == o.stop && estop == o.estop && speed == o.speed &&
           fall == o.fall && log_mode == o.log_mode && streams == o.streams &&
           heartbeat_s == o.heartbeat_s && auto_clear == o.auto_clear;
  }
};
constexpr size_t kConfigBytes = 12;

inline bool validLogMode(uint8_t v) { return v == kLogOff || v == kLogOnCommand; }
inline bool validHeartbeat(uint8_t v) { return v == 5 || v == 15 || v == 30; }

inline void encodeConfig(const Config& c, uint8_t out[kConfigBytes]) {
  out[0] = kProtocolVersion;
  out[1] = c.steer;
  out[2] = c.stop;
  out[3] = c.estop;
  out[4] = c.speed;
  out[5] = c.fall;
  out[6] = c.log_mode;
  out[7] = c.streams;
  out[8] = c.heartbeat_s;
  out[9] = c.auto_clear ? 1 : 0;
  out[10] = c.locked ? 1 : 0;
  out[11] = kNumFallModes;
}

// False if any value is out of range. Byte 11 (highest fall mode) is ignored.
inline bool parseConfig(const uint8_t* p, size_t len, Config& out) {
  if (len != kConfigBytes || p[0] != kProtocolVersion) return false;
  const auto in = [](uint8_t v, uint8_t hi) { return v >= 1 && v <= hi; };
  if (!in(p[1], kNumSteerModes) || !in(p[2], kNumStopButtons) || !in(p[3], kNumEstopModes) ||
      !in(p[4], kNumSpeedModes) || !in(p[5], kNumFallModes)) {
    return false;
  }
  if (!validLogMode(p[6]) || (p[7] & ~kStreamsAll) != 0 || !validHeartbeat(p[8]) || p[9] > 1 ||
      p[10] > 1) {
    return false;
  }
  out.steer = p[1];
  out.stop = p[2];
  out.estop = p[3];
  out.speed = p[4];
  out.fall = p[5];
  out.log_mode = p[6];
  out.streams = p[7];
  out.heartbeat_s = p[8];
  out.auto_clear = p[9] != 0;
  out.locked = p[10] != 0;
  return true;
}

// While locked, only a write that changes nothing but the lock is accepted.
inline Result checkConfigWrite(const Config& now, const Config& next, bool stopped) {
  if (now.locked && !next.sameExceptLock(now)) return kLocked;
  return stopped ? kOk : kNotStopped;
}

// --- LOG_DATA ---
constexpr size_t kDumpHeaderBytes = 4;
constexpr size_t kMaxRecordsPerFrame = 10;  // 247-byte MTU
constexpr size_t kMaxFrameBytes = kDumpHeaderBytes + kMaxRecordsPerFrame * kRecordBytes;

// Whole records that fit in one notification, or 0 if the phone has not agreed a big enough MTU.
inline size_t recordsPerFrame(uint16_t mtu) {
  if (mtu < 3 + kDumpHeaderBytes + kRecordBytes) return 0;
  const size_t n = (mtu - 3 - kDumpHeaderBytes) / kRecordBytes;
  return n > kMaxRecordsPerFrame ? kMaxRecordsPerFrame : n;
}
inline void encodeDumpHeader(uint8_t* out, uint16_t seq, uint8_t records) {
  out[0] = 2;
  put16(out + 1, seq);
  out[3] = records;
}
constexpr size_t kDumpEndBytes = 11;
inline void encodeDumpEnd(uint8_t out[kDumpEndBytes], uint16_t id, uint32_t size, uint32_t crc) {
  out[0] = 3;
  put16(out + 1, id);
  put32(out + 3, size);
  put32(out + 7, crc);
}

// --- Closed log files: /logs/00012_1.bin = file 12, saved by the skier's phone ---
struct LogFile {
  uint16_t id = 0;
  uint32_t size = 0;  // whole records only
  uint8_t has = 0;    // kSkierHas | kGuideHas
};
constexpr size_t kLogNameBytes = 24;

inline void formatLogName(char out[kLogNameBytes], uint16_t id, uint8_t has) {
  snprintf(out, kLogNameBytes, "/logs/%05u_%u.bin", static_cast<unsigned>(id),
           static_cast<unsigned>(has & 0x03));
}
// Accepts a bare name or a full path.
inline bool parseLogName(const char* path, uint16_t& id, uint8_t& has) {
  const char* slash = strrchr(path, '/');
  const char* n = slash ? slash + 1 : path;
  if (strlen(n) != 11 || n[5] != '_' || strcmp(n + 7, ".bin") != 0) return false;
  uint32_t v = 0;
  for (int i = 0; i < 5; ++i) {
    if (n[i] < '0' || n[i] > '9') return false;
    v = v * 10 + static_cast<uint32_t>(n[i] - '0');
  }
  if (v == 0 || v > 65535 || n[6] < '0' || n[6] > '3') return false;
  id = static_cast<uint16_t>(v);
  has = static_cast<uint8_t>(n[6] - '0');
  return true;
}

// LIST_FILES entry
constexpr size_t kFileEntryBytes = 7;
inline void encodeFileEntry(uint8_t* out, const LogFile& f) {
  put16(out, f.id);
  put32(out + 2, f.size);
  out[6] = f.has;
}

// Which closed file to delete when flash is nearly full: one the skier's phone has, then one the
// guide's phone has, then the oldest. `files` is in the order the files were closed. A file above
// `keep_unsaved_over` that no phone has is never picked: that is a whole log from before this
// firmware, and it is better to stop logging than to lose it. Returns -1 if nothing may go.
inline int pickFileToDelete(const LogFile* files, size_t n, uint32_t keep_unsaved_over, uint16_t protect_id = 0) {
  int guide = -1, plain = -1;
  for (size_t i = 0; i < n; ++i) {
    if (protect_id != 0 && files[i].id == protect_id) continue;
    if (files[i].has & kSkierHas) return static_cast<int>(i);
    if (files[i].has & kGuideHas) {
      if (guide < 0) guide = static_cast<int>(i);
    } else if (plain < 0 && files[i].size <= keep_unsaved_over) {
      plain = static_cast<int>(i);
    }
  }
  return guide >= 0 ? guide : plain;
}

// --- Which phones have finished ---
// DONE, with an optional byte: 1 = finished, but without every log.
constexpr uint8_t kDoneIncomplete = 1;

// One bit per phone slot, since Bluetooth came on.
struct FinishedPhones {
  uint8_t done = 0;
  uint8_t incomplete = 0;  // of those, the ones that still lack files

  static uint8_t slotBit(uint8_t slot) { return static_cast<uint8_t>(1U << slot); }
  bool isDone(uint8_t slot) const { return done & slotBit(slot); }
  bool isIncomplete(uint8_t slot) const { return incomplete & slotBit(slot); }
  void finish(uint8_t slot, bool complete) {
    back(slot);
    done |= slotBit(slot);
    if (!complete) incomplete |= slotBit(slot);
  }
  void back(uint8_t slot) {
    done &= static_cast<uint8_t>(~slotBit(slot));
    incomplete &= static_cast<uint8_t>(~slotBit(slot));
  }
  // The phone in this slot was unpaired, and later ones move down.
  void remove(uint8_t slot) {
    done = without(done, slot);
    incomplete = without(incomplete, slot);
  }

 private:
  static uint8_t without(uint8_t mask, uint8_t slot) {
    return static_cast<uint8_t>((mask & (slotBit(slot) - 1U)) | ((mask >> (slot + 1)) << slot));
  }
};

// --- Side button ---
enum class ButtonEvent : uint8_t {
  kNone,
  kPressed,   // just went down: show the screen
  kAskAgain,  // awake: a second press within 5 s confirms that both people are stopped
  kConnect,   // turn Bluetooth on for the phones already paired
  kPair,      // held 5 s: let one new phone pair
  kRefused,   // awake, and a skiing control was used in the last 10 s
};

class PhoneButton {
 public:
  static constexpr uint32_t kShortMs = 1500;
  static constexpr uint32_t kHoldMs = 5000;
  static constexpr uint32_t kConfirmMs = 5000;
  static constexpr uint32_t kControlQuietMs = 10000;

  // Forget this press; act again only after the button is released.
  void ignoreUntilUp() {
    ignore_ = true;
    armed_ = false;
  }
  bool waitingForConfirm(uint32_t now) const { return armed_ && now - armed_ms_ <= kConfirmMs; }

  // `quiet_ms` = time since a skiing control was last used.
  ButtonEvent update(uint32_t now, bool down, bool asleep, bool bt_on, uint32_t quiet_ms) {
    if (quiet_ms < kControlQuietMs) armed_ = false;
    if (ignore_) {
      if (!down) ignore_ = false;
      was_down_ = down;
      held_ = true;
      return ButtonEvent::kNone;
    }
    const bool busy = !asleep && quiet_ms < kControlQuietMs;
    if (down && !was_down_) {
      was_down_ = true;
      held_ = false;
      down_ms_ = now;
      return ButtonEvent::kPressed;
    }
    if (down && !held_ && now - down_ms_ >= kHoldMs) {
      held_ = true;
      armed_ = false;
      return busy ? ButtonEvent::kRefused : ButtonEvent::kPair;
    }
    if (down || !was_down_) return ButtonEvent::kNone;
    was_down_ = false;
    if (held_ || now - down_ms_ > kShortMs) return ButtonEvent::kNone;  // let go before 5 s
    // Never turns Bluetooth off: the guide cannot see whether the unit is asleep, and may press once too
    // often. Any skiing control turns it off, and so does finishing or finding no phone.
    if (bt_on) return ButtonEvent::kNone;
    if (asleep) return ButtonEvent::kConnect;
    if (busy) return ButtonEvent::kRefused;
    if (waitingForConfirm(now)) {
      armed_ = false;
      return ButtonEvent::kConnect;
    }
    armed_ = true;
    armed_ms_ = now;
    return ButtonEvent::kAskAgain;
  }

 private:
  bool was_down_ = false;
  bool held_ = false;
  bool ignore_ = false;
  bool armed_ = false;
  uint32_t down_ms_ = 0;
  uint32_t armed_ms_ = 0;
};

}  // namespace phone
}  // namespace ski_ctl
