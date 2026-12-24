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

    grid = np.arange(t_gps0, t_gps1 + 1, search_step_s, dtype=float)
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
    spd_grid = np.interp(grid, skier_gps[:, 0], np.maximum(0.0, skier_gps[:, 5]))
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
    m = (ts >= ep + w0) & (ts <= ep + w1)
    if np.any(m):
        return float(np.min(np.maximum(0.0, pts[m, 5])))
    # Distinguish an iOS CoreLocation stationary pause (`v_chord < 0.85 m/s` across the gap, which
    # upper-bounds minimum speed by the Mean Value Theorem) from a moving GPS dropout (`v_chord >= 0.85 m/s`),
    # which MUST return None so a GPS dropout never masquerades as a 0 m/s stop!
    idx = int(np.searchsorted(ts, ep + 0.5 * (w0 + w1)))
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


def classify_signal_validity(
    row: dict[str, Any],
    cat: str,
    seg: str,
    tier: str,
    ep: float | None,
    skier_gps: np.ndarray,
    is_dec23: bool = False,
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
    if rtype == "SPEED":
        if is_dec23:
            return "accidental_speed"
        return "valid_speed"
    if rtype == "STEER":
        return "shakedown_steer" if tier == "shakedown_noisy" else "valid_steer"
    if rtype == "STOP":
        if is_dec23:
            if seg in ("run_4", "run_5", "run_6"):
                return "accidental_front_m5_stop"
            if ep is not None and abs(ep - ts_epoch("2026-12-23 12:28:00 -0700")) < 3.0:
                return "accidental_front_m5_stop"
            return "attempted_stop_followed_by_estop"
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
    session_ts0_overrides: dict[int, float] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[int, float]]:
    """Enrich event and heartbeat records with GPS-aligned timestamps, run/other segments, and validity."""
    ts0_map: dict[int, float] = {}
    if is_dec23:
        ts0_map.update(DEC23_SESSION_TS0)
    if session_ts0_overrides:
        ts0_map.update(session_ts0_overrides)

    # Auto-estimate any remaining unsynced sessions that contain STEER events
    sids = sorted({int(r["session_id"]) for r in events + hbs})
    for sid in sids:
        if sid in ts0_map:
            continue
        se = [e for e in events if int(e["session_id"]) == sid]
        if any(e.get("unix_s") for e in se):
            continue
        est = estimate_session_ts0(se, skier_gps)
        if est is not None and est[1] >= 3.0:
            ts0_map[sid] = est[0]

    parsed_segments = (
        [(ts_epoch(s), ts_epoch(e), cat, lbl) for s, e, cat, lbl in DEC23_TIMELINE_SEGMENTS]
        if is_dec23
        else build_segments_from_slopes_actions(slopes_actions)
    )
    run_tiers = DEC23_RUN_TIERS if is_dec23 else {}

    def classify_rec(sid: int, ep: float | None) -> tuple[str, str]:
        if ep is None:
            if is_dec23 and 13 <= sid <= 24:
                return ("other", "dead_batt_boot_morning")
            if is_dec23 and 27 <= sid <= 48:
                return ("other", "dead_batt_boot_afternoon")
            return ("other", "unanchored_boot")
        for s0, s1, cat, lbl in parsed_segments:
            if s0 <= ep < s1:
                return (cat, lbl)
        return ("other", "other_unclassified")

    def get_slopes_action(ep: float | None) -> str:
        if ep is None:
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
            if r.get("unix_s"):
                ep: float | None = float(r["unix_s"])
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
            sig_val = classify_signal_validity(r, cat, seg, tier, ep, skier_gps, is_dec23=is_dec23)

            g_alt = g_spd = s_alt = s_spd = dist_s = ""
            if ep is not None:
                gi = interp_gps_at(guide_gps, ep)
                si = interp_gps_at(skier_gps, ep)
                if gi is not None:
                    g_alt, g_spd = f"{gi[2]:.1f}", f"{gi[3]:.2f}"
                if si is not None:
                    s_alt, s_spd = f"{si[2]:.1f}", f"{si[3]:.2f}"
                if gi is not None and si is not None:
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
                    "slopes_action": get_slopes_action(ep),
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
    for cat in ("run", "other"):
        chb = [h for h in hb_out if h["category"] == cat]
        cev = [e for e in ev_out if e["category"] == cat and not (e["type"] == "SLEEP" and e["subtype"] == "PROMPT")]
        prompts = sum(1 for e in ev_out if e["category"] == cat and e["type"] == "SLEEP" and e["subtype"] == "PROMPT")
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


def resolve_slopes_files(log_dir: Path, guide_arg: str | None, skier_arg: str | None) -> tuple[Path, Path]:
    if guide_arg and skier_arg:
        return Path(guide_arg), Path(skier_arg)
    slopes = sorted(log_dir.glob("*.slopes"))
    guide_p = Path(guide_arg) if guide_arg else next((p for p in slopes if "guide" in p.name.lower()), None)
    skier_p = Path(skier_arg) if skier_arg else next((p for p in slopes if "skier" in p.name.lower()), None)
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

    guide_gps = load_slopes_gps(guide_p, "RawGPS.csv")
    skier_gps = load_slopes_gps(skier_p, "RawGPS.csv")
    slopes_actions = load_slopes_actions(skier_p)
    is_dec23 = "2026-12-23" in log_dir.name

    ev_out, hb_out, ts0_map = align_dataset(
        events, hbs, guide_gps, skier_gps, slopes_actions, is_dec23=is_dec23
    )

    print(f"Aligned log directory: {log_dir} (sessions anchored: {sorted(ts0_map.keys())})\n")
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
