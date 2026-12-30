# Merged Ski Guide Firmware (M5StickS3 + Seeed XIAO ESP32S3 + ESP-NOW)

This folder merges [`huangbj16/ski_guide`](https://github.com/huangbj16/ski_guide) (ESP-NOW 100 m radio, JoyStick Hat wrap-around fix, Dual Button open-wire check, `t01`–`t06` bench tests) with our full multi-mode ski control system (5-Step Spoken Setup Mode, HaptiX steering, 4 left-arm speed modes including **Accelerando/Ritardando** parking-sensor pulses, bidirectional opt-in Sleep, IMU fall detection, low-battery warnings, and 5-motor wiring).

The previous MicroPython BLE implementation remains untouched in [`../code/`](../code/) as a backup.

- **Hardware Assembly & Waterproofing (`v22`–`v25` Guide Case, `v05` Waterproof Guide Case, `v14`–`v17` VibraForge Cases & `v5` VCA Pods):** [`../cases/ASSEMBLY.md`](../cases/ASSEMBLY.md), [`../cases/waterproof-guide-case/ASSEMBLY.md`](../cases/waterproof-guide-case/ASSEMBLY.md), [`../cases/vca-pod/HANDOFF.md`](../cases/vca-pod/HANDOFF.md) & [`../docs/shirt-mounting-guide.md`](../docs/shirt-mounting-guide.md)
- **Printable 2-Page Pocket Cheat Sheets (pick the one matching your Setup Step 2 Stop configuration):**
  - **Stick-Click Stop (Default — `STICK CLK`):** [`../docs/cheatsheet/ski_cheatsheet_stick_click_stop.pdf`](../docs/cheatsheet/ski_cheatsheet_stick_click_stop.pdf)
  - **Front-M5 Stop (`FRONT M5`):** [`../docs/cheatsheet/ski_cheatsheet_front_m5_stop.pdf`](../docs/cheatsheet/ski_cheatsheet_front_m5_stop.pdf)

---

## Hardware & Wiring

### Guide Unit (M5StickS3)
- **JoyStick Hat (U073)** on the Hat2-Bus (`SDA G8`, `SCL G0`, I2C `0x38`). **Fit only while StickS3 is OFF** (double-click power button); the 8 pins sit in the `GND .. 5V_IN` row with the joystick on the screen side.
- **Unit Dual Button (U025)** on the Grove port: **Yellow (`G9`) = Red (Slower)**, **White (`G10`) = Blue (Faster)** *(verified in `t03`; set `kDualBtnSwap = true` in [`libraries/SkiControl/src/ski_config.h`](libraries/SkiControl/src/ski_config.h) if mounted inverted)*.

### Skier Unit (VibraForge Control Unit + Seeed XIAO ESP32S3)
> **Attach the XIAO's external u.FL 2.4 GHz antenna before powering on!** Power the Control Unit from a USB-C power bank via the PCB's **top-right USB-C port** (never plug both USB-C ports at once).

Default 5-motor layout (`SKI_WIRING_4MOTOR_PER_CHAIN = 0` in [`ski_config.h`](libraries/SkiControl/src/ski_config.h); hold the Control Unit face-up with **`USB1` power USB-C at top-right**):
- **CN1 (`•`, left-top, `D0` / `GPIO 1`, chain 0):** `chest_left` (`addr 0`) → `chest_right` (`addr 1`)
- **CN2 (`••`, left-bottom, `D1` / `GPIO 2`, chain 1):** `right_arm` (`addr 0`)
- **CN3 (`•••`, right-bottom, `D2` / `GPIO 3`, chain 2):** `left_arm` upper/elbow (`addr 0`, Slower) → `left_arm_2` lower/wrist (`addr 1`, Faster); Non-Emergency Stop buzzes **both** together (`3 × 200 ms` `d15` pulses)
- **CN4 (`••••`, right-top, `D3` / `GPIO 4`, chain 3):** spare (`addr 0` / `addr 1`); buzzes only in the power-on / `BOOT` self-check, which sweeps all 8 port/address positions.

> **Cable & VCA Pod Polarity Warning:** Small round LRA pods (`Board_LRA v4`, input on `-X`) use standard **Pin `1→1` STEMMA QT / Qwiic** cables (U-fold check with crimp windows UP: identical `Black–Red–Blue–Yellow` order on both plugs). Big **VCA pods** have input on **`+X`** (arrow tail + sunken bar), and older `Board_VCA` PCBs (`RX GND +5V VCC` silkscreen on `CN6` Input) have a reversed input pinout — plugging a `Pin 1→1` cable into a legacy `Board_VCA` Input **shorts `+5V ↔ GND`** and trips the Control Unit's `F2` (`LF200`) polyfuse at `~125 °C`! Legacy `Board_VCA` units require a labeled **`Pin 1→4` flipped cable** on their Input (`CN5` Output is standard `Pin 1→1`).

*(Set `SKI_WIRING_4MOTOR_PER_CHAIN = 1` in `ski_config.h` to match Bingjian's 4-motor 1-per-port layout: `D0` left arm, `D1` left chest, `D2` right arm, `D3` right chest. `2-MTR SPLIT` and Stop automatically fall back to single-motor `left_arm`.)*

---

## One-Time Toolchain Setup (macOS / Linux)

```bash
arduino-cli config init
arduino-cli config add board_manager.additional_urls \
  https://static-cdn.m5stack.com/resource/arduino/package_m5stack_index.json \
  https://espressif.github.io/arduino-esp32/package_esp32_index.json
arduino-cli core update-index
arduino-cli core install m5stack:esp32@3.3.10 esp32:esp32@3.2.1
arduino-cli lib install "M5Unified@0.3.0" "M5GFX@0.3.0" "EspSoftwareSerial@8.1.0"
```

---

## Build, Test & Flash

All commands run from `firmware/`:

```bash
cd firmware

# 1. Run native Mac/Linux C++ unit tests (no hardware needed)
make test

# 2. First upload to a StickS3 running UIFlow2: hold power button ~2 s until green LED blinks (download mode)
make flash T=guide

# 3. Disconnect StickS3, connect XIAO ESP32S3 (attach u.FL antenna first!)
make flash T=skier
```

### Fixed MAC Pairing + Automatic Spare-Swap Fallback
Out of the box, [`libraries/SkiLink/src/ski_pairing.h`](libraries/SkiLink/src/ski_pairing.h) has all-zero MACs so the two units **auto-learn each other on the bench** immediately. Before skiing, copy the `kGuideMac` and `kSkierMac` lines printed in the serial monitor into `libraries/SkiLink/src/ski_pairing.h` (git-ignored) and re-run `make upload T=guide` and `make upload T=skier` so they link to each other immediately at boot.

**Swapping spare hardware in the field (no laptop needed):** If a paired unit is not heard within **`5 s` of boot** (e.g., you swapped in a spare StickS3 or spare XIAO), the board automatically falls back to open discovery and locks onto the first valid partner that answers — and stays locked to that peer for the rest of the session (never unlocks mid-run; power-cycle to swap again).

### Hardware Bench Tests (`t01`–`t06`)
Bingjian's standalone bench tests are included under `tests/`:
- `make flash T=t01_board_check` — StickS3 buttons, speaker, Grove 5 V, I2C scan, MAC
- `make flash T=t02_joystick_hat` — JoyStick Hat range, drift, wrap check
- `make flash T=t03_dual_button` — Dual Button Red/Blue check & unplug detection
- `make upload T=t04_espnow_skier_stub` + `make flash T=t04_espnow_guide` — ESP-NOW range / RSSI / RTT walk test
- `make flash T=t05_inputs_combined` — Combined stick + buttons test
- `make upload T=t06_poc_skier` + `make flash T=t06_poc_guide` — Minimal end-to-end vibration demo

*(To restore UIFlow2 on the StickS3 later, flash it with M5Burner.)*

---

## Quick Start: Controls & 5-Step Spoken Setup Mode

All 29 spoken voice prompts are embedded directly in StickS3 Flash (`guide/voice_clips.h`, git-ignored and auto-generated by `make compile`/`make flash`; if building from Arduino IDE after a fresh clone, run `make voices` once first). The screen auto-sleeps after `10 s` (press side **`BtnB`** to wake it; set `kScreenAlwaysOn = true` in `ski_config.h` for bench testing).

- **Back Top (Blue, `G10`) = Faster**, **Back Bottom (Red, `G9`) = Slower** in all modes.
- **Short-press side `BtnB`:** enter **5-Step Spoken Setup Mode** (all motors OFF; auto-cancels after `20 s`; press **`BtnB`** again from any step to **Save & Exit** to NVS):
  - **Joystick Left / Right:** switch tabs (`Step 1` ↔ `Step 5`, wraps around)
  - **Joystick Up / Down** *(or Front `M5`)*: cycle options
    1. **Step 1 — Steering:**
       - **`RABBIT`** (*"Rabbit hop"*): Pascher et al. (2023) HaptiX Variant 1 (`40 ms` taps, `80 ms` SOA, uniform `d15`): partial pushes hop `opposite → target` (`1+1` gentle, `2+2` medium); full rail pushes fire pure target-side `3` taps (`L-L-L` / `R-R-R`)
       - **`SWIPE`** (*"Motion swipe"*): Israr & Poupyrev (2011) *Tactile Brush* apparent motion (`d = 55–120 ms` equal duration, dynamic `SOA = 0.32*d + 47.3 ms`, `200 Hz` quarter-sine attack/decay envelopes peaking at equal `d15`, constant-energy overlap on partial pushes; pure target-side `120 ms` brush swells on full rail pushes)
       - **`2-ARM`** (*"Two arm"*): L/R wrists (`d10` gentle / `d13` full, `2.6 Hz` hold-pulsing), E-Stop = both arms (`d15`)
       - **`PHANTOM`** (*"Phantom pan"*): Seiler et al. (2020) continuous steady constant-energy power-law balance ($A_L = A_v\sqrt{1-\beta},\; A_R = A_v\sqrt{\beta}$) across all 16 chest amplitude steps up to `d15`
       - **`DYN-PAN`** (*"Dynamic pan"*): Eguchi et al. (2022) `1 Hz` (`1000 ms`) trapezoidal virtual-angle perturbation with `100 ms` sweeps and exponential spatial kernel ($T = 15$) across `d0–d15` (steady `d15` at hard L/R)
       - **`RABBIT2`** (*"Fast rabbit hop"*): Fast merging rabbit (`25 ms` taps, `10 ms` gap / `35 ms` SOA): opposite chest fires at most `1` short lead tap that **fades weaker** as you push further (`35%` `d11` → `16%` `d8` → `0%`), while target chest grows **stronger, denser & faster** (`1` tap → `2` rapid `d14→d15` taps → `3` rapid target-only taps, pause shrinking `160 → 80 ms`)
       - **`1-SIDE`** (*"Single side pulse"*): Pulses **only** the chest motor on the turn side (`0` opposite-side vibration at any deflection), increasing linearly in **both frequency (`2.2 → 10 Hz`) and intensity (`d10` `27%` → `d15` `100%`)** as you move outward from center
    2. **Step 2 — Stop / E-Stop Button:** `STICK CLK` (Click = Stop, `2×` = Check/Sleep, Front `M5` = E-Stop) · `FRONT M5` (swapped)
    3. **Step 3 — E-Stop Behavior:**
       - **`BOTH BK: ON`** *(default)*: E-Stop (`right_arm`, or both arms in `2-ARM`): rapid urgent `6.25 Hz` pulse (`110 ms ON / 50 ms OFF` at `d15`, min 1 s on click or held until release; distinct from the full-body Fall / Link-Loss siren); squeezing Blue+Red also fires E-Stop.
       - **`BOTH BK: OFF`**: E-Stop on dedicated button only; squeezing Blue+Red slows down (Red wins). No latch.
       - *(`LATCH 5S` is disabled and no longer offered.)*
    4. **Step 4 — Left-Arm Speed Cue (all 4 modes buzz LOWER arm `left_arm_2` ONLY for Faster, and UPPER arm `left_arm` ONLY for Slower):**
       - **`SPLIT HI/LO`**: weak `d10` double-pulse on lower arm = Faster / strong `d15` on upper arm = Slower.
       - **`2-MTR SPLIT`**: pure `d15` positional pulses — `2 × 160 ms` on lower arm = Faster / `1 × 320 ms` on upper arm = Slower.
       - **`SPLIT RAMP`**: fast `d0 → d15` crescendo on lower arm = Faster / `d15 → d0` decrescendo on upper arm = Slower.
       - **`SPLIT PULSE`** *(parking-sensor cadence)*: 5 crisp `50 ms` taps at `d15` — **Accelerando** (`180 → 125 → 80 → 45 ms` gaps) on lower arm = Faster; **Ritardando** (`45 → 80 → 125 → 180 ms` gaps) on upper arm = Slower. Clearly distinct from the steady `200 ms` on/off Non-Emergency Stop pulse on **both** left-arm motors.
    5. **Step 5 — Fall Detection:** `OFF` · `IMPACT` · `FREEFALL` · `IMP+STILL` · `SPIN+IMP` · `VERT DROP` (applied immediately on Save; moving-only gate requires `>= 1.5 s` of pre-drop skiing motion so stationary lanyard drops are ignored; fires the brownout-safe alternating 3-motor Chest↔Arms siren for 5 s; click Stop to cancel).

- **Hold side `BtnB` (`> 1.5 s`):** simulate lost link.
- **Auto-Sleep (chairlift / lodge):**
  - **Guide:** automatically sleeps after **`2 min` idle** when connected (or `3 min` when disconnected). Sends the sleep cue to the skier (`left_arm` `d15 → d13 → d10`, link-loss alarm suppressed), then **fully stops Wi-Fi (`esp_wifi_stop()`)**, powers down the speaker codec, and enters **ESP32-S3 Light Sleep** (`50 ms` hops when unplugged) for ~10× lower battery draw. Move the stick or press any button (including side `BtnB`) to wake automatically (~30 ms radio restart + skier wakes on the first packet). If left asleep **unplugged on battery for `60 min` continuously** (`kSleepAutoPowerOffMs` in `ski_config.h`), the guide logs `POWER_OFF:AUTO_SLEEP` and shuts itself off silently so a forgotten unit cannot drain to `0%` overnight (click the power button once to turn it back on).
  - **Skier (`BOOT` / `GPIO 0`):**
    - **Press during alarm:** immediately silences an active link-lost buzz.
    - **Short press (when awake):** 5-motor self-check sweep (+ link double-tap if linked).
    - **Hold `1.5 s`, then release:** toggle Sleep/Wake and sync the guide StickS3 automatically over ESP-NOW.
- **XIAO LED:** steady ON = linked & awake · **2 Hz blink** = no link · OFF = sleeping.

> **Silencing the link-lost siren:** once the guide has noticed it, double-click the front M5 button. The siren stays off until the link has been back for 10 s, then re-arms. Stick-fault and fall alarms are not affected.

---

### Turning the guide (StickS3) on and off

| You want to | Do this | You hear |
|---|---|---|
| Turn on | Click the power button once | Rising 4-note tune |
| Turn off | Double-click the power button (put the system to sleep first, or the skier gets the link-lost buzz) | Falling tune, then it powers off |
| Restart | Double-click off, then click on. A single click while it is on does nothing (if the firmware freezes, single-click restart comes back after 3 s) | Falling, then rising tune |
| Program mode | Plug in USB, hold the power button until the green LED blinks, let go. Click once to leave | Fast high beeps while you hold |

The firmware takes over the double-click from the power chip to play the tune. Set `kPowerButtonSounds = false` in `ski_config.h` for plain silent hardware behavior.

## Quick Start, Page 2: Learning Walkthrough (feel every skier cue, in order)

Use this before ski day, or to train a new skier or guide. It plays every signal the skier can receive, one after another, using your saved Setup choices (steering style, stop button, speed style).

**Start it** (either way; the skier unit must be on and linked)
- **From the skier:** hold the skier's `BOOT` button for **5 s** (extra-long). The skier feels a chest double-tap to confirm the request, and the guide starts about 1 s later. The guide ignores the request unless its own controls have been untouched for 10 s, so a bumped `BOOT` can't take over a run in progress (it plays a low refusal buzz).
- **From the guide:** hold the **front M5 button while powering the guide on**, until the screen says `DEMO`.

Each cue starts with a short tick on the guide and lasts 4-7 s. The screen shows the cue name, a body diagram of the firing motors, and `n/12`.

**Controls during the demo**
- **Skier `BOOT` tap:** next cue.
- **Skier `BOOT` hold 1.5 s:** exit.
- **Any guide control** (stick, click, Blue, Red, front button, side B) **exits immediately.** E-Stop and steering are never locked out by a demo started by mistake.
- When all 12 cues are done it returns to normal by itself. No restart, so the skier unit does not see a link loss.

Skier `BOOT` summary (normal use): tap = self-check sweep · hold 1.5 s then release = sleep/wake · hold 5 s = start demo. *(Sleep/wake now fires on release, so a long hold never sleeps the unit on its way to the demo.)*

| # | Cue | What the skier feels |
|---|-----|----------------------|
| 1 | Steer left | Chest-left pattern for your steering style (`RABBIT`, `SWIPE`, `2-ARM` left wrist, `PHANTOM`, `DYN-PAN`, `RABBIT2`, `1-SIDE`) |
| 2 | Steer right | Mirror pattern on the right (`2-ARM`: right wrist) |
| 3 | Faster | Lower left-arm (`left_arm_2`) cue for your speed style, played twice on a tap |
| 4 | Slower | Upper left-arm (`left_arm`) cue, played once on a tap |
| 5 | Stop | Three `2.5 Hz` strong pulses (`3 × 200 ms` at `d15`) on **both** left-arm motors |
| 6 | E-Stop | Right arm rapid `6.25 Hz` urgent pulse (`110 ms ON / 50 ms OFF` at `d15`), at least 1 s (both arms in `2-ARM`) |
| 7 | Connection check | Each motor buzzes in turn, then a left + right arm double-tap |
| 8 | Low battery | Left arm strong, medium, weak, repeated 3 times |
| 9 | Fall warning | Full-body siren (alternating 3-motor Chest+R ↔ L-Arms+R at `2.5 Hz`, `d15`) for 5 s |
| 10 | Link lost | The guide goes silent on purpose; the skier unit raises its own alarm: full-body siren (`d15`) for 2 s |
| 11 | Sleep | Left arm strong, medium, weak (guide goes quiet) |
| 12 | Wake | Left arm weak, then strong |

**Notes**
- Cues 10-12 are made by the skier unit itself. Cue 10 is the one to learn best: it means "the guide is not reaching you".
- E-Stop in the demo is always the plain non-latching one (`LATCH 5S` is disabled).
- The demo makes the skier unit buzz, so only run it when the skier is not in use. Set `kSkierDemoEnabled = false` in `ski_config.h` to disable the skier-side trigger.

## On-Device All-Day Metrics & Evening Download

The M5StickS3 logs every command (steering L/R gestures with duration & peak `x`/`y`, Faster/Slower, Stop, E-Stop start/end, Connection Check, Sleep/Wake, Setup changes, Demo), radio health (RSSI, RTT, delivery %, link drops, skier reboots), battery/thermal health, hardware faults, and passive 20 Hz IMU motion summaries (`peak_g`, `peak_dps`, and `> 2.5 g` impacts) into its built-in **1.5 MB LittleFS flash partition** (`/ski_log.bin`, ~56,000 records = 3–5 ski days).

- **Safe for skiing:** writes batch in RAM and flush only when idle (never during an active motor/E-Stop command), plus on Sleep, Setup Save, and Power-Off.
- **90% IMU cutoff:** at `>= 90%` flash full, passive IMU logging stops automatically (badge turns yellow) while all commands, radio/link events, faults, and non-IMU heartbeats keep logging up to `96%`.
- **Syncing with Slopes (phone ski tracker):** `events.csv` and `heartbeats.csv` include ISO-8601 `wall_time` and `unix_s` timestamps. Run `make logs-sync` before leaving (or stay in Sleep Mode instead of powering off at lunch) and `make logs-pull` in the evening anchors the session to sub-second accuracy against Slopes GPX/CSV exports.

```bash
cd firmware
make logs-sync   # optional: stamp laptop wall-clock before heading out
make logs-info   # check flash usage, sessions, and IMU logging status
make logs-pull   # evening download (CRC32-verified) -> firmware/logs/YYYY-MM-DD_HHMMSS/{events.csv,heartbeats.csv,summary.md}
make logs-clear  # wipe StickS3 flash ONLY after verifying your downloaded files
```

---

## Pre-Snow Checklist
- [ ] Copy `kGuideMac` and `kSkierMac` into `firmware/libraries/SkiLink/src/ski_pairing.h` and reflash both boards.
- [x] **Guide watchdog:** `kWatchdogEnabled = true` in [`libraries/SkiControl/src/ski_config.h`](libraries/SkiControl/src/ski_config.h) (reboots the StickS3 automatically if `loop()` hangs for `10 s`). Reflash `guide` (`make upload T=guide`).
- [ ] **Skier watchdog:** reflash `skier` once (`make upload T=skier`) so it has the always-on loop watchdog (`kSkierWatchdogTimeoutS = 5`). It needs no setting: a hung skier reboots itself, motors off, then the power-on sweep plays. On boot the serial log prints `Reset reason: ...` and flags `WATCHDOG REBOOT` if that is why it restarted.
- [ ] Optionally set `kSetupLocked = true` in the same `ski_config.h` once snow settings are final, and reflash `guide`.
- [ ] Run `t03_dual_button` to confirm Blue = Faster and Red = Slower in your case orientation (flip `kDualBtnSwap` if needed).
- [ ] Charge USB-C power banks and enable Anker Trickle-Charge mode (double-press power button until green LED; re-enable every ~2 hrs).
