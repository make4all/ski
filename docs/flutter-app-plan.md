# Ski Guide Flutter App — Planning Document (v0.6)

## 0. Scope & Decisions (updated 2026-12-28)

- **v1:** On-Command log sync, settings, export, and pairing for two phones (guide and skier). Bluetooth is never on while skiing.
- **Slopes requirement (v1):** on the slopes the skier has only phone buzzes: no screen reader, Braille or sound. Reconnecting and syncing must work with the phone locked in a pocket and no action by the skier (§5).
- **v2:** Chairlift Burst Sync first, then live phone alerts (Smart Continuous).
- **Fall detection:** the on-stick plan is ready ([`fall-detection-plan.md`](fall-detection-plan.md)). The new `SKI+FALL` mode becomes the default and starts **silent**: it logs what it would have done and never alarms until its criteria are met.
- **Hardware:** this plan is for the **current StickS3 guide unit**. A future controller is not being designed yet; things to figure out are noted in §11.
- **Awaiting skier review:** Braille wording, haptic patterns and pairing flow, drafted in the [design doc](https://claude.ai/artifact/Y3WPy1E62qY8tLXmzyMFjV).

**Decided 2026-12-28:**
- Both phones can be connected at once, and one button action reconnects both.
- Both phones can change settings. The latest save wins and the other phone is notified.
- Logs may be deleted from the stick once the **skier's** phone has them. If space runs out, the oldest go first.
- The skier pairs on their own, at home, with a 32-cell Braille display (contracted Braille). No Braille display on the slopes or in the lodge.
- Pairing uses no code; the short pairing-window risk is accepted.
- The 1/2/5 buzz counts are used with the app open; background auto-syncs on a locked phone drop the connect buzz and buzz only the outcome (**2** = done, **5** = problem).
- With no phone available, the stick uses its last saved settings. There is no on-stick settings menu once Setup Mode is removed.

**Still to test:**
- Where does the skier carry the phone (iPhone 14), and can they feel and count the buzzes there? Unknown until tested.

## 1. Goals & Confirmed Decisions

Build an **iOS-first** (Android-ready) **Flutter companion app** for the M5StickS3 ski guide controller (`firmware/guide/guide.ino`) that:

1. **Replaces on-device Setup Mode** on the StickS3 while **keeping real-time 200 Hz input + ESP-NOW control on the StickS3** (the phone is never in the safety-critical ski control loop).
2. **Repurposes the StickS3 "program" button (Side `BtnB`)** to control the Bluetooth (BLE) connection to the Flutter app, **only while stopped** (no new hardware buttons; see §5).
3. **Offloads data logging to the phone** using the exact existing **24-byte `LogRecord` binary schema** ([`firmware/libraries/SkiControl/src/ski_telemetry.h`](../firmware/libraries/SkiControl/src/ski_telemetry.h)) so all existing Python analysis & Slopes alignment scripts (`firmware/tools/pull_logs.py`, `data/align_slopes.py`, `data/export_clean_tables.py`) work seamlessly.
4. **Adds granular logging & battery settings:** toggle individual logging streams (including IMU logging), and choose **On-Command / Daily Download** or **Off** in v1. v2 adds **Chairlift / Auto-Sleep Burst Sync**, then **Smart Continuous** with phone alerts (disconnect, low battery).
5. **Fully accessible for DeafBlind users (VoiceOver + Braille Display & TalkBack):** designed from day one so the skier can install and independently operate every screen using a screen reader, refreshable Braille display, and distinct iPhone haptic alert patterns (never relying on audio-only or color-only cues).
6. **Frees StickS3 Flash & expands LittleFS:** once the app can change every setting (end of Phase 1), removes the 5-step spoken Setup Mode and its ~28 setup voice WAVs from `voice_clips.h` (keeping speaker tones + `battery_low.wav`), freeing ~1 MB of app flash, and **updates the ESP32-S3 partition table** so that space actually expands the LittleFS partition (e.g., from 1.5 MB to 2.5–3 MB) for full-day logs + `SKI+FALL` IMU bursts.
7. **Leaves phone-side GPS/run logging to Slopes** for now (automatic BLE `TIME_SYNC` keeps StickS3 timestamps tightly aligned with Slopes exports), and **defers phone-side fall detection** until real fall data is collected to guide the algorithm.
8. **Locks in the Dec 26 end-of-day control mode** as the firmware and app default, except fall detection, which moves to `SKI+FALL` (§2).

---

## 2. Locked-In Default Control Mode (from Dec 26 End of Day)

Verified from the end of `events.csv`, `heartbeats.csv`, and `turns.csv` in `December-26 data/2026-12-26_165248` (Sessions 83 & 84, `2026-12-26T16:52:30-07:00`):

| Setting | `ski_config.h` Constant | Old Default | **New Locked Default** | Description |
|---|---|---:|---:|---|
| Steering Style | `kDefaultSteerMode` | `1` (`RABBIT`) | **`6` (`RABBIT2`)** | Fast merging rabbit (`25 ms` taps, `10 ms` gap, fading opposite lead) |
| Stop / E-Stop Button | `kDefaultStopButton` | `1` (`STICK_CLK`) | **`2` (`FRONT_M5`)** | Front `M5` = Stop (`2×` = Check/Sleep); Stick Click = E-Stop |
| Both Back E-Stop | `kDefaultEstopMode` | `1` (`BOTH_BK_ON`) | **`1` (`BOTH_BK_ON`)** | Blue+Red squeezed together also fires E-Stop |
| Left-Arm Speed Cue | `kDefaultSpeedMode` | `1` (`SPLIT_HI/LO`) | **`2` (`2-MTR_SPLIT`)** | Pure `d15` positional pulses: `2×160 ms` lower arm = Faster, `1×320 ms` upper = Slower |
| Fall Detection | `kDefaultFallMode` | `1` (`OFF`) | **`7` (`SKI+FALL`, silent)** | Skiing gate → impact → loss of posture. Logs only while `kFallSkiLive = false`. Replaces `FREEFALL`, which missed the one real fall. Not implemented yet; see [`fall-detection-plan.md`](fall-detection-plan.md) |

---

## 3. System Architecture & Radio Coexistence

```mermaid
flowchart LR
  subgraph Skier["Skier (Wearable)"]
    XIAO["Seeed XIAO ESP32-S3<br/>VibraForge Control Unit<br/>5x LRA-X Motors"]
  end

  subgraph GuideHand["Guide Hand (M5StickS3 — C++ Firmware)"]
    S3["M5StickS3 (guide.ino)<br/>200 Hz Stick + PlanEngine<br/>24-byte TelemetryTracker<br/>ESP-NOW <-> Skier<br/>NimBLE Peripheral <-> Phone"]
  end

  subgraph GuidePocket["Paired iPhones: guide + skier (Flutter App)"]
    APP["Flutter App (iOS-first)<br/>Settings & Profiles<br/>BLE Sync + Live Stream<br/>ski_log.bin / CSV / ZIP<br/>iOS Share Sheet & Files"]
  end

  S3 <-- "ESP-NOW 2.4 GHz<br/>(~7 ms RTT, 100 m range)" --> XIAO
  APP <-- "BLE (NimBLE GATT)<br/>Config + Time Sync + Logs" --> S3
```

### Radio Architecture & Coexistence Strategy
The StickS3's ESP32-S3 shares **one 2.4 GHz radio** between Wi-Fi (ESP-NOW) and BLE:
- **On-Command (v1) & Chairlift Burst Sync (v2) — Zero Coexistence:** BLE stays **completely OFF** during active ski runs. For Burst, at 2-min Auto-Sleep the StickS3 calls `esp_wifi_stop()` first, then briefly runs NimBLE for `10–15 s` to flush that run's logs + grab `TIME_SYNC`, and shuts NimBLE down before entering Light Sleep (`0.12 %/min`).
- **Smart Continuous Mode (v2; Live Phone Alerts + Auto-Sleep Light Sleep):** BLE stays connected during active runs (using ESP32-S3 software coexistence `CONFIG_ESP_COEX_SW_COEXIST_ENABLE`, relaxed `100–200 ms` connection interval, and `1–2 s` batched log notifications) so the StickS3 can push real-time **Disconnect** and **Low-Battery** alerts to the iPhone. At 2-min Auto-Sleep on the chairlift, the StickS3 flushes the final batch and **shuts BLE down cleanly** alongside `esp_wifi_stop()` so chairlift Light Sleep (`0.12 %/min`) is still preserved (~5–10% total StickS3 battery/day).
- **Skiing always wins over BLE:** BLE starts only when the StickS3 is already asleep, or after a deliberate confirmation: a second `BtnB` press, or the `5 s` pairing hold. The stick refuses if any skiing control was used in the last `10 s` *(proposed)*. If it was awake, the StickS3 sends the skier the Sleep command and waits for the ACK before stopping ESP-NOW, so the skier's `350 ms` watchdog never fires a false alarm. A single accidental `BtnB` press while awake must never stop ESP-NOW.
- **Abort on any control input:** Moving the stick or pressing any skiing control during BLE (including a Burst sync) immediately stops BLE, resumes ESP-NOW and wakes the skier. *Proposed limit: skier link restored within `500 ms` of the input; confirm on the bench.*
- **Coexistence gate for Smart Continuous (proposed limits, confirm before testing):** over 60 min with BLE connected, zero `LINK_LOST` events and no gap between received frames above `175 ms` (half the `350 ms` timeout) in either direction. Include log batches, flash writes and reconnects. If it fails, Smart Continuous does not ship.

---

## 4. Bluetooth Battery Impact Analysis (StickS3 & iPhone)

### Baseline Measured StickS3 Drain (from `data/analyze_battery.py`)
From Dec 26 StickS3 measurements:
- **Awake with ESP-NOW active:** ~`1.5 %/min` (~65 min continuous awake; ~180 mA total draw with Wi-Fi + 5 V Grove boost + JoyStick Hat).
- **Wi-Fi stopped, CPU awake (no Light Sleep):** ~`0.22 %/min` (~7.5 hrs; ~25–30 mA).
- **ESP32-S3 Light Sleep (`esp_wifi_stop()` + 50 ms hops on chairlifts):** ~`0.12 %/min` (~13–14 hrs; ~12–15 mA — **12× lower** than awake).

Because a typical ski day is **~60–75% idle/chairlift time**, **whether BLE prevents Light Sleep on chairlifts** matters far more than BLE power during active runs.

### Comparison of BLE Operating Options

| Option | StickS3 Awake Impact (Active Skiing) | StickS3 Idle / Chairlift Impact | Estimated Full-Day StickS3 Cost | ESP-NOW Coexistence While Skiing | iPhone Battery Impact |
|---|---|---|---|---|---|
| **A. On-Command / Daily Download** *(BLE off until `BtnB`)* | **0%** (BLE off) | **0%** (full Light Sleep, `0.12 %/min`) | **< 1%** (one 30–60 s sync at end of day) | **None** | Negligible |
| **B. Chairlift / Auto-Sleep Burst Sync** *(BLE wakes ~10 s only at 2-min auto-sleep, flushes run, then shuts off)* | **0%** (BLE off during runs) | **~0.2–0.3% per lift ride** (~10 s burst, then full Light Sleep) | **~2–3%** over a full ski day | **None** | Very low (~1%/hr background scan/reconnect) |
| **C. Smart Continuous** *(BLE connected while skiing; flushes + disconnects BLE at 2-min auto-sleep so Light Sleep still works)* | **+8–12%** (~10–20 mA on top of ESP-NOW with 100–200 ms conn interval + 1–2 s batching) | **0%** (BLE shuts down for Light Sleep; auto-reconnects on wake) | **~5–10%** over a full ski day | **Active** (requires the Phase 2 coexistence gate, §3) | Low (~1–3%/hr) |
| **D. Always-On Continuous** *(BLE stays connected 100% of the day, including chairlifts)* | **+8–12%** | **2.5× to 4× worse** (`~0.3–0.5 %/min` vs `0.12 %/min` because BLE blocks deep Light Sleep) | **+40–60% extra drain** (risks dying mid-afternoon in cold) | **Active** | Low (~2–4%/hr) |

### Key Battery Takeaways
1. **Never keep BLE connected during chairlift idle (avoid Option D):** Blocking Light Sleep for 3+ hours of lift rides is the single biggest battery killer.
2. **Offer Option A in v1, then B and C in v2:**
   - **On-Command / Daily Download (Option A)** gives zero battery penalty and zero radio coexistence risk.
   - **Auto-Sleep Burst Sync (Option B)** is the best "unlimited storage" compromise: BLE never competes with ESP-NOW during a run, empties each run's logs (~2–10 KB in ~1 s) into the phone as you get on the chairlift, gets a fresh `TIME_SYNC`, and immediately returns to `0.12 %/min` Light Sleep.
   - **Smart Continuous (Option C)** works well when live monitoring is needed, as long as BLE disconnects cleanly when the StickS3 enters Auto-Sleep.
3. **Note on IMU battery impact:** The BMI270 chip itself draws `< 1 mA`, so turning off passive IMU logging saves modest battery (~1–2%, estimated before `SKI+FALL`) but reduces flash use and BLE transfer. `SKI+FALL` polls the IMU at 100 Hz whenever it is selected, so IMU polling will normally be on; remeasure battery with it.

---

## 5. Repurposing the "Program" Button (Side `BtnB`)

No new physical buttons are added. Side `BtnB` changes from 5-step Setup Mode to:

| Action | Behavior |
|---|---|
| **Short press (sleeping)** | Wakes the screen for `10 s` and starts BLE for **already-paired phones only** (`60 s`). The skier stays asleep. Pressing again turns BLE off. Screen shows `BT READY` + stick name or ID. |
| **Short press (awake)** | Wakes the screen for `10 s`. A second press within `5 s` confirms both people are stopped and starts BLE. Without it nothing else happens and ESP-NOW keeps running. |
| **Hold `5 s` (stopped)** | Opens pairing for **one new phone** for `60 s`. The hold is its own confirmation, so the skier can do it alone without the screen. |
| **While connected to phone** | Screen shows `BT LINKED` + sync/config status. Any skiing control ends BLE and restores the skier link (§3). |
| **Simulate link loss** | Moves from the `1.5 s` hold to the app's Diagnostics sheet, so a gloved hold never triggers a fake disconnect. |

**Two situations:**
- **First pairing (at home, with VoiceOver/Braille; the skier can do it alone):** once per phone and stick, including the spare stick. iOS requires a tap to approve pairing, so this cannot be done by buzzes alone. The app asks whose phone it is (skier or guide), then ends with a pocket check on a locked phone.
- **Reconnecting (on the slopes, buzzes only):** the guide or skier presses `BtnB` while stopped. Both locked phones reconnect through a pending CoreBluetooth connection, sync and disconnect by themselves. Background auto-syncs skip the connect buzz (`S1`) so a quick sync can never merge into a false error count; the skier feels only the final outcome: **2** = sync finished (`S2`), **5** = problem (`S3`).
- **Knowing the state without asking:** for a background auto-sync, **2 buzzes** means synced and disconnected, and **5 buzzes** means a problem (including a dropped connection before sync finishes). With the app open, **1 buzz** = connected, **2** = done, **5** = problem. Both phones are iPhone 14s, which have no Action button. Back Tap could be tried later, but may trigger by accident in a pocket.
- **No buzz** means the phone did not connect. The phone cannot detect that, so the StickS3 screen shows the guide which phones connected. Skiing never depends on the phone.

**Safety guarantee:** Connecting or disconnecting the phone **never** triggers the skier's 2 s link-lost alarm, and never delays steering/Stop/E-Stop beyond the abort limit in §3.

---

## 6. Data Format & Logging Settings

### 6.1 Compatible Binary Format (`LogRecord`, 24 bytes)
We reuse `ski_ctl::LogRecord` ([`firmware/libraries/SkiControl/src/ski_telemetry.h`](../firmware/libraries/SkiControl/src/ski_telemetry.h)) verbatim over BLE:
- **100% compatible** with `firmware/tools/pull_logs.py decode <ski_log.bin>` and all `data/*.py` analysis scripts (`events.csv`, `heartbeats.csv`, `summary.md`, `align_slopes.py`).
- **Auto `TIME_SYNC` on every BLE connect:** Fixes the current "reboot loses RAM wall-clock" limitation documented in [`docs/logging-and-video-alignment.md`](logging-and-video-alignment.md). Whenever the Flutter app connects, it immediately sends `SYNC_TIME(unix_s, tz_offset_s, unix_ms_part)`, writing a `RecType::kTimeSync` record so every synced session aligns with Slopes GPX exports. The milliseconds go in the record's unused `p2` field, so the 24-byte format is unchanged. `pull_logs.py` must be updated to read `p2` and to use the nearest sync; today it keeps only the last sync in a session.
- **Session deduplication:** Records are identified by `(stick_id, session_id, ts_ms, type, flags)`. `session_id` is a per-stick boot counter, so two sticks can reuse the same number. `stick_id` is not in the 24-byte record; the app stores it with each download and puts it in the export file name.

### 6.2 App Settings Screen

#### A. Control Mode Settings (synced to StickS3 NVS `"ski"`)
- **Steering Style:** `RABBIT2` *(default)*, `RABBIT`, `SWIPE`, `2-ARM`, `PHANTOM`, `DYN-PAN`, `1-SIDE`
- **Stop / E-Stop Button:** `FRONT_M5` *(default)*, `STICK_CLK`
- **Both Back Buttons E-Stop:** `ON` *(default)*, `OFF`
- **Left-Arm Speed Cue:** `2-MTR_SPLIT` *(default)*, `SPLIT_HI/LO`, `SPLIT_RAMP`, `SPLIT_PULSE`
- **Fall Detection:** `SKI+FALL` *(default once implemented)*, `OFF`, `FREEFALL`, `IMPACT`, `IMP+STILL`, `SPIN+IMP`, `VERT_DROP`. While `SKI+FALL` is silent, the app must say so plainly (`"Fall detection, logging only"`), so nobody believes they are protected by an alarm.
- **Reset to Dec 26 Defaults** button + **Lock Settings for Ski Day** toggle.
- **Enforced by the StickS3, not just the app:** the lock is stored on the stick, and the stick refuses control-mode changes, demos and simulated link loss while locked, or unless it is asleep or a stopped confirmation was given (§5).

#### B. Data Logging & Battery Settings (synced to StickS3 NVS `"ski"`)
- **Logging & Connection Mode:**
  1. **`Chairlift Burst Sync`** *(v2, ~2–3% battery/day)* — BLE stays off during active runs; wakes for `10–15 s` right after `esp_wifi_stop()` on auto-sleep to flush the run + grab `TIME_SYNC`, then enters full Light Sleep.
  2. **`Smart Continuous`** *(v2; required for live phone disconnect/low-battery alarms — ~5–10% battery/day)* — BLE stays connected while awake to stream logs and deliver instant phone haptic/audio alerts; flushes & shuts BLE down at auto-sleep so chairlift Light Sleep is preserved.
  3. **`On-Command / Daily Download`** *(v1 default; lowest battery, <1%/day)* — StickS3 buffers to 1.5 MB LittleFS with BLE completely off until `BtnB` is pressed. *Capacity needs checking: earlier estimates said 3–5 ski days, but at 38,170 records/day (the UI spec's Dec 26 example, ~916 KB) it is about 1.5 days.*
  4. **`Off`** — Logging disabled.
- **Phone Alerts (v2; Haptic + Optional Audio — requires `Smart Continuous`):**
  - **Locked phone:** iOS is not expected to play custom `CoreHaptics` patterns in the background. Prototype on a locked iPhone first. The likely fallback is a count of standard notification buzzes, which Focus or notification settings may mute. The skier cannot read alert text on the slopes, so the count must carry the meaning.
  - **Alerts-off state:** force-quitting the app generally stops background Bluetooth relaunch, so the app must show when alerts cannot be delivered.
  - **Skier Disconnect Alarm:** Strong repeating iPhone buzz + optional siren sound (never relies on audio alone). Background delivery depends on the prototype above.
  - **Low Battery & Stick Fault Alerts:** Distinct haptic patterns + optional spoken/tone alert.
  - **Haptic Only vs. Haptic + Audio** toggle (essential for DeafBlind users and quiet/lodge use).
- **Phone-Side Fall Detection:** *Explicitly deferred (not implemented in v1).* Collecting real fall data first to guide the torso-mounted phone fall detector. This is separate from `SKI+FALL` on the stick.
- **Per-Stream Toggles:**
  - **IMU Logging** (`ON` / `OFF`) — Passive 20 Hz IMU polling, `HIGH_G_IMPACT` records, heartbeat IMU peaks, and `SKI+FALL` IMU bursts. Keep it on while `SKI+FALL` is silent: the bursts are the evidence for deciding whether to turn the alarm on. The app warns before switching it off.
  - **Commands** (`ON` / `OFF`) — `STEER`, `SPEED`, `STOP`, `CHECK` gestures.
  - **Heartbeats** (`ON` / `OFF`, optional interval `5 s` / `15 s` / `30 s`) — battery, temp, RSSI, RTT, delivery %.
  - **Always on (no toggle):** `BOOT`, `TIME_SYNC`, `CONFIG`, `LINK`, `SLEEP`, `FAULT`, `ESTOP`, `POWER_OFF`. The decoder needs `BOOT`/`TIME_SYNC` for wall-clock time, and the rest are safety records.
- **Auto-Clear StickS3 Flash after Verified Download:** `ON` / `OFF` (only clears the verified, closed log file, after the CRC32 passes AND the file is durably saved on the phone; see §7). "Saved" means on the **skier's** phone; a sync to the guide's phone alone never clears. If flash fills up, the stick deletes the oldest closed files first, starting with any the guide's phone already has. This replaces today's behaviour of pausing logging at 96%. Start deleting before 90%, where IMU logging and bursts are cut off.

---

## 7. StickS3 ↔ Flutter BLE GATT Protocol

Use **NimBLE-Arduino** on the StickS3 with a single custom GATT service:
- **Device Name:** `SkiGuide-<last4MAC>` (e.g., `SkiGuide-A3F2`) so multiple guide units / spares are distinguishable.
- **MTU:** Request `247` bytes (10 × 24-byte `LogRecord`s per notification), but size frames from the MTU actually negotiated, since iOS chooses it.
- **Security:** Every characteristic requires an encrypted, bonded connection. Up to two phones are bonded. A new phone can bond only during the `60 s` window opened by the `5 s` `BtnB` hold. Pairing uses no code, so it stays usable without sight or hearing; the accepted risk is a skilled attacker nearby during that window.
- **Phone role:** Each bond is stored as `skier` or `guide`, with which closed log files that phone has verified. A clear is honoured only for files the skier's phone has.
- **Stick name:** The name chosen in the app is saved on the stick, so both phones show it. Until then the app shows the last 4 characters of the MAC.

| Characteristic | Properties | Payload |
|---|---|---|
| `STATUS` | Read, Notify | Compact struct (~20 B): `fw_tag`, `session_id`, `batt_pct`, `batt_mv`, `temp_c`, `skier_linked`, `sleeping`, `flash_used_bytes`, `flash_total_bytes`, `log_records_pending`, `settings_locked`. |
| `CONFIG` | Read, Write, Notify | Versioned struct (~16 B): control modes + `log_mode` (0=off, 1=on-command, 2=chairlift-burst, 3=smart-continuous) + `log_flags` bitmask (IMU, commands, heartbeats) + `hb_interval_s` + `auto_clear`. StickS3 validates, refuses control changes when locked or not stopped (§6.2), saves to NVS, applies, and logs `RecType::kConfig`. |
| `ALERT` (v2) | Notify | Instant 4-byte alert push during `Smart Continuous` mode: `[u8 alert_type (1=link_lost, 2=link_restored, 3=low_batt, 4=stick_fault, 5=fall_detected), u8 severity, u16 detail]` so the phone fires immediate haptic + audio alarms without waiting for a batched log frame. |
| `COMMAND` | Write, Notify (ACK) | `0x01 SYNC_TIME(i32 epoch_s, i32 tz_s, u16 ms)` · `0x02 LIST_FILES` *(returns closed `file_id`s + sizes + per-role sync flags)* · `0x03 DUMP_START(u16 file_id, u32 byte_offset)` · `0x04 DUMP_ABORT` · `0x05 CLEAR_LOGS(u16 file_id, u32 verified_bytes, u32 crc32)` · `0x06 START_DEMO` · `0x07 SIMULATE_LINK_LOSS`. |
| `LOG_DATA` | Notify | Framed chunks: `[u8 kind (1=live, 2=bulk), u16 seq, u8 rec_count, N × 24B LogRecord]`. Bulk dump ends with a `DUMP_END` frame carrying `[u16 file_id, u32 total_bytes, u32 crc32]`. |

### Throughput & Reliability
- Heavy ski day (~15,000 records = ~360 KB): **~10–18 s** over BLE at typical iOS throughput (~20–40 KB/s).
- Full 1.5 MB flash: **~40–75 s**, with resume-from-`byte_offset` if interrupted.
- **No records lost or raced between two phones:** `LIST_FILES` (or a first `DUMP_START` when the active log is non-empty) flushes and closes the current log file into a numbered `file_id` and opens a new active file. Only closed files are downloaded, and `CLEAR_LOGS(file_id, verified_bytes, crc32)` deletes a closed file only when its size and `crc32` match, the request comes from the **skier's** phone, and **no other connected phone has an active dump reading that `file_id`**.
- **Serialized bulk downloads:** when both phones connect at once on `BtnB`, the StickS3 streams one bulk `LOG_DATA` dump at a time (**skier's phone first**, then guide's phone) so two concurrent dumps never halve BLE throughput or blow iOS's background execution window.
- **Demo and simulated link loss need ESP-NOW,** which is off while the phone is connected in v1. On either command the stick ACKs, disconnects the phone, resumes ESP-NOW and then runs it. The phone reconnects with a `BtnB` press.
- The times above assume a fast connection interval. Smart Continuous uses `100–200 ms`, so request a faster one before a bulk download.

---

## 8. iPhone Export Options & Tradeoffs

| Option | How It Works | Pros | Cons |
|---|---|---|---|
| **1. Native iOS Share Sheet (`share_plus`) + iOS Files App** *(Recommended for v1)* | App saves every downloaded session locally in its `Documents/` folder (exposed in the built-in iOS **Files** app via `UIFileSharingEnabled`). Tapping **Export** opens the native iOS Share Sheet: **AirDrop**, **Mail**, **Messages**, **Save to Files**, or **Save to Google Drive** (if the Google Drive app is installed). | Zero OAuth/API credentials to maintain; works completely offline via AirDrop in the lodge; works identically on Android later via Android Share Sheet. | Manual 2-tap export at end of day. |
| **2. Direct Google Drive API Upload** *(Optional v2)* | App signs into Google via OAuth and auto-uploads directly to `Shared drives/DeafBlind-ski/` on Wi-Fi. | Hands-free auto-backup on Wi-Fi. | Requires Google Cloud OAuth setup, UW Shared Drive approval/scopes, token refresh, and offline retry queue. |

### Recommended Export File Format
Save and share **one `.zip` bundle per session/day** (e.g., `ski_A3F2_2026-12-26_165248.zip`) containing:
1. `ski_log.bin` — lossless raw 24-byte records (drop-in for `python3 firmware/tools/pull_logs.py decode`).
2. `events.csv` — decoded in Dart matching `pull_logs.py` (immediately ready for `data/align_slopes.py` & `data/export_clean_tables.py`).
3. `heartbeats.csv` — decoded in Dart matching `pull_logs.py`.
4. `imu_bursts.csv` — decoded `RecType 15` (`kImuBurst`) records, once `SKI+FALL` is implemented.
5. `summary.md` — human-readable session summary previewable directly on iPhone.

---

## 9. Accessibility & UI Specification

Full screen wireframes, DeafBlind accessibility requirements (iOS VoiceOver, refreshable Braille displays, TalkBack, `CoreHaptics` alert patterns, `MergeSemantics`, Dynamic Type, persistent status lines), and interaction details are documented in [`docs/flutter-ui-spec.md`](flutter-ui-spec.md). Exact Braille wording, haptic patterns and pairing steps are drafted in the [design doc](https://claude.ai/artifact/Y3WPy1E62qY8tLXmzyMFjV), which wins where the two differ *(once the skier finishes reviewing it, export it into `docs/` in this repo so the source of truth lives in git)*.

### 9.1 iOS Signing, Capabilities & TestFlight Distribution (Individual Account)

Approved **Individual** Apple Developer account (`$99/yr`) covers Xcode signing, background BLE, notifications, and TestFlight distribution:

- **Permanent Bundle ID & App Store Connect Record:** Lock in one reverse-DNS Bundle ID (e.g., `org.make4all.skiguide` or `edu.washington.make4all.skiguide`) before first install and never change it — CoreBluetooth state restoration, BLE bonding, and TestFlight upgrades are all tied to it. Include a `1024×1024` non-transparent App Icon (required for TestFlight upload).
- **Required `Info.plist` Keys & Capabilities:**
  - `UIBackgroundModes`: `bluetooth-central` (required for locked-iPhone background reconnect & auto-sync).
  - `NSBluetoothAlwaysUsageDescription`: concise, VoiceOver/Braille-friendly Bluetooth permission text.
  - `UIFileSharingEnabled = YES` and `LSSupportsOpeningDocumentsInPlace = YES` (exposes saved logs in the iPhone **Files** app).
  - `ITSAppUsesNonExemptEncryption = NO` (skips Apple's encryption questionnaire on every TestFlight upload; standard BLE link encryption is exempt).
  - **Focus / Notification setup:** add a one-time setup check on both the guide's and skier's iPhones allowing the app through Focus / Do Not Disturb so background buzzes aren't silenced.
- **TestFlight Distribution (External Testing for Skier & Guide):**
  - Because an **Individual** account cannot add other Apple IDs as App Store Connect team members, **Internal TestFlight** only covers the developer's own Apple ID.
  - Use **External TestFlight** so the skier (and any other guide) can install and update the app at home on their own Apple ID. The first build of each new version goes through a quick **Beta App Review** (~24 hrs; subsequent builds with the same version number skip review) and needs a short "What to Test" note (mentioning custom ESP32 hardware) plus a simple Privacy Policy URL (e.g., a markdown/GitHub Pages doc in this repo).
  - **Fast local backup:** Register the skier's and guide's iPhone UDIDs in the Developer Portal so USB/Xcode installs (valid up to 1 year, no Apple review wait) are always available for emergency same-day fixes.
- **90-Day Build Expiry:** TestFlight builds expire 90 days after upload — upload a fresh build before ski trips so no one gets locked out at the mountain.
- **v2 Entitlement — Apple Critical Alerts (Optional):** For v2 live Skier Disconnect alarms that must bypass the iPhone Mute switch and Focus mode, submit Apple's **Critical Alerts entitlement** request (~1–2 weeks to approve) once v1 is running.

---

## 10. Implementation Phases

- **Phase 0 — Locked-iPhone Prototype, Firmware Defaults & NimBLE Integration:**
  - **First, a locked-iPhone prototype:** background reconnect after hours in a pocket, **a real 500 KB–1 MB bulk transfer + resume-from-`byte_offset` across iOS background suspension**, buzz counts (**2** = done, **5** = problem) verified against iOS's default notification vibration pattern through ski clothes, Focus/Silent mode, force-quit, and restart before first unlock. The v1 slopes flow depends on this.
  - Update `ski_config.h` defaults to Dec 26 values (`RABBIT2`, `FRONT_M5`, `BOTH_BK_ON`, `2-MTR_SPLIT`) with one-time NVS schema migration (`cfg_ver = 2`). Set fall detection to `7` (`SKI+FALL`) once it is implemented, following [`fall-detection-plan.md`](fall-detection-plan.md); until then leave it unchanged.
  - **Keep Setup Mode for now.** Move its entry so it does not clash with the new `BtnB` actions during development.
  - Add the bonded NimBLE GATT service (`STATUS`, `CONFIG`, `COMMAND`, `LOG_DATA`), stopped-only and lock checks, log file rotation, and granular logging toggles in `ski_telemetry.h`.
  - Bench-test `esp_wifi_stop()` → NimBLE → Light Sleep → ESP-NOW wake, including abort on control input against the §3 limit.
- **Phase 1 — Flutter Core (v1; iOS-first, Accessible by Default):**
  - Packages: `flutter_blue_plus`, `share_plus`, `archive`, `vibration` / `CoreHaptics` channel for in-app haptic patterns.
  - **Skier reviews** the Braille wording, haptic patterns and pairing flow before the screens are finalized, then tests them on a real iPhone and Braille display.
  - Pairing for two phones, automatic `TIME_SYNC`, read/write `CONFIG`, status card, `LOG_DATA` download with CRC32 verification + optional flash clear, and `.zip` export via iOS Share Sheet & Files app.
  - Slopes reconnect: `UIBackgroundModes: bluetooth-central`, CoreBluetooth state restoration, automatic sync, and buzz-count notifications.
  - Diagnostics sheet (skier demo, simulate link loss).
  - Update `pull_logs.py` for millisecond time sync. The Dart decoder must also handle `kImuBurst` and `kFaultFallShadow`, and keep unknown record types in `ski_log.bin` rather than dropping them.
  - Set permanent Bundle ID, `1024×1024` icon, `Info.plist` keys (§9.1), and a simple repo Privacy Policy URL; upload v1 to **External TestFlight** for the skier's and guide's iPhones (plus register UDIDs for USB fallback).
  - **Then** remove the 5-step Setup Mode & setup WAVs, once the app can change every setting, and update the ESP32-S3 partition table (`partitions.csv`) to expand LittleFS (e.g., to 2.5–3 MB).
- **Phase 2 — Chairlift Burst, then Live Alerts (v2):**
  - Extend the Phase 0 locked-iPhone results to live alerts (apply early for Apple's **Critical Alerts** entitlement if bypass-mute alarms are desired).
  - Chairlift Burst: reuse the v1 background reconnect, triggered by auto-sleep instead of `BtnB`.
  - Smart Continuous: run the §3 coexistence gate and measure battery draw, then add the `ALERT` characteristic and phone alarms for Skier Disconnect, Low Battery, and Stick Fault.
  - A phone fall alert (`ALERT` type 5) only after `SKI+FALL` leaves silent mode.
- **Phase 3 — Field Test, Android Pass & Future Work:**
  - Verify on-snow battery life, VoiceOver/Braille usability with the skier, and Slopes alignment.
  - Add Android BLE permissions + TalkBack verification + Foreground Service.
  - *Future (after collecting real fall data):* Phone-side torso fall detection (optionally commanding StickS3 to buzz skier over BLE).
  - *Optional skier firmware note:* Adding 1-byte `reset_reason` to `StatusFrame` in `firmware/skier/skier.ino` to diagnose skier reboots.

---

## 11. Future Guide Controller: Things to Figure Out (not being built)

Notes only. Expected: a Seeed XIAO board, 2 buttons and a 1D joystick, no screen, speaker or vibration, with the skier unit unchanged.

**Agreed in principle:**
- It connects to paired phones automatically at power-on and at auto-sleep. After an unexpected reset it restores the skier link first and skips the search.
- A new phone is paired by holding both buttons for `5 s` while turning on.
- The board must be ESP32-based, to keep ESP-NOW with the skier unit, and needs a voltage divider to read its battery (XIAO ESP32S3).

**To figure out:**
- **Safety:** how the guide learns the skier link is lost, with no siren. This must be solved before skiing with it.
- How 2 buttons and the joystick cover Faster, Slower, Stop, E-Stop, link check and sleep.
- What replaces the other guide feedback: low battery, stick fault, link check, sleep and wake.
- Whether it needs an IMU: the base XIAO ESP32S3 has none, and `SKI+FALL` and IMU logging depend on one.
- How the guide knows a phone did not connect.
- Changing settings without a phone.
- Battery life, which must be measured again.
