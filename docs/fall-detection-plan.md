# Implementation Plan: Guide Fall Detector (`SKI+FALL`, shadow mode first)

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

> **Revision (2026-12-28): simplified.** The first version of this plan had two detection paths and about 35 tuned
> constants, fitted to one real fall, one hard stop and a set of lanyard false alarms. With a single real fall, every
> threshold is a guess, and tests written from the same scenarios only show the code follows the plan, not that the
> thresholds hold on snow. This version keeps the smallest detector that explains the field cases, ships it **silent**
> (logging what it would have done), and adds the IMU burst recorder so the thresholds can be checked against real runs
> before any alarm is enabled. Nothing from the first version was implemented; this is the plan from scratch.

---

## Principles

1. **One real fall is not a training set.** Treat every threshold as a hypothesis. Prefer fewer numbers over more.
2. **Collect data first.** The detector runs in shadow mode (logs, never sounds) until logged bursts show it behaves.
3. **Leave modes 1-6 alone.** They keep their current behaviour and settings.
4. **Only add machinery that a logged failure demands.** Anything not justified by field data goes in the deferred list below.

## Detector (mode 7 = `SKI+FALL`): skiing gate, then impact, then loss of posture

Controller geometry (M5StickS3, portrait `setRotation(0)`): `+Z` out of the screen, `+X` right, `Y` along the long axis.
Held while skiing the controller is roughly horizontal with the screen up, so the tracked gravity vector `up` has
`up.z` near `+1`. (Axis signs to be confirmed on the bench with the serial `i` stream below.)

1. **Skiing gate** (`was_skiing`): in 250 ms buckets, a bucket counts when mean `up.z >= 0.55` (horizontal grip) **and**
   the standard deviation of `|a|` is `>= 0.08 g` (snow chatter). `was_skiing` is true when at least **7 of the 10 buckets
   covering the period from 3.0 s to 0.5 s ago** count. The newest 0.5 s is excluded so the fall itself cannot arm
   the gate. A controller dangling on the strap (`up` along `Y`, `up.z` low), a chairlift ride (no chatter), standing
   still and "just braked to a stop" (the quiet buckets push the count under 7) all fail the gate by construction.
2. **Onset**: `|a| >= 2.35 g` while `was_skiing`.
3. **Confirm**: 350 ms after onset the smoothed `up.z` is still `< 0.38` (the controller is sideways, face-down or
   inverted and has not come back), and the guide did not steer during the window. Otherwise discard.
4. **Output**: see "Shadow mode" below.

Gravity tracker: gyro-propagated `up`, pulled toward the accelerometer direction whenever `|a|` is within 0.25 g of 1 g
(about 800 ms time constant). `vertical_drop` (mode 6) keeps its own copy; do not refactor it.

That is **seven numbers**: `0.55`, `0.08 g`, `7/10`, `2.35 g`, `350 ms`, `0.38`, and the tracker constant.

### What each field case should do

| Case | Behaviour | Confidence |
|---|---|---|
| Run 8 powder fall (`2.54 g`, `286 -> 1023 deg/s`, `8.4 m/s`) | Gate true, onset at `>= 2.35 g`, controller tumbles away from horizontal, confirm at `+350 ms`: **fires** | One real example; the design target |
| Race 4 hard stop (`3.23 g`, `389 deg/s` arm upswing; `2.54 g`, `236 deg/s` braking) | Onset fires on the upswing. It is rejected only if the controller is back above `up.z = 0.38` at `+350 ms` | **Unverified.** This is the main risk: it depends on how far the arm tilts the controller. The burst recorder is how we find out |
| 37 ski bumps up to `4.46 g` | Onset fires, posture stays horizontal: rejected | Plausible |
| 137 `FALL_START` from modes 1-6 (stationary, lift, post-brake lanyard drops) | Fail the gate: rejected | Plausible. Real logs will confirm |

## Shadow mode (the default for mode 7)

`kFallSkiLive = false` in [`ski_config.h`](../firmware/libraries/SkiControl/src/ski_config.h). When a confirm passes, the
detector does **not** sound the guide or siren the skier. It logs a new fault `kFaultFallShadow` (`p0` = peak `|a|` in
mg, `p1` = onset-to-confirm ms, `p2` = smoothed `up.z` x 1000) and triggers an IMU burst. Setup Step 5 still offers
`SKI+FALL`; the label tells the user it is currently silent.

Going live later is one more constant (`kFallPreWarnMs`, default 250) plus a guide-only chirp that STOP cancels before
the 5 s skier siren. **Do not build the live path until the shadow criteria below are met.**

## IMU burst recorder (the part that makes the thresholds checkable)

- **[`ski_telemetry.h`](../firmware/libraries/SkiControl/src/ski_telemetry.h)**: add `RecType::kImuBurst = 15`. Each record is
  24 bytes with a 12-byte payload, so it carries **two 50 Hz samples as 12 signed bytes**: accel at `1/16 g` per step
  (range about +/-8 g), gyro at `16 deg/s` per step (range +/-2000 deg/s). `flags` = detector state bits
  (`skiing`, `shadow_onset`, `shadow_fired`) + trigger cause; `aux` = index of the first sample relative to the trigger.
  The `0.08 g` chatter threshold is only coarsely resolved at `1/16 g`; if that matters in review, widen the payload
  rather than the threshold.
- RAM ring of 75 samples (1.5 s at 50 Hz, about 0.9 KB). On a trigger, write `-1.5 s .. +1.5 s` (about 75 records,
  1.8 KB). Triggers: shadow fire, `FALL_START` from any mode, and `HIGH_G_IMPACT >= 2.35 g` while `was_skiing`.
  10 s cooldown. Skip the burst (and count the skip) if the RAM log queue lacks room. Disabled together with the
  passive IMU logging at 90% flash.
- **[`guide.ino`](../firmware/guide/guide.ino)**: poll the IMU at 100 Hz while mode 7 is selected (`kImuPeriodMs = 10`;
  modes 1-6 stay at 50 Hz). Verify on the bench that BMI270 (`M5.In_I2C`) and the external Joystick Hat (`G8/G0`)
  do not contend on the same hardware I2C peripheral at 100 Hz. Add a single-key `i` serial toggle (like `s` for the
  stick) that streams `IMU`, `up` and the gate state at 25 Hz for a 10 second bench check of axis signs.
- **[`pull_logs.py`](../firmware/tools/pull_logs.py)**: add `FALL_NAMES[7]`, decode `RecType 15` into `imu_bursts.csv`
  (de-quantized to g and deg/s), and `kFaultFallShadow`. `events.csv` and `heartbeats.csv` keep their schemas so the
  `data/*.py` scripts are unaffected.

## When to turn it on (criteria for leaving shadow mode)

Replay every logged burst through the detector offline (`code/falls.py` gets a mirror of the same detector so the
laptop and the firmware share one definition). Enable the alarm only when:

1. A **full day or more of skiing**, including hard stops and bumps, produces **zero** shadow fires on non-falls.
2. It fires on **every real or deliberately staged fall** we have a burst for (staged soft-snow falls count).
3. The Race 4 hard stop burst (or an equivalent) is rejected with a margin, not by a hair.

If a criterion fails, adjust one number, replay the same bursts, and repeat. Never retune on a single event.

## Deferred (not built; add only if the logs show the failure)

- **Moving handle drop (weightless, then tether snap).** No real example exists. All 137 field false alarms were
  lanyard swings the skiing gate already rejects. Revisit if a drop while skiing is ever logged.
- **Dangling-lanyard latch, STOP/E-STOP suppression window, calm-grip cancel, tumble-angle onset, gyro-RMS bound on the
  gate, the "recent 1.25 .. 0.5 s" check.** These patch problems of the old modes; the simple gate may not need them.
- **Pre-warn state machine and guide chirp** (live path, see above).
- **`fall_7.wav` voice clip.** The Setup Step 5 voice reads `fall_N`; add the clip when mode 7 is first offered
  (16 kHz mono PCM, `make -C firmware voices`).
- **Machine learning.** Needs many labelled falls; we have one.

## Planned file changes

| File | Change |
|---|---|
| `firmware/libraries/SkiControl/src/ski_config.h` | the seven constants, `kFallSkiLive = false`, mode 7 in the step-5 comment |
| `firmware/libraries/SkiControl/src/ski_falls.h` | `kFallSkiGuide = 7`; gravity tracker, bucket ring, gate, onset/confirm; no changes to modes 1-6 |
| `firmware/libraries/SkiControl/src/ski_plan_engine.h` | `kNumFallModes = 7`, label `"SKI+FALL"` |
| `firmware/libraries/SkiControl/src/ski_telemetry.h` | `RecType::kImuBurst = 15`, `kFaultFallShadow`, burst ring and writer |
| `firmware/guide/guide.ino` | 100 Hz IMU poll in mode 7, shadow logging, `i` serial toggle, step-5 spacing for 7 rows |
| `firmware/tools/pull_logs.py` | decode mode 7, burst and shadow records |
| `code/falls.py` and [`fall-detection.md`](fall-detection.md) | mirror the detector; document mode 7 and the shadow criteria |
| `firmware/tests/host/test_ski_control.cpp` | see below |

## Tests (host, 100 Hz synthetic IMU)

Keep these few and say plainly what they do and do not show. They verify the code does what this plan says. They do not
validate the thresholds, because the inputs are our own simulation of the same cases.

1. **Powder wipeout** (`2.5 g` impact, tumbling away from horizontal, no weightlessness): shadow fire at about `+350 ms`.
2. **Hard stop and bumps** (arm tilts to about 45 degrees and returns; `3.2 g` bumps with the controller horizontal): no fire.
3. **Gate rejects** stationary, dangling-on-strap, chairlift vibration and "braked to a stop 1.5 s earlier": no fire.
4. **Shadow mode is silent:** with `kFallSkiLive = false`, `alarmActive()` and any pre-warn stay false on a confirm,
   and a fault record plus a burst are produced.
5. **Burst recorder:** a trigger writes about 75 records with round-trippable values, respects the 10 s cooldown and the
   90% flash cut-off.
6. Existing modes 1-6 tests unchanged.

Also run `make -C firmware test` and `make -C firmware compile T=guide` to check flash and RAM budgets with no warnings.
