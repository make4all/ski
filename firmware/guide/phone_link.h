// Phone link: the Bluetooth side of the guide unit. Part of guide.ino (included once, after telem).
//
// Byte layouts and command rules: docs/ble-protocol.md. Pure logic: ski_phone.h.
//
// Safety rules kept here:
//   - The stick has one 2.4 GHz radio. Bluetooth runs only while both units are asleep and ESP-NOW is off.
//   - Any skiing control ends Bluetooth. wakeHardwareFromSleep() calls requestStop(), and restarts ESP-NOW
//     as soon as isOff(). The slow part runs in its own task, so loop() keeps reading the controls.
//   - Bluetooth code runs in its own task. It only passes events to loop() and reads copies made under
//     `lock`, so files, settings and the engine are touched only by loop().
#pragma once

#include <NimBLEDevice.h>

#include <deque>
#include <string>
#include <vector>

static_assert(MYNEWT_VAL(BLE_STORE_MAX_CCCDS) >= 10,
              "build_opt.h was not applied: with room for only 8 subscriptions, a second iPhone would "
              "make the Bluetooth library silently unpair the first");

namespace bt {

using phone::Result;

constexpr uint8_t kNoPhone = 0xFF;
constexpr size_t kMaxLinks = 3;            // two phones and one being turned away
constexpr uint32_t kStopLimitMs = 3000;    // Bluetooth still not off: restart the guide unit
constexpr uint32_t kAnswerMs = 200;        // time for a last answer to go out before disconnecting
constexpr uint32_t kSkierFirstMs = 3000;   // the guide's phone waits while the skier's was active this recently
constexpr uint32_t kSmallLogBytes = 4096;  // do not close another log file for less than this

enum class State : uint8_t { kOff, kWaitRadio, kOn, kStopping };
enum class After : uint8_t { kNothing, kDemo, kFakeLinkLoss };

struct __attribute__((packed)) Phone {  // saved in NVS as "phones"
  uint8_t type;
  uint8_t addr[6];
  uint8_t role;
};

// --- Shared with the Bluetooth task; use only while holding `lock` ---
portMUX_TYPE lock = portMUX_INITIALIZER_UNLOCKED;
struct Link {
  uint16_t handle = BLE_HS_CONN_HANDLE_NONE;
  uint8_t phone = kNoPhone;  // index in `phones` once signed in
};
Link links[kMaxLinks];
Phone phones[phone::kMaxPhones];
uint8_t phoneCount = 0;
bool pairing = false;
uint8_t statusBytes[phone::kStatusBytes];
uint8_t configBytes[phone::kConfigBytes];
uint32_t pendingFor[3];  // by role

// --- Bluetooth task -> loop() ---
enum EventKind : uint8_t { kEvConnected, kEvSignedIn, kEvRejected, kEvFull, kEvGone, kEvCommand, kEvConfig };
struct Event {
  uint8_t kind;
  uint16_t handle;
  uint8_t len;
  uint8_t data[36];
};
QueueHandle_t events = nullptr;
volatile bool stopFinished = false;
volatile bool stopFailed = false;

// --- loop() only ---
struct Message {
  NimBLECharacteristic* to;
  std::vector<uint8_t> data;
};
struct SaveCheck {  // CLEAR_LOGS: reading a file back to check the phone's CRC
  bool active = false;
  uint16_t id = 0;
  uint32_t size = 0, pos = 0, crc = 0, want = 0;
  File file;
};
struct Session {
  uint16_t handle = BLE_HS_CONN_HANDLE_NONE;
  bool signedIn = false;
  bool done = false;
  bool listed = false;
  bool wantsDump = false;
  uint16_t dumpId = 0;
  uint32_t dumpOffset = 0;
  uint32_t sinceMs = 0, lastUseMs = 0, statusMs = 0;
  std::deque<Message> out;
  SaveCheck save;
};
struct Dump {
  bool active = false;
  bool ending = false;
  uint16_t handle = 0, id = 0, seq = 0;
  uint32_t size = 0, offset = 0, pos = 0, crc = 0;
  uint8_t frame[phone::kMaxFrameBytes];
  size_t frameLen = 0;
  File file;
};

State state = State::kOff;
After after = After::kNothing;
std::vector<Session*> sessions;
Dump dump;
phone::FinishedPhones finished;
bool closedForPhone = false;
bool statusDirty = false;
bool stopSoon = false;
PhoneOff stopWhy = kPhoneOffDone;
uint32_t onMs = 0, windowEndMs = 0, stopSoonMs = 0, stopStartMs = 0, statusMadeMs = 0;
std::string stickName;
uint8_t stickId[2] = {};
char message1[20] = "", message2[20] = "";
uint32_t messageMs = 0;
constexpr uint32_t kMessageMs = 6000;
struct KnownCrc {
  uint16_t id = 0;
  uint32_t crc = 0;
} knownCrc[4];
uint8_t nextKnownCrc = 0;
NimBLECharacteristic *chStatus = nullptr, *chConfig = nullptr, *chCommand = nullptr, *chLog = nullptr;

void say(uint32_t now, const char* a, const char* b = "") {
  strlcpy(message1, a, sizeof(message1));
  strlcpy(message2, b, sizeof(message2));
  messageMs = now;
}
bool hasMessage(uint32_t now) { return message1[0] != '\0' && now - messageMs < kMessageMs; }

bool isOff() { return state == State::kOff; }
// A closed log file that must not be deleted right now, or 0.
uint16_t busyFile() {
  if (dump.active) return dump.id;
  for (const Session* s : sessions) {
    if (s->save.active) return s->save.id;
  }
  return 0;
}

// ---------------------------------------------------------------------
// Bluetooth task
// ---------------------------------------------------------------------
void post(uint8_t kind, uint16_t handle, const uint8_t* data = nullptr, size_t len = 0) {
  Event e = {};
  e.kind = kind;
  e.handle = handle;
  if (len <= sizeof(e.data)) {  // longer = not one of ours; sent on empty and answered "bad request"
    e.len = static_cast<uint8_t>(len);
    if (len > 0) memcpy(e.data, data, len);
  }
  xQueueSend(events, &e, 0);
}

uint8_t phoneOn(uint16_t handle) {
  for (const Link& l : links) {
    if (l.handle == handle) return l.phone;
  }
  return kNoPhone;
}

class ServerEvents : public NimBLEServerCallbacks {
  void onConnect(NimBLEServer*, NimBLEConnInfo& info) override {
    portENTER_CRITICAL(&lock);
    for (Link& l : links) {
      if (l.handle == BLE_HS_CONN_HANDLE_NONE) {
        l.handle = info.getConnHandle();
        l.phone = kNoPhone;
        break;
      }
    }
    portEXIT_CRITICAL(&lock);
    post(kEvConnected, info.getConnHandle());
  }

  void onDisconnect(NimBLEServer*, NimBLEConnInfo& info, int) override {
    portENTER_CRITICAL(&lock);
    for (Link& l : links) {
      if (l.handle == info.getConnHandle()) l = Link();
    }
    portEXIT_CRITICAL(&lock);
    post(kEvGone, info.getConnHandle());
  }

  // Encryption finished. Outside the pairing window the stick does not offer bonding, so only a phone
  // paired earlier arrives here as bonded.
  void onAuthenticationComplete(NimBLEConnInfo& info) override {
    const uint16_t h = info.getConnHandle();
    const NimBLEAddress addr = info.getIdAddress();
    uint8_t kind = kEvRejected;
    uint8_t isNew = 0;
    if (info.isEncrypted() && info.isBonded()) {
      portENTER_CRITICAL(&lock);
      uint8_t who = kNoPhone;
      for (uint8_t i = 0; i < phoneCount; ++i) {
        if (phones[i].type == addr.getType() && memcmp(phones[i].addr, addr.getVal(), 6) == 0) who = i;
      }
      if (who == kNoPhone && pairing) {
        if (phoneCount < phone::kMaxPhones) {
          who = phoneCount++;
          phones[who].type = addr.getType();
          memcpy(phones[who].addr, addr.getVal(), 6);
          phones[who].role = phone::kRoleUnset;
          pairing = false;  // one new phone per 5 s hold
          isNew = 1;
        } else {
          kind = kEvFull;
        }
      }
      if (who != kNoPhone) {
        kind = kEvSignedIn;
        for (Link& l : links) {
          if (l.handle == h) l.phone = who;
        }
      }
      portEXIT_CRITICAL(&lock);
    }
    if (kind == kEvSignedIn) {
      post(kind, h, &isNew, 1);
    } else {
      uint8_t a[7];
      a[0] = addr.getType();
      memcpy(a + 1, addr.getVal(), 6);
      post(kind, h, a, sizeof(a));
    }
  }
} serverEvents;

class ChannelEvents : public NimBLECharacteristicCallbacks {
  void onRead(NimBLECharacteristic* c, NimBLEConnInfo& info) override {
    uint8_t buf[phone::kStatusBytes];
    size_t len = 0;
    portENTER_CRITICAL(&lock);
    const uint8_t who = phoneOn(info.getConnHandle());
    if (who != kNoPhone) {
      if (c == chStatus) {
        len = sizeof(statusBytes);
        memcpy(buf, statusBytes, len);
        phone::put32(buf + phone::kStatusPendingAt, pendingFor[phones[who].role]);
      } else {
        len = sizeof(configBytes);
        memcpy(buf, configBytes, len);
      }
    }
    portEXIT_CRITICAL(&lock);
    c->setValue(buf, len);
  }

  void onWrite(NimBLECharacteristic* c, NimBLEConnInfo& info) override {
    portENTER_CRITICAL(&lock);
    const bool ok = phoneOn(info.getConnHandle()) != kNoPhone;
    portEXIT_CRITICAL(&lock);
    if (!ok) return;
    const NimBLEAttValue v = c->getValue();
    post(c == chConfig ? kEvConfig : kEvCommand, info.getConnHandle(), v.data(), v.size());
  }
} channelEvents;

// Everything in here can take a while when a phone has gone out of range, so loop() does not wait for it.
void stopTask(void*) {
  NimBLEServer* server = NimBLEDevice::getServer();
  if (NimBLEDevice::getAdvertising()) NimBLEDevice::getAdvertising()->stop();
  if (server) {
    for (const uint16_t h : server->getPeerDevices()) server->disconnect(h);
    for (int i = 0; i < 12 && server->getConnectedCount() > 0; ++i) vTaskDelay(pdMS_TO_TICKS(10));
  }
  bool ok = NimBLEDevice::deinit(true);
  if (!ok) {
    vTaskDelay(pdMS_TO_TICKS(50));
    ok = NimBLEDevice::deinit(true);
  }
  stopFailed = !ok;
  stopFinished = true;
  vTaskDelete(nullptr);
}

// ---------------------------------------------------------------------
// loop(): helpers
// ---------------------------------------------------------------------
Session* find(uint16_t handle) {
  for (Session* s : sessions) {
    if (s->handle == handle) return s;
  }
  return nullptr;
}

uint8_t phoneOf(const Session& s) {
  portENTER_CRITICAL(&lock);
  const uint8_t who = phoneOn(s.handle);
  portEXIT_CRITICAL(&lock);
  return who;
}

uint8_t roleOf(const Session& s) {
  const uint8_t who = phoneOf(s);
  return who == kNoPhone ? static_cast<uint8_t>(phone::kRoleUnset) : phones[who].role;
}

bool savePhones() {
  if (!prefs.begin("ski", false)) return false;
  bool ok = true;
  if (phoneCount == 0) {
    if (prefs.isKey("phones")) ok = prefs.remove("phones");
  } else {
    ok = prefs.putBytes("phones", phones, phoneCount * sizeof(Phone)) == phoneCount * sizeof(Phone);
  }
  prefs.end();
  return ok;
}

phone::Config currentConfig() {
  phone::Config c = logSettings;
  c.steer = engine.steerMode();
  c.stop = engine.stopButton();
  c.estop = engine.estopMode();
  c.speed = engine.speedMode();
  c.fall = engine.fallMode();
  return c;
}

// Records this kind of phone does not have. The active file counts until it has been closed for a phone.
uint32_t pendingRecords(uint8_t role) {
  const uint8_t bit = phone::roleBit(role);
  uint32_t bytes = closedForPhone ? 0 : telem::activeBytes;
  for (size_t i = 0; i < telem::fileCount; ++i) {
    if (bit == 0 || !(telem::files[i].has & bit)) bytes += telem::files[i].size;
  }
  return bytes / sizeof(LogRecord);
}

// Refresh the copies the Bluetooth task reads from.
void refreshCopies(uint32_t now, bool skiingResumed = false) {
  statusMadeMs = now;
  phone::Status st;
  st.skier_linked = linkUp(now) || sleepWasConnected;
  st.sleeping = engine.isSleeping();
  st.stopped = engine.isSleeping() && !skiingResumed;
  st.locked = logSettings.locked;
  st.skiing_resumed = skiingResumed;
  st.fw_tag = kLogFwTag;
  st.session = telemetry.sessionId();
  st.batt_pct = cachedBattPct;
  st.batt_mv = cachedBattMv;
  st.temp_enc = encodeTempC(temperatureRead());
  st.flash_used = telem::fsUsed;
  st.flash_total = telem::totalFsBytes;
  uint8_t sb[phone::kStatusBytes], cb[phone::kConfigBytes];
  phone::encodeStatus(st, sb);
  phone::encodeConfig(currentConfig(), cb);
  const uint32_t p[3] = {pendingRecords(0), pendingRecords(1), pendingRecords(2)};
  portENTER_CRITICAL(&lock);
  memcpy(statusBytes, sb, sizeof(sb));
  memcpy(configBytes, cb, sizeof(cb));
  memcpy(pendingFor, p, sizeof(p));
  portEXIT_CRITICAL(&lock);
}

void send(Session& s, NimBLECharacteristic* to, const uint8_t* data, size_t len) {
  s.out.push_back({to, std::vector<uint8_t>(data, data + len)});
}

void answer(Session& s, uint8_t cmd, Result r, const uint8_t* payload = nullptr, size_t len = 0) {
  std::vector<uint8_t> m = {static_cast<uint8_t>(cmd | phone::kAnswerBit), r};
  if (len > 0) m.insert(m.end(), payload, payload + len);
  s.out.push_back({chCommand, std::move(m)});
}

void sendStatus(Session& s, uint32_t now) {
  s.statusMs = now;
  uint8_t b[phone::kStatusBytes];
  memcpy(b, statusBytes, sizeof(b));  // written only by loop()
  phone::put32(b + phone::kStatusPendingAt, pendingFor[roleOf(s)]);
  send(s, chStatus, b, sizeof(b));
}

void setPairing(bool on) {
  portENTER_CRITICAL(&lock);
  pairing = on;
  portEXIT_CRITICAL(&lock);
  NimBLEDevice::setSecurityAuth(on, false, true);  // bonding is offered only in the pairing window
}

void endSoon(uint32_t now, PhoneOff why) {
  if (stopSoon) return;
  stopSoon = true;
  stopSoonMs = now;
  stopWhy = why;
}

// ---------------------------------------------------------------------
// Log files
// ---------------------------------------------------------------------
void rememberCrc(uint16_t id, uint32_t crc) {
  knownCrc[nextKnownCrc].id = id;
  knownCrc[nextKnownCrc].crc = crc;
  nextKnownCrc = (nextKnownCrc + 1) % 4;
}

File openLog(int i) {
  char name[phone::kLogNameBytes];
  phone::formatLogName(name, telem::files[i].id, telem::files[i].has);
  return LittleFS.open(name, FILE_READ);
}

void closeDump() {
  if (dump.file) dump.file.close();
  dump.active = false;
  dump.ending = false;
  dump.frameLen = 0;
}

void cancelFileWork(Session& s) {
  if (dump.active && dump.handle == s.handle) closeDump();
  s.wantsDump = false;
  if (s.save.file) s.save.file.close();
  s.save.active = false;
}

// True while a guide's phone may still ask for files it does not have: until it finishes or, if it has
// not connected, until the search window closes. Otherwise the skier's quicker phone would leave the
// guide's with nothing, or with a failed download. A guide's phone that finished without every file
// keeps them until Bluetooth goes off, so it can fetch them next time.
bool guidePhoneExpected(uint32_t now) {
  if (state != State::kOn) return false;
  const bool windowOpen = static_cast<int32_t>(windowEndMs - now) > 0;
  for (uint8_t i = 0; i < phoneCount; ++i) {
    if (phones[i].role != phone::kRoleGuide) continue;
    if (finished.isIncomplete(i)) return true;
    if (finished.isDone(i)) continue;
    if (windowOpen) return true;
    for (const Session* s : sessions) {
      if (s->signedIn && s->listed && !s->done && phoneOf(*s) == i) return true;
    }
  }
  return false;
}

// Clear after sync: delete files the skier's phone has.
void deleteSaved(uint32_t now) {
  if (!logSettings.auto_clear) return;
  const bool guideExpected = guidePhoneExpected(now);
  bool any = false;
  for (size_t i = telem::fileCount; i-- > 0;) {
    const phone::LogFile& f = telem::files[i];
    if (!(f.has & phone::kSkierHas)) continue;
    bool wanted = dump.active && dump.id == f.id;
    for (const Session* s : sessions) {
      if (s->save.active && s->save.id == f.id) wanted = true;
    }
    if (guideExpected && !(f.has & phone::kGuideHas)) wanted = true;
    if (wanted) continue;
    telem::deleteFile(i);
    any = true;
  }
  if (any) {
    telem::updateSpace();
    statusDirty = true;
  }
}

void finishSave(Session& s, uint32_t crc) {
  const uint32_t now = millis();
  const uint16_t id = s.save.id;
  const bool match = crc == s.save.want;
  if (s.save.file) s.save.file.close();
  s.save.active = false;
  if (!match) return answer(s, phone::kCmdClearLogs, phone::kCrcMismatch);
  const uint8_t bit = phone::roleBit(roleOf(s));
  if (bit == 0) return answer(s, phone::kCmdClearLogs, phone::kNotAllowed);
  if (!telem::markSaved(id, bit)) return answer(s, phone::kCmdClearLogs, phone::kFailed);
  answer(s, phone::kCmdClearLogs, phone::kOk);
  deleteSaved(now);
  statusDirty = true;
}

// One slice per pass, so a big file never holds up the control loop.
void stepSave(Session& s) {
  static uint8_t buf[2048];
  const uint32_t left = s.save.size - s.save.pos;
  if (left == 0) {
    rememberCrc(s.save.id, s.save.crc);
    return finishSave(s, s.save.crc);
  }
  const size_t n = s.save.file.read(buf, left < sizeof(buf) ? left : sizeof(buf));
  if (n == 0) {
    s.save.file.close();
    s.save.active = false;
    return answer(s, phone::kCmdClearLogs, phone::kFailed);
  }
  s.save.crc = phone::crc32Update(s.save.crc, buf, n);
  s.save.pos += n;
}

void startSave(Session& s, uint16_t id, uint32_t size, uint32_t crc) {
  const int i = telem::fileIndex(id);
  if (i < 0) return answer(s, phone::kCmdClearLogs, phone::kNotFound);
  if (s.save.active) return answer(s, phone::kCmdClearLogs, phone::kFailed);
  if (size != telem::files[i].size) return answer(s, phone::kCmdClearLogs, phone::kCrcMismatch);
  s.save.id = id;
  s.save.size = size;
  s.save.want = crc;
  s.save.pos = 0;
  s.save.crc = 0;
  for (const KnownCrc& k : knownCrc) {
    if (k.id == id) return finishSave(s, k.crc);
  }
  s.save.file = openLog(i);
  if (!s.save.file) return answer(s, phone::kCmdClearLogs, phone::kFailed);
  s.save.active = true;
}

// One download at a time, the skier's phone first.
bool mayDump(const Session& s, uint32_t now) {
  if (dump.active) return false;
  if (roleOf(s) == phone::kRoleSkier) return true;
  for (const Session* o : sessions) {
    if (o != &s && o->signedIn && !o->done && roleOf(*o) == phone::kRoleSkier &&
        pendingRecords(phone::kRoleSkier) > 0 && now - o->lastUseMs < kSkierFirstMs) {
      return false;
    }
  }
  return true;
}

bool beginDump(Session& s) {
  s.wantsDump = false;
  const int i = telem::fileIndex(s.dumpId);
  if (i < 0) return false;
  dump.file = openLog(i);
  if (!dump.file) return false;
  dump.active = true;
  dump.ending = false;
  dump.handle = s.handle;
  dump.id = s.dumpId;
  dump.size = telem::files[i].size;
  dump.offset = s.dumpOffset;
  dump.pos = 0;
  dump.crc = 0;
  dump.seq = 0;
  dump.frameLen = 0;
  return true;
}

// Sends as much as the Bluetooth buffers take, for a few ms per pass.
void stepDump(uint32_t now) {
  if (!dump.active) {
    for (Session* s : sessions) {
      if (!s->wantsDump || !mayDump(*s, now)) continue;
      if (!beginDump(*s)) NimBLEDevice::getServer()->disconnect(s->handle);  // the app then says so
      break;
    }
    return;
  }
  Session* s = find(dump.handle);
  if (!s) return closeDump();
  const size_t perFrame = phone::recordsPerFrame(NimBLEDevice::getServer()->getPeerMTU(dump.handle));
  const uint32_t t0 = millis();
  while (dump.active && millis() - t0 < 8) {
    if (dump.frameLen > 0) {
      // Leave some buffers free for answers and STATUS.
      if (os_msys_num_free() < 8 || !chLog->notify(dump.frame, dump.frameLen, dump.handle)) return;
      dump.frameLen = 0;
      s->lastUseMs = now;
      if (dump.ending) closeDump();
      continue;
    }
    if (dump.pos >= dump.size) {
      rememberCrc(dump.id, dump.crc);
      phone::encodeDumpEnd(dump.frame, dump.id, dump.size, dump.crc);
      dump.frameLen = phone::kDumpEndBytes;
      dump.ending = true;
      continue;
    }
    // Before a resumed download reaches its offset, only the checksum needs these bytes.
    const bool skipping = dump.pos < dump.offset;
    const size_t want = std::min<size_t>(skipping ? dump.offset - dump.pos : dump.size - dump.pos,
                                         perFrame * sizeof(LogRecord));
    const size_t n = want == 0 ? 0 : dump.file.read(dump.frame + phone::kDumpHeaderBytes, want);
    if (n != want || n == 0) {
      Serial.println("PHONE: could not read the log file");
      closeDump();
      NimBLEDevice::getServer()->disconnect(s->handle);
      return;
    }
    dump.crc = phone::crc32Update(dump.crc, dump.frame + phone::kDumpHeaderBytes, n);
    dump.pos += n;
    s->lastUseMs = now;
    if (skipping) continue;
    phone::encodeDumpHeader(dump.frame, dump.seq++, static_cast<uint8_t>(n / sizeof(LogRecord)));
    dump.frameLen = phone::kDumpHeaderBytes + n;
  }
}

// ---------------------------------------------------------------------
// Commands
// ---------------------------------------------------------------------
void onConfigWrite(Session& s, const Event& e, uint32_t now) {
  const phone::Config old = currentConfig();
  phone::Config next;
  if (!phone::parseConfig(e.data, e.len, next)) return answer(s, phone::kCmdConfigWrite, phone::kBadRequest);
  const Result r = phone::checkConfigWrite(old, next, engine.isSleeping());
  if (r != phone::kOk) return answer(s, phone::kCmdConfigWrite, r);

  if (next.log_mode == phone::kLogOff && old.log_mode != phone::kLogOff) {
    telemetry.logConfig(now, kCfgSaved, activeModes(), 0, 0);  // the last thing the log says
    telem::flush(now, true);
  }
  engine.applyModes(next.steer, next.stop, next.estop, next.speed, next.fall);
  fallAlarm.setMode(engine.fallMode());
  wasFalling = false;
  logSettings = next;
  telem::applyLogSettings();
  const bool saved = saveSettings();
  if (next.log_mode != phone::kLogOff) {
    if (old.log_mode == phone::kLogOff) {  // a log needs these two to be readable
      telemetry.logBoot(now, static_cast<uint8_t>(esp_reset_reason()), activeModes(), 0, telem::currentEpoch(now));
      if (telem::syncedEpoch > 0) telemetry.logTimeSync(now, telem::currentEpoch(now), telem::syncedTz);
    }
    telemetry.logConfig(now, kCfgSaved, activeModes(), 0, 0);
  }
  refreshCopies(now);
  for (Session* o : sessions) {
    if (o->signedIn) send(*o, chConfig, configBytes, sizeof(configBytes));
  }
  answer(s, phone::kCmdConfigWrite, saved ? phone::kOk : phone::kFailed);
  if (!old.auto_clear && next.auto_clear) deleteSaved(now);
  statusDirty = true;
}

void sendFileList(Session& s, uint32_t now) {
  telem::flush(now, true);
  if (!closedForPhone || telem::activeBytes >= kSmallLogBytes) {
    telem::closeActive();
    closedForPhone = true;
  }
  s.listed = true;
  const uint16_t mtu = NimBLEDevice::getServer()->getPeerMTU(s.handle);
  const size_t room = mtu > 40 ? std::min<size_t>(mtu - 3, 244) : 20;
  const size_t per = (room - 4) / phone::kFileEntryBytes;
  size_t at = 0;
  do {
    uint8_t p[2 + 34 * phone::kFileEntryBytes];
    p[0] = static_cast<uint8_t>(telem::fileCount);
    p[1] = static_cast<uint8_t>(at);
    size_t n = 0;
    for (; n < per && at < telem::fileCount; ++n, ++at) {
      phone::encodeFileEntry(p + 2 + n * phone::kFileEntryBytes, telem::files[at]);
    }
    answer(s, phone::kCmdListFiles, phone::kOk, p, 2 + n * phone::kFileEntryBytes);
  } while (at < telem::fileCount);
  statusDirty = true;
}

void sendInfo(Session& s) {
  uint8_t p[6 + phone::kMaxPhones + phone::kMaxNameBytes];
  size_t n = 0;
  p[n++] = stickId[0];
  p[n++] = stickId[1];
  p[n++] = roleOf(s);
  p[n++] = phoneCount;
  for (uint8_t i = 0; i < phoneCount; ++i) p[n++] = phones[i].role;
  p[n++] = static_cast<uint8_t>(stickName.size());
  memcpy(p + n, stickName.data(), stickName.size());
  n += stickName.size();
  p[n++] = phoneOf(s);  // so a phone knows which of the paired phones it is
  answer(s, phone::kCmdGetInfo, phone::kOk, p, n);
}

void forgetPhone(uint8_t slot) {
  const NimBLEAddress addr(phones[slot].addr, phones[slot].type);
  std::vector<uint16_t> drop;
  portENTER_CRITICAL(&lock);
  for (uint8_t i = slot + 1; i < phoneCount; ++i) phones[i - 1] = phones[i];
  phoneCount--;
  portEXIT_CRITICAL(&lock);
  for (Link& l : links) {
    portENTER_CRITICAL(&lock);
    const bool gone = l.phone == slot;
    if (gone) {
      l.phone = kNoPhone;
    } else if (l.phone != kNoPhone && l.phone > slot) {
      l.phone--;
    }
    const uint16_t h = l.handle;
    portEXIT_CRITICAL(&lock);
    if (gone) drop.push_back(h);
  }
  finished.remove(slot);
  savePhones();
  if (NimBLEDevice::isInitialized()) {
    NimBLEDevice::deleteBond(addr);
    for (const uint16_t h : drop) {
      if (Session* s = find(h)) {
        s->signedIn = false;
        cancelFileWork(*s);
        s->sinceMs = millis() - kPhoneSignInMs + kAnswerMs;  // dropped once its answer is out
      }
    }
  }
}

void onCommand(Session& s, const Event& e, uint32_t now) {
  if (e.len == 0) return;
  const uint8_t cmd = e.data[0];
  const uint8_t* a = e.data + 1;
  const size_t n = e.len - 1U;
  s.lastUseMs = now;
  const auto bad = [&] { answer(s, cmd, phone::kBadRequest); };

  switch (cmd) {
    case phone::kCmdSyncTime:
      if (n != 10 || !telem::syncTime(now, static_cast<int32_t>(phone::get32(a)),
                                      static_cast<int32_t>(phone::get32(a + 4)), phone::get16(a + 8))) {
        return bad();
      }
      return answer(s, cmd, phone::kOk);

    case phone::kCmdListFiles:
      s.done = false;
      return sendFileList(s, now);

    case phone::kCmdDumpStart: {
      if (n != 6) return bad();
      s.done = false;
      cancelFileWork(s);
      const uint16_t id = phone::get16(a);
      const uint32_t offset = phone::get32(a + 2);
      const int i = telem::fileIndex(id);
      if (i < 0) return answer(s, cmd, phone::kNotFound);
      if (offset > telem::files[i].size || offset % sizeof(LogRecord) != 0) return bad();
      if (phone::recordsPerFrame(NimBLEDevice::getServer()->getPeerMTU(s.handle)) == 0) {
        return answer(s, cmd, phone::kFailed);
      }
      s.dumpId = id;
      s.dumpOffset = offset;
      s.wantsDump = true;
      // Ask for a fast connection. 2 s without the phone then counts as gone.
      NimBLEDevice::getServer()->updateConnParams(s.handle, 12, 24, 0, 200);
      return answer(s, cmd, mayDump(s, now) ? phone::kOk : phone::kQueued);
    }

    case phone::kCmdDumpAbort:
      return cancelFileWork(s);

    case phone::kCmdClearLogs:
      if (n != 10) return bad();
      return startSave(s, phone::get16(a), phone::get32(a + 2), phone::get32(a + 6));

    case phone::kCmdStartDemo:
    case phone::kCmdSimulateLinkLoss:
      if (logSettings.locked) return answer(s, cmd, phone::kLocked);
      if (!engine.isSleeping()) return answer(s, cmd, phone::kNotStopped);
      answer(s, cmd, phone::kOk);
      after = cmd == phone::kCmdStartDemo ? After::kDemo : After::kFakeLinkLoss;
      return endSoon(now, kPhoneOffCommand);

    case phone::kCmdSetName: {
      if (n > phone::kMaxNameBytes) return bad();
      stickName.assign(reinterpret_cast<const char*>(a), n);
      bool ok = prefs.begin("ski", false);
      if (ok) {
        ok = prefs.putBytes("name", n > 0 ? stickName.data() : "\0", n > 0 ? n : 1) > 0;
        prefs.end();
      }
      return answer(s, cmd, ok ? phone::kOk : phone::kFailed);
    }

    case phone::kCmdSetRole: {
      if (n != 1 || (a[0] != phone::kRoleSkier && a[0] != phone::kRoleGuide)) return bad();
      const uint8_t who = phoneOf(s);
      if (who == kNoPhone) return answer(s, cmd, phone::kNotAllowed);
      portENTER_CRITICAL(&lock);
      phones[who].role = a[0];
      portEXIT_CRITICAL(&lock);
      statusDirty = true;
      return answer(s, cmd, savePhones() ? phone::kOk : phone::kFailed);
    }

    case phone::kCmdGetInfo:
      return sendInfo(s);

    case phone::kCmdForgetPhone:
      if (n != 1) return bad();
      if (a[0] >= phoneCount) return answer(s, cmd, phone::kNotFound);
      answer(s, cmd, phone::kOk);
      return forgetPhone(a[0]);

    case phone::kCmdDone: {
      answer(s, cmd, phone::kOk);
      cancelFileWork(s);
      s.done = true;
      const uint8_t who = phoneOf(s);
      if (who != kNoPhone) finished.finish(who, !(n >= 1 && a[0] == phone::kDoneIncomplete));
      deleteSaved(now);
      return;
    }

    default:
      return bad();
  }
}

// ---------------------------------------------------------------------
// On and off
// ---------------------------------------------------------------------
void begin() {
  events = xQueueCreate(24, sizeof(Event));
  uint8_t mac[6];
  esp_read_mac(mac, ESP_MAC_BT);
  stickId[0] = mac[4];
  stickId[1] = mac[5];
  if (!prefs.begin("ski", true)) return;
  if (prefs.isKey("phones")) {
    const size_t n = prefs.getBytesLength("phones");
    if (n % sizeof(Phone) == 0 && n <= sizeof(phones) && prefs.getBytes("phones", phones, n) == n) {
      phoneCount = static_cast<uint8_t>(n / sizeof(Phone));
      for (uint8_t i = 0; i < phoneCount; ++i) {
        if (phones[i].role > phone::kRoleGuide) phones[i].role = phone::kRoleUnset;
      }
    }
  }
  if (prefs.isKey("name")) {
    char buf[phone::kMaxNameBytes + 1] = {};
    const size_t n = prefs.getBytesLength("name");
    if (n <= phone::kMaxNameBytes) prefs.getBytes("name", buf, n);
    stickName = buf;
  }
  prefs.end();
}

bool turnOn(uint32_t now) {
  char name[16];
  snprintf(name, sizeof(name), "SkiGuide-%02X%02X", stickId[0], stickId[1]);
  xQueueReset(events);
  if (!NimBLEDevice::init(name)) return false;
  NimBLEDevice::setMTU(247);
  NimBLEDevice::setSecurityIOCap(BLE_HS_IO_NO_INPUT_OUTPUT);
  NimBLEDevice::setSecurityInitKey(BLE_SM_PAIR_KEY_DIST_ENC | BLE_SM_PAIR_KEY_DIST_ID);
  NimBLEDevice::setSecurityRespKey(BLE_SM_PAIR_KEY_DIST_ENC | BLE_SM_PAIR_KEY_DIST_ID);
  setPairing(pairing);

  // Bonds that are not in our list: a phone forgotten or turned away while power was lost.
  std::vector<NimBLEAddress> strangers;
  for (int i = 0; i < NimBLEDevice::getNumBonds(); ++i) {
    const NimBLEAddress a = NimBLEDevice::getBondedAddress(i);
    bool known = false;
    for (uint8_t k = 0; k < phoneCount; ++k) {
      known = known || (phones[k].type == a.getType() && memcmp(phones[k].addr, a.getVal(), 6) == 0);
    }
    if (!known) strangers.push_back(a);
  }
  for (const NimBLEAddress& a : strangers) NimBLEDevice::deleteBond(a);

  telem::refreshSpace();
  refreshCopies(now);
  NimBLEServer* server = NimBLEDevice::createServer();
  server->setCallbacks(&serverEvents, false);
  server->advertiseOnDisconnect(false);
  NimBLEService* svc = server->createService(phone::kServiceUuid);
  chStatus = svc->createCharacteristic(
      phone::kStatusUuid, NIMBLE_PROPERTY::READ | NIMBLE_PROPERTY::READ_ENC | NIMBLE_PROPERTY::NOTIFY, 32);
  chConfig = svc->createCharacteristic(phone::kConfigUuid,
                                       NIMBLE_PROPERTY::READ | NIMBLE_PROPERTY::READ_ENC | NIMBLE_PROPERTY::WRITE |
                                           NIMBLE_PROPERTY::WRITE_ENC | NIMBLE_PROPERTY::NOTIFY,
                                       32);
  chCommand = svc->createCharacteristic(
      phone::kCommandUuid, NIMBLE_PROPERTY::WRITE | NIMBLE_PROPERTY::WRITE_ENC | NIMBLE_PROPERTY::NOTIFY, 64);
  chLog = svc->createCharacteristic(phone::kLogDataUuid, NIMBLE_PROPERTY::NOTIFY, 32);
  for (NimBLECharacteristic* c : {chStatus, chConfig, chCommand}) c->setCallbacks(&channelEvents);

  NimBLEAdvertising* adv = NimBLEDevice::getAdvertising();
  NimBLEAdvertisementData data, scan;
  data.setFlags(BLE_HS_ADV_F_DISC_GEN | BLE_HS_ADV_F_BREDR_UNSUP);
  data.setCompleteServices(NimBLEUUID(phone::kServiceUuid));  // iOS finds the stick in the background by this
  scan.setName(name);
  adv->enableScanResponse(true);
  adv->setMinInterval(32);  // 20-30 ms, so a phone in a pocket reconnects quickly
  adv->setMaxInterval(48);
  if (!adv->setAdvertisementData(data) || !adv->setScanResponseData(scan) || !adv->start()) return false;
  return true;
}

void start(uint32_t now, bool pairNew) {
  if (state == State::kStopping || demoMode || engine.isInSetup()) return;
  if (!pairNew && phoneCount == 0) {
    say(now, "No phone paired", "Hold 5 s to pair");
    ensureSpeakerAwake();
    speaker.playResetRefused(now);
    return;
  }
  ensureSpeakerAwake();
  speaker.playWakeTick(now);
  message1[0] = '\0';
  windowEndMs = now + kPhoneWindowMs;
  if (state == State::kOn) {
    stopSoon = false;
    setPairing(pairNew);
    return;
  }
  pairing = pairNew;
  if (state == State::kOff) {
    state = State::kWaitRadio;
    onMs = now;
  }
  if (!engine.isSleeping()) {
    // Send the skier unit to sleep first, so it does not take the silence for a lost guide.
    telemetry.onPhoneSleep(now, activeModes());
    telem::flush(now, true);
    const bool wasLinked = linkUp(now);
    engine.forceSleep(now);
    beginSleepRadioHandshake(now, wasLinked);
    const uint8_t off[kMotorCount] = {};
    sendMotorFrame(now, off, true);
  }
}

void turnedOff(uint32_t now) {
  state = State::kOff;
  chStatus = chConfig = chCommand = chLog = nullptr;
  xQueueReset(events);
  portENTER_CRITICAL(&lock);
  for (Link& l : links) l = Link();
  pairing = false;
  portEXIT_CRITICAL(&lock);
  const uint32_t took = static_cast<uint32_t>(std::max<int32_t>(0, ski::elapsedMs(now, stopStartMs)));
  telemetry.logLink(now, kLinkPhoneOff, activeModes(), static_cast<int32_t>(now - onMs), stopWhy,
                    static_cast<int32_t>(took));
  Serial.printf("PHONE: Bluetooth off (reason %u) in %lu ms\n", static_cast<unsigned>(stopWhy), (unsigned long)took);

  if (stopWhy != kPhoneOffSkiing) deleteSaved(now);  // while skiing, the skier link comes first

  // The screen is hidden in the case, so tell the guide how it went by sound.
  ensureSpeakerAwake();
  if (stopWhy == kPhoneOffDone) speaker.playConnectedChime(now);
  if (stopWhy == kPhoneOffTimeout || stopWhy == kPhoneOffFailed) speaker.playResetRefused(now);

  const After next = after;
  after = After::kNothing;
  if (next == After::kNothing || stopWhy != kPhoneOffCommand) return;
  engine.forceWake(now);
  wakeHardwareFromSleep(now);
  setScreenAwake(true);
  screenOffAtMs = now + kScreenTimeoutMs;
  if (next == After::kDemo) {
    startDemo(now, kDemoStartApp);
  } else {
    fakeLoss = FakeLoss::kWaiting;
    fakeLossMs = now;
  }
}

// Safe to call at any time, any number of times. Returns at once; poll() finishes the job.
void requestStop(PhoneOff why) {
  if (state == State::kOff || state == State::kStopping) {
    // A control used while Bluetooth was already closing for a demo cancels the demo.
    if (state == State::kStopping && why == kPhoneOffSkiing) stopWhy = why;
    return;
  }
  const uint32_t now = millis();
  stopWhy = why;
  if (state == State::kWaitRadio) {
    state = State::kOff;
    pairing = false;
    after = After::kNothing;
    return;
  }
  if (why == kPhoneOffSkiing) {
    refreshCopies(now, /*skiingResumed=*/true);
    for (Session* s : sessions) {
      if (s->signedIn) chStatus->notify(statusBytes, sizeof(statusBytes), s->handle);
    }
  }
  for (Session* s : sessions) {
    cancelFileWork(*s);
    delete s;
  }
  sessions.clear();
  closeDump();
  state = State::kStopping;
  stopStartMs = now;
  stopFinished = false;
  stopFailed = false;
  if (xTaskCreatePinnedToCore(stopTask, "btstop", 4096, nullptr, 3, nullptr, 0) != pdPASS) {
    Serial.println("PHONE: no memory for the stop task -> restarting");
    ESP.restart();
  }
}

void failedToStart(uint32_t now) {
  Serial.println("PHONE: Bluetooth did not start");
  say(now, "Bluetooth failed", "Try again");
  speaker.playResetRefused(now);
  state = State::kOn;  // so that requestStop() undoes whatever did start
  requestStop(kPhoneOffFailed);
}

void onEvent(const Event& e, uint32_t now) {
  Session* s = find(e.handle);
  switch (e.kind) {
    case kEvConnected:
      if (!s) {
        s = new Session();
        s->handle = e.handle;
        s->sinceMs = s->lastUseMs = now;
        sessions.push_back(s);
      }
      break;
    case kEvSignedIn: {
      if (!s) break;
      const bool isNew = e.len > 0 && e.data[0] != 0;
      s->signedIn = true;
      s->lastUseMs = now;
      s->statusMs = now;
      const uint8_t who = phoneOf(*s);
      if (who != kNoPhone) finished.back(who);
      if (isNew) {
        setPairing(false);
        savePhones();
        speaker.playConnectedChime(now);
      }
      Serial.printf("PHONE: connected (%s)\n", isNew ? "newly paired" : "paired earlier");
      break;
    }
    case kEvRejected:
    case kEvFull:
      if (e.kind == kEvFull) {
        say(now, "2 phones already", "Remove one in app");
        speaker.playResetRefused(now);
      }
      Serial.println(e.kind == kEvFull ? "PHONE: refused, two phones are already paired"
                                       : "PHONE: refused, not paired (hold the side button 5 s to pair)");
      if (e.len == 7) {
        // Forget a stranger's bond, but never a paired phone's: its sign-in may only have been cut short.
        bool known = false;
        for (uint8_t i = 0; i < phoneCount; ++i) {
          known = known || (phones[i].type == e.data[0] && memcmp(phones[i].addr, e.data + 1, 6) == 0);
        }
        if (!known) NimBLEDevice::deleteBond(NimBLEAddress(e.data + 1, e.data[0]));
      }
      NimBLEDevice::getServer()->disconnect(e.handle);
      break;
    case kEvGone:
      if (!s) break;
      if (s->signedIn && !s->done) windowEndMs = std::max(windowEndMs, now + kPhoneWindowMs / 2);  // let it come back
      cancelFileWork(*s);
      sessions.erase(std::find(sessions.begin(), sessions.end(), s));
      delete s;
      deleteSaved(now);
      statusDirty = true;
      break;
    case kEvCommand:
      if (s && s->signedIn) onCommand(*s, e, now);
      break;
    case kEvConfig:
      if (s && s->signedIn) {
        s->lastUseMs = now;
        onConfigWrite(*s, e, now);
      }
      break;
  }
}

void serve(uint32_t now) {
  NimBLEServer* server = NimBLEDevice::getServer();
  const bool windowOpen = static_cast<int32_t>(windowEndMs - now) > 0;
  static bool wasOpen = false;
  if (!windowOpen && pairing) setPairing(false);
  if (!windowOpen && wasOpen) deleteSaved(now);
  wasOpen = windowOpen;
  const bool dirty = statusDirty;  // anything that changes below is sent on the next pass
  statusDirty = false;

  size_t signedIn = 0, working = 0;
  for (Session* s : sessions) {
    if (!s->signedIn) {
      // Pairing waits for a person to answer the iPhone's question, so give that the whole window.
      if (now - s->sinceMs >= (pairing ? kPhoneWindowMs : kPhoneSignInMs)) server->disconnect(s->handle);
    } else {
      signedIn++;
      if (!s->done && now - s->lastUseMs >= kPhoneIdleMs) s->done = true;
      if (!s->done) working++;
      if (dirty || now - s->statusMs >= kPhoneStatusMs) {
        if (now - statusMadeMs >= 500 || dirty) refreshCopies(now);
        sendStatus(*s, now);
      }
    }
    while (!s->out.empty() && os_msys_num_free() > 4 &&
           s->out.front().to->notify(s->out.front().data.data(), s->out.front().data.size(), s->handle)) {
      s->out.pop_front();
    }
    if (s->save.active) stepSave(*s);
    // Once nobody is being searched for, a finished phone can go: it cannot reconnect by itself.
    if (!windowOpen && s->signedIn && s->done && s->out.empty()) server->disconnect(s->handle);
  }
  if (now - statusMadeMs >= 2000) refreshCopies(now);
  if (!stopSoon) stepDump(now);

  // Keep looking for phones while one is still expected. A finished phone stays connected until then,
  // or iOS would reconnect it at once and it would sync again.
  NimBLEAdvertising* adv = NimBLEDevice::getAdvertising();
  const bool look = windowOpen && !stopSoon && sessions.size() < kMaxLinks &&
                    (pairing || signedIn < phoneCount);
  if (look != adv->isAdvertising()) {
    if (look) {
      adv->start();
    } else {
      adv->stop();
    }
  }

  const uint8_t all = static_cast<uint8_t>((1U << phoneCount) - 1U);
  if (!stopSoon && working == 0) {
    if (finished.done != 0 && finished.done == all && !pairing) {
      endSoon(now, kPhoneOffDone);
    } else if (!windowOpen && (sessions.empty() || signedIn > 0)) {
      endSoon(now, finished.done != 0 ? kPhoneOffDone : kPhoneOffTimeout);
    }
  }
  if (stopSoon && now - stopSoonMs >= kAnswerMs) requestStop(stopWhy);
}

// Every pass of loop(), except in Setup Mode and the demo (Bluetooth is off in both).
void poll(uint32_t now) {
  switch (state) {
    case State::kOff:
      return;
    case State::kWaitRadio:
      if (!engine.isSleeping()) return requestStop(kPhoneOffSkiing);
      if (!radio.isSuspended()) return;  // still telling the skier unit to sleep
      stopSoon = false;
      finished = {};
      closedForPhone = false;
      statusDirty = false;
      if (!turnOn(now)) return failedToStart(now);
      state = State::kOn;
      onMs = now;
      windowEndMs = now + kPhoneWindowMs;
      telemetry.logLink(now, kLinkPhoneOn, activeModes(), pairing ? 1 : 0);
      Serial.printf("PHONE: Bluetooth on, stick %02X%02X%s\n", stickId[0], stickId[1],
                    pairing ? ", a new phone may pair" : "");
      return;
    case State::kOn: {
      if (!engine.isSleeping()) return requestStop(kPhoneOffSkiing);
      Event e;
      while (state == State::kOn && xQueueReceive(events, &e, 0) == pdTRUE) onEvent(e, now);
      if (state == State::kOn) serve(now);
      return;
    }
    case State::kStopping:
      if (stopFinished && !stopFailed) return turnedOff(now);
      // Signed: the side button calls requestStop() earlier in this same pass, so stopStartMs can be a few
      // ms ahead of `now`.
      if (stopFinished || ski::elapsedMs(now, stopStartMs) >= static_cast<int32_t>(kStopLimitMs)) {
        // ESP-NOW cannot start while Bluetooth holds the radio. A restart brings the skier link back.
        Serial.println("PHONE: Bluetooth would not stop -> restarting");
        ESP.restart();
      }
      return;
  }
}

// USB serial: "PHONES" lists the paired phones, "PHONES CLEAR" forgets them (both phones lost or replaced).
bool serialCommand(const char* line) {
  if (strcmp(line, "PHONES") == 0) {
    Serial.printf("PHONES %u stick=%02X%02X name=\"%s\"\n", phoneCount, stickId[0], stickId[1], stickName.c_str());
    for (uint8_t i = 0; i < phoneCount; ++i) {
      Serial.printf("  %u: %s\n", i + 1,
                    phones[i].role == phone::kRoleSkier   ? "skier"
                    : phones[i].role == phone::kRoleGuide ? "guide"
                                                          : "role not set");
    }
    return true;
  }
  if (strcmp(line, "PHONES CLEAR") == 0) {
    if (!isOff()) {
      Serial.println("PHONES_ERR Bluetooth is on");
      return true;
    }
    while (phoneCount > 0) forgetPhone(phoneCount - 1);  // their bonds go when Bluetooth next starts
    Serial.println("PHONES_OK none paired");
    return true;
  }
  return false;
}

// ---------------------------------------------------------------------
// Screen
// ---------------------------------------------------------------------
bool wantsScreen(uint32_t now) { return state != State::kOff || hasMessage(now); }
// Stay lit while something is happening; a phone left open on its settings page lets the screen go dark.
bool keepsScreenOn(uint32_t now) {
  return state != State::kOff && (dump.active || static_cast<int32_t>(windowEndMs - now) > 0);
}

void render(uint32_t now) {
  canvas.fillSprite(TFT_BLACK);
  canvas.fillRect(0, 0, 135, 30, canvas.color565(20, 60, 140));
  canvas.setFont(&fonts::Font4);
  canvas.setTextColor(TFT_WHITE);
  canvas.drawString(state == State::kOff       ? "PHONE"
                    : state == State::kStopping ? "BT OFF"
                    : pairing                   ? "BT PAIR"
                    : sessions.empty()          ? "BT READY"
                                                : "BT LINK",
                    4, 4);
  canvas.setFont(&fonts::Font2);
  if (hasMessage(now)) {
    canvas.setTextColor(TFT_YELLOW);
    canvas.drawString(message1, 4, 44);
    canvas.drawString(message2, 4, 64);
  }
  if (state == State::kOff) return;
  char id[8];
  snprintf(id, sizeof(id), "%02X%02X", stickId[0], stickId[1]);
  canvas.setTextColor(canvas.color565(180, 220, 255));
  canvas.drawString(stickName.empty() ? id : stickName.c_str(), 4, 92);
  int y = 118;
  for (uint8_t i = 0; i < phoneCount; ++i, y += 44) {
    const char* who = phones[i].role == phone::kRoleSkier   ? "Skier's phone"
                      : phones[i].role == phone::kRoleGuide ? "Guide's phone"
                                                            : "New phone";
    char what[20] = "waiting";
    uint16_t color = canvas.color565(140, 140, 140);
    if (finished.isDone(i)) {
      const bool part = finished.isIncomplete(i);
      strlcpy(what, part ? "not all saved" : "done", sizeof(what));
      color = part ? TFT_YELLOW : TFT_GREEN;
    }
    for (const Session* s : sessions) {
      if (!s->signedIn || phoneOf(*s) != i || s->done) continue;
      color = TFT_WHITE;
      if (dump.active && dump.handle == s->handle && dump.size > 0) {
        snprintf(what, sizeof(what), "sending %u%%",
                 static_cast<unsigned>((static_cast<uint64_t>(dump.pos) * 100U) / dump.size));
      } else {
        strlcpy(what, s->wantsDump ? "next" : "connected", sizeof(what));
      }
    }
    canvas.setTextColor(canvas.color565(180, 220, 255));
    canvas.drawString(who, 4, y);
    canvas.setTextColor(color);
    canvas.drawString(what, 14, y + 18);
  }
  canvas.setTextColor(canvas.color565(140, 140, 140));
  canvas.drawString("Side button: BT off", 4, 222);
}

}  // namespace bt
