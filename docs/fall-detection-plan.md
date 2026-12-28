# Implementation Plan: Fast-Latency Guide Fall & Moving-Drop Detector (`SKI+DROP`)

## Summary of Field Data Findings (Dec 23, 24 & 26, 2026)

- **Case 1 — Guide's Real Fall (Dec 26 Run 8, `13:37:42.7`, Whistler powder wipeout at `8.4 m/s`):**
  - Missed by `FREEFALL` (and would also be missed by `IMPACT`, `SPIN+IMP`, and `IMP+STILL` at `3.0 g`): deep powder prevented `< 0.40 g` weightlessness and cushioned peak acceleration to **`2.54–2.55 g`** while the guide tumbled/slid for `~11 s` (`286 → 360 → 1023+ °/s`) to `0.00 m/s`.
- **Case 2 — High-G Controlled Race Stop (Dec 26 Run 6 / Race 4, `12:02:26.1`, stopping from `10.55 m/s` to grab the skier's pole) + `54` Other Moving High-G Events (`>= 2.5 g`):**
  - Reached **`3.23 g / 389 °/s`** on arm upswing, **`2.54 g / 236 °/s`** at edge-set snow spray, and **`4.28 g / 453 °/s`** 5 s peak (`55` moving `HIGH_G_IMPACT`s across all 3 days: `37` carving bumps up to `4.46 g` where skiing continued, `18` controlled hockey stops up to `8.15 g`).
  - `FREEFALL` fired **`0` false alarms** across all `55` moving bumps/stops because a held controller never goes `< 0.40 g` weightless for `>= 60 ms`. However, scalar `g` + `dps` thresholds alone cannot separate a `2.54 g` powder fall from a `3.23–4.28 g` hockey stop without tracking **3D orientation loss** relative to the horizontal skiing grip.
- **Case 3A — All `137` `FALL_START` Alarms (`46` Dec 23, `30` Dec 24, `61` Dec 26):**
  - CoreLocation `RawGPS.csv` chord-speed analysis confirms **`137 / 137` (`100%`) occurred while non-skiing**: `82` in village/lodge/top wait, `5` on chairlifts, `43` during mid-run stationary pauses (`< 0.85 m/s`), and `7` right after braking to a stop (`1.5–4.5 s` after stopping, `5/7` right after sending `STOP`/`E-STOP`). **`0` occurred during continuous downhill skiing.**
  - `91` still fired on Dec 24 & 26 *with* `wasMovingBeforeDrop()` enabled because: (1) single-sample `|a - 1g| >= 0.22 g || |gyro| >= 50 °/s` per `250 ms` bucket triggers on casual stationary hand movements/dangling swings (`run_stopped` median `peak_dps = 313 °/s`), (2) `kFallMoveSkipBuckets = 2` (`0.5 s`) is shorter than `kFallLeadUpMs` (`1.0 s`) and `freefall_was_moving_ || wasMovingBeforeDrop()` allowed the drop itself to satisfy the pre-window, (3) no dangling-lanyard latch (`34/137` were repeat swing clusters `<= 30 s` apart), and (4) requiring only `6/12` buckets (`1.5 s` of `3.0 s`) stayed armed for `2+ s` after braking to a dead stop.

---

## Design Constraints Locked In

1. **Controller & Lanyard Geometry (90° Orthogonal Gravity Separation):**
   - On the M5StickS3 (`M5Unified` canonical frame in portrait `setRotation(0)`), `+Z` points out of the screen/joystick face, `+X` points right (toward `BtnB`), and `±Y` runs along the stick's long axis (top JoyStick Hat ↔ bottom USB-C port).
   - **Held while skiing (roughly horizontal, screen/joystick up):** tracked gravity vector `up` sits near **`+Z`** (`up.z >= 0.60`, within `~53°` of horizontal; longitudinal `|up.y|` small).
   - **Hanging on wrist strap (attached at bottom USB-C end):** controller hangs **vertically nose-down** (USB-C end up, JoyStick Hat down), rotating `up` ~90° onto the longitudinal **`Y` axis** (`|up.y| >= 0.78` and `up.z <= 0.45`). *(We use `|up.y|` + `up.z` so detection is invariant to `±Y` sign, and verify exact sign via live USB serial IMU readout.)*
   - **Body wipeout posture:** torso + held controller tip sideways, face-down, or inverted (`up.z < 0.38`, `> 68°` from screen-up horizontal) or tumble through `>= 140°` net 3D rotation.
2. **Latency Budget (`<= 250 ms` Pre-Warn at `25+ mph` / `11.2+ m/s`):**
   - At `25 mph`, `250 ms` is `2.8 m` (`9 ft`). Long `1–2.5 s` post-event stillness windows are eliminated.
   - Stationary-drop rejection is done **before and during** the drop (horizontal-skiing chatter gate + recent `-1.25..-0.50 s` chatter check + dangling-lanyard disarm latch), so **Moving Drop** fires its `250 ms` guide pre-warn **immediately at tether snap** and alerts the skier `250 ms` later unless cancelled via `STOP`.
   - **Body Fall** confirms persistent loss of horizontal posture / multi-axis tumble over a fast **`350 ms`** window after a `>= 2.35 g` + tumble onset, then plays the **`250 ms`** guide pre-warn (`~0.6 s` total from impact to skier siren).
3. **Setup Mode Step 5 (`Mode 7 = SKI+DROP`):**
   - `packModes()` in [`ski_telemetry.h`](../firmware/libraries/SkiControl/src/ski_telemetry.h) allocates 3 bits (`0..7`) for `fall_mode`, with `1..6` currently used. Adding **`7 = SKI+DROP` (`kFallSkiGuide = 7`)** preserves 100% backward compatibility with all Dec 23–26 `ski_log.bin` files while adding the unified detector to Step 5 alongside `1..6`.

---

## Detector State Machine & Signal Flow

```mermaid
flowchart TD
    IMU["100 Hz BMI270 (accel, gyro) + Control Context"] --> UP["Gyro-Propagated 3D Gravity Tracker (up_)"]
    UP --> LATCH["Dangling-Lanyard Latch: |up.y| >= 0.78 & up.z <= 0.45 -> Disarm Drop Until Horizontal Re-Grip (>= 1.0 s) or Command"]
    UP --> SKI["250 ms Bucket Skiing Estimator (-3.0 s .. -0.5 s): Horizontal Grip (mean up.z >= 0.55) + Continuous Snow Chatter (std |a| >= 0.08 g) + Bounded Gyro RMS (<= 260 dps)"]
    SKI --> GATE["was_horizontal_skiing: >= 7/10 buckets active AND >= 2/3 recent buckets (-1.25..-0.50 s) active"]

    GATE --> PATH_A["Path A (Moving Handle Drop): Freefall |a| < 0.45 g (>= 60 ms) -> Tether Snap |a| >= 3.0 g & |gyro| >= 300 dps within 900 ms (suppressed 10 s after intentional STOP/E-STOP)"]
    GATE --> PATH_B["Path B (Guide Body Wipeout): Onset |a| >= 2.35 g + Tumble (|gyro| >= 240 dps or >= 95 deg in 600 ms) -> 350 ms Loss of Horizontal Grip (up.z < 0.38 or >= 150 deg tumble, no STEER)"]

    PATH_A --> PRE["250 ms Guide Speaker Pre-Warn Chirp (Cancel if STOP pressed or calm horizontal grip restored)"]
    PATH_B --> PRE
    PRE --> SIREN["5 s Skier Emergency Full-Body Siren + Guide Fall Warble"]
```

### How Each Case Behaves Under `SKI+DROP`

| Case | Path A (Moving Drop) | Path B (Body Wipeout) | Outcome |
|---|---|---|---|
| **1. Run 8 Powder Fall (`2.54 g`, `286 -> 1023 °/s`, `8.4 m/s`)** | No `< 0.45 g` freefall | `was_horizontal_skiing` = true → `2.45–2.55 g` + `286 °/s` onset → torso/hand tips off horizontal (`up.z < 0.38`) & tumbles without steering for `350 ms` | **Fires** (`350 ms` confirm + `250 ms` pre-warn = `~0.6 s`) |
| **2. Race 4 Hard Stop (`3.23–4.28 g`, `389 °/s`, `10.5 m/s`) & `37` Ski Bumps** | Hand holds controller → no `>= 60 ms` `< 0.45 g` freefall | Ski bumps stay horizontal (`up.z >= 0.60`); upright hockey stop has coherent braking load without sideways/inverted tumble & returns upright (or follows `STOP`/`E-STOP`) | **Rejected** (`0` false alarms) |
| **3A. `137` Stationary / Lift / Just-Stopped Drops** | `130` rejected by `was_horizontal_skiing` + `Dangling-Lanyard Latch`; `7` post-stop drops (`1.5–4.5 s` after braking) rejected by recent `-1.25..-0.50 s` chatter decay + `10 s` `STOP`/`E-STOP` pause cooldown | Rejected by `was_horizontal_skiing` = false (and `Path A` freefall vetoes `Path B` when stationary) | **Rejected** |
| **3B. Handle Drop While Skiing (`25+ mph`)** | `was_horizontal_skiing` = true at freefall start → `< 0.45 g` (`>= 60 ms`) → `>= 3.0 g` + `>= 300 °/s` tether snap & vertical whip | Handled by Path A immediately | **Fires** (`0 ms` confirm + `250 ms` pre-warn = **`0.25 s`**) |

---

## Planned File Changes

### 1. Core Fall & Moving-Drop Engine (Pure C++17, Host-Testable)
- **[`firmware/libraries/SkiControl/src/ski_config.h`](../firmware/libraries/SkiControl/src/ski_config.h)**
  - Bump IMU active poll period from `20 ms` (`50 Hz`) to **`10 ms` (`100 Hz`)** (`kImuPeriodMs = 10` in `guide.ino`) for sharper freefall/impact/gyro integration.
  - Add `kFallPreWarnMs = 250` and `SKI+DROP` (`Mode 7`) tuning constants: `kFallSkiChatStdMinG = 0.08f`, `kFallSkiHorizMinUpZ = 0.55f`, `kFallSkiGyroRmsMaxDps = 260.0f`, `kFallSkiRecentBuckets = 3`, `kFallSkiMinRecentActive = 2`, `kFallDanglingMinAbsUpY = 0.78f`, `kFallDanglingMaxUpZ = 0.45f`, `kFallRegripHoldMs = 1000`, `kFallStopSuppressDropMs = 10000`, `kFallWipeoutImpactG = 2.35f`, `kFallWipeoutGyroDps = 240.0f`, `kFallWipeoutConfirmMs = 350`, `kFallWipeoutMaxUpZ = 0.38f`.
- **[`firmware/libraries/SkiControl/src/ski_falls.h`](../firmware/libraries/SkiControl/src/ski_falls.h)**
  - Add `kFallSkiGuide = 7` to `FallMode`.
  - Add continuous 3D gravity estimator `updateUpVector(accel, gyro, dt_s)` shared across modes.
  - Replace the single-sample peak `recordMotion()` ring with a `250 ms` bucket summary ring (`16` buckets = `4.0 s`) storing per-bucket sample count, `accel_std_g`, `gyro_rms_dps`, and `mean_up_z`, plus `wasHorizontalSkiing()` (`-3.0..-0.5 s` + recent `-1.25..-0.50 s` check) and `dangling_latched_` state.
  - Accept optional control context `notifyControl(bool steer_or_faster, bool stop_or_estop, uint32_t now_ms)` so intentional `STOP`/`E-STOP` pauses suppress lanyard-drop false alarms for `10 s` (cleared immediately on the next `STEER` or `FASTER`), and intentional control input clears `dangling_latched_`.
  - Add `preWarnActive()` alongside `alarmActive()` (`update()` transitions `Idle -> PreWarn (250 ms) -> Alarm (5000 ms)`), with `cancel()` clearing both `PreWarn` and `Alarm`.
- **[`firmware/libraries/SkiControl/src/ski_plan_engine.h`](../firmware/libraries/SkiControl/src/ski_plan_engine.h)**
  - Raise `kNumFallModes` from `6` to **`7`** and return `"SKI+DROP"` for `fallModeLabel(7)`.

### 2. Black-Box 6-Axis IMU Burst Recorder & Guide Audio/Serial Integration
- **[`firmware/libraries/SkiControl/src/ski_telemetry.h`](../firmware/libraries/SkiControl/src/ski_telemetry.h)**
  - Add `RecType::kImuBurst = 15` (fits inside the existing 24-byte `LogRecord` with zero format breakage: each record packs `2` `50 Hz` 6-axis samples `[ax, ay, az, gx, gy, gz]` + detector state bits `[skiing, dangling, prewarn, alarm]`).
  - Maintain a tiny RAM circular buffer (`100` samples at `50 Hz` = `2.0 s` pre-trigger, `~1.4 KB` RAM) and capture `-1.5 s .. +1.5 s` (`75` records = `1.8 KB`) whenever `FALL_START`, pre-warn cancel, or `HIGH_G_IMPACT >= 2.35 g` while moving occurs (`10 s` cooldown; auto-disabled alongside passive IMU at `>= 90%` flash full).
  - Log `kFaultFallPreWarnCancel` when a `250 ms` pre-warn is cancelled by `STOP` or horizontal recovery so field logs show near-misses clearly.
- **[`firmware/guide/guide.ino`](../firmware/guide/guide.ino)**
  - Poll IMU at `100 Hz` (`kImuPeriodMs = 10`) when fall detection is active.
  - Pass control state (`steer/faster` vs `stop/estop`) into `fallAlarm.notifyControl(...)`.
  - Play a distinct crisp `250 ms` `playFallPreWarn(now)` chirp (`2800 -> 3400 Hz` double-pip) on `preWarnActive()` rising edge **before** `falling` asserts `applyEmergencySiren` to the skier; allow `STOP` click during either `preWarnActive()` or `falling` to cancel immediately before/during skier buzz.
  - Add `'i'` single-key USB serial toggle (alongside `'s'` for `STICK`) streaming `IMU` + `up` + `skiing/dangling` state at `25 Hz` for 10-second bench verification of axis signs and drop thresholds.
  - Update Step 5 Setup screen spacing (`7` rows, `18 px` pitch, matching Step 1's 7-row layout in `renderSetup()`).
- **[`code/voice/fall_7.wav`](../code/voice/) & [`firmware/guide/voice_clips.h`](../firmware/guide/voice_clips.h)**
  - Synthesize `fall_7.wav` (*"Ski fall and drop"*) matching existing 16 kHz mono PCM WAV format and regenerate `voice_clips.h` via `make -C firmware voices`.

### 3. Log Decoder, Legacy Python Parity, Docs & Tests
- **[`firmware/tools/pull_logs.py`](../firmware/tools/pull_logs.py)**
  - Add `FALL_NAMES[7] = "SKI+DROP"` and decode `RecType 15` (`IMU_BURST`) into an optional `imu_bursts.csv` file when present (keeping `events.csv` and `heartbeats.csv` schemas untouched for existing `data/*.py` scripts).
- **[`code/falls.py`](../code/falls.py) & [`docs/fall-detection.md`](fall-detection.md)**
  - Mirror `SkiGuideFallDetector` (`"ski_guide"`) in `code/falls.py` so Python laptop simulations & tests share identical physics, and document Mode 7 in `docs/fall-detection.md`.
- **[`firmware/tests/host/test_ski_control.cpp`](../firmware/tests/host/test_ski_control.cpp)**
  - Add deterministic 100 Hz C++ unit tests verifying:
    1. **Simulated Run 8 soft-powder wipeout (`2.48 g` + `280 °/s` + sideways/inverted tip, no freefall)** → fires `PreWarn` at `~350 ms`, `Alarm` at `~600 ms`.
    2. **Simulated Race 4 hard hockey stop (`3.4 g` arm swing + `4.2 g` braking load, staying upright/returning horizontal, plus `3.2 g` moving ski bumps)** → `0` pre-warns, `0` alarms.
    3. **Moving lanyard drop while skiing horizontally (`< 0.40 g` `80 ms` → `3.8 g` + `700 °/s` whip into vertical `Y` hang)** → fires `PreWarn` immediately (`0 ms` post-snap), `Alarm` at `+250 ms`; clicking `STOP` at `+120 ms` cancels before skier buzzes.
    4. **Stationary gear-adjustment drop, dangling pendulum repeat swings (`5×`), chairlift ride drop, and "brake-to-stop then drop `1.5 s` later"** → `0` alarms.
  - Compile both `make -C firmware test` and `make -C firmware compile T=guide` to verify flash/RAM budgets and zero warnings.
