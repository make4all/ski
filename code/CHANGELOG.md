# Ski Guide Controller — Code & Firmware Changelog

Tracks changes to the merged Arduino C++ ESP-NOW firmware (`firmware/`), post-session telemetry/GPS/video analysis tools (`data/`), the legacy M5StickS3 MicroPython BLE controller (`code/*.py`, `code/voice/`), and the skier-side VibraForge Arduino BLE sketches (`code/vibraforge_firmware/`). For CAD enclosure history, see the root `CHANGELOG.md` and `vibraforge-cases/CHANGELOG.md`.

---

## 2026-12-28

### Telemetry, GPS & video analysis suite (`data/`)
- **Slalom race gates vs. free-skiing turn-response analyzer (`data/analyze_race_response.py`, `data/test_analyze_race_response.py`):** Automatically segments timed slalom race windows (`Start Hut -> Finish Scoreboard`) from race-run approach/runout trails and non-race free-skiing runs, computing event-triggered signed turn-rate (`°/s`), cumulative heading change (`°`), and lateral trajectory (`m`) impulse responses relative to `STEER` cue onset, turn autonomy vs. compliance, cue lead-time distributions, joystick hold styles, and turn kinematics (`skier_turn_response_races_vs_other.png`).
- **Haptic HUD movie & camera-overlay fixes (`data/visualize_skier_haptics.py`, `data/_macos_haptic_movie.m`, `data/test_visualize_skier_haptics.py`):**
  - Replaced single-threaded `AVAssetWriter` polling with dual serial dispatch queues (`requestMediaDataWhenReadyOnQueue:`) and native source audio sample-rate/channel matching so long camera overlays never deadlock at the audio/video muxer horizon.
  - Suppressed false `LINK LOST (Skier 2s Watchdog)` siren banners on brief `< 2,000 ms` packet drops (`LINK_LOST` closed by `LINK_UP` before `2 s`) so sub-second radio glitches no longer mask concurrent `STEER` cues.
  - Compacted the side-by-side/overlay HUD card layout without truncating motor waveform labels, and unified Dec 26 clip start times in `resolve_video_t0_ts_ms()` with `data/video_sync.py` (`+3.261 s` audio-calibrated GoPro offset and `10,540,210 ms` `IMG_9788` gate-shift anchor).

---

## 2026-12-27

### Video-to-log alignment & review tools (`data/`, `docs/logging-and-video-alignment.md`)
- **Single-source clip sync & audio cross-correlation (`data/video_sync.py`, `data/audio_sync.py`, `data/extract_audio.swift`):** Measured the GoPro-to-iPhone clock offset directly by cross-correlating `GX010005.MP4` audio against `IMG_9786.MOV` across six `20 s` windows over `300 s` (`+3.261 s`, `4.6 ms` spread, replacing the earlier `+2.620 s` estimate) and anchored `IMG_9788.MOV` (`10,540,210 ms ± 100 ms`) from the skier's gate-hit frame match against `GX010007.MP4`.
- **Frame-stepping timing inspector & direct review renderer (`data/timing_review.py`, `data/render_review_videos.py`, `data/mux_audio.swift`):** Added browser-based frame-by-frame press/response marking (reporting median offset and drift in `ms/min`) and direct container-PTS review video rendering without motor re-simulation.

---

## 2026-12-26

### C++ guide firmware: 60-minute continuous unplugged sleep auto-power-off (`ski_battery.h`, `ski_config.h`, `ski_telemetry.h`, `guide.ino`, `tools/pull_logs.py`)
- **Root-cause diagnosis of Dec 26 pre-ski `BROWNOUT`s (`Sessions 72, 74, 76, 78, 80, 83`):** None occurred during skiing (`Session 83` ran `334.6 min` uninterrupted across all 9 runs). After Dec 25 bench testing, `Session 70` sat on USB for `711 min`, was unplugged without double-clicking power-off, and drained `90% → 0%` (`3068 mV`) over `156.5 min` in Light Sleep (`5 V` Grove boost + JoyStick Hat quiescent draw). Starting Dec 26 morning at `19%–42%` (`3456–3642 mV`) caused 5 cold-boot `POWERON → BROWNOUT` pairs (`S71→72..S79→80`) at `t ≈ 2.6 s` during morning `make flash` uploads (cold-boot 2.4 GHz Wi-Fi RF cal + first `sendMotorFrame()` TX + screen backlight + flash flush) and 1 `4.63 s` brownout (`S82 → S83` at `41% / 3630 mV`) when `CONFIG:SAVED` simultaneously wrote NVS, flushed LittleFS, and played peak-normalized `saved.wav` on the 1 W speaker amp. Across `S12–S84`, `100%` of brownouts occurred at `batt ≤ 42%` (`0/14` at `batt ≥ 62%`).
- **Auto-power-off after extended unplugged sleep (`kSleepAutoPowerOffMs = 3600000`):** Added pure-C++17 `SleepPowerOffTimer` (`ski_battery.h`), counting only while the guide is **asleep, radio suspended, and unplugged** (`!cachedCharging && cachedVbusMv <= 4000`). Any wake activity, Setup/Demo entry, or USB/power-bank `VBUS` presence resets the countdown; unplugging USB or a power bank shutting off while already asleep starts a fresh `60 min` window (well above the `≤ 32.3 min` longest ski-day lunch sleep across Dec 23–26).
- **Silent shutdown & telemetry (`POWER_OFF:AUTO_SLEEP`):** On timeout, refreshes battery `%`/`mV`, logs `RecType::kPowerOff` with `kPowerOffAutoSleep` (`flags = 1`, decoded as `AUTO_SLEEP` vs. `flags = 0` `CLEAN` in `tools/pull_logs.py`), flushes LittleFS, disables Grove `5 V`, releases the `M5PM1` power-button override so single-click power-on works normally, and calls `M5.Power.powerOff()` silently without waking the screen or speaker. Bumped `kLogFwTag` to `20261226` and added `test_sleep_auto_power_off_timer_and_telemetry` (`29/29` host C++ tests passing).

### Pre-ski C++ guide firmware tuning, bench tools & multi-day telemetry/haptic tools (`firmware/`, `data/`)
- **Zero-lag cross-snap & steep `-Y` droop threshold (`ski_config.h`, `ski_plan_engine.h`):** Raised `kCrossYSplit` from `0.75f` to **`0.99f`** (preventing downward thumb droop during gloved hard turns from crossing into `SLOWER`), set **`SKI_CROSS_AVG_MS = 0`** so snapped axis pushes transmit immediately with zero running-average lag, unified telemetry and engine steering deadzone at `kSteerDeadzone = 0.20f`, and tightened `joystick_unwrap.h` rail-hold latch (`|v| >= 85`, `kWrapMaxHold = 2000` / `~10 s`).
- **Live joystick bench tools (`firmware/tools/stick_view.py`, `stick_cal.py`, `Makefile`):** Added `make stick` (live Mac 2D stick/cross-snap visualizer) and `make stick-cal` (7-target guided matching benchmark logging `x` error, `y` margin, and accidental button presses).
- **Sleep ACK handshake, flash safety & WAV header normalization (`guide.ino`, `ski_telemetry.h`, `gen_voice_header.py`, `skier.ino`):** Added `60 ms` sleep-frame retries (`300 ms` fast window, `10 s` `kSleepRadioMaxWaitMs` connected cap, immediate post-`300 ms` suspend when already disconnected) and checked `radio.resume()` rollback (`FLUSH_SLOW`, `RADIO_RESUME_FAIL`, `SLEEP_NO_ACK` fault codes); switched `LittleFS.begin(true)` to `LittleFS.begin(false)` (manual `LOG FORMAT` only); repacked canonical 44-byte PCM WAV headers (stripping `ffmpeg`/`afconvert` `JUNK`/`FLLR` chunks so `M5.Speaker.playWav()` plays all 30 clips reliably); remapped skier ports (`CN1` chest L+R, `CN2` right arm, `CN3` left arm upper+lower, `CN4` spare) with an 8-position power-on self-check sweep.
- **Dual-phone Skier + Guide `.slopes` GPS pairing & effective-command tables (`data/align_slopes.py`, `data/export_clean_tables.py`):** Paired separate Skier and Guide `.slopes` archives (computing live `guide_skier_dist_m` separation and detecting physical ski turns directly on the blind Skier's GPS track on Dec 24 & Dec 26), automatically isolated prior-day LittleFS carryover sessions, fixed blank-battery / GPS-dropout / `m_sub` edge cases, and added `effective_cmd_type` / `effective_cmd_subtype` columns preserving both raw controller inputs and effective signals (such as `STOP` repurposed as `STEER:RIGHT` while right chest was unplugged on Dec 24 `Run 2`).
- **Skier body + front/back controller haptic visualizer (`data/visualize_skier_haptics.py`, `data/_macos_haptic_movie.m`):** Interactive offline HTML player, static multi-panel PNG generator, and macOS CoreGraphics/AVFoundation `.mp4` / ProRes-4444 alpha `.mov` & camera-overlay renderer showing the 5 VibraForge actuators, signal banner, front/back handheld button/thumbstick state, and rolling duty waveforms from any raw or aligned guide log (`29/29` Python unit tests passing).

---

## 2026-12-24

### C++ guide firmware: aligned all 4 chest steering modes with source papers & unlocked full `0–100%` (`d0–d15`) chest range
- **Full 16-step physical amplitude curve on chest (`ski_config.h`, `ski_plan_engine.h`):** Added `pctToDuty()` mapping normalized physical amplitude `[0..1]` directly against VibraForge's hardware `kAmplitudePct[16]` curve up to **`d15` (`100%`)** instead of linearly interpolating duty indices `10..13` (`27–59%`). Stop, Speed, and E-Stop live on the arms, so chest steering now uses full `d0–d15` dynamic range with smooth sub-`d10` fades on the secondary motor. Retired redundant `-Y` droop deadband math in `computeSteer()` now that `snapCross()` snaps `y = 0` inside `|y| <= kCrossYSplit`.
- **Paper 1 — Pascher et al. (CHI EA '23, *HaptiX*, `arXiv:2303.16805` — Option A):** Kept compact ski tap durations (`40/40 ms` = `80 ms` SOA in `RABBIT`; `25/10 ms` = `35 ms` SOA in `RABBIT2`). In `RABBIT` (Variant 1), partial deflections hop `1+1` / `2+2` at uniform `d15` (`150 ms` pause) and full rail pushes (`amount >= 0.85`) fire pure target-side `3` taps. In `RABBIT2` (*Fast rabbit hop*), opposite chest fires at most `1` short lead tap whose amplitude **fades weaker** with deflection (`35%` `d11` → `16%` `d8` → `0%`), while the target chest grows **stronger, denser, and faster** (`1` tap → `1+2` asymmetric double-tap `d14 → d15` → `3` target-only taps `d13 → d14 → d15`, with pause shrinking `160 → 80 ms`).
- **Paper 2 — Israr & Poupyrev (CHI '11, *Tactile Brush* — Option A):** Restored equal pulse durations ($d \in [55..120]\text{ ms}$ velocity-scaled across partial pushes `amount < 0.85`) and dynamic linear onset law $\text{SOA}(d) = \text{round}(0.32 d + 47.3\text{ ms})$ (`65–86 ms`), with `200 Hz` quarter-sine attack/decay envelopes peaking at equal `d15` (`100%`) and constant-energy overlap normalization; full rail pushes (`amount >= 0.85`, `|x| >= 0.88`) fire pure target-side `120 ms` quarter-sine brush swells (`90 ms` rest, zero opposite-side buzz).
- **Left-Arm Speed & Non-Emergency Stop Spatial Split (`SPLIT HI/LO`, `2-MTR SPLIT`, `SPLIT RAMP`, `SPLIT PULSE`, `STOP`):** Split all 4 speed modes by motor position so **Faster** buzzes the **lower arm (`left_arm_2`) ONLY**, **Slower** buzzes the **upper arm (`left_arm`) ONLY**, and **Non-Emergency Stop** pulses **both upper and lower left-arm motors (`left_arm` + `left_arm_2`) together** at `2.5 Hz` (`200 ms ON / 200 ms OFF` × 3 at `d15`, falling back to `left_arm` in 4-motor bench mode). Mode 2 (`2-MTR SPLIT`) delivers pure `d15` positional pulses (`2 × 160 ms` lower arm = Faster, `1 × 320 ms` upper arm = Slower) instead of a 2-motor swipe.
- **Joystick Input Shaping & Cross-Snap (`stick_shaper.h`, `ski_plan_engine.h`):** Reduced `StickConfig::deadZone` from `15%` (`0.15f`) to **`8%` (`0.08f`)** around the boot-calibrated center, and reordered `snapCross()` so raw `(x, y)` is cross-snapped onto the axes **before** the `kCrossAvgMs` running average.
- **Added Step 1 Option 7 — `1-SIDE` (*"Single side pulse"*, `ski_config.h`, `ski_plan_engine.h`, `steer_7.wav`):** Pure single-side chest pulsing (`0` opposite-motor vibration at any deflection) that scales linearly in **both pulse frequency (`2.2 → 10.0 Hz`, `55 ms` taps) and physical intensity (`d10` `27%` → `d15` `100%`)** as the stick moves outward from center.
- **Paper 3 — Seiler et al. (EuroHaptics '20, *Phantom Sensation*):** Restored continuous steady activation (Option 3C; optional `kPhantomBreathing = false` toggle) using true physical constant-energy amplitudes $A_L = A_v\sqrt{1-\beta},\; A_R = A_v\sqrt{\beta}$ across `d0–d15` with a `±15%` sternum center gap ($\beta \in [0..0.35]$ Left, $[0.65..1.0]$ Right) and $A_v \in [0.75..1.0]$.
- **Paper 4 — Eguchi et al. (EuroHaptics '22, *Dynamic Between-Tactor*, `arXiv:2207.07120`):** Restored exact **`1000 ms` (`1 Hz`)** trapezoidal period and **`100 ms`** virtual-angle sweeps across a `60°` tactor span passed through Eguchi's overlapping exponential spatial kernel $y(\theta) = \max(0, 1 - \exp(-(60^\circ - |\theta - d|)/15))$ (`d0–d15`, starting phase on the target tactor), with steady continuous `d15` on on-tactor pushes (`amount >= 0.92`). Updated host C++ tests (`25/25` passing).

---

## 2026-12-23

### C++ guide & skier firmware: pulsed right-arm E-Stop, brownout-safe Fall/Link-Loss siren, and Moving-Only Fall Gate
- **Distinct rapid-pulsed E-Stop (`ski_config.h`, `ski_plan_engine.h`):** Right-arm E-Stop (or both arms in `2-ARM`) now fires a sharp **`110 ms ON / 50 ms OFF` (`6.25 Hz`, `d15`)** rapid pulse instead of a flat continuous buzz — cutting through snow vibration and skin adaptation while staying clearly distinct from slower `2.5 Hz` left-arm Stop and full-body Fall/Link-Loss alarms.
- **Brownout-safe alternating 3-motor Emergency Siren (`ski_config.h`, `guide.ino`, `skier.ino`):** Replaced simultaneous all-5-motors `d15` blasts (which coincided with 3 of 4 `SKIER_REBOOT` brownouts in 2026-12-23 logs) with `applyEmergencySiren()` — alternating **Chest L+R + Right Arm** ↔ **Left Arm 1+2 + Right Arm** at `2.5 Hz` (`160 ms ON / 40 ms OFF`, `d15`, max 3 motors simultaneously) for Guide Fall (5 s), Demo Fall, and Skier Link-Loss Watchdog (2 s).
- **Moving-Only Fall Gate (`ski_falls.h`, `guide.ino`):** Requires `>= 1.5 s` of sustained pre-drop skiing IMU motion in the `-3.5 s .. -0.5 s` window before a drop (excluding the drop itself) so dropping the handheld on its strap while stopped is ignored; clicking Stop immediately cancels an active fall alarm. Updated host unit tests (`20/20` passing).

### C++ guide firmware: 2-minute Auto-Sleep with full Wi-Fi shutdown + Light Sleep (battery & bug fixes)
- **Root-cause fixes from 2026-12-23 ski logs:**
  - Fixed the 200 Hz `SLEEP PROMPT` speaker/flash storm when disconnected (`18,141` events in logs, heating StickS3 to `68.5 °C`).
  - Fixed the instant-wake bug (`45–65 ms` sleep durations) by ignoring buttons still held from entering sleep until released.
- **Auto-Sleep (`ski_config.h`, `ski_plan_engine.h`, `ski_link.h/.cpp`, `guide.ino`):**
  - Automatically puts guide + skier to sleep after **`2 min` idle** when connected (`kSleepTimeoutMs = 120000`) or **`3 min` idle** when disconnected (`kSleepDisconnectedTimeoutMs = 180000`).
  - Once the skier ACKs sleep (or after `300 ms`), the guide calls `radio.suspend()` (`esp_wifi_stop()` — drops ~100 mA Wi-Fi RX to 0 mA), powers down the speaker codec (`M5.Speaker.end()`), and enters **ESP32-S3 Light Sleep** (`50 ms` hops when unplugged; skipped while USB VBUS is present so `make logs-pull` works seamlessly).
  - Any joystick move or button press (including side `BtnB`) immediately resumes Wi-Fi (`~30 ms`) with a 1.5 s reconnect warble grace window and wakes the sealed skier unit on the first packet (no skier reflash required).

### C++ guide firmware: added `RABBIT2` (Step 1 option 6) and tuned other steering modes faster & lighter
- Kept original **`RABBIT`** (`40 ms ON / 40 ms OFF`, `80 ms` SOA, `d14–15`) intact as Step 1 Option 1.
- Added **`RABBIT2`** (*"Fast rabbit hop"*, `steer_6.wav`) as Step 1 Option 6 (`kNumSteerModes = 6`): shorter **`25 ms ON / 10 ms OFF` (`35 ms` SOA)**, **`90–170 ms`** pause, and gentler **`d11` (35%, calm) / `d13` (59%, urgent)** for cross-chest saltation/merging A/B testing on snow.
- Tuned the other Step 1 steering modes faster and slightly lighter to match (`d13` ceiling while keeping Stop / E-Stop / Alarms at full `d15`): **`SWIPE`** (`50 ms` lead / `40 ms` SOA / `60 ms` land, `70–160 ms` rest, `d11–13`), **`2-ARM`** (`d13` steering, `d15` E-Stop), **`PHANTOM`** (`d10–13`), and **`DYN-PAN`** (`600 ms` / `~1.67 Hz` cycle, `60 ms` crossfade ramp, `d10–13`). Updated telemetry decoder (`pull_logs.py`) and host unit tests (`20/20` passing).

---

## 2026-12-21

### C++ guide firmware: on-device all-day telemetry logging (`ski_telemetry.h`, `guide.ino`, `tools/pull_logs.py`)
- **LittleFS binary logger (`1.5 MB` partition, 24-byte packed records, ~56k capacity):** captures every command (steering L/R duration + peak/mean `x`/`y`, Faster/Slower + simultaneous-steer flag, Stop, E-Stop start/end + source, Connection Check, Sleep/Wake, Setup changes/saves, Demo), radio & skier health (link drops/durations, RSSI/RTT, delivery %, automatic skier-reboot detection from `skier.uptime_ms`), battery/thermal health (`%`, `mV`, charging, die `°C`, max loop pass `µs`), hardware faults, and passive 20 Hz IMU motion peaks + `> 2.5 g` impacts (even when `Fall Mode = OFF`).
- **Real-time safe + 90% IMU cutoff:** 192-record RAM ring buffer flushes only when idle (never during an active motor/E-Stop command), plus on Sleep, Setup Save, and right before `pwrbtn::powerOff()`. At `>= 90%` flash full, passive IMU logging stops automatically (screen badge `LOG XX%` turns yellow) while commands, radio events, and heartbeats continue logging up to `96%`.
- **Evening download & Slopes timestamps:** added `make logs-sync`, `make logs-info`, `make logs-pull` (CRC32-verified Base64 dump → `events.csv`, `heartbeats.csv` with ISO-8601 `wall_time` + `unix_s`, and auto-generated `summary.md`), and `make logs-clear`. Added 2 new host unit test suites (`19/19` passing).

---

## 2026-12-15

### C++ firmware: guide power-button sounds
- Boot tune, power-off tune (firmware takes over the M5PM1 double-click, `kPowerButtonSounds`), and warning beeps while the power button is held. On/off instructions added to the README and cheat sheet. Compiles; not yet tested on hardware.

- Single-click reset is disabled while the firmware is running, so a bumped power button can't reboot the guide mid-run. It is restored during a long hold (program mode), before power-off, and if `loop()` hangs for 3 s.

### C++ firmware: guide can silence the link-lost siren
- Double-click the front M5 button while disconnected. Stays silent through brief reconnects and re-arms once the link has been up for 10 s. Stick-fault and fall alarms are not affected. Host tested; not yet tested on hardware.

### C++ firmware: E-Stop minimum 1 s buzz
- `kEmergencyHoldMs = 1000`: a click buzzes for 1 s, a longer hold buzzes until release. Fixed `clearActiveCues()` cancelling this timer, which made any non-zero value a no-op. Host tests updated. Not yet tested on hardware.

### C++ firmware: LATCH 5S disabled, learning walkthrough, skier wake fix
- **`LATCH 5S` disabled** (`kNumEstopModes = 2`): Setup offers only the two momentary E-Stop modes; a stale saved or configured 3 falls back to mode 1. Latch code stays in place but unreachable.
- **Learning walkthrough** (`ski_demo.h`, `guide.ino`): play all 12 skier cues in order. Start: hold the front M5 button at guide power-on, or hold skier `BOOT` 5 s (guide must have been idle 10 s). In the demo skier `BOOT` tap = next, hold 1.5 s = exit, and any guide control exits. Ends without a restart. Skier sleep/wake now fires on `BOOT` release (hold 1.5-5 s) so the 5 s demo hold never sleeps first. Described as "Page 2" of the Quick Start in `firmware/README.md`.
- **Skier wake fix** (`skier.ino`): on link recovery, if the guide is awake and the skier is still asleep, the skier wakes with the wake cue (previously it stayed asleep, alarms suppressed, until the first motor command).
- Corrected stale "500 ms" link-timeout comments to 350 ms.

### Added Phantom Pan & Dynamic Between-Tactor Steering Modes (Step 1 Options 4 & 5)
- Expanded Step 1 (Steering Style) in `plans.py`, `config.py`, `main.py`, and `screen.py` from 3 to **5 selectable options** so all four major chest directional illusions (plus `2-ARM`) can be A/B tested on the shirt:
  - **4. `PHANTOM` (*"Phantom pan"* — Seiler et al., EuroHaptics 2020, `10.1007/978-3-030-58147-3_42`):** Simultaneous `chest_left` + `chest_right` vibration using constant-energy power-law weights ($\sqrt{1-u}, \sqrt{u}$) mapped into VibraForge's perceptible `d10–d15` band (`0` at hard opposite turn) so perceived intensity stays uniform across the midpoint without dropping into the dead `d1–d8` range.
  - **5. `DYN-PAN` (*"Dynamic pan"* — Eguchi et al., EuroHaptics 2022, `arXiv:2207.07120`):** On-tactor solid `d15` at hard left/right; between-tactor angles use a `1 Hz` (`DYN_PAN_PERIOD_MS = 1000`) trapezoidal local-motion perturbation with `100 ms` (`DYN_PAN_RAMP_MS = 100`) power-law crossfade ramps, dwelling longer on the target side proportional to inverse distance.
- Generated matching 16 kHz mono spoken prompts (`code/voice/steer_4.wav`, `code/voice/steer_5.wav`) and added unit tests (`test_steer4_phantom_power_law_pan`, `test_steer5_dynamic_between_tactor_pan`; **50/50 tests passing**).
- **Removed Emergency Stop latching (`EMERGENCY_HOLD_MS = 0`):** E-Stop now buzzes only while the E-Stop trigger is held (or while a joystick fault persists) and stops immediately on release instead of latching for 1 second.

---

## 2026-12-15

### Ported `PHANTOM`, `DYN-PAN` Steering & Momentary E-Stop to ESP-NOW `firmware/`
- **Two new chest steering styles in `SkiControl` + `guide.ino` (Setup Step 1 now 1..5):**
  - **`PHANTOM` (mode 4, `steer_4.wav` *"Phantom pan"*):** Seiler et al. (EuroHaptics 2020) steady simultaneous power-law balance (`sqrt(1-u)`, `sqrt(u)`) mapped into perceptible `d10–15` (pure `d15` at hard L/R).
  - **`DYN-PAN` (mode 5, `steer_5.wav` *"Dynamic pan"*):** Eguchi et al. (EuroHaptics 2022) `1 Hz` trapezoidal perturbation with `100 ms` power-law crossfade ramps between chest motors, dwelling longer on the target side (solid `d15` at hard L/R).
- **Momentary default E-Stop (`kEmergencyHoldMs = 0`):** Step 3 modes 1 (`BOTH BK: ON`) and 2 (`BOTH BK: OFF`) now act momentarily (active while E-Stop button / Both Back / sustained stick fault is active, stopping immediately on release with no 1 s hold); Step 3 mode 3 (`LATCH 5S`) remains available as the opt-in Bingjian 5 s latched E-Stop.
- Regenerated `firmware/guide/voice_clips.h` (28 clips, 848.4 KiB) and expanded `firmware/tests/host/test_ski_control.cpp` to 14 test suites.
- **Thermal & battery optimizations (`guide.ino`, `skier.ino`, `SkiLink`):** Dropped CPU clock from `240 MHz` to `80 MHz` (`setCpuFrequencyMhz(80)`), replaced busy-spinning `loop()` with FreeRTOS-yielding `delay(2)` (`delay(25)` / `delay(20)` in Sleep), slowed idle all-motors-off TX from `50 Hz` to `20 Hz` (`50 ms`, still `0 ms` immediate on any input/change), enabled `WIFI_PS_MIN_MODEM` during opt-in Sleep Mode (`Link::setLowPower`), and added `temp=%.1fC` (`temperatureRead()`) to `STATS`.

---

## 2026-12-14

### Merged Arduino C++ ESP-NOW Firmware (`firmware/`) + Parking-Sensor Pulse Speed Mode
- **Moved off BLE to ESP-NOW (`firmware/`):** Merged Bingjian's [`huangbj16/ski_guide`](https://github.com/huangbj16/ski_guide) (`SkiLink` ESP-NOW 100 m / ~3 ms RTT radio, `GuideInputs` with JoyStick Hat `unwrap()` int8 wrap-around fix + boot centring + Dual Button 300 µs open-wire unplug check, and `t01`–`t06` bench tests) with our full multi-mode ski control architecture (`firmware/libraries/SkiControl/`, `firmware/guide/guide.ino`, `firmware/skier/skier.ino`). Legacy MicroPython BLE code remains in `code/` as backup.
- **New Speed Mode 4 — `1-MTR PULSE` (Parking-Sensor Accelerando / Ritardando):**
  - Added Step 4 choice #4 (`1-MTR PULSE`, spoken `speed_4.wav`: *"One motor, pulse rate"*) on `left_arm` at crisp `d15` (`170 Hz` resonant carrier):
    - **Faster (Blue):** 5 × `50 ms` taps with shrinking OFF gaps (`180 → 125 → 80 → 45 ms`, 4 Hz → 10.5 Hz accelerando; 2× on tap, repeats while held).
    - **Slower (Red):** 5 × `50 ms` taps with widening OFF gaps (`45 → 80 → 125 → 180 ms`, 10.5 Hz → 4 Hz ritardando; 1× on tap, repeats while held).
  - Unmistakably distinct from the steady `200 ms` ON/OFF Non-Emergency Stop pulse on `left_arm`.
- **Optional Bingjian Latched E-Stop (`Step 3 = LATCH 5S`):**
  - Expanded Step 3 (`E-STOP`) to 3 choices: `1S + BOTH BK` (default), `1S NO BK`, and `LATCH 5S` (spoken `back_estop_3.wav`). In `LATCH 5S`, E-Stop or `350 ms` link loss fires a 5 s all-motors alarm and latches both units across reboots until the guide holds the chosen Stop button for `1 s` (refused while link down or E-Stop held), triggering a 450 ms chest double-tap all-clear.
  - **Skier alarm silence (`BOOT` button):** Pressing `BOOT` (`GPIO 0`) on the skier's control unit immediately silences the 5 s buzz (notifying the guide via `kStatusAlarmSilenced` so the screen switches `E-STOP 5S` → `LATCHED`), while keeping the E-Stop latch active until the guide resets. Documented in `firmware/README.md`.
- **Hardware Safety Fixes & XIAO Improvements:**
  - Verified Dual Button mapping (`G9` yellow = Red/Slower, `G10` white = Blue/Faster; `kDualBtnSwap` toggle in `ski_config.h`).
  - Lowered default StickS3 speaker volume to `180` (~70%, below M5's 75% battery brownout limit).
  - Embedded all 26 spoken WAV clips directly into StickS3 Flash (`firmware/guide/voice_clips.h` via `firmware/tools/gen_voice_header.py`).
  - XIAO skier LED now blinks at `2 Hz` when disconnected, holds steady ON when linked, and turns OFF while sleeping; supports both 5-motor default wiring and 4-motor 1-per-port (`SKI_WIRING_4MOTOR_PER_CHAIN`).
  - Bumped skier→guide `StatusFrame` rate (`kStatusPeriodMs`) from `200 ms` (5 Hz) to `50 ms` (~16.7–20 Hz) and tightened `kLinkTimeoutMs` to `350 ms` (~6–7× status-packet drop margin, faster dropout detection for racers; default E-Stop mode remains non-latched `1S + BOTH BK`).
  - Guide disconnect audio now plays the full 2 s alternating siren on link loss, followed by repeating `180 ms` warbles (`3400/2600 Hz`) every `500 ms` for as long as the link remains disconnected.
  - Fixed unsigned `now - rx_ms` wrap-around race (`ski::elapsedMs()` signed subtraction) in `guide.ino`, `skier.ino`, and `t04`/`t06` bench tests so an ESP-NOW callback timestamp 1 ms ahead of `loop()`'s `now` can never underflow and trigger a false link-loss alarm.
  - Switched ESP-NOW `kChannel` from `1` to `11` (less crowded than default ch 1 around resort Wi-Fi), added `Serial.setTxTimeoutMs(0)` to `skier.ino` (prevents power-bank USB-CDC stalls), git-ignored `firmware/guide/voice_clips.h` (4 MB, auto-generated by `make compile`/`make flash`), and added `5 s` boot-time open-discovery fallback (`Link::clearPeer()`) so spare StickS3/XIAO swaps work on the mountain without a laptop while still locking to the peer once connected.
  - Kept on-wire motor duties at `0` during non-latched `LINK LOST!` (no spurious 5 ms `d15` spike over ESP-NOW on a return-path hiccup; skier's own `350 ms` watchdog handles skier buzz), paused TX during `BtnB` fake-disconnect to test the real skier watchdog end-to-end, and added 2-packet reconnect hysteresis on the guide (keeping the 2 s link-lost siren unchanged).
- **Skier loop watchdog (`firmware/skier/skier.ino`):** always-on `5 s` task watchdog (`kSkierWatchdogTimeoutS` in `ski_config.h`, independent of the guide's `kWatchdogEnabled`). A hung skier loop would otherwise leave motors buzzing and could never raise the link-loss alarm; it now reboots itself (motors off, then the power-on sweep) and prints `Reset reason:` on boot, flagging `WATCHDOG REBOOT` / `PANIC REBOOT`. Compiles clean for XIAO ESP32-S3; not yet flashed or bench-tested. The guide's watchdog is still **off by default**: set `kWatchdogEnabled = true` before ski day.
- **Native Mac C++ Unit Tests (`make -C firmware test`):** 12 comprehensive `clang++ -std=c++17 -Wall -Wextra -Werror` test suites verifying `MotorFrame` protocol, HaptiX `RABBIT`/`SWIPE`/`2-ARM`, all 4 speed modes (including exact accelerando/ritardando gap timings), `LATCH 5S` + `STOP-7` reset refusal, opt-in sleep sync, 5-step setup, fall detectors, battery monitor, and `uint32_t` rollover.

---

## 2026-12-12

### 5-Step Spoken Setup Mode, Elbow↔Wrist Speed Cue & Fixed Back Triggers
- **Fixed Back Triggers (all chest-steering modes):** Back Top (Blue, `GPIO 9`) is always **Faster**, Back Bottom (Red, `GPIO 10`) is always **Slower**; **Non-Emergency Stop** pulses **ONE left-arm motor only (`left_arm`, `addr 0`)** at `d15` (`200 ms` on/off, **3 crisp pulses on tap** via `STOP_HOLD_MS = 1050`, or continues while held; cancelled immediately by Faster, E-Stop, or double-click Check/Sleep).
- **3-Option Left-Arm Speed Cue (`DEFAULT_SPEED_MODE` / Step 4 — works across ALL steering modes including `2-ARM`):** Updated active 5-motor wiring to **2 chest (`chest_left`, `chest_right`), 2 left arm (`left_arm` elbow `addr 0`, `left_arm_2` wrist `addr 1`), and 1 right arm (`right_arm` `addr 0`)** in `config.py` and `SKI_MOTORS[]` in both `.ino` sketches (removed `right_arm_2`; 5 motors = 15 bytes per BLE write).
  - `1-MTR HI/LO` (`speed_mode=1`): solid `d10` (`27%`) Faster / solid `d15` (`100%`) Slower on `left_arm`.
  - `2-MTR SWIPE` (`speed_mode=2`): overlapping apparent-motion swipe (`80 ms` lead, `73 ms` SOA, `90 ms` land, independent timer so steering works simultaneously): **Faster** = **elbow → wrist** crescendo (`d11` 35% → `d15` 100%), **Slower** = **wrist → elbow** decrescendo (`d15` 100% → `d11` 35%).
  - `1-MTR RAMP` (`speed_mode=3`): fast 16-level intensity sweep on `left_arm` (`SPEED_RAMP_STEP_MS = 30`, `SPEED_RAMP_REST_MS = 120`, `600 ms` cycle): **Faster** = `d0 → d15` crescendo, **Slower** = `d15 → d0` decrescendo.
  - **Tap-to-complete speed cues:** On a quick tap, **Faster (Blue) plays twice** (`2×` ramp `1080 ms`, `2×` swipe `466 ms`, or `2×` weak `200 ms` pulses `520 ms`) and **Slower (Red) plays once** (`1×` ramp `480 ms`, `1×` swipe `163 ms`, or `1×` `400 ms` buzz) without holding the button; holding repeats continuously; interrupted immediately by opposite speed, Stop, E-Stop, double-click, or a fresh Turn Left flick in `2-ARM`.
- **Unified `2-ARM` Steering Mode (`steer_mode=3`):** Joystick Left/Right only (Up/Down ignored so pushing Up never mimics E-Stop); Left = solid `d15` on left wrist (`left_arm_2` in `2-MTR SWIPE`, or `left_arm` in 1-motor speed modes); Right = solid `d15` on `right_arm`; E-Stop = BOTH arms (`left_arm` + `left_arm_2` + `right_arm`); Faster, Slower, and 3-pulse Non-Emergency Stop work identically to chest modes.
- **Stop / E-Stop / Check-Sleep Pairing (Steps 2 & 3):**
  - Choose `STICK CLK` (Stick Click = Stop, `2×` Stick Click = Check/Sleep, Front `M5` = instant 1 s E-Stop) or `FRONT M5` (Front `M5` = Stop, `2×` Front `M5` = Check/Sleep, Stick Click = instant 1 s E-Stop).
  - Independent toggle for **Both Back Buttons E-Stop** (`ON` by default: Blue+Red squeeze also fires 1 s E-Stop; `OFF`: Red/Slower wins safely).
- **Skier VibraForge `BOOT` Button (`GPIO 0`), Two-Way BLE `NOTIFY` & Sleep Confirmation (both `.ino` sketches + `device.py` + `main.py` + `plans.py`):**
  - Added `BLE2902` + `PROPERTY_NOTIFY` on both skier sketches and non-blocking CCCD subscription (`_STATE_DISCOVER_DESC` → `_STATE_ENABLE_NOTIFY`, backwards-compatible with stock firmware) in `device.py`.
  - **Power-on & Skier Self-Check:** VibraForge runs a 5-motor startup sweep on power-on, and **short-pressing `BOOT` (`GPIO 0`)** runs the 5-motor self-check sweep anytime (+ crisp left+right arm double-tap at the end if BLE-linked; cancelled immediately by any active guide command, unaffected by idle all-off keepalives).
  - **Skier Sleep / Wake Toggle & Confirmation Feel:** **Long-pressing `BOOT` (`1.5 s`)** toggles Sleep/Wake (with `40 ms` release debounce) and notifies the guide's StickS3 (`0x02` Sleep / `0x03` Wake) so both sides stay in sync (`b-boo` / wake tick on guide). Entering sleep from **either** skier or guide plays **`left_arm` strong (`d15`) → medium (`d13`) → weak (`d10`) × 1** (`540 ms`); skier-initiated wake plays rising `d10 → d15`. While asleep (whether guide- or skier-initiated), the StickS3 periodically re-sends `0xFF 0xFE 0x00` (`SLEEP_RESEND_MS = 1500`) so chairlift BLE reconnects stay asleep silently (suppressing the connected chime while asleep). Guide-initiated wake immediately sends **`WAKE_COMMAND` (`0xFF 0xFD 0x00`)** to turn the skier LED green and re-arm the disconnect failsafe before the first turn.
- **Guide StickS3 Low-Battery Alert (Both Sides):** Below `20%` (every `60 s`) / `10%` (every `20 s`) while idle, the StickS3 plays **3 descending tones + spoken `"Battery low."` (`code/voice/battery_low.wav`)** AND buzzes the skier's `left_arm` **`strong (d15) → medium (d13) → weak (d10)` × 3** (`1940 ms`, immediately cancelled by any active command).
- **Spoken + Visual 5-Step Setup Mode (`code/voice/`, 24 WAVs including `battery_low.wav`):**
  - Single short-press of side button `BtnB` (protected inside case) enters Setup Mode; motors are forced OFF; pressing `BtnB` again from any step immediately saves all 5 settings to NVS (`steer`, `stopbtn`, `bkestop`, `speed`, `fall`), applies Fall Detection live without rebooting, and speaks `"Saved."`.
  - 4-way joystick D-pad navigation: **Left / Right** switches tabs (`Steer ↔ Stop ↔ Back E-Stop ↔ Speed ↔ Fall`, wrapping around); **Up / Down** (or `M5`) cycles choices and speaks each option aloud via `Speaker.playWavFile()` (with chirp fallback if `/flash/voice/` is absent). Auto-cancels without saving after `20 s` idle.
  - Added `SETUP_LOCKED = False` in `config.py` (set `True` to lock out on ski day).

### HaptiX Directional Cues (`arXiv:2303.16805`) & 50 Hz Loop Tuning
- Replaced static amplitude steering (`PULSE-LR`, `FULL15-LR`, `2D-PAN`, `4D-PAN`) after bench testing showed low duties (`d1–d8`) are imperceptible and steady dual-motor amplitude balance blurs on skin.
- Implemented two spatio-temporal illusions in `plans.py` at crisp **`d14–d15`** (`77%–100%`), plus `2-ARM` minimal fallback:
  - **`RABBIT` (Cutaneous Rabbit / Sensory Saltation):** 3 rapid `40 ms` taps (`40 ms` gap, `80 ms` SOA; `100–220 ms` inter-phrase pause) hopping across chest motors (`L-L-R → L-R-R → R-R-R`); outer/forward push increases cadence.
  - **`SWIPE` (Apparent Vibrotactile Motion):** overlapping `L→R` / `R→L` sweep using Israr & Poupyrev's *Tactile Brush* optimal SOA (`80 ms` lead, `73 ms` SOA, `90 ms` land; `90–220 ms` rest).
- Bumped `UPDATES_PER_SECOND` from `30` → **`50 Hz`** (`20 ms`/tick) and exposed all 9 Rabbit/Swipe timing knobs in `config.py`.

### Hardware Bench Debugging & Safety Hardening
- **MicroPython `math.hypot` crash fix:** Replaced `math.hypot()` (absent in UIFlow2 MicroPython v2.4.8) with `math.sqrt()`, which had caused a connect→crash→reboot loop (`P1 NO LINK` + QT Py 2 s buzz). Added `sys.print_exception(e)` to `main.py`'s crash handler.
- **BLE GATT discovery & write reliability (`device.py`):** Removed `gattc_exchange_mtu()` call that raced NimBLE `gattc_discover_services()` with `EBUSY`; added 18-byte 3-byte-aligned chunking, `_IRQ_GATTC_WRITE_DONE` status checks with immediate resend on failure, and quantized duty diffing (`diff_motor_duties`) to prevent analog-jitter BLE spam.
- **Crash, hang & fault protection:**
  - `main.py`: `try/except Exception:` sends all-off and calls `machine.reset()` (leaving `KeyboardInterrupt` uncaught for `mpremote`), plus optional `machine.WDT` (`WATCHDOG_ENABLED = False` for bench testing; **set `True` before skiing**).
  - `plans.py`: `300 ms` debounced Joystick HAT I2C fault decoupled from BLE `LINK LOST!`, triggering 1 s skier E-Stop + 2 s loud guide siren; pressing/moving any control while still disconnected replays the 2 s guide-only disconnect siren (2 s cooldown, zero motor buzz); wrap-safe `ticks_diff`/`ticks_add`.
  - **Opt-in Sleep Mode:** Never auto-sleeps mid-run; after `3 min` idle plays a 3-note chime with a `10 s` confirmation window; confirmed sleep sends `0xFF 0xFE 0x00` (`SLEEP_COMMAND`, safe for stock VibraForge firmware) so skier Control Unit suppresses false chairlift/lodge disconnect alarms.
- **Skier Arduino sketches (`BLE_peripheral_QTPyS3_ski.ino` & `BLE_peripheral_XIAOESP32S3_ski.ino`):**
  - Added `2.5 s` BLE supervision timeout (`updateConnParams(..., 6, 12, 0, 250)`), `2.0 s` stale-command watchdog (Option B: fires one 2 s all-motors alert then stops if writes stall while vibrating), `0xFF 0xFE 0x00` silent sleep (dim blue LED), `onConnect()` cleanup of active disconnect buzz/LED, and chain `0..3` bounds checking.
- **Added IMU Fall Detection (`falls.py`) & Low-Battery Monitor (`battery.py`):** Opt-in BMI270 guide fall detectors (`docs/fall-detection.md`) and smoothed StickS3 battery warning chirps.
- **Audio-first UI & Power Saving:** Auto-off StickS3 screen after `10 s` (`SCREEN_ALWAYS_ON = False`); built-in `1 W` speaker (`2.6–3.4 kHz` resonance) used for all status/alarm cues.
- **Unit Tests (`code/tests/`):** 48 automated laptop unit tests covering `plans.py`, `vibraforge.py`, `signals.py`, `falls.py`, and `battery.py` (`python3 -m unittest discover -v -s code/tests`).
- **Docs:** Added printable foldable pocket reference card (`docs/ski_plans_cheatsheet.pdf` & `.png`) and flashing guide (`code/vibraforge_firmware/README.md`).

---

## Pre-Snow Checklist (Before Dec 21)
- [ ] Flip `WATCHDOG_ENABLED = True` in `code/config.py` and re-copy to StickS3 *(legacy MicroPython/BLE firmware only)*.
- [ ] **C++ ESP-NOW firmware:** set `kWatchdogEnabled = true` in `firmware/libraries/SkiControl/src/ski_config.h` and reflash `guide`; reflash `skier` once to pick up its always-on watchdog (see `firmware/README.md` Pre-Snow Checklist).
- [ ] Once Steering / Buttons / Speed / Fall choices are finalized on snow, optionally set `SETUP_LOCKED = True` in `code/config.py`.
- [ ] Re-flash `BLE_peripheral_QTPyS3_ski.ino` (or `BLE_peripheral_XIAOESP32S3_ski.ino` when Seeed XIAO arrives) so `SKI_MOTORS[]` includes `left_arm_2` (`{1, 1}`).
- [ ] Charge all power banks to 100%; on Anker banks, **double-press the power button** (green LED/dot) to enable **Trickle-Charge mode**, and **re-enable every ~2 hours** (Anker auto-exits trickle mode after 2 hrs). Bench-test 5 min idle to confirm your bank doesn't auto-sleep.
