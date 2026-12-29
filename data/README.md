# Ski Session Telemetry & Slopes GPS Analysis Tools

Consolidated post-session analysis scripts and unit tests covering all diagnostics and charts recorded in `notes.md` and `ALIGNMENT_REPORT.md`.

Each script auto-discovers the newest session folder under `data/` or `firmware/logs/` if `[LOG_DIR]` is omitted, and never modifies raw log files (`ski_log.bin`, `events.csv`, `heartbeats.csv`, `*.slopes`).

## Scripts

1. **`analyze_battery.py`** (tests: `test_analyze_battery.py`)
   - Per-session battery drain rates, idle-gap distributions, auto-sleep runtime simulations, sleep-prompt diagnostics, active-vs.-idle IMU motion percentiles, and `FALL_START` / `SKIER_REBOOT` correlations.
   ```bash
   python3 data/analyze_battery.py [LOG_DIR]
   ```

2. **`align_slopes.py`** (tests: `test_align_slopes.py`)
   - Aligns M5StickS3 `events.csv` and `heartbeats.csv` with Guide & Skier `.slopes` GPS archives (`RawGPS.csv` + `Metadata.xml`), segments downhill `run`s vs. `other` activity (testing, lifts, gondola, village), audits `STOP`/`ESTOP`/`SPEED` against Skier GPS speed, and writes `events_aligned.csv` and `heartbeats_aligned.csv`.
   ```bash
   python3 data/align_slopes.py [LOG_DIR] [--no-write]
   ```

3. **`analyze_steering.py`** (tests: `test_analyze_steering.py`)
   - Counts physical ski turns (`>= 10°` monotonic GPS heading reversals while moving `>= 1.5 m/s`) and matches them to steering episodes, evaluates Quick Bump vs. Repeated Bumps vs. Long Hold heading/lateral-shift trajectories, audits joystick `(peak_x, mean_y)` `-Y` thumb droop and `+Y`-only opposite-motor bleed removal, and (with `--plots`) regenerates `runs_alignment_and_turns.png`, `bump_vs_hold_response.png`, and `joystick_droop_and_mapping.png`.
   ```bash
   python3 data/analyze_steering.py [LOG_DIR] [--plots]
   ```

4. **`analyze_run_anatomy.py`** (tests: `test_analyze_run_anatomy.py`)
   - Computes per-run supervisory autonomy breakdowns (autonomous vs. haptic-guided physical turns, longest silent-carving streaks, moving E-Stop decelerations, and dyad separation), exports optional JSON (`--json`), and (with `--plots`) renders the 3-panel publication-grade `anatomy_of_a_run.png` figure for any run (`--run run_5` by default).
   ```bash
   python3 data/analyze_run_anatomy.py [LOG_DIR] [--run run_5] [--plots]
   ```

5. **`export_clean_tables.py`** (tests: `test_export_clean_tables.py`)
   - Exports the analysis-ready, non-destructive behavioral tables **`commands.csv`** (one row per guide command all day, zero rows deleted) and **`turns.csv`** (one row per physical ski turn across all downhill runs, covering both guided and unguided autonomous turns), linked via `episode_id` and `turn_id`.
   ```bash
   python3 data/export_clean_tables.py [LOG_DIR] [--turn-deg 10.0]
   ```

6. **`visualize_skier_haptics.py`** (tests: `test_visualize_skier_haptics.py`)
   - Visualizes **any** guide telemetry log (`ski_log.bin`, `events.csv`, `events_aligned.csv`, or log folder) showing:
     1. The **Signal Sent** banner directly above the skier's head (plus remapped effective signal or unplugged/disconnected warnings),
     2. The **Skier Body** (`Guide POV` from behind, with 1-click `Front Mirror` toggle) animating which of the 5 VibraForge buzzers (`chest_left`, `chest_right`, `left_arm` upper, `left_arm_2` lower, `right_arm` wrist) was buzzing and at what duty (`d0–d15` / `0–100%`),
     3. The **Guide Handheld Front & Back** (Front 2D thumbstick, Stick Center Click, Screen, and Front `M5` button; Back Top `Blue` `FASTER` and Bottom `Red` `SLOWER` paddles + `BOTH_BACK` dual squeeze) lighting up what was physically pressed vs. tap-latched, and
     4. A **5-Channel Rolling Waveform Strip** + optional side-by-side `<video>` sync (e.g., `IMG_9777.MOV`).
   - Writes:
     - Offline interactive HTML player (`skier_haptic_viz.html`),
     - Static multi-panel or single-instant (`--at-ms`) PNG figure (`--png`, `skier_haptic_snapshot.png`),
     - Standalone `.mp4` (H.264) or transparent-alpha `.mov` (Apple ProRes 4444 via `--transparent` for dropping onto a video editor timeline) haptic movie (`--movie [OUT.mp4] [--start-ms T0 --end-ms T1 | --duration-s D] [--fps 30]`), and
     - Direct HUD video overlay composited onto an existing camera `.MOV` / `.MP4` with original audio preserved (`--overlay-video CLIP.MOV [--movie OUT.mp4] [--overlay-pos bottom-right|top-right|bottom-left|top-left|side-by-side] [--video-t0-ms MS] [--trim-start-s S --trim-duration-s D]`; auto-aligns via QuickTime `creationdate`/`mvhd` metadata when `events_aligned.csv` is present).
   ```bash
   python3 data/visualize_skier_haptics.py [LOG_PATH] [--session SID] [--png [OUT.png]] [--at-ms MS]
   python3 data/visualize_skier_haptics.py [LOG_PATH] --movie [OUT.mp4] [--start-ms T0 --duration-s 20] [--transparent]
   python3 data/visualize_skier_haptics.py [LOG_PATH] --overlay-video CLIP.MOV [--movie OUT.mp4] [--overlay-pos bottom-right]
   ```

7. **`timing_review.py`** (+ `audio_sync.py`, `video_sync.py`)
   - Builds a browser page per video clip for frame-by-frame visual verification of guide log presses against video (reports median offset and drift in `ms/min` and exports marks as CSV), paired with `audio_sync.py` (multi-window audio cross-correlation across overlapping cameras) and `video_sync.py` (`video_sync_overrides.json` canonical per-clip `t0_ts_ms` table).
   ```bash
   python3 data/timing_review.py LOG_DIR --video CLIP --t0-ts-ms N --session 83
   ```

8. **`render_review_videos.py`** (+ `video_sync.py`, `mux_audio.swift`)
   - Renders timing-check review videos directly from original camera clips at native container presentation timestamps with a minimal non-simulated strip (clip times, guide/wall time, sync basis/uncertainty, raw logged presses, and stick figure). Supports `--list` and `--all`; see `docs/logging-and-video-alignment.md`.

9. **`analyze_race_response.py`** (tests: `test_analyze_race_response.py`)
   - Compares blind skier turn-response dynamics in timed **Slalom Race Gates** (`Start Hut -> Finish Scoreboard`) vs. **Race-Run Approach/Runout** connector skiing and **Non-Race Free-Skiing** runs: event-triggered signed turn-rate (`°/s`), cumulative heading change (`°`), and lateral trajectory (`m`) relative to `STEER` cue onset, turn autonomy vs. compliance, cue lead-time distributions, joystick hold durations, and physical turn kinematics. With `--plots`, writes the 6-panel `skier_turn_response_races_vs_other.png` figure; `--json` exports full metrics and curves.
   ```bash
   python3 data/analyze_race_response.py [LOG_DIR] [--plots] [--json OUT.json]
   ```

10. **`render_run_videos.py`** (tests: `test_render_run_videos.py`)
   - Renders per-run H.264 `.mp4` videos (`15 fps` default, `--fps` configurable, native `1.0x` real time for iMovie and alignment review) into `<DAY_DIR>/run_videos/` across any or all ski-day folders (`--all-days`):
     - `<run_id>_combined.mp4` (`1280×720`, 16:9): 2-skier GPS track animation on top + simple non-simulated pressed-log strip below (exact 16:9 so iMovie never crops top or bottom).
     - `<run_id>_tracks.mp4` (`1280×720`, 16:9): standalone 2-skier `.slopes` GPS track animation in a moving local Guide-POV window (`Downhill ↑` so `Left = Skier's Left`, showing live speeds, altitudes, dyad distance, visited `RawGPS.csv` fix ticks, command onset markers pinned on the skier's trail, and a North-up full-run overview inset).
     - `<run_id>_strip.mp4` (`1280×270`): standalone simple non-simulated pressed-log strip (`guide ts_ms`, wall time, active modes, overlapping camera clip timestamps, logged press chips, 2D stick circle, and steady body-location figure).
     - `<run_id>_<CLIP>.mp4` (`1920×1080`, 16:9, e.g. Day 2 `run_4_IMG_9777.mp4`): aligns the overlapping camera video (`1280×720` top-left with original audio muxed via `mux_audio.swift`) directly with the corresponding `run_4_combined` window (`640×720` 2-skier GPS tracks top-right + `1920×360` pressed-log strip below, evaluated at the container's native frame timestamps).
   ```bash
   python3 data/render_run_videos.py --list --all-days
   python3 data/render_run_videos.py --all-days [--workers 3]
   ```

---

## Analysis-Ready CSV Datasets (`commands.csv` & `turns.csv`)

### Non-Destructive Error Marking & Recommended Filters
No logged commands or turns are deleted. Instead, off-run tests, accidental button triggers, hardware quirks, and shakedown runs are tagged explicitly so analysts can choose their own inclusion criteria:

- **`commands.csv` (multi-day totals — Dec 23: `859` rows; Dec 24: `1,703` rows / `721` in-run; Dec 26: `2,226` active-day rows / `1,049` in-run):**
  - **All valid downhill commands (e.g., Dec 23 Runs 1–6):** `exclude_recommended == False` (`201` rows on Dec 23: `182` steers + `19` moving E-Stops; excludes off-run bench/lodge/lift/gondola commands, physically guided `run_7a`, accidental `FRONT_M5` `STOP`s, accidental `SPEED` paddle triggers, and stationary repeat E-Stops).
  - **Clean runs only (post-shakedown):** `exclude_recommended == False` **and** `is_shakedown == False` (`97` rows on Dec 23 Runs 3–6: `90` steers + `7` moving E-Stops).
  - **One row per multi-bump steering episode (no double-counting):** add `is_episode_primary == True` (`51` clean steering episodes on Dec 23 Runs 3–6; `53` primary episodes inside Dec 26's four timed slalom courses).
  - **Studying accidental button ergonomics:** filter `is_accidental_trigger == True` and inspect `quality_flags` (`off_run_testing`, `off_run_lift`, `off_run_gondola`, `off_run_gear_carry`, `physical_guiding`, `shakedown_run`, `neg_y_droop_bleed`, `near_stick_wrap_glitch`, `accidental_speed_unintelligible`, `both_back_squeeze_stagger`, `brief_paddle_brush`, `accidental_front_m5_stop`, `counter_squeeze_with_estop`, `attempted_stop_overridden_by_estop`, `stationary_or_repeat_estop`).

- **`turns.csv` (Dec 23: `348` single-phone turns across 7 runs; Dec 24: `293` paired Skier turns across Runs 2–5a; Dec 26: `521` paired Skier turns across 9 runs, including `50` timed slalom-gate turns):**
  - When both **Skier** and **Guide** `.slopes` archives are present in the day folder (Dec 24 and Dec 26), `align_slopes.py` and `export_clean_tables.py` detect physical turns directly on the **Skier's** GPS track and populate live `guide_skier_dist_m` dyad separation alongside both phones' speeds and altitudes.
  - **All haptic-run turns:** `exclude_recommended == False` (`339` turns on Dec 23 Runs 1–6; `293` on Dec 24; `521` on Dec 26 with `419` cued / `390` `cue_matched`).
  - **Clean-run turns:** `exclude_recommended == False` **and** `is_shakedown == False` (`230` turns on Dec 23 Runs 3–6: `36` `cue_matched`, `20` `cue_window_opposite`, `174` `unguided_autonomous`).
  - **Joining commands and turns:** link `commands.csv` (`episode_id`, `matched_turn_id`) ↔ `turns.csv` (`turn_id`, `triggering_episode_id`, `triggering_command_ids`).

### Physical Ski Turn Definition (`10°` Heading-Hysteresis Rule)
A physical ski turn in `turns.csv` (and `analyze_steering.py` / `analyze_run_anatomy.py` / `analyze_race_response.py`) is defined as a **monotonic swing of unwrapped GPS Doppler course (`RawGPS.csv` col 4) of at least `10.0°` (`--turn-deg 10.0`)** between direction reversals within a continuous moving bout (`skier_speed >= 1.5 m/s`, inter-point GPS gap `<= 8.0 s`):
- **Why `10°`:** Slopes logs iPhone CoreLocation GPS points at `~0.33–0.5 Hz` (`2.0–3.0 s` median interval while skiing). A `10°` hysteresis threshold rejects single-sample GPS course jitter (`~2°–4°`) while capturing linked carving turns (median duration `3.0–4.0 s` in free-skiing, `2.0 s` in slalom gates). Very short-radius `< 2 s` micro-wiggles can be smoothed over by `2–3 s` GPS spacing, so turn counts are a conservative lower bound on physical edge changes.
- **Guided vs. Unguided Turn Window (`3.5 s`):** A turn is marked `is_guided == True` if a steering episode overlaps `[turn_start - 3.5 s, turn_end - 0.2 s]`:
  - `cue_matched`: turn direction (`LEFT` / `RIGHT`) matches the commanded steering direction.
  - `cue_window_opposite`: opposite-edge setup or transition carve occurring inside that `3.5 s` cue window before/during the line change.
  - `unguided_autonomous`: autonomous linked rhythm turn outside any steering cue window.

### Key Column Groups
- **`commands.csv`:**
  - *Identity & Timing:* `command_id`, `session_id`, `ts_ms`, `aligned_wall_time`, `aligned_unix_s`, `time_source`
  - *Context & Modes:* `is_downhill_run`, `category`, `segment`, `run_id`, `run_tier`, `slopes_action`, `steer_mode`, `speed_mode`, `stop_btn`, `estop_mode`, `fall_mode`, `link_connected`, `rssi_dbm`, `rtt_ms`
  - *Unpacked Inputs & Effective Remapping:* `cmd_type`, `cmd_subtype` (raw physical controller input), `effective_cmd_type`, `effective_cmd_subtype` (communicated signal received by the skier—e.g., `STEER` / `RIGHT` when `STOP` was repurposed for right turns while the right chest motor was unplugged on Dec 24 `Run 2`, or `NONE` / `UNPLUGGED_MOTOR` and `NONE` / `LINK_DISCONNECTED` when no haptic reached the skier), `cue_duration_ms`, `button_hold_ms`, `peak_x`, `mean_x`, `peak_y`, `mean_y`, `with_speed`, `with_steer`, `legacy_u`, `legacy_opposite_motor_bleed`, `fixed_pos_y_s`
  - *Multi-Bump Episodes:* `episode_id`, `bump_index`, `episode_bump_count`, `episode_active_ms`, `episode_span_s`, `episode_type` (`quick_bump`, `multi_2`, `multi_3plus`, `long_hold`), `is_episode_primary`
  - *GPS Kinematics & Outcomes:* `skier_alt_m`, `guide_alt_m`, `skier_speed_pre_mps`, `skier_speed_min_post_mps`, `skier_speed_delta_mps`, `guide_speed_pre_mps`, `guide_skier_dist_m`, `heading_change_2p5s_deg`, `heading_change_6s_deg`, `lateral_shift_3s_m`, `lateral_shift_6s_m`, `lateral_shift_end_plus_2p5s_m`, `matched_turn_id`, `matched_turn_dir_agrees`
  - *Quality & Filtering:* `exclude_recommended`, `is_shakedown`, `is_accidental_trigger`, `signal_validity`, `quality_flags`
- **`turns.csv`:**
  - *Turn Kinematics:* `turn_id`, `run_id`, `segment`, `run_tier`, `start_wall_time`, `start_unix_s`, `end_unix_s`, `duration_s`, `turn_dir`, `heading_swing_deg`, `abs_heading_swing_deg`, `lateral_disp_m`, `along_track_dist_m`, `alt_drop_m`, `skier_speed_mean_mps`, `skier_speed_peak_mps`, `guide_speed_mean_mps`, `guide_skier_dist_m`
  - *Active Modes & Guidance Linkage:* `steer_mode`, `speed_mode`, `stop_btn`, `estop_mode`, `is_guided`, `turn_guidance_class`, `triggering_episode_id`, `triggering_command_ids`, `episode_bump_count`, `episode_type`, `cue_lead_time_s`
  - *Quality & Filtering:* `exclude_recommended`, `is_shakedown`, `quality_flags`

## Running Unit Tests

```bash
MPLCONFIGDIR=/tmp/mpl_cache python3 -m unittest discover -s data -p "test_*.py" -v
```
