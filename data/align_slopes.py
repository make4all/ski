#!/usr/bin/env python3
"""Align Ski Guide telemetry (events.csv & heartbeats.csv) with Slopes GPS (.slopes) archives.

Consolidates log-to-GPS clock alignment, `run` vs `other` segmentation (separating downhill
skiing from bench/lodge testing, lifts, mid-run mode demos, gondola downloads, and village walk),
and GPS speed auditing of `STOP` / `ESTOP` / `SPEED` signal validity.

Outputs (written into LOG_DIR unless `--no-write` is passed):
  - `events_aligned.csv`
  - `heartbeats_aligned.csv`

Usage:
  python3 data/align_slopes.py [LOG_DIR] [--guide-slopes FILE] [--skier-slopes FILE] [--no-write]

If LOG_DIR is omitted, the newest folder containing `events.csv`, `heartbeats.csv`, and at least
one `.slopes` archive under `December-26 data/` or `firmware/logs/` is selected automatically.
"""

from __future__ import annotations

import argparse
from collections import Counter
import csv
import datetime as dt
import math
from pathlib import Path
import sys
from typing import Any
import xml.etree.ElementTree as ET
import zipfile

import numpy as np

DEFAULT_TZ = dt.timezone(dt.timedelta(hours=-7))

EXTRA_COLS = [
    "aligned_wall_time",
    "aligned_unix_s",
    "time_source",
    "category",
    "segment",
    "run_tier",
    "signal_validity",
    "slopes_action",
    "guide_alt_m",
    "guide_speed_mps",
    "skier_alt_m",
    "skier_speed_mps",
    "guide_skier_dist_m",
]

# Empirically cross-validated ts_ms=0 epoch anchors & detailed segment boundaries for 2026-12-23_162837.
# For future ski logs without device TIME_SYNC, `estimate_session_ts0()` automatically estimates the
# ts_ms=0 epoch by maximizing signed STEER-vs-GPS-turn-rate + ESTOP-vs-GPS-deceleration correlation.
DEC23_SESSION_TS0: dict[int, float] = {
    25: 1798051063.0,  # 2026-12-23T11:37:43.000-07:00 (+11.0 sigma GPS turn-rate peak)
    26: 1798062450.0,  # 2026-12-23T14:47:30.000-07:00 (gondola top power-bank unplug -> village separation)
}

DEC23_TIMELINE_SEGMENTS: list[tuple[str, str, str, str]] = [
    ("2026-12-23 09:45:00 -0700", "2026-12-23 10:20:00 -0700", "other", "pre_ski_hardware_testing"),
    ("2026-12-23 11:15:22 -0700", "2026-12-23 11:35:58 -0700", "other", "lift_1"),
    ("2026-12-23 11:35:58 -0700", "2026-12-23 11:43:43 -0700", "other", "pre_run_1_setup_and_test"),
    ("2026-12-23 11:43:43 -0700", "2026-12-23 11:59:58 -0700", "run",   "run_1"),
    ("2026-12-23 11:59:58 -0700", "2026-12-23 12:02:49 -0700", "other", "lift_2_queue"),
    ("2026-12-23 12:02:49 -0700", "2026-12-23 12:08:43 -0700", "other", "lift_2"),
    ("2026-12-23 12:08:43 -0700", "2026-12-23 12:16:58 -0700", "other", "pre_run_2_top_transition"),
    ("2026-12-23 12:16:58 -0700", "2026-12-23 12:19:30 -0700", "run",   "run_2"),
    ("2026-12-23 12:19:30 -0700", "2026-12-23 12:20:05 -0700", "other", "run_2_midslope_mode_test"),
    ("2026-12-23 12:20:05 -0700", "2026-12-23 12:20:46 -0700", "run",   "run_2"),
    ("2026-12-23 12:20:46 -0700", "2026-12-23 12:22:48 -0700", "other", "run_2_midslope_mode_test"),
    ("2026-12-23 12:22:48 -0700", "2026-12-23 12:30:32 -0700", "run",   "run_2"),
    ("2026-12-23 12:30:32 -0700", "2026-12-23 12:35:55 -0700", "other", "lift_3_queue"),
    ("2026-12-23 12:35:55 -0700", "2026-12-23 12:40:41 -0700", "other", "lift_3"),
    ("2026-12-23 12:40:41 -0700", "2026-12-23 12:40:48 -0700", "other", "pre_run_3_top_transition"),
    ("2026-12-23 12:40:48 -0700", "2026-12-23 12:47:12 -0700", "run",   "run_3"),
    ("2026-12-23 12:47:12 -0700", "2026-12-23 12:50:57 -0700", "other", "lift_4_queue"),
    ("2026-12-23 12:50:57 -0700", "2026-12-23 13:00:29 -0700", "other", "lift_4"),
    ("2026-12-23 13:00:29 -0700", "2026-12-23 13:22:09 -0700", "other", "midday_lodge_break_link_off"),
    ("2026-12-23 13:22:09 -0700", "2026-12-23 13:46:41 -0700", "other", "midday_hardware_and_mode_testing"),
    ("2026-12-23 13:46:41 -0700", "2026-12-23 14:01:08 -0700", "run",   "run_4"),
    ("2026-12-23 14:01:08 -0700", "2026-12-23 14:07:24 -0700", "other", "lift_5_queue"),
    ("2026-12-23 14:07:24 -0700", "2026-12-23 14:14:18 -0700", "other", "lift_5"),
    ("2026-12-23 14:14:18 -0700", "2026-12-23 14:14:22 -0700", "other", "pre_run_5_top_transition"),
    ("2026-12-23 14:14:22 -0700", "2026-12-23 14:19:11 -0700", "run",   "run_5"),
    ("2026-12-23 14:19:11 -0700", "2026-12-23 14:23:51 -0700", "other", "lift_6_queue"),
    ("2026-12-23 14:23:51 -0700", "2026-12-23 14:30:07 -0700", "other", "lift_6"),
    ("2026-12-23 14:30:07 -0700", "2026-12-23 14:34:50 -0700", "run",   "run_6"),
    ("2026-12-23 14:34:50 -0700", "2026-12-23 14:38:38 -0700", "other", "lift_7_queue"),
    ("2026-12-23 14:38:38 -0700", "2026-12-23 14:44:25 -0700", "other", "lift_7"),
    ("2026-12-23 14:44:25 -0700", "2026-12-23 14:44:31 -0700", "other", "pre_run_7_top_transition"),
    ("2026-12-23 14:44:31 -0700", "2026-12-23 14:45:50 -0700", "run",   "run_7a_ski_to_gondola"),
    ("2026-12-23 14:45:50 -0700", "2026-12-23 14:50:45 -0700", "other", "gondola_top_unstrap_and_board"),
    ("2026-12-23 14:50:45 -0700", "2026-12-23 15:08:59 -0700", "other", "gondola_download_ride"),
    ("2026-12-23 15:08:59 -0700", "2026-12-23 15:28:30 -0700", "other", "village_base_walk_and_batt_drain"),
    ("2026-12-23 16:25:00 -0700", "2026-12-23 16:35:00 -0700", "other", "evening_usb_log_pull"),
]

DEC23_RUN_TIERS: dict[str, str] = {
    "run_1": "shakedown_noisy",
    "run_2": "shakedown_noisy",
    "run_3": "clean_chest_dynpan",
    "run_4": "clean_2arm_backup",
    "run_5": "clean_2arm_backup",
    "run_6": "clean_2arm_backup",
    "run_7a_ski_to_gondola": "physical_guiding_exclude",
}

# Empirically locked ts_ms=0 epoch anchor & detailed segment boundaries for 2026-12-24_180129.
# Session 58 is calibrated to +-15 ms against IMG_9777.MOV's 8-button opening sequence
# (`video_t = 0.000 s <-> ts_ms = 14,765,210 ms`, QuickTime creationdate 2026-12-24T13:59:18-0700)
# and cross-validated within 1.0 s by blind 4.5-hour GPS turn-rate correlation (+7.0 sigma).
DEC24_SESSION_TS0: dict[int, float] = {
    58: 1798131193.290,  # 2026-12-24T09:53:13.290-07:00
}

DEC24_VIDEO_SYNC: dict[str, Any] = {
    "video_file": "IMG_9777.MOV",
    "session_id": 58,
    "video_t0_ts_ms": 14765210,
    "video_t0_unix_s": 1798145958.500,
    "video_duration_s": 366.268,
}

DEC24_TIMELINE_SEGMENTS: list[tuple[str, str, str, str]] = [
    ("2026-12-24 09:50:00 -0700", "2026-12-24 09:54:07 -0700", "other", "pre_run_1_village_boot_no_link"),
    ("2026-12-24 09:54:07 -0700", "2026-12-24 09:54:53 -0700", "run",   "run_1"),
    ("2026-12-24 09:54:53 -0700", "2026-12-24 10:22:15 -0700", "other", "village_gondola_queue_and_mode_test"),
    ("2026-12-24 10:22:15 -0700", "2026-12-24 10:37:26 -0700", "other", "lift_1"),
    ("2026-12-24 10:37:26 -0700", "2026-12-24 11:06:28 -0700", "other", "pre_run_2_top_hardware_and_mode_testing"),
    ("2026-12-24 11:06:28 -0700", "2026-12-24 11:28:50 -0700", "run",   "run_2"),
    ("2026-12-24 11:28:50 -0700", "2026-12-24 11:30:15 -0700", "other", "run_2_midslope_mode_test"),
    ("2026-12-24 11:30:15 -0700", "2026-12-24 11:39:21 -0700", "run",   "run_2"),
    ("2026-12-24 11:39:21 -0700", "2026-12-24 11:47:30 -0700", "other", "run_2_midslope_stationary_test"),
    ("2026-12-24 11:47:30 -0700", "2026-12-24 11:58:18 -0700", "run",   "run_2"),
    ("2026-12-24 11:58:18 -0700", "2026-12-24 13:09:39 -0700", "other", "midday_village_lunch_and_mode_testing"),
    ("2026-12-24 13:09:39 -0700", "2026-12-24 13:31:28 -0700", "other", "lift_2"),
    ("2026-12-24 13:31:28 -0700", "2026-12-24 13:32:29 -0700", "other", "pre_run_3_top_transition"),
    ("2026-12-24 13:32:29 -0700", "2026-12-24 13:36:45 -0700", "run",   "run_3"),
    ("2026-12-24 13:36:45 -0700", "2026-12-24 13:41:55 -0700", "other", "run_3_guide_overshoot_uphill_hike"),
    ("2026-12-24 13:41:55 -0700", "2026-12-24 13:46:31 -0700", "run",   "run_3"),
    ("2026-12-24 13:46:31 -0700", "2026-12-24 13:52:25 -0700", "other", "lift_3_queue"),
    ("2026-12-24 13:52:25 -0700", "2026-12-24 13:58:04 -0700", "other", "lift_3"),
    ("2026-12-24 13:58:04 -0700", "2026-12-24 13:59:46 -0700", "other", "pre_run_4_video_sync_and_transition"),
    ("2026-12-24 13:59:46 -0700", "2026-12-24 14:06:54 -0700", "run",   "run_4"),
    ("2026-12-24 14:06:54 -0700", "2026-12-24 14:11:21 -0700", "other", "lift_4_queue"),
    ("2026-12-24 14:11:21 -0700", "2026-12-24 14:17:01 -0700", "other", "lift_4"),
    ("2026-12-24 14:17:01 -0700", "2026-12-24 14:17:07 -0700", "other", "pre_run_5_top_transition"),
    ("2026-12-24 14:17:07 -0700", "2026-12-24 14:19:07 -0700", "run",   "run_5a_ski_to_gondola"),
    ("2026-12-24 14:19:07 -0700", "2026-12-24 14:21:40 -0700", "other", "gondola_top_unstrap_and_board"),
    ("2026-12-24 14:21:40 -0700", "2026-12-24 14:38:40 -0700", "other", "gondola_download_ride"),
    ("2026-12-24 14:38:40 -0700", "2026-12-24 14:55:00 -0700", "other", "village_base_walk_and_exit"),
    ("2026-12-24 17:55:00 -0700", "2026-12-24 18:10:00 -0700", "other", "evening_usb_log_pull"),
]

# Confirmed field note on Dec 24 Run 2 (before lunch): partway down Run 2 the right chest motor
# unplugged and was replugged during lunch (11:58-13:09). After diagnosing & demoing at 11:28:50-11:30:15
# (1460 m), the guide used STOP (FRONT_M5, pulsing left_arm) to mean "Turn Right" and ESTOP (BOTH_BACK)
# for stops through the remainder of Run 2 down to the village (11:30:15-11:58:18).
DEC24_R2_UNPLUGGED_RIGHT_WINDOW: tuple[str, str] = (
    "2026-12-24 11:30:15 -0700",
    "2026-12-24 11:58:18 -0700",
)

DEC24_RUN_TIERS: dict[str, str] = {
    "run_1": "unlinked_base_glide",
    "run_2": "clean_chest_dynpan",
    "run_3": "clean_chest_dynpan",
    "run_4": "clean_chest_rabbit",
    "run_5a_ski_to_gondola": "clean_chest_rabbit",
}

# Empirically locked ts_ms=0 epoch anchor & detailed segment boundaries for 2026-12-26_165248.
# Session 83 (334.6 min continuous ski session, 2,667 events) is calibrated to +-15 ms against
# `third party video/IMG_9786.MOV` (`creationdate = 2026-12-26T10:29:27-0700`), which opens with
# two deliberate triple-taps on the Back Top (FASTER) paddle:
#   - Triple-Tap #1 (`ts_ms = 4,973,071`, `dur = 1,273 ms`, `hold_ms = 583 ms`): Tap 1 at frame 7
#     (`0.233 s`), Tap 2 at frame 18 (`0.600 s`), Tap 3/release through `00:01:23` (`1.767 s`).
#   - Triple-Tap #2 (`ts_ms = 4,976,327`, `dur = 1,252 ms`, `hold_ms = 543 ms`): Tap 1 at frame 105
#     (`3.500 s`) through Tap 3 at frame 129 (`4.300 s`), followed by `STEER:RIGHT` (`4,977,969`)
#     at `5.13 s` -> `video_t0_ts_ms = 4,972,830 ms` (`ts0 = 1798301194.620`).
# Cross-validated 93 min later on `IMG_9788.MOV` (Run 6 Race Lap 4), where the `12:02:26.1`
# `HIGH_G_IMPACT` (`3.23 g, 389.2 deg/s`, `ts_ms = 10,551,506`) lands at `vid_t = +11.68 s`, the
# exact video frame (`11.7 s`) of the gate-hit spinout snow cloud!
DEC26_SESSION_TS0: dict[int, float] = {
    83: 1798301194.620,  # 2026-12-26T09:06:34.620-07:00
}

DEC26_VIDEO_SYNC: dict[str, Any] = {
    "video_file": "IMG_9786.MOV",
    "session_id": 83,
    "video_t0_ts_ms": 4972830,
    "video_t0_unix_s": 1798306167.450,
    "video_duration_s": 425.260,
}

DEC26_TIMELINE_SEGMENTS: list[tuple[str, str, str, str]] = [
    ("2026-12-26 09:06:00 -0700", "2026-12-26 09:55:20 -0700", "other", "pre_run_1_morning_boot_and_village_walk"),
    ("2026-12-26 09:55:20 -0700", "2026-12-26 09:56:32 -0700", "run",   "run_1"),
    ("2026-12-26 09:56:32 -0700", "2026-12-26 10:00:35 -0700", "other", "lift_1_queue"),
    ("2026-12-26 10:00:35 -0700", "2026-12-26 10:18:08 -0700", "other", "lift_1"),
    ("2026-12-26 10:18:08 -0700", "2026-12-26 10:23:21 -0700", "other", "pre_run_2_top_transition"),
    ("2026-12-26 10:23:21 -0700", "2026-12-26 10:35:52 -0700", "run",   "run_2"),
    ("2026-12-26 10:35:52 -0700", "2026-12-26 10:39:33 -0700", "other", "lift_2_queue"),
    ("2026-12-26 10:39:33 -0700", "2026-12-26 10:44:22 -0700", "other", "lift_2"),
    ("2026-12-26 10:44:22 -0700", "2026-12-26 10:47:05 -0700", "other", "pre_run_3_top_transition"),
    ("2026-12-26 10:47:05 -0700", "2026-12-26 10:53:13 -0700", "run",   "run_3"),
    ("2026-12-26 10:53:13 -0700", "2026-12-26 10:57:40 -0700", "other", "run_3_race_start_gate_wait"),
    ("2026-12-26 10:57:40 -0700", "2026-12-26 11:00:05 -0700", "run",   "run_3"),
    ("2026-12-26 11:00:05 -0700", "2026-12-26 11:04:34 -0700", "other", "lift_3_queue"),
    ("2026-12-26 11:04:34 -0700", "2026-12-26 11:10:19 -0700", "other", "lift_3"),
    ("2026-12-26 11:10:19 -0700", "2026-12-26 11:10:25 -0700", "other", "pre_run_4_top_transition"),
    ("2026-12-26 11:10:25 -0700", "2026-12-26 11:15:25 -0700", "run",   "run_4"),
    ("2026-12-26 11:15:25 -0700", "2026-12-26 11:19:56 -0700", "other", "run_4_race_start_gate_wait"),
    ("2026-12-26 11:19:56 -0700", "2026-12-26 11:21:59 -0700", "run",   "run_4"),
    ("2026-12-26 11:21:59 -0700", "2026-12-26 11:25:00 -0700", "other", "lift_4_queue"),
    ("2026-12-26 11:25:00 -0700", "2026-12-26 11:31:30 -0700", "other", "lift_4"),
    ("2026-12-26 11:31:30 -0700", "2026-12-26 11:32:19 -0700", "other", "pre_run_5_top_transition"),
    ("2026-12-26 11:32:19 -0700", "2026-12-26 11:39:01 -0700", "run",   "run_5"),
    ("2026-12-26 11:39:01 -0700", "2026-12-26 11:43:08 -0700", "other", "run_5_race_start_gate_wait"),
    ("2026-12-26 11:43:08 -0700", "2026-12-26 11:45:12 -0700", "run",   "run_5"),
    ("2026-12-26 11:45:12 -0700", "2026-12-26 11:47:28 -0700", "other", "lift_5_queue"),
    ("2026-12-26 11:47:28 -0700", "2026-12-26 11:53:10 -0700", "other", "lift_5"),
    ("2026-12-26 11:53:10 -0700", "2026-12-26 11:53:16 -0700", "other", "pre_run_6_top_transition"),
    ("2026-12-26 11:53:16 -0700", "2026-12-26 11:57:25 -0700", "run",   "run_6"),
    ("2026-12-26 11:57:25 -0700", "2026-12-26 12:02:10 -0700", "other", "run_6_race_start_gate_wait"),
    ("2026-12-26 12:02:10 -0700", "2026-12-26 12:05:34 -0700", "run",   "run_6"),
    ("2026-12-26 12:05:34 -0700", "2026-12-26 12:53:41 -0700", "other", "midday_lodge_lunch_break"),
    ("2026-12-26 12:53:41 -0700", "2026-12-26 13:00:38 -0700", "other", "lift_6"),
    ("2026-12-26 13:00:38 -0700", "2026-12-26 13:01:14 -0700", "other", "pre_run_7_top_transition"),
    ("2026-12-26 13:01:14 -0700", "2026-12-26 13:02:05 -0700", "run",   "run_7"),
    ("2026-12-26 13:02:05 -0700", "2026-12-26 13:13:14 -0700", "other", "lift_7_peak2peak_queue"),
    ("2026-12-26 13:13:14 -0700", "2026-12-26 13:28:22 -0700", "other", "lift_7_peak2peak_gondola"),
    ("2026-12-26 13:28:22 -0700", "2026-12-26 13:37:12 -0700", "other", "pre_run_8_whistler_top_wait"),
    ("2026-12-26 13:37:12 -0700", "2026-12-26 13:37:55 -0700", "run",   "run_8"),
    ("2026-12-26 13:37:55 -0700", "2026-12-26 13:39:58 -0700", "other", "run_8_powder_wipeout_recovery"),
    ("2026-12-26 13:39:58 -0700", "2026-12-26 14:13:56 -0700", "run",   "run_8"),
    ("2026-12-26 14:13:56 -0700", "2026-12-26 14:17:28 -0700", "other", "lift_8_queue"),
    ("2026-12-26 14:17:28 -0700", "2026-12-26 14:27:22 -0700", "other", "lift_8"),
    ("2026-12-26 14:27:22 -0700", "2026-12-26 14:30:56 -0700", "other", "pre_run_9_top_transition"),
    ("2026-12-26 14:30:56 -0700", "2026-12-26 14:40:41 -0700", "run",   "run_9a_ski_to_whistler_village"),
    ("2026-12-26 14:40:41 -0700", "2026-12-26 15:10:00 -0700", "other", "whistler_village_walk_and_shuttle"),
    ("2026-12-26 16:48:00 -0700", "2026-12-26 17:00:00 -0700", "other", "evening_usb_log_pull"),
]

DEC26_RUN_TIERS: dict[str, str] = {
    "run_1": "clean_chest_rabbit2",
    "run_2": "clean_chest_rabbit2",
    "run_3": "clean_chest_rabbit2_race",
    "run_4": "clean_chest_rabbit2_race",
    "run_5": "clean_chest_rabbit2_race",
    "run_6": "clean_chest_rabbit2_race",
    "run_7": "clean_chest_rabbit2",
    "run_8": "clean_chest_rabbit2",
    "run_9a_ski_to_whistler_village": "clean_chest_rabbit2",
}


def ts_epoch(str_dt: str) -> float:
    return dt.datetime.strptime(str_dt, "%Y-%m-%d %H:%M:%S %z").timestamp()


def fmt_iso(ep: float, tz: dt.timezone = DEFAULT_TZ) -> str:
    return dt.datetime.fromtimestamp(ep, tz=tz).isoformat(timespec="milliseconds")


def fmt_hms(ep: float, tz: dt.timezone = DEFAULT_TZ) -> str:
    return dt.datetime.fromtimestamp(ep, tz=tz).strftime("%H:%M:%S")


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (
        math.sin(math.radians(lat2 - lat1) / 2.0) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2.0) ** 2
    )
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def find_latest_slopes_log_dir(repo_root: Path) -> Path | None:
    candidates: list[Path] = []
    search_bases = [
        repo_root / "data",
        repo_root / "December-26 data",
        repo_root / "firmware" / "logs",
    ]
    for base in search_bases:
        if not base.is_dir():
            continue
        for child in base.iterdir():
            if not child.is_dir():
                continue
            if (child / "events.csv").is_file() and (child / "heartbeats.csv").is_file() and list(child.glob("*.slopes")):
                candidates.append(child)
            for grand in child.iterdir():
                if (
                    grand.is_dir()
                    and (grand / "events.csv").is_file()
                    and (grand / "heartbeats.csv").is_file()
                    and list(grand.glob("*.slopes"))
                ):
                    candidates.append(grand)
    return max(candidates, key=lambda p: p.name) if candidates else None


def load_slopes_gps(zpath: Path, member: str = "RawGPS.csv") -> np.ndarray:
    """Load headerless Slopes GPS table: [t, lat, lon, alt, course, spd, hacc, vacc]."""
    rows: list[list[float]] = []
    with zipfile.ZipFile(zpath) as z:
        names = set(z.namelist())
        target = member if member in names else ("GPS.csv" if "GPS.csv" in names else member)
        for line in z.read(target).decode("utf-8").splitlines():
            if line.strip():
                rows.append([float(x) for x in line.split(",")])
    if not rows:
        return np.zeros((0, 6), dtype=float)
    arr = np.array(rows, dtype=float)
    return arr[np.argsort(arr[:, 0])]


def load_slopes_actions(zpath: Path) -> list[tuple[float, float, str]]:
    """Parse Slopes Metadata.xml <actions> into [(start_epoch, end_epoch, 'Run_1'|'Lift_1'), ...]."""
    with zipfile.ZipFile(zpath) as z:
        if "Metadata.xml" not in z.namelist():
            return []
        root = ET.fromstring(z.read("Metadata.xml").decode("utf-8"))
    actions_el = root.find("actions")
    if actions_el is None:
        return []
    out: list[tuple[float, float, str]] = []
    for a in actions_el:
        at = a.attrib
        if "start" in at and "end" in at and "type" in at:
            num = at.get("numberOfType", "0")
            out.append((ts_epoch(at["start"]), ts_epoch(at["end"]), f"{at['type']}_{num}"))
    return sorted(out, key=lambda x: x[0])


def interp_gps_at(
    pts: np.ndarray, t: float, max_gap_s: float = 30.0
) -> tuple[float, float, float, float] | None:
    """Return (lat, lon, alt_m, speed_mps) interpolated at epoch t, or None if outside track."""
    if len(pts) == 0:
        return None
    ts = pts[:, 0]
    if t < ts[0] - 2.0 or t > ts[-1] + 2.0:
        return None
    idx = int(np.searchsorted(ts, t))
    if idx == 0:
        return (float(pts[0, 1]), float(pts[0, 2]), float(pts[0, 3]), max(0.0, float(pts[0, 5])))
    if idx >= len(ts):
        return (float(pts[-1, 1]), float(pts[-1, 2]), float(pts[-1, 3]), max(0.0, float(pts[-1, 5])))
    t0, t1 = float(ts[idx - 1]), float(ts[idx])
    gap = t1 - t0
    if gap > max_gap_s:
        if abs(t - t0) <= 3.0:
            return (float(pts[idx - 1, 1]), float(pts[idx - 1, 2]), float(pts[idx - 1, 3]), max(0.0, float(pts[idx - 1, 5])))
        if abs(t1 - t) <= 3.0:
            return (float(pts[idx, 1]), float(pts[idx, 2]), float(pts[idx, 3]), max(0.0, float(pts[idx, 5])))
        w = (t - t0) / gap
        lat = (1 - w) * pts[idx - 1, 1] + w * pts[idx, 1]
        lon = (1 - w) * pts[idx - 1, 2] + w * pts[idx, 2]
        alt = (1 - w) * pts[idx - 1, 3] + w * pts[idx, 3]
        return (float(lat), float(lon), float(alt), 0.0)
    w = (t - t0) / gap if gap > 0 else 0.0
    lat = (1 - w) * pts[idx - 1, 1] + w * pts[idx, 1]
    lon = (1 - w) * pts[idx - 1, 2] + w * pts[idx, 2]
    alt = (1 - w) * pts[idx - 1, 3] + w * pts[idx, 3]
    spd = (1 - w) * max(0.0, float(pts[idx - 1, 5])) + w * max(0.0, float(pts[idx, 5]))
    return (float(lat), float(lon), float(alt), float(spd))


def estimate_session_ts0(
    session_events: list[dict[str, str]],
    skier_gps: np.ndarray,
    search_step_s: float = 1.0,
) -> tuple[float, float] | None:
    """Estimate `ts_ms = 0` Unix epoch for an unsynced session by correlating signed STEER commands
    against 1 Hz Skier GPS heading rate (`deg/s`). Returns `(best_ts0_epoch, z_score)` or None.
    """
    steers = [e for e in session_events if e.get("type") == "STEER"]
    if len(steers) < 3 or len(skier_gps) < 10:
        return None

    t_gps0 = math.ceil(float(skier_gps[0, 0]))
    t_gps1 = math.floor(float(skier_gps[-1, 0]))
    if t_gps1 - t_gps0 < 30:
        return None

    # Pad the search grid by +-5400 s (90 min) of zero turn-rate outside `[t_gps0, t_gps1]` so sessions
    # powered on BEFORE Slopes GPS recording began (e.g. Dec 26 Session 83 booting 36 min early) are not
    # edge-clipped by `np.correlate(..., mode="valid")`.
    pad_s = 5400.0
    grid = np.arange(t_gps0 - pad_s, t_gps1 + pad_s + 1, search_step_s, dtype=float)
    # Build 1 Hz unwrapped Doppler course turn-rate series (positive = right/CW, negative = left/CCW)
    valid = (skier_gps[:, 5] >= 1.2) & (skier_gps[:, 4] >= 0)
    if np.sum(valid) < 8:
        return None
    vgps = skier_gps[valid]
    c_unwrap = np.zeros(len(vgps), dtype=float)
    c_unwrap[0] = vgps[0, 4]
    for i in range(1, len(vgps)):
        c_unwrap[i] = c_unwrap[i - 1] + ((vgps[i, 4] - vgps[i - 1, 4] + 180.0) % 360.0 - 180.0)
    hdg_grid = np.interp(grid, vgps[:, 0], c_unwrap)
    spd_grid = np.interp(grid, skier_gps[:, 0], np.maximum(0.0, skier_gps[:, 5]), left=0.0, right=0.0)
    omega = np.gradient(hdg_grid, search_step_s)
    omega[spd_grid < 1.2] = 0.0

    # Build session command impulse series on relative seconds from min ts_ms
    rel_t0_ms = min(int(e["ts_ms"]) for e in steers)
    rel_t1_ms = max(int(e["ts_ms"]) + int(e.get("duration_ms") or 500) for e in steers)
    cmd_len = int(math.ceil((rel_t1_ms - rel_t0_ms) / 1000.0 / search_step_s)) + 6
    cmd = np.zeros(cmd_len, dtype=float)
    for e in steers:
        sgn = 1.0 if e.get("subtype") == "RIGHT" else -1.0
        st_s = (int(e["ts_ms"]) - rel_t0_ms) / 1000.0
        dur_s = max(0.3, int(e.get("duration_ms") or 400) / 1000.0)
        # Skier heading response peaks ~0.5..3.5 s after cue onset
        i0 = max(0, int(round((st_s + 0.5) / search_step_s)))
        i1 = min(cmd_len, int(round((st_s + dur_s + 3.0) / search_step_s)) + 1)
        cmd[i0:i1] += sgn

    if np.all(cmd == 0) or len(omega) <= len(cmd):
        return None
    corr = np.correlate(omega - np.mean(omega), cmd - np.mean(cmd), mode="valid")
    std = float(np.std(corr))
    best_idx = int(np.argmax(corr))
    z = float((corr[best_idx] - np.mean(corr)) / std) if std > 1e-9 else 0.0
    best_rel0_epoch = float(grid[best_idx])
    best_ts0 = best_rel0_epoch - (rel_t0_ms / 1000.0)
    return (best_ts0, z)


def build_segments_from_slopes_actions(
    slopes_actions: list[tuple[float, float, str]]
) -> list[tuple[float, float, str, str]]:
    """Fallback timeline builder for general `.slopes` archives based on Metadata.xml actions."""
    segs: list[tuple[float, float, str, str]] = []
    for s0, s1, name in slopes_actions:
        if name.lower().startswith("run"):
            segs.append((s0, s1, "run", name.lower()))
        else:
            segs.append((s0, s1, "other", name.lower()))
    return segs


def speed_mean_before(pts: np.ndarray, ep: float, window_s: float = 6.0) -> float | None:
    """Mean GPS speed (m/s) in `[ep - window_s, ep]`, or None if GPS has a dropout / no coverage."""
    if len(pts) == 0:
        return None
    ts = pts[:, 0]
    if ep < ts[0] - 2.0 or ep > ts[-1] + 2.0:
        return None
    m = (ts >= ep - window_s) & (ts <= ep)
    if np.any(m):
        return float(np.mean(np.maximum(0.0, pts[m, 5])))
    # When iOS CoreLocation pauses RawGPS fixes because the skier is standing still (< ~10 m distanceFilter),
    # mean chord speed across the bracketing fix pair upper-bounds speed during the pause.
    idx = int(np.searchsorted(ts, ep - 0.5 * window_s))
    if 0 < idx < len(ts):
        gap_s = float(ts[idx] - ts[idx - 1])
        if 8.0 <= gap_s <= 180.0:
            chord_m = haversine_m(
                float(pts[idx - 1, 1]), float(pts[idx - 1, 2]),
                float(pts[idx, 1]), float(pts[idx, 2]),
            )
            v_chord = chord_m / gap_s
            if v_chord < 0.85:
                return v_chord
    return None


def speed_min_after(pts: np.ndarray, ep: float, w0: float = 1.0, w1: float = 10.0) -> float | None:
    """Minimum GPS speed (m/s) in `[ep + w0, ep + w1]`, or None on a moving GPS dropout / no coverage."""
    if len(pts) == 0:
        return None
    ts = pts[:, 0]
    if ep < ts[0] - 2.0 or ep > ts[-1] + 2.0:
        return None
    lo, hi = ep + w0, ep + w1
    cands: list[float] = []
    m = (ts >= lo) & (ts <= hi)
    if np.any(m):
        cands.append(float(np.min(np.maximum(0.0, pts[m, 5]))))
    # Distinguish an iOS CoreLocation stationary pause (`v_chord < 0.85 m/s` across a >=8 s gap overlapping
    # `[lo, hi]`, including stops where iOS emitted one last braking fix inside `[lo, hi]` and then paused
    # fixes for 10-120 s while standing still) from a moving GPS dropout (`v_chord >= 0.85 m/s`), which
    # MUST return None when no in-window fix exists so a dropout never masquerades as a 0 m/s stop!
    i0 = max(1, int(np.searchsorted(ts, lo)))
    i1 = min(len(ts) - 1, int(np.searchsorted(ts, hi)))
    for idx in range(i0, i1 + 1):
        t_a, t_b = float(ts[idx - 1]), float(ts[idx])
        gap_s = t_b - t_a
        overlap_s = min(t_b, hi) - max(t_a, lo)
        if 8.0 <= gap_s <= 180.0 and overlap_s >= 1.5:
            chord_m = haversine_m(
                float(pts[idx - 1, 1]), float(pts[idx - 1, 2]),
                float(pts[idx, 1]), float(pts[idx, 2]),
            )
            v_chord = chord_m / gap_s
            if v_chord < 0.85:
                cands.append(v_chord)
    return min(cands) if cands else None


def classify_signal_validity(
    row: dict[str, Any],
    cat: str,
    seg: str,
    tier: str,
    ep: float | None,
    skier_gps: np.ndarray,
    is_dec23: bool = False,
    is_dec24: bool = False,
    is_dec26: bool = False,
) -> str:
    rtype = row.get("type", "")
    if not rtype:
        return ""
    if cat != "run":
        return "non_run"
    if rtype not in ("STEER", "SPEED", "STOP", "ESTOP"):
        return "system_or_imu"
    if seg == "run_7a_ski_to_gondola":
        return "physical_guide_artifact"
    in_dec24_unplugged_r = (
        is_dec24
        and seg == "run_2"
        and ep is not None
        and ts_epoch(DEC24_R2_UNPLUGGED_RIGHT_WINDOW[0]) <= ep < ts_epoch(DEC24_R2_UNPLUGGED_RIGHT_WINDOW[1])
    )
    if rtype == "SPEED":
        if is_dec23:
            return "accidental_speed"
        return "valid_speed"
    if rtype == "STEER":
        if in_dec24_unplugged_r and row.get("subtype") == "RIGHT":
            return "unplugged_motor_no_haptic"
        return "shakedown_steer" if tier == "shakedown_noisy" else "valid_steer"
    if rtype == "STOP":
        if is_dec23:
            if seg in ("run_4", "run_5", "run_6"):
                return "accidental_front_m5_stop"
            if ep is not None and abs(ep - ts_epoch("2026-12-23 12:28:00 -0700")) < 3.0:
                return "accidental_front_m5_stop"
            return "attempted_stop_followed_by_estop"
        if in_dec24_unplugged_r:
            return "repurposed_stop_as_right"
        if (
            is_dec26
            and seg == "run_8"
            and ep is not None
            and ts_epoch("2026-12-26 13:37:35 -0700") <= ep <= ts_epoch("2026-12-26 13:37:52 -0700")
        ):
            # Confirmed field note: accidental FRONT_M5 ("prefer stop") press during top-of-Whistler powder wipeout
            return "accidental_front_m5_stop"
        if ep is not None:
            v_pre = speed_mean_before(skier_gps, ep)
            v_post = speed_min_after(skier_gps, ep)
            if v_pre is None or v_post is None:
                return "unverified_stop_gps_gap"
            if v_pre >= 1.0 and v_post < 0.85:
                return "valid_stop_moving"
        return "unverified_or_stationary_stop"
    if rtype == "ESTOP":
        if ep is None:
            return "unverified_estop_gps_gap"
        v_pre = speed_mean_before(skier_gps, ep)
        v_post = speed_min_after(skier_gps, ep, 1.0, 10.0)
        if v_pre is None or v_post is None:
            return "unverified_estop_gps_gap"
        if v_pre >= 1.0 and v_post < 0.85:
            return "valid_estop_moving"
        return "stationary_or_repeat_estop"
    return "system_or_imu"


def align_dataset(
    events: list[dict[str, str]],
    hbs: list[dict[str, str]],
    guide_gps: np.ndarray,
    skier_gps: np.ndarray,
    slopes_actions: list[tuple[float, float, str]],
    *,
    is_dec23: bool = False,
    is_dec24: bool = False,
    is_dec26: bool = False,
    same_phone: bool | None = None,
    session_ts0_overrides: dict[int, float] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[int, float]]:
    """Enrich event and heartbeat records with GPS-aligned timestamps, run/other segments, and validity."""
    if same_phone is None:
        same_phone = guide_gps is skier_gps

    ts0_map: dict[int, float] = {}
    if is_dec23:
        ts0_map.update(DEC23_SESSION_TS0)
    if is_dec24:
        ts0_map.update(DEC24_SESSION_TS0)
    if is_dec26:
        ts0_map.update(DEC26_SESSION_TS0)
    if session_ts0_overrides:
        ts0_map.update(session_ts0_overrides)

    sids = sorted({int(r["session_id"]) for r in events + hbs})
    rows_by_sid: dict[int, list[dict[str, str]]] = {sid: [] for sid in sids}
    ev_by_sid: dict[int, list[dict[str, str]]] = {sid: [] for sid in sids}
    for r in events:
        ev_by_sid[int(r["session_id"])].append(r)
        rows_by_sid[int(r["session_id"])].append(r)
    for r in hbs:
        rows_by_sid[int(r["session_id"])].append(r)

    sid_dur_s: dict[int, float] = {
        sid: (max((int(r["ts_ms"]) for r in rows_by_sid[sid]), default=0) / 1000.0)
        for sid in sids
    }
    sid_sync_min: dict[int, float] = {}
    sid_sync_max: dict[int, float] = {}
    for sid in sids:
        us = [float(r["unix_s"]) for r in rows_by_sid[sid] if r.get("unix_s")]
        if us:
            sid_sync_min[sid] = min(us)
            sid_sync_max[sid] = max(us)

    sid_fw: dict[int, int] = {}
    for e in events:
        if e.get("type") == "BOOT":
            for tok in (e.get("detail") or "").split():
                if tok.startswith("fw="):
                    try:
                        sid_fw[int(e["session_id"])] = int(tok.split("=", 1)[1])
                    except ValueError:
                        pass

    # Detect prior-day flash carryover sessions:
    #   (a) any session whose own TIME_SYNC (or a later session's TIME_SYNC on flash) precedes
    #       today's Slopes GPS start by > 4 hours, OR
    #   (b) any earlier session recorded under an older firmware build (`fw < min_active_day_fw`)
    #       left on flash from before reflashing without formatting.
    prior_day_sids: set[int] = set()
    gps_t0 = float(skier_gps[0, 0]) if len(skier_gps) > 0 else None
    gps_t1 = float(skier_gps[-1, 0]) if len(skier_gps) > 0 else None
    if gps_t0 is not None and gps_t1 is not None:
        cutoff_ep = gps_t0 - 14400.0
        for sid in sids:
            later_syncs = [sid_sync_min[s2] for s2 in sids if s2 >= sid and s2 in sid_sync_min]
            if later_syncs and min(later_syncs) < cutoff_ep:
                prior_day_sids.add(sid)
        active_fws = [
            sid_fw[sid]
            for sid in sids
            if sid in sid_fw
            and (
                (sid in ts0_map and ts0_map[sid] >= cutoff_ep)
                or (sid in sid_sync_min and sid_sync_min[sid] >= cutoff_ep)
            )
        ]
        if active_fws:
            min_active_fw = min(active_fws)
            for sid in sids:
                later_old = [sid_fw[s2] for s2 in sids if s2 >= sid and s2 in sid_fw and sid_fw[s2] < min_active_fw]
                if later_old:
                    prior_day_sids.add(sid)

    # Build occupied wall-clock spans [start_ep, end_ep] for already-known sessions so auto-estimated
    # unsynced sessions respect monotonic session ordering and never overlap an anchored session.
    anchored_spans: dict[int, tuple[float, float]] = {}
    for sid in sids:
        if sid in prior_day_sids:
            continue
        if sid in ts0_map:
            anchored_spans[sid] = (ts0_map[sid], ts0_map[sid] + sid_dur_s[sid])
        elif sid in sid_sync_min:
            anchored_spans[sid] = (sid_sync_min[sid], sid_sync_max[sid])

    def _span_compatible(cand_sid: int, cand_ts0: float) -> bool:
        c0, c1 = cand_ts0, cand_ts0 + sid_dur_s[cand_sid]
        for asid, (a0, a1) in anchored_spans.items():
            # Allow tiny 2 s clock jitter at session boundaries, but forbid overlap or order inversion
            if cand_sid < asid and c1 > a0 + 2.0:
                return False
            if cand_sid > asid and c0 < a1 - 2.0:
                return False
        return True

    # Auto-estimate remaining unsynced non-carryover sessions, accepting highest z-score first
    candidates: list[tuple[float, int, float]] = []
    for sid in sids:
        if sid in ts0_map or sid in prior_day_sids or sid in sid_sync_min:
            continue
        est = estimate_session_ts0(ev_by_sid[sid], skier_gps)
        if est is not None and est[1] >= 3.0:
            candidates.append((est[1], sid, est[0]))
    for _, sid, est_ts0 in sorted(candidates, reverse=True):
        if _span_compatible(sid, est_ts0):
            ts0_map[sid] = est_ts0
            anchored_spans[sid] = (est_ts0, est_ts0 + sid_dur_s[sid])

    # Backward cumulative-duration carryover check: when `kLogFwTag` was not bumped across days
    # (e.g. Dec 24 -> Dec 25 14.5h overnight sleep test -> Dec 26 ski day), walk backwards from
    # today's earliest anchored session; once cumulative prior uptime precedes `gps_t0 - 4h`, all
    # those earlier sessions (and any sessions before them) are prior-day flash carryover.
    if gps_t0 is not None and anchored_spans:
        cutoff_ep = gps_t0 - 14400.0
        earliest_sid = min(anchored_spans.keys())
        earliest_start = anchored_spans[earliest_sid][0]
        if earliest_start <= gps_t0 + 1800.0:
            cum_back_s = 0.0
            for prev_sid in sorted((s for s in sids if s < earliest_sid), reverse=True):
                cum_back_s += sid_dur_s[prev_sid]
                if earliest_start - cum_back_s < cutoff_ep:
                    for old_sid in sids:
                        if old_sid <= prev_sid:
                            prior_day_sids.add(old_sid)
                    break
    if is_dec26:
        # Sessions 12..82 on flash are Dec 23..25 carryover (including Dec 25 USB reflash/bench boots 71..82)
        for s in sids:
            if s <= 82:
                prior_day_sids.add(s)

    if is_dec23:
        parsed_segments = [(ts_epoch(s), ts_epoch(e), cat, lbl) for s, e, cat, lbl in DEC23_TIMELINE_SEGMENTS]
        run_tiers = DEC23_RUN_TIERS
    elif is_dec24:
        parsed_segments = [(ts_epoch(s), ts_epoch(e), cat, lbl) for s, e, cat, lbl in DEC24_TIMELINE_SEGMENTS]
        run_tiers = DEC24_RUN_TIERS
    elif is_dec26:
        parsed_segments = [(ts_epoch(s), ts_epoch(e), cat, lbl) for s, e, cat, lbl in DEC26_TIMELINE_SEGMENTS]
        run_tiers = DEC26_RUN_TIERS
    else:
        parsed_segments = build_segments_from_slopes_actions(slopes_actions)
        run_tiers = {}

    first_day_sid = min(anchored_spans.keys()) if anchored_spans else None

    def classify_rec(sid: int, ep: float | None) -> tuple[str, str]:
        if sid in prior_day_sids:
            return ("other", "prior_day_flash_carryover")
        if ep is None:
            if is_dec23 and 13 <= sid <= 24:
                return ("other", "dead_batt_boot_morning")
            if is_dec23 and 27 <= sid <= 48:
                return ("other", "dead_batt_boot_afternoon")
            if first_day_sid is not None and sid < first_day_sid:
                return ("other", "pre_ski_bench_or_sleep")
            return ("other", "unanchored_boot")
        for s0, s1, cat, lbl in parsed_segments:
            if s0 <= ep < s1:
                return (cat, lbl)
        return ("other", "other_unclassified")

    def get_slopes_action(sid: int, ep: float | None) -> str:
        if ep is None or sid in prior_day_sids:
            return ""
        for s0, s1, name in slopes_actions:
            if s0 <= ep <= s1:
                return name
        return "none"

    def enrich(rows: list[dict[str, str]]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for r in rows:
            sid = int(r["session_id"])
            ts_ms = int(r["ts_ms"])
            if sid in prior_day_sids:
                if r.get("unix_s"):
                    ep: float | None = float(r["unix_s"])
                    wtime = fmt_iso(ep)
                    tsrc = "prior_day_device_sync"
                else:
                    ep = None
                    wtime = ""
                    tsrc = "prior_day_carryover"
            elif r.get("unix_s"):
                ep = float(r["unix_s"])
                wtime = fmt_iso(ep)  # always format in uniform DEFAULT_TZ (avoids mixed UTC boot anchors)
                tsrc = "device_sync"
            elif sid in ts0_map:
                ep = ts0_map[sid] + ts_ms / 1000.0
                wtime = fmt_iso(ep)
                tsrc = "slopes_aligned"
            else:
                ep = None
                wtime = ""
                tsrc = "unanchored_0s_boot"

            cat, seg = classify_rec(sid, ep)
            tier = run_tiers.get(seg, "clean_run" if cat == "run" else "non_run")
            sig_val = classify_signal_validity(
                r, cat, seg, tier, ep, skier_gps, is_dec23=is_dec23, is_dec24=is_dec24, is_dec26=is_dec26
            )

            g_alt = g_spd = s_alt = s_spd = dist_s = ""
            if ep is not None and sid not in prior_day_sids:
                gi = interp_gps_at(guide_gps, ep)
                si = interp_gps_at(skier_gps, ep)
                if gi is not None:
                    g_alt, g_spd = f"{gi[2]:.1f}", f"{gi[3]:.2f}"
                if si is not None:
                    s_alt, s_spd = f"{si[2]:.1f}", f"{si[3]:.2f}"
                if not same_phone and gi is not None and si is not None:
                    dist_s = f"{haversine_m(gi[0], gi[1], si[0], si[1]):.1f}"

            nr: dict[str, Any] = dict(r)
            nr.update(
                {
                    "aligned_wall_time": wtime,
                    "aligned_unix_s": f"{ep:.3f}" if ep is not None else "",
                    "time_source": tsrc,
                    "category": cat,
                    "segment": seg,
                    "run_tier": tier,
                    "signal_validity": sig_val,
                    "slopes_action": get_slopes_action(sid, ep),
                    "guide_alt_m": g_alt,
                    "guide_speed_mps": g_spd,
                    "skier_alt_m": s_alt,
                    "skier_speed_mps": s_spd,
                    "guide_skier_dist_m": dist_s,
                }
            )
            out.append(nr)
        return out

    return enrich(events), enrich(hbs), ts0_map


def print_alignment_summary(
    ev_out: list[dict[str, Any]],
    hb_out: list[dict[str, Any]],
    skier_gps: np.ndarray,
) -> None:
    print("=== 1. RUNS VS OTHER SUMMARY ===")
    carry_hb = [h for h in hb_out if h["segment"] == "prior_day_flash_carryover"]
    carry_ev = [e for e in ev_out if e["segment"] == "prior_day_flash_carryover"]
    if carry_hb or carry_ev:
        c_sids = sorted({int(r["session_id"]) for r in carry_hb + carry_ev})
        print(
            f"  [PRIOR-DAY CARRYOVER EXCLUDED FROM TODAY] sessions={c_sids[0]}..{c_sids[-1]} "
            f"| heartbeats={len(carry_hb)} | events={len(carry_ev)}"
        )
    for cat in ("run", "other"):
        chb = [h for h in hb_out if h["category"] == cat and h["segment"] != "prior_day_flash_carryover"]
        cev = [
            e
            for e in ev_out
            if e["category"] == cat
            and e["segment"] != "prior_day_flash_carryover"
            and not (e["type"] == "SLEEP" and e["subtype"] == "PROMPT")
        ]
        prompts = sum(
            1
            for e in ev_out
            if e["category"] == cat
            and e["segment"] != "prior_day_flash_carryover"
            and e["type"] == "SLEEP"
            and e["subtype"] == "PROMPT"
        )
        cmds = Counter(
            f"{e['type']}:{e['subtype']}"
            for e in cev
            if e["type"] in ("STEER", "SPEED", "STOP") or (e["type"] == "ESTOP" and e["subtype"].startswith("END_"))
        )
        hb_secs = sum(30.0 if h.get("sleeping") == "1" else 5.0 for h in chb)
        print(
            f"  [{cat.upper():5s}] heartbeats={len(chb):4d} (~{hb_secs/60.0:5.1f} min) | "
            f"events={len(cev):4d} (SLEEP:PROMPT={prompts})"
        )
        print(
            f"    STEER:L={cmds['STEER:LEFT']} STEER:R={cmds['STEER:RIGHT']} "
            f"FASTER={cmds['SPEED:FASTER']} SLOWER={cmds['SPEED:SLOWER']} "
            f"STOP={cmds['STOP:STOP']} ESTOP={cmds['ESTOP:END_BOTH_BACK'] + cmds['ESTOP:END_DEDICATED_BTN']}"
        )

    print("\n=== 2. DOWNHILL RUN STOP / ESTOP GPS SPEED AUDIT ===")
    for e in ev_out:
        if e["category"] != "run":
            continue
        if e["type"] == "STOP" or (e["type"] == "ESTOP" and e["subtype"].startswith("START_")):
            ep = float(e["aligned_unix_s"]) if e["aligned_unix_s"] else None
            v_pre = speed_mean_before(skier_gps, ep) if ep is not None else None
            v_post = speed_min_after(skier_gps, ep) if ep is not None else None
            vp_s = f"{v_pre:4.1f}" if v_pre is not None else "   ?"
            va_s = f"{v_post:4.1f}" if v_post is not None else "   ?"
            wt = e["aligned_wall_time"][11:19] if len(e["aligned_wall_time"]) >= 19 else "-"
            print(
                f"  {e['segment']:22s} {wt}  {e['type']:5s} {e['subtype']:20s} "
                f"skier={vp_s}->{va_s} m/s  [{e['signal_validity']}]"
            )

    spd_runs = [e for e in ev_out if e["category"] == "run" and e["type"] == "SPEED"]
    holds = [
        int(tok.split("=", 1)[1])
        for e in spd_runs
        for tok in (e.get("detail") or "").split()
        if tok.startswith("hold_ms=")
    ]
    if holds:
        short = sum(1 for h in holds if h <= 150)
        med = sorted(holds)[len(holds) // 2]
        print(f"\n=== 3. IN-RUN SPEED TRIGGER HOLD AUDIT ===")
        print(f"  In-run SPEED triggers: n={len(holds)}, median hold={med} ms, <=150 ms={short}/{len(holds)}")


def _slopes_source_device(zpath: Path) -> str:
    try:
        with zipfile.ZipFile(zpath) as z:
            if "Metadata.xml" in z.namelist():
                root = ET.fromstring(z.read("Metadata.xml").decode("utf-8"))
                return root.attrib.get("sourceDevice", "")
    except Exception:
        pass
    return ""


def resolve_slopes_files(log_dir: Path, guide_arg: str | None, skier_arg: str | None) -> tuple[Path, Path]:
    if guide_arg and skier_arg:
        return Path(guide_arg), Path(skier_arg)
    slopes = sorted(log_dir.glob("*.slopes"))
    guide_p = Path(guide_arg) if guide_arg else next((p for p in slopes if "guide" in p.name.lower()), None)
    skier_p = Path(skier_arg) if skier_arg else next((p for p in slopes if "skier" in p.name.lower()), None)

    # When two .slopes archives exist and only one is labeled in its filename (e.g. `... - skier ...slopes`
    # alongside `December 26, 2026 - Whistler Blackcomb.slopes`), pair the unlabeled archive with the other role
    # (also recognizing known device IDs: Skier = iPhone14,7, Guide = iPhone15,2).
    if len(slopes) >= 2:
        if skier_p is None:
            skier_p = next((p for p in slopes if p != guide_p and _slopes_source_device(p) == "iPhone14,7"), None)
        if guide_p is None:
            guide_p = next((p for p in slopes if p != skier_p and _slopes_source_device(p) == "iPhone15,2"), None)
        if skier_p is not None and guide_p is None:
            guide_p = next((p for p in slopes if p != skier_p), None)
        elif guide_p is not None and skier_p is None:
            skier_p = next((p for p in slopes if p != guide_p), None)

    if skier_p is None and slopes:
        skier_p = slopes[0]
    if guide_p is None:
        guide_p = skier_p  # single-phone fallback
    if guide_p is None or skier_p is None:
        raise FileNotFoundError(f"No .slopes archive found in {log_dir}")
    return guide_p, skier_p


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("log_dir", nargs="?", help="Folder containing events.csv, heartbeats.csv, and *.slopes")
    parser.add_argument("--guide-slopes", help="Explicit path to guide .slopes zip archive")
    parser.add_argument("--skier-slopes", help="Explicit path to skier .slopes zip archive")
    parser.add_argument("--no-write", action="store_true", help="Print alignment audit without writing *_aligned.csv")
    args = parser.parse_args()

    log_dir = Path(args.log_dir) if args.log_dir else find_latest_slopes_log_dir(repo_root)
    if log_dir is None or not (log_dir / "events.csv").is_file() or not (log_dir / "heartbeats.csv").is_file():
        print("Error: could not find events.csv and heartbeats.csv. Pass a log directory path.", file=sys.stderr)
        return 1

    try:
        guide_p, skier_p = resolve_slopes_files(log_dir, args.guide_slopes, args.skier_slopes)
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    with (log_dir / "events.csv").open(newline="", encoding="utf-8") as f:
        ev_reader = csv.DictReader(f)
        ev_fields = [c for c in (ev_reader.fieldnames or []) if c not in EXTRA_COLS]
        events = list(ev_reader)
    with (log_dir / "heartbeats.csv").open(newline="", encoding="utf-8") as f:
        hb_reader = csv.DictReader(f)
        hb_fields = [c for c in (hb_reader.fieldnames or []) if c not in EXTRA_COLS]
        hbs = list(hb_reader)

    same_phone = guide_p.resolve() == skier_p.resolve()
    guide_gps = load_slopes_gps(guide_p, "RawGPS.csv")
    skier_gps = guide_gps if same_phone else load_slopes_gps(skier_p, "RawGPS.csv")
    slopes_actions = load_slopes_actions(skier_p)
    is_dec23 = "2026-12-23_162837" in log_dir.name
    is_dec24 = "2026-12-24_180129" in log_dir.name
    is_dec26 = "2026-12-26_165248" in log_dir.name

    ev_out, hb_out, ts0_map = align_dataset(
        events,
        hbs,
        guide_gps,
        skier_gps,
        slopes_actions,
        is_dec23=is_dec23,
        is_dec24=is_dec24,
        is_dec26=is_dec26,
        same_phone=same_phone,
    )

    note = f" [single .slopes archive: {skier_p.name}]" if same_phone else ""
    print(f"Aligned log directory: {log_dir} (sessions anchored: {sorted(ts0_map.keys())}){note}\n")
    print_alignment_summary(ev_out, hb_out, skier_gps)

    if not args.no_write:
        with (log_dir / "events_aligned.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=ev_fields + EXTRA_COLS)
            w.writeheader()
            w.writerows(ev_out)
        with (log_dir / "heartbeats_aligned.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=hb_fields + EXTRA_COLS)
            w.writeheader()
            w.writerows(hb_out)
        print(f"\nWrote {len(ev_out)} rows to {log_dir / 'events_aligned.csv'}")
        print(f"Wrote {len(hb_out)} rows to {log_dir / 'heartbeats_aligned.csv'}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
