# Guide logging and video alignment: design record

Status: written 2026-12-26 after the Dec 26 ski day, from a read of the code and the Dec 26 data.
Nothing here was changed in code. Items I could not verify are marked **(unverified)**.

Why this exists: the Dec 26 helmet-cam / phone overlays look misaligned, and in Race 2 (Run 4, GoPro
`GX010006`) the misalignment seems to grow as the skier goes down the course. This document
(1) describes how the M5StickS3 guide records its log, (2) describes how that log is lined up with
video, (3) lists where timing error can enter, with what is ruled out and what is still open, and
(4) proposes changes so the next ski day can be aligned without guessing.

**Short answer on the Race 2 drift: the root cause is not found.** The pieces I could check
(clock arithmetic, renderer arithmetic, sleep accounting) cannot produce a drift that grows over a
45-75 s awake window. The strongest remaining suspects are (a) the overlay is a *reconstruction*, not a
recording, and (b) the Race 2 side-by-side / thumb-zoom files were made by tools that are not in the
repo. Section 5 lists the tests that separate them.

---

## 1. On-device logging (guide, M5StickS3)

### 1.1 Overview

```
 control loop (guide.ino)            TelemetryTracker (ski_telemetry.h)            LittleFS
 ------------------------            ----------------------------------            --------
 now = millis()                      push(type, flags, aux, ts_ms, p0..p2)
 engine.step(in) -> out   --------->   onControlStep(): gesture tracking   ->  RAM ring buffer
 radio/IMU/battery/faults ---------->  onStatus / onImpact / logFault ...       192 x 24-byte records
                                                                                     |
                                       shouldFlush() / flush()  -------------------> /ski_log.bin (append)
 USB serial: LOG DUMP / SYNC / CLEAR  <--- pull_logs.py (Mac) decodes to events.csv + heartbeats.csv
```

Pure logic lives in `firmware/libraries/SkiControl/src/ski_telemetry.h` (host-tested). Flash writes,
serial dump and the clock live in `firmware/guide/guide.ino` (namespace `telem`).

### 1.2 Time base

- Every record carries `ts_ms`: a `uint32_t` of `millis()` **since this boot** (`guide.ino:1610`,
  passed down as `now`). It wraps at 49.7 days (not a concern: the device reboots daily).
- **There is no wall clock on the device.** `ts_ms` is milliseconds since boot, nothing else.
- Wall time exists only if the Mac sends `LOG SYNC <epoch_s> <tz_s>` over USB
  (`guide.ino:1468`; `pull_logs.py sync`). The device then stores `syncedEpoch` and `syncedAtMs` **in
  RAM** and writes a `TIME_SYNC` record. `currentEpoch()` (`guide.ino:1225`) extends it as
  `syncedEpoch + (now - syncedAtMs)/1000` with **integer-second** resolution.
- RAM means a reboot loses it. A brownout or reset puts you back to "no wall clock" until the next sync.
  `BOOT` records carry the epoch only if a sync happened earlier *in that boot*.
- Light sleep (50 ms hops when unplugged and idle, `kSleepLightSleepMs`): `millis()` is expected to keep
  counting through light sleep because ESP-IDF adds the RTC-measured sleep time back to the system
  timer. **(unverified on this device.)** That correction uses the RTC slow clock, which is far less
  accurate than the main crystal.
- `ts_ms` is the time of the loop pass that handled the event, not of the physical action. Sources of
  jitter: stick poll 5 ms (`kStickPeriodMs`), loop pass time (`loop_max_us` saturates around 10 ms),
  and LittleFS flushes (a flush can stall the loop; slow ones now log `FLUSH_SLOW`).

### 1.3 Sessions

A session = one boot. `nextSessionId()` (`guide.ino:1231`) increments a counter in NVS on every boot
and stamps it into every record (`session_id`). `ts_ms` restarts at 0 each session, so **time is only
comparable within a session**. A `BOOT` record is written first and carries the reset reason
(`POWERON`, `BROWNOUT`, ...), mode bits, and `fw` tag. The firmware tag is bumped by hand
(`kLogFwTag`, bumped to `20261226` after the Dec 26 session), so it does not identify a build uniquely:
Dec 26 BOOT records still say `fw=20261224`.

### 1.4 Record format

All records are 24 bytes, little-endian, packed (`LogRecord`, `ski_telemetry.h:106`):

| field | bytes | meaning |
|---|---|---|
| magic, version | 1+1 | `0x53`, `1` |
| type | 1 | `RecType`: 1 BOOT, 2 TIME_SYNC, 3 CONFIG, 4 STEER, 5 SPEED, 6 STOP, 7 ESTOP, 8 CHECK, 9 SLEEP, 10 LINK, 11 FAULT, 12 DEMO, 13 POWER_OFF, 14 HEARTBEAT |
| flags | 1 | per-type subtype or bits |
| session_id | 2 | boot counter |
| aux | 2 | packed modes (steer 3 b, stop 2, estop 2, speed 3, fall 3) |
| ts_ms | 4 | ms since boot (see 1.5 for what instant this is) |
| p0, p1, p2 | 4 each | per-type payload |

### 1.5 What instant each record's `ts_ms` marks

Gesture records are **collapsed**: one record per continuous action, written when the action ends.

| record | `ts_ms` is | payload |
|---|---|---|
| STEER | **start** of the deflection | p0 = duration ms; p1 = peak_x (low 16 b) + mean_x (high 16 b), x1000; p2 = peak_y + mean_y |
| SPEED | start of the FASTER/SLOWER cue | duration, button hold time, `held`, `with_steer` |
| STOP / ESTOP | start of the press | hold time, source (front M5, both-back, stick fault) |
| LINK, FAULT, SLEEP, BOOT, CONFIG | the event | event-specific |
| HEARTBEAT | emission time | battery, temp, RSSI, RTT, delivery %, IMU peaks; every 5 s awake, 30 s asleep |

Consequence: **file order is end-of-gesture order, not time order.** In Race 2 a SPEED row at 16.40 s
appears before a STEER row at 15.92 s. Any consumer must sort by `ts_ms`.

STEER start/end are decided on the *effective* stick (after the cross-snap layer), not on the raw
thumb: they begin when the engine starts sending a cue, which lags the physical thumb motion. Per
`data/December-26 data/2026-12-25/notes.md`, the build flashed on Dec 26 morning (`07:28–07:55`) had
`snapCross()` active (`kCrossYSplit = 0.99f`, `StickConfig::deadZone = 0.08f`) and the running average
disabled (`SKI_CROSS_AVG_MS = 0`), though the unbumped `fw` tag in `BOOT` could not show this on its own.

### 1.6 Buffering, flushing, flash limits

- RAM ring buffer of 192 records (`kQueueCapacity`). If full, records are **dropped** and counted.
- Flush rules (`shouldFlush`, `ski_telemetry.h:204`): forced at 7/8 full; at 3/4 full when no motor is
  active; otherwise every 30 s; never while a motor command is active. Writes append to `/ski_log.bin`.
- At 90% of flash, passive IMU logging stops; at 96% all logging stops. File size and "pct" are shown
  on screen and in `LOG INFO`.
- The log is a binary dump; `pull_logs.py pull` downloads it over USB serial as base64 lines with a
  CRC32, and does not clear flash until `make logs-clear`.

### 1.7 What the log does **not** contain

- **No actual stick trajectory.** Only start, duration, peak and mean of each deflection.
- **No actual motor duty or transmit times.** The log records the *command gesture*. What each of the
  five motors did, and when, is re-simulated later (section 2.4).
- **No skier-side timestamps.** The skier has its own `millis()`; none of it is logged on the guide.
  Heartbeats do not include skier uptime (only a reboot detector uses it).
- No microsecond or frame-level timing, no absolute time, no sync marker that is visible to a camera.

### 1.8 Decoding

`firmware/tools/pull_logs.py` unpacks records into `events.csv` and `heartbeats.csv`. It builds a
wall-clock anchor **per session** from a `TIME_SYNC`, or a `BOOT` that carried an epoch, or the pull-time
epoch for the session that is current at pull. Otherwise the `wall_time` / `unix_s` columns are blank.

---

## 2. Alignment between the log and video

Alignment is three separate mappings. Mixing them up is the source of most confusion.

```
 guide ts_ms --(A: ts0, one number per session)--> wall-clock epoch
 wall-clock  --(B: slopes GPS, for analysis)-----> skier/guide position, speed, turns
 wall-clock  --(C: per-clip t0)------------------> video time
 (overlay shortcut: ts_ms <-> video time directly = video_t0_ts_ms)
```

### 2.1 (A) Guide clock to wall clock: `ts0`

For a session with no device sync, `align_slopes.py` takes a hard-coded **`ts0`** (epoch seconds
corresponding to `ts_ms = 0`) from tables at `align_slopes.py:52..` (Dec 23), `:109..` (Dec 24),
`:173..` (Dec 26). If none exists it estimates one by correlating signed STEER commands against the
skier's GPS heading rate (`estimate_session_ts0`, `align_slopes.py:374`; ~1 s step, 0.5-3.5 s
response model, so good to roughly +/-1 s, not better).

The model is `epoch = ts0 + ts_ms/1000`: **one offset, no rate term.** It assumes the guide's
`millis()` runs at exactly real time for the whole session.

**Dec 26 specifics.** Session 83 (5 h 35 min) booted at `~09:06:37` with reset reason **BROWNOUT**
(immediately after `Session 82`, `batt = 41% / 3630 mV`, browned out at `t = 4.63 s` on `CONFIG:SAVED`
after unplugging from laptop bench testing in `Session 81`) and never received
a `LOG SYNC`, so it has no wall clock at all. Only the evening pull session (84) got one. Everything
about session 83's wall time comes from one anchor:

1. In `IMG_9786.MOV` (iPhone) the guide taps the FASTER paddle three times, twice. The first tap's
   press matches a log event at `ts_ms = 4,973,071` at video time 0.233 s, giving
   `video_t0_ts_ms = 4,972,830`. That match is frame-accurate (about 15-30 ms). All three taps in the
   opening group registered: each inter-tap gap was inside the `460 ms` `2-MTR_SPLIT` `FASTER` tap-latch
   window (`160 + 140 + 160 ms`), so firmware merged them into one record with `duration_ms = 1,273` and
   summed button-down `hold_ms = 583` (`167 + 183 + 233 ms`; a missed Tap 1 could produce at most
   `~416 ms` hold and `~910 ms` duration). Anchoring to the second triple-tap (`ts_ms = 4,976,327` at
   `3.500 s`) agrees within `11 ms`.
2. The iPhone's `creationdate` is `10:29:27 -0700`, whole seconds only. The code assumes the true
   start is `+0.45 s`, so `video_t0_unix_s = ...167.45` and `ts0 = 1798301194.620`
   (`align_slopes.py:185`, `DEC26_VIDEO_SYNC`).

So `ts0` inherits an unknown **fraction of a second (-0.45 to +0.55 s)** from step 2. That does not
matter for `IMG_9786` itself (step 1 is exact for that clip), but it matters for every other clip
(2.3).

### 2.2 (B) GPS alignment

`.slopes` archives (`RawGPS.csv`, `Metadata.xml`) from the skier and guide iPhones give position and
speed at about 3 s spacing (median 3.0 s on Dec 26, not the 0.5 Hz in `data/README.md`). They are used
for run segmentation, turn detection and cue/turn matching. At 3 s resolution GPS cannot validate
anything finer than about a second, so **it cannot check video alignment.**

A coarse check I ran for this document: per-run lag between steering commands and GPS heading rate,
searched over +/-8 s. Every run on Dec 26 came out at 0.0 s (one at -0.5 s) with weak scores
(z about 2). Full-session blind GPS correlation (`estimate_session_ts0`) differs from the `IMG_9786`
triple-tap `ts0` by `+0.48 s` on its default `0.5 s` grid; refining the grid to `0.25 s` removes
`0.31 s` of `1 Hz` linear-interpolation ripple, leaving `+0.17 s` from its `[+0.5 .. dur + 3.0 s]`
boxcar vs. the skier's `+2.0 s` peak turn rate (`< 15 ppm` crystal drift over 4.3 h).

### 2.3 (C) Clip start times

`resolve_video_t0_ts_ms` (`visualize_skier_haptics.py`) delegates Dec 26 Session 83 clips in
`data/video_sync.py` directly to `video_sync.clip_info()` (including `video_sync_overrides.json`), and
falls back to container metadata for unlisted clips:

| clip type | source of start time | resolution / known error |
|---|---|---|
| `IMG_9786.MOV`, `IMG_9777.MOV` | tap-matched (`video_sync.py` / calibrated constant) | +/-15-30 ms |
| `IMG_9788.MOV` | gate-shift frame match against `GX010007.MP4` (`video_sync.py`, section 2.8) | +/-100 ms |
| other iPhone `.MOV` (`IMG_9787.MOV`) | `creationdate` (whole s) `+0.45 s` guess, minus `ts0` | **+/-0.5 s each**, independent per clip |
| GoPro `GX*.MP4` | container `mvhd` creation time (whole s) `+3.261 s` (audio-correlated, section 2.6), minus `ts0` | **+/-0.5 s each** + GoPro clock drift |

The `+2.62 s` GoPro correction was measured once, on `GX010005` (Run 2) against the `IMG_9786` anchor,
and applied to every GoPro clip that day. GoPro's real-time clock and the iPhone's are separate and
unsynchronised; `mvhd` is also truncated to whole seconds, so each clip has its own random 0-1 s error
on top of the calibrated constant.

Resulting `video t = 0` positions on the guide clock (computed from the rules above):

| clip | `video_t0_ts_ms` | basis |
|---|---|---|
| IMG_9786 (sync clip) | 4,972,830 | tap match |
| GX010005 (Run 2) | 4,992,641 | mvhd + 3.261 s (audio cross-correlation) |
| GX010006 (Race 2, Run 4) | **7,994,641** | mvhd + 3.261 s; timecode track says 7,993,656, unresolved (see 2.6) |
| IMG_9787 (Race 3) | 9,384,830 | creationdate + 0.45 s |
| GX010007 (Race 4, Run 6) | 10,444,641 | mvhd + 3.261 s |
| IMG_9788 (Race 4, Run 6) | 10,540,210 | gate-shift match to GX010007 (was 10,539,830 from creationdate + 0.45 s; see 2.8) |

One cross-check exists: the Run 6 `HIGH_G_IMPACT` at `ts_ms = 10,551,506` lands at 11.68 s in
`IMG_9788` (spinout seen at about 11.7 s). The same event predicts 107.5 s in `GX010007`; a coarse
motion-energy scan of its low-res proxy shows activity rising from about 107 s, which is consistent but
does not pin the offset to better than a second. **The GoPro offset has not been verified against a
sharp event.**

### 2.4 The overlay is a reconstruction

`visualize_skier_haptics.py` rebuilds the HUD from the *event* log:

- Each event becomes a cue with `t0 = ts_ms`, `t1 = ts_ms + duration` (`:323` and below).
- `evaluate_haptics_at_ms` (`:953`) re-simulates which motors would be buzzing from the cue type,
  elapsed time since `t0`, and the steering mode (pulse patterns, hold pulsing, crescendo).
- `evaluate_controller_inputs` (`:861`) draws the thumbstick **at a constant x/y (peak or mean) for the
  whole gesture**, then back to centre at `t1`. The real thumb does not move that way.
- Frames are sampled at `sample_hz` into a TSV (`build_movie_frames_tsv`, `:1660`) with evenly spaced
  rows; `_macos_haptic_movie.m` picks a row as `lead + round(relS * sampleHz)` where `relS` is the
  video frame's presentation time (`:1108`).

I checked that arithmetic: row spacing is uniform, the index uses the video's own presentation
timestamps (so variable frame rate is handled), and trim offsets are carried through. **The renderer
does not introduce a rate error.** The derived `Race2_*` files are the same length as the source
(75.9 s vs 75.89 s), so none of them was retimed.

**Replacement (2026-12-26).** `data/render_review_videos.py` now renders every review video straight from the
original clips, using the container's own frame times, with a deliberately simple overlay: each clip's name and
own time on its pane, and in a strip below the guide `ts_ms`, wall time, each clip's sync basis and uncertainty,
chips for what the log says is pressed, a stick circle, and a stick figure with a red dot. All per-clip start times
live in one table, `data/video_sync.py` (corrections go in `data/video_sync_overrides.json`). Audio comes from the
original through `data/mux_audio.swift`. Output goes to `review_videos/` in the day folder. List and run jobs with
`python3 data/render_review_videos.py --list` / `--all`. The old `Race2_*`, `Run2_*`, `Race4_*` and
`*_haptic_overlay` files were made by the older simulation or the untracked tools and should not be trusted for
timing.

Not in the repo (and now superseded): `/tmp/render_thumb_zoom` and `/tmp/render_side_by_side` (compiled, no source found).
The `Race2_*thumb_zoom*`, `Race2_*side_overlay*` and `Race4_*side_by_side*` videos came from them or
from a similar ad hoc step, so their timing logic **cannot be audited.**

---

### 2.5 Frame rates (measured from the container, Dec 26)

| clip | frame rate | frame timing |
|---|---|---|
| GoPro `GX010006.MP4` (and `.LRV`) | 59.94 fps | all 4,549 frames exactly 16.68 ms apart (constant) |
| iPhone `IMG_9786/9787/9788.MOV` | **24 fps** (23.99 average) | 41.67 ms, with about 1% of frames at 43.33 ms (rounding), so effectively constant |

Neither is variable frame rate, so a variable-rate clip does not explain a drift. **The iPhone clips are not
30 fps.** The notes' "frame 7 / 18 / 105 / 129" labels for the `IMG_9786` taps are `time x 30`, not frame numbers
of the 24 fps file (those would be 6-7 / 18 / 84 / 103). The times in the notes are right: a motion-energy
trace of the hand region shows the second tap burst at 3.50 s and the thumb brush at 5.13 s in container time,
and the spacing between the two triple-taps (3.27 s in video, 3.256 s in the log) agrees to about 10 ms.
So the sync anchor stands, but **any tool that converts frames to time with a fixed 30 fps would run 25% fast on
these clips.** The repo renderer uses presentation timestamps and is not affected; the untracked renderers
could not be checked.

## 3. Error budget

| source | size | grows over a run? | status |
|---|---|---|---|
| iPhone creationdate fraction (+0.45 guess) | up to +/-0.5 s per clip | no | known, unfixed |
| GoPro `mvhd` truncation + single-clip +2.62 s | up to +/-0.5 s per clip | no | known, unfixed |
| GoPro vs iPhone clock drift since calibration | likely < 0.1 s per hour **(unverified)** | no | unmeasured |
| `ts_ms` marks loop time, not thumb time | tens of ms | no | known |
| cross-snap averaging (200 ms) delaying gesture start | about 20-30 ms at threshold, longer for speed pushes | no | new in current source |
| guide `millis()` rate error while awake (crystal) | tens of ppm = a few ms over 45 s | negligible | expected |
| light-sleep clock error (RTC slow clock) | 0.1-1% of time asleep **(unverified)**; about 220 s asleep between the sync clip and Race 2, about 500 s before Race 4 | jumps at sleeps, flat while awake | unmeasured |
| HUD reconstruction vs real engine output | unknown | **can be, within a long gesture** | open |
| steering stick drawn at constant x for whole gesture | visual only | **looks like drift** | open |
| undocumented zoom / side-by-side renderers | unknown | unknown | open |

## 4. Reading of the Race 2 symptom

A drift that grows steadily over a 45-75 s awake window needs a clock-rate error of order 1%
(10,000 ppm). A crystal is off by tens of ppm, the light-sleep error stops accumulating once awake, and
the renderer rate checks out. So a pure clock explanation does not fit.

What the Race 2 log does show: between 14 s and 43 s in the clip the guide made **12 steer holds of
1.2-3.7 s each** (full deflection, `peak_x` about 1.0, gaps of 0.1-1.3 s between them), plus a few speed
taps. The HUD draws each hold as a stationary, full stick for its whole length and re-simulates the pulse
pattern from the hold's start. If the thumb in the video actually flicks and relaxes inside a hold, or the
simulated pulse phase differs from the real engine, the mismatch is small at the start of each hold and
large at its end. That makes alignment look bad at the end of every hold, not just later in the run, and
hold length shows no clear trend (1.6-1.9 s early, 1.2-3.7 s later).

So **neither a clock error nor the reconstruction explains a steady growth across the whole run.** Two
explanations are still open: the ad hoc zoom / side-by-side renderer, and a rate difference in how the
GoPro and the guide clocks were related that I could not measure. Section 5 is how to tell them apart.

## 5. How to find out (tests, cheapest first)

1. **Compare renderers on the same clip.** Watch `GX010006_haptic_overlay.mp4` (repo renderer) next to
   `Race2_GoPro_thumb_zoom_with_side_overlay.mp4` (ad hoc). If only the second drifts, the problem is in
   the undocumented tool.
2. **Measure offset at several points in the clip.** In the thumb-zoom video, note the frame where each
   paddle press or stick release happens, at the start, middle and end of Race 2, and compare with
   the logged `ts_ms` (`video t0 = 7,994,000`). A constant offset means anchor error; an offset that
   grows means rate or reconstruction.
3. **Check the event ordering assumption.** Sort by `ts_ms` before building cues (file order is end-of-
   gesture order; see 1.5). Confirm the overlay builder sorts.
4. **Bench rate test.** With the guide awake on USB, record 30 minutes of video of a clock plus
   scripted button taps, then compare. This also measures sleep-clock error if the test includes sleep.

**Tool for tests 2 and 4: `data/timing_review.py`.** It writes a web page per clip that jumps to every
logged press, burns in video and guide time, lets you step frame by frame and press S / E where you see the
press start / end, then reports the median error and the drift in ms per minute, and exports the marks as
CSV. Its side panel shows only what the log says was pressed (no motor simulation). Example:
`python3 data/timing_review.py LOG_DIR --video CLIP.mp4 --t0-ts-ms 7994000 --session 83`. Use the GoPro
`.LRV` proxy (the script links it under an `.mp4` name). The page's video picture has only been checked up to
seeking; I could not confirm frames render in a headless browser. Leave `--fps` unset: it reads the real frame
rate (iPhone clips are 24 fps, not 30; see 2.5).

## 6. Proposed design changes

Firmware (guide):
1. **Audible sync marker.** A short logged chirp (`SYNC` record with its own `ts_ms`) played on the guide
   speaker at boot, every few minutes, and on a double-click of a spare button. Chirps are easy to find
   in video audio (+/-10 ms) and give many anchors per clip, which gives offset **and** rate.
2. **Persist wall time.** Store `syncedEpoch` in NVS/RTC and write `TIME_SYNC` on every boot, so a
   brownout does not erase it. Check whether the StickS3 has a battery-backed RTC **(unverified)**.
3. **Sync twice a day.** Run `make logs-sync` at the start and again at the end; two anchors give a rate.
4. **Log what happened, not what was commanded.** Add a compact `DUTY` record on every change of the
   motor frame sent to the skier, and a downsampled stick trajectory (for example 20 Hz) while the stick is
   deflected. Then the overlay needs no simulation.
5. **Git hash in `BOOT`** (not a hand-bumped number), plus the active input-layer settings (split,
   dead zone, averaging constant).
6. Log skier uptime in heartbeats so guide and skier timelines can be tied together.

Analysis:
1. Replace file-name special cases in `resolve_video_t0_ts_ms` with a per-clip `sync.json`
   (`offset_s`, `rate`, anchors used, uncertainty), written by an alignment tool.
2. Fit `epoch = ts0 + (1 + k) * ts_ms/1000` per session from two or more anchors; report residuals.
3. For GoPro, read the timecode track (the files carry one) or GPMF GPS time **(unverified)** instead of
   `mvhd` plus a hand-picked constant.
4. Bring the thumb-zoom and side-by-side renderers into the repo with tests.
5. Keep the overlay but label it "reconstructed" until item 4 of the firmware list is in.

## 7. Open questions for the owner

- Is "Race 2" the `GX010006` clip (Run 4)? Is the HUD ahead of or behind the thumb, and by how much at
  the start vs the end?
- Which overlay file did you see it in (repo renderer or the thumb-zoom / side-by-side versions)?
- Did the guide ever receive `LOG SYNC` on Dec 26? **Resolved:** No — after morning laptop flashes
  (`Sessions 71–80`, low battery from `Session 70`'s overnight unplugged sleep drain) and a clean power-off
  (`Session 81` at `42%`), `Session 82` was powered on away from the laptop and browned out at `4.63 s` on
  `CONFIG:SAVED`, booting straight into `Session 83` (`BOOT:BROWNOUT`) with no USB serial connection.
- Was the Dec 26 guide running firmware with the cross-snap layer and with averaging? **Resolved** from
  `data/December-26 data/2026-12-25/notes.md`: Dec 26 morning (`07:28–07:55`) flashed `snapCross()` **on**
  (`kCrossYSplit = 0.99f`, `8%` raw deadzone, `7. 1-SIDE` added) with averaging **off** (`SKI_CROSS_AVG_MS = 0`).


### 2.6 GoPro start-time correction (2026-12-27)

The `+2.62 s` GoPro constant was wrong by 0.641 s. `data/audio_sync.py` cross-correlates the audio of `GX010005`
with `IMG_9786` (both recorded the same scene): six 20 s windows between 0 and 300 s agree on
`IMG_9786_t = GX010005_t + 19.8108 s`, spread 4.6 ms, so the two clocks also run at the same rate. The table had
19.170 s. The constant is therefore +3.261 s, and every GoPro start moved by +641 ms.

Human marks of the skier's first visible response to a press (`timing_review.py`, 2026-12-26) said the log was about
1 s late on all GoPro clips. After the +641 ms correction the median residual is about -0.2 s on `GX010005` and
`GX010007` (noise per mark about 0.4 s). They did not support "the skier moves before the cue".
`GX010006` (Race 2) is not resolved: its two marks still lead by about 0.5 s, and its container timecode implies a
start 985 ms earlier than the table (the GoPro timecode differences between clips match the table for the other two).
No iPhone clip overlaps `GX010006`, so it cannot be checked by audio.
The audio check of `GX010007` against `IMG_9788` (29 s long) is too weak to use (corr 0.044).
`data/visualize_skier_haptics.py` now reads Dec 26 clip starts from `data/video_sync.py` (and uses `+3.261 s` as its
fallback for any unlisted Dec 26 GoPro clip), and also suppresses false 2 s `LINK_LOST` siren banners on `< 2,000 ms`
radio glitches.

### 2.7 Independent check: the guide's hard stop in Race 4 (2026-12-27)

At guide ts 10,551,506 the guide log has `HIGH_G_IMPACT` (3.23 g, 389 deg/s). Per the guide, this is **the guide
stopping hard to grab the skier's pole** after the skier hit a gate and spun out. It is not the skier's crash and not
the guide's fall (the guide's fall is the Whistler one, accidental STOP at 13:37:42.7, ts 16,268,050, which no video
covers: the first afternoon GoPro clip starts 13:42:05, the first iPhone clip 13:43:05).

In `GX010007` the camera view tips and the hand holding the controller is thrown up at about 107.0 s (first changed
frame 107.05 s, last normal frame 106.95 s). The corrected GoPro start (10,444,641) predicts 106.87 s; the old start
(10,444,000) predicted 107.51 s, after the guide is already tumbling. So the correction in 2.6 is supported to about
0.13 s by one event.

Not supported: the earlier note that `IMG_9788` at 11.68 s is "the exact frame of the spinout snow cloud". That time was
computed from this guide-stop timestamp. The skier's spinout comes before the stop. To use it for `IMG_9788`, find
the frame where the skier hits the gate and the matching moment in `GX010007`.

### 2.8 `IMG_9788` start time from the skier's gate shift (2026-12-27)

The user marked the first visible shift of the gate the skier hit: `IMG_9788` frame 211 (8.793 s) and, in the GoPro,
`GX010007` frame 6258 (104.404 s; earliest possible 6253, 104.321 s, because the gate is partly hidden by another).
With the corrected GoPro start (10,444,641) this gives `IMG_9788` t0 = 10,540,168 to 10,540,252 ms. Used: 10,540,210 ms,
+/-100 ms. The old creationdate+0.45 s guess (10,539,830) was 380 ms early, inside its stated +/-500 ms.
The same guess rule is still used for `IMG_9787` and may be off by a similar amount.

Second check (user, `GX010007` frame 6468 = 107.91 s): snow starts flying off the guide's skis as the stop begins. The log's
second `HIGH_G_IMPACT` (ts 10,552,639, 2.54 g, 236 deg/s) maps to 108.00 s with the corrected start, 0.09 s after the
visible start. The first record (ts 10,551,506, 3.23 g, 389 deg/s, the hand-with-controller lunge) maps to 106.87 s,
0.09 to 0.19 s before the visible lunge. The two residuals have opposite signs and average about 0 s. With the old start the
records would sit 0.5 to 0.7 s after the visible events.

Correction (user, same clip): the handheld does not enter the GoPro frame until frame 6482 (108.14 s) and is at its lowest
at frame 6512 (108.64 s). The "hand with the controller thrown up" at about 107.2 s described above is therefore not the handheld.
The stop starts at 107.91 s (frame 6468). The second `HIGH_G_IMPACT` (108.00 s corrected) falls 0.09 s after the stop starts and
0.14 s before the handheld enters the frame: a clean match. The first record (106.87 s) sits about 1 s before the stop starts and
0.09 to 0.19 s before a visible view tilt at about 107.0 s whose cause is unidentified, so it is a weaker check.

Update (user, `GX010007`): the arm holding the handheld swings up, peaks at about frame 6443 (107.49 s) and then comes down
(handheld still out of frame). Taken as the swing behind the first `HIGH_G_IMPACT` (106.87 s corrected, 3.23 g, 389 deg/s),
the record falls about 0.6 s before the peak, near the start of the upswing; the first visible change in the frames is
about 107.0 s. The user was fairly but not fully sure this is the same swing ("I think so"). The frame where the swing begins
was not marked, so this record gives no tighter bound than about +/-0.2 s. The 113.88 s record (3.05 g, 553 deg/s) coincides
with the handheld swinging into view (113.75 to 114.0 s) but has no marked frame yet.
