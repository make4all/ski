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

---

## Analysis-Ready CSV Datasets (`commands.csv` & `turns.csv`)

### Non-Destructive Error Marking & Recommended Filters
No logged commands or turns are deleted. Instead, off-run tests, accidental button triggers, hardware quirks, and shakedown runs are tagged explicitly so analysts can choose their own inclusion criteria:

- **`commands.csv` (`859` rows on Dec 23: `531 STEER`, `214 SPEED`, `50 STOP`, `64` merged `ESTOP` presses):**
  - **All valid downhill commands (Runs 1–6):** `exclude_recommended == False` (`201` rows: `182` steers + `19` moving E-Stops; excludes off-run bench/lodge/lift/gondola commands, physically guided `run_7a`, accidental `FRONT_M5` `STOP`s, accidental `SPEED` paddle triggers, and stationary repeat E-Stops).
  - **Clean runs only (Runs 3–6, post-shakedown):** `exclude_recommended == False` **and** `is_shakedown == False` (`97` rows: `90` steers + `7` moving E-Stops).
  - **One row per multi-bump steering episode (no double-counting):** add `is_episode_primary == True` (`51` clean steering episodes on Runs 3–6; `106` across Runs 1–6).
  - **Studying accidental button ergonomics:** filter `is_accidental_trigger == True` and inspect `quality_flags` (`off_run_testing`, `off_run_lift`, `off_run_gondola`, `off_run_gear_carry`, `physical_guiding`, `shakedown_run`, `neg_y_droop_bleed`, `near_stick_wrap_glitch`, `accidental_speed_unintelligible`, `both_back_squeeze_stagger`, `brief_paddle_brush`, `accidental_front_m5_stop`, `counter_squeeze_with_estop`, `attempted_stop_overridden_by_estop`, `stationary_or_repeat_estop`).

- **`turns.csv` (`348` rows on Dec 23 across all 7 downhill runs):**
  - **All haptic-run turns (Runs 1–6):** `exclude_recommended == False` (`339` turns; excludes only physically guided `run_7a`).
  - **Clean-run turns (Runs 3–6):** `exclude_recommended == False` **and** `is_shakedown == False` (`230` turns: `36` `cue_matched`, `20` `cue_window_opposite`, `174` `unguided_autonomous`).
  - **Joining commands and turns:** link `commands.csv` (`episode_id`, `matched_turn_id`) ↔ `turns.csv` (`turn_id`, `triggering_episode_id`, `triggering_command_ids`).

### Physical Ski Turn Definition (`10°` Heading-Hysteresis Rule)
A physical ski turn in `turns.csv` (and `analyze_steering.py` / `analyze_run_anatomy.py`) is defined as a **monotonic swing of unwrapped GPS Doppler course (`RawGPS.csv` col 4) of at least `10.0°` (`--turn-deg 10.0`)** between direction reversals within a continuous moving bout (`skier_speed >= 1.5 m/s`, inter-point GPS gap `<= 8.0 s`):
- **Why `10°`:** Slopes logs iPhone CoreLocation GPS points at `0.5 Hz` (`2.0 s` median interval while skiing). A `10°` hysteresis threshold rejects single-sample GPS course jitter (`~2°–4°`) while capturing normal linked carving turns (median duration `4.0 s`, median heading swing `24°`). Very short-radius `< 2 s` micro-wiggles can be smoothed over by `0.5 Hz` GPS, so `348` turns on Dec 23 (`245–425` across `15°–6°` thresholds) is a conservative lower bound on physical edge changes.
- **Guided vs. Unguided Turn Window (`3.5 s`):** A turn is marked `is_guided == True` if a steering episode overlaps `[turn_start - 3.5 s, turn_end - 0.2 s]`:
  - `cue_matched`: turn direction (`LEFT` / `RIGHT`) matches the commanded steering direction.
  - `cue_window_opposite`: opposite-edge setup or transition carve occurring inside that `3.5 s` cue window before/during the line change.
  - `unguided_autonomous`: autonomous linked rhythm turn outside any steering cue window.

### Key Column Groups
- **`commands.csv`:**
  - *Identity & Timing:* `command_id`, `session_id`, `ts_ms`, `aligned_wall_time`, `aligned_unix_s`, `time_source`
  - *Context & Modes:* `is_downhill_run`, `category`, `segment`, `run_id`, `run_tier`, `slopes_action`, `steer_mode`, `speed_mode`, `stop_btn`, `estop_mode`, `fall_mode`, `link_connected`, `rssi_dbm`, `rtt_ms`
  - *Unpacked Inputs:* `cmd_type`, `cmd_subtype`, `cue_duration_ms`, `button_hold_ms`, `peak_x`, `mean_x`, `peak_y`, `mean_y`, `with_speed`, `with_steer`, `legacy_u`, `legacy_opposite_motor_bleed`, `fixed_pos_y_s`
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
