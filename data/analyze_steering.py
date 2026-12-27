#!/usr/bin/env python3
"""Post-session steering, physical turn count, bump-vs-hold, and joystick droop analysis + plots.

Consolidates the analyses and figures recorded in `notes.md` (Sections 4–6):
  1. Physical ski turn detection (`>= 10 deg` monotonic GPS heading swings while moving `>= 1.5 m/s`),
     comparing Skier vs. Guide turn counts and matching turns to active steering episodes.
  2. Bump-vs.-Hold communication protocol trajectories (`1x Quick Bump < 0.55 s` = one lane shift
     vs. `2 Bumps`, `3+ Bumps`, and `1 Long Hold >= 0.55 s`).
  3. Joystick `(peak_x, mean_y)` directionality & `-Y` thumb-droop audit, comparing opposite-motor
     bleed under legacy `atan2(x, |y|)` against the `+Y`-only upper-half-plane `computeSteer()`
     mapping and listing `STICK_GLITCH` wrap/I2C counters.
  4. Optional regeneration (`--plots`) of:
       - `runs_alignment_and_turns.png`
       - `bump_vs_hold_response.png`
       - `joystick_droop_and_mapping.png`

Usage:
  python3 data/analyze_steering.py [LOG_DIR] [--plots] [--turn-deg 10.0]

If `events_aligned.csv` is not yet present in LOG_DIR, run `python3 data/align_slopes.py` first.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import csv
import datetime as dt
import math
from pathlib import Path
import sys
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import align_slopes as asl  # noqa: E402

R_EARTH_M = 6371000.0


def parse_detail_kv(detail: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for tok in (detail or "").split():
        if "=" in tok:
            k, v = tok.split("=", 1)
            try:
                out[k] = float(v)
            except ValueError:
                out[k] = v
    return out


def compute_steer_vector_legacy(x: float, y: float, deadzone: float = 0.20) -> tuple[float, float, float]:
    """Legacy polar mapping `theta = atan2(x, |y|)` that folded -Y thumb droop onto +Y center."""
    mag = min(1.0, math.hypot(x, y))
    if mag < deadzone:
        return (0.0, 0.5, 0.0)
    theta = math.atan2(x, abs(y))
    u = (theta + 0.5 * math.pi) / math.pi
    s = 2.0 * u - 1.0
    return (s, u, abs(s))


def compute_steer_vector_pos_y(
    x: float,
    y: float,
    deadzone: float = 0.20,
    pos_y_deadband: float = 0.15,
) -> tuple[float, float, float]:
    """New upper-half-plane mapping matching `PlanEngine::computeSteer()` in `ski_plan_engine.h`:
      - Gates pure vertical pushes (`|x| < deadzone` -> silent `(0.0, 0.5, 0.0)`).
      - Clamps all `-Y` droop (`y <= pos_y_deadband` -> `y_pos = 0`).
      - Retains 'a little L/R' via `+Y > pos_y_deadband` upper rim or partial `|x|`.
    Returns `(s, u, amount)` where `s in [-1, 1]`, `u in [0, 1]`, `amount = |s| in [0, 1]`.
    """
    x = max(-1.0, min(1.0, x))
    y = max(-1.0, min(1.0, y))
    if abs(x) < deadzone:
        return (0.0, 0.5, 0.0)
    y_pos = (y - pos_y_deadband) / (1.0 - pos_y_deadband) if y > pos_y_deadband else 0.0
    rad = min(1.0, math.hypot(x, y_pos))
    r_mag = max(0.0, min(1.0, (rad - deadzone) / (1.0 - deadzone)))
    angle_frac = math.atan2(x, y_pos) / (0.5 * math.pi)
    s = max(-1.0, min(1.0, r_mag * angle_frac))
    u = 0.5 * (1.0 + s)
    return (s, u, abs(s))


def extract_run_intervals(
    aligned_events: list[dict[str, str]],
    slopes_actions: list[tuple[float, float, str]],
    is_dec23: bool = False,
    is_dec24: bool = False,
    is_dec26: bool = False,
) -> list[tuple[str, str, str, list[tuple[float, float]]]]:
    """Return ordered `[(seg_id, display_label, run_tier, [(t0, t1), ...]), ...]` for downhill runs."""
    if is_dec23:
        by_seg: dict[str, list[tuple[float, float]]] = defaultdict(list)
        order: list[str] = []
        for s_str, e_str, cat, lbl in asl.DEC23_TIMELINE_SEGMENTS:
            if cat == "run":
                if lbl not in by_seg:
                    order.append(lbl)
                by_seg[lbl].append((asl.ts_epoch(s_str), asl.ts_epoch(e_str)))
        pretty = {
            "run_1": "Run 1\n(Rabbit*)",
            "run_2": "Run 2\n(Rab/Dyn*)",
            "run_3": "Run 3\n(Dyn-Pan)",
            "run_4": "Run 4\n(2-Arm)",
            "run_5": "Run 5\n(2-Arm)",
            "run_6": "Run 6\n(2-Arm)",
            "run_7a_ski_to_gondola": "Run 7a\n(Phys*)",
        }
        return [
            (seg, pretty.get(seg, seg), asl.DEC23_RUN_TIERS.get(seg, "clean_run"), by_seg[seg])
            for seg in order
        ]

    if is_dec24:
        by_seg24: dict[str, list[tuple[float, float]]] = defaultdict(list)
        order24: list[str] = []
        for s_str, e_str, cat, lbl in asl.DEC24_TIMELINE_SEGMENTS:
            if cat == "run":
                if lbl not in by_seg24:
                    order24.append(lbl)
                by_seg24[lbl].append((asl.ts_epoch(s_str), asl.ts_epoch(e_str)))
        pretty24 = {
            "run_1": "Run 1\n(Unlinked*)",
            "run_2": "Run 2\n(Dyn-Pan)",
            "run_3": "Run 3\n(Dyn-Pan)",
            "run_4": "Run 4\n(Rabbit+Vid)",
            "run_5a_ski_to_gondola": "Run 5a\n(Rabbit)",
        }
        return [
            (seg, pretty24.get(seg, seg), asl.DEC24_RUN_TIERS.get(seg, "clean_run"), by_seg24[seg])
            for seg in order24
        ]

    if is_dec26:
        by_seg26: dict[str, list[tuple[float, float]]] = defaultdict(list)
        order26: list[str] = []
        for s_str, e_str, cat, lbl in asl.DEC26_TIMELINE_SEGMENTS:
            if cat == "run":
                if lbl not in by_seg26:
                    order26.append(lbl)
                by_seg26[lbl].append((asl.ts_epoch(s_str), asl.ts_epoch(e_str)))
        pretty26 = {
            "run_1": "Run 1\n(Base)",
            "run_2": "Run 2\n(Warmup)",
            "run_3": "Run 3\n(Race 1)",
            "run_4": "Run 4\n(Race 2)",
            "run_5": "Run 5\n(Race 3)",
            "run_6": "Run 6\n(Race 4)",
            "run_7": "Run 7\n(To P2P)",
            "run_8": "Run 8\n(Whistler)",
            "run_9a_ski_to_whistler_village": "Run 9a\n(Village)",
        }
        return [
            (seg, pretty26.get(seg, seg), asl.DEC26_RUN_TIERS.get(seg, "clean_run"), by_seg26[seg])
            for seg in order26
        ]

    runs: list[tuple[str, str, str, list[tuple[float, float]]]] = []
    for s0, s1, name in slopes_actions:
        if name.lower().startswith("run"):
            seg = name.lower()
            tier = next(
                (e["run_tier"] for e in aligned_events if e.get("segment") == seg and e.get("run_tier")),
                "clean_run",
            )
            runs.append((seg, name.replace("_", " "), tier, [(s0, s1)]))
    return runs


def detect_turns_hysteresis(
    gps_pts: np.ndarray,
    intervals: list[tuple[float, float]],
    min_angle_deg: float = 10.0,
    min_spd: float = 1.5,
    max_gap_s: float = 8.0,
) -> list[dict[str, Any]]:
    """Detect physical ski turns as monotonic unwrapped GPS course swings `>= min_angle_deg`
    between heading reversals inside continuous moving bouts (`speed >= min_spd`).
    """
    turns: list[dict[str, Any]] = []
    if len(gps_pts) == 0:
        return turns

    for t0, t1 in intervals:
        sub = gps_pts[(gps_pts[:, 0] >= t0) & (gps_pts[:, 0] <= t1)]
        bouts: list[np.ndarray] = []
        cur: list[np.ndarray] = []
        for row in sub:
            if row[5] >= min_spd and row[4] >= 0:
                if cur and (row[0] - cur[-1][0]) > max_gap_s:
                    if len(cur) >= 3:
                        bouts.append(np.array(cur))
                    cur = [row]
                else:
                    cur.append(row)
            else:
                if len(cur) >= 3:
                    bouts.append(np.array(cur))
                cur = []
        if len(cur) >= 3:
            bouts.append(np.array(cur))

        for b in bouts:
            ts = b[:, 0]
            c = b[:, 4]
            u = np.zeros(len(c), dtype=float)
            u[0] = c[0]
            for i in range(1, len(c)):
                u[i] = u[i - 1] + ((c[i] - c[i - 1] + 180.0) % 360.0 - 180.0)

            pivots = [0]
            direction = 0
            ext_idx = 0
            ext_val = u[0]
            for i in range(1, len(u)):
                if direction == 0:
                    if u[i] - u[0] >= min_angle_deg:
                        direction, ext_idx, ext_val = 1, i, u[i]
                    elif u[0] - u[i] >= min_angle_deg:
                        direction, ext_idx, ext_val = -1, i, u[i]
                elif direction == 1:
                    if u[i] >= ext_val:
                        ext_idx, ext_val = i, u[i]
                    elif ext_val - u[i] >= min_angle_deg:
                        pivots.append(ext_idx)
                        direction, ext_idx, ext_val = -1, i, u[i]
                else:
                    if u[i] <= ext_val:
                        ext_idx, ext_val = i, u[i]
                    elif u[i] - ext_val >= min_angle_deg:
                        pivots.append(ext_idx)
                        direction, ext_idx, ext_val = 1, i, u[i]
            if ext_idx != pivots[-1] and abs(u[ext_idx] - u[pivots[-1]]) >= min_angle_deg:
                pivots.append(ext_idx)

            for a_i, b_i in zip(pivots, pivots[1:]):
                dh = float(u[b_i] - u[a_i])
                if abs(dh) >= min_angle_deg:
                    turns.append(
                        {
                            "dir": "RIGHT" if dh > 0 else "LEFT",
                            "t_start": float(ts[a_i]),
                            "t_end": float(ts[b_i]),
                            "dur_s": float(ts[b_i] - ts[a_i]),
                            "d_heading": dh,
                            "avg_spd": float(np.mean(b[a_i : b_i + 1, 5])),
                        }
                    )
    return turns


def build_steering_episodes(
    steer_rows: list[dict[str, str]],
    max_gap_s: float = 2.5,
) -> list[dict[str, Any]]:
    """Group consecutive same-direction STEER events (plus STOP commands explicitly marked
    `signal_validity == 'repurposed_stop_as_right'`) within `max_gap_s` into episodes, skipping
    unplugged no-haptic steers (`signal_validity == 'unplugged_motor_no_haptic'`).

    Sorts by onset timestamp first because on-device gesture records are flushed when the
    gesture ends while carrying the start `ts_ms`.
    """
    ordered = sorted(
        (
            e
            for e in steer_rows
            if e.get("aligned_unix_s") and e.get("signal_validity") != "unplugged_motor_no_haptic"
        ),
        key=lambda e: (float(e["aligned_unix_s"]), int(e.get("ts_ms") or 0)),
    )
    episodes: list[dict[str, Any]] = []
    for e in ordered:
        t_st = float(e["aligned_unix_s"])
        dur_s = int(e.get("duration_ms") or 0) / 1000.0
        t_en = t_st + dur_s
        d = "RIGHT" if e.get("signal_validity") == "repurposed_stop_as_right" else e["subtype"]
        seg = e.get("segment", "")
        if (
            episodes
            and episodes[-1]["segment"] == seg
            and episodes[-1]["dir"] == d
            and (t_st - episodes[-1]["t_end"]) <= max_gap_s
        ):
            ep = episodes[-1]
            ep["t_end"] = max(ep["t_end"], t_en)
            ep["n_bumps"] += 1
            ep["active_dur_s"] += dur_s
            ep["max_single_dur_s"] = max(ep["max_single_dur_s"], dur_s)
            ep["events"].append(e)
        else:
            wtime = e.get("aligned_wall_time", "")
            episodes.append(
                {
                    "segment": seg,
                    "run_tier": e.get("run_tier", ""),
                    "mode": e.get("steer_mode", ""),
                    "dir": d,
                    "t_start": t_st,
                    "t_end": t_en,
                    "wtime": wtime[11:19] if len(wtime) >= 19 else "",
                    "n_bumps": 1,
                    "active_dur_s": dur_s,
                    "max_single_dur_s": dur_s,
                    "events": [e],
                }
            )
    return episodes


def match_guided_turns(
    turns: list[dict[str, Any]],
    episodes: list[dict[str, Any]],
    cue_window_s: float = 3.5,
) -> tuple[int, int]:
    """Count `(cue_window_turns, cue_direction_matched_turns)` among `turns`."""
    cued_any = 0
    cued_same = 0
    for tr in turns:
        matching = [
            ep
            for ep in episodes
            if (ep["t_start"] <= tr["t_end"] - 0.2) and (ep["t_end"] + cue_window_s >= tr["t_start"])
        ]
        if matching:
            cued_any += 1
            if any(ep["dir"] == tr["dir"] for ep in matching):
                cued_same += 1
    return cued_any, cued_same


def _interp_xy(
    ts: np.ndarray, east: np.ndarray, north: np.ndarray, t: float, max_gap_s: float = 8.0
) -> np.ndarray | None:
    idx = int(np.searchsorted(ts, t))
    if idx <= 0 or idx >= len(ts):
        return None
    dt_gap = float(ts[idx] - ts[idx - 1])
    if dt_gap > max_gap_s or dt_gap <= 0:
        return None
    w = (t - float(ts[idx - 1])) / dt_gap
    return np.array(
        [(1.0 - w) * east[idx - 1] + w * east[idx], (1.0 - w) * north[idx - 1] + w * north[idx]],
        dtype=float,
    )


def analyze_episode_trajectories(
    episodes: list[dict[str, Any]],
    skier_gps: np.ndarray,
    t_grid: np.ndarray | None = None,
) -> dict[str, Any]:
    """Compute heading-change (`deg`) and cross-track lateral shift (`m`) response curves
    relative to the skier's `[-2.5 s .. 0 s]` pre-cue velocity vector for each moving episode.
    """
    if t_grid is None:
        t_grid = np.arange(-1.0, 6.5, 0.5)
    if len(skier_gps) < 3:
        return {"t_grid": [float(x) for x in t_grid], "episodes": [], "curves": {}}

    lat0 = math.radians(float(skier_gps[0, 1]))
    s_ts = skier_gps[:, 0]
    s_east = np.radians(skier_gps[:, 2] - skier_gps[0, 2]) * R_EARTH_M * math.cos(lat0)
    s_north = np.radians(skier_gps[:, 1] - skier_gps[0, 1]) * R_EARTH_M

    analyzed: list[dict[str, Any]] = []
    for ep in episodes:
        t0, t1 = ep["t_start"], ep["t_end"]
        p0 = _interp_xy(s_ts, s_east, s_north, t0)
        p_pre = _interp_xy(s_ts, s_east, s_north, t0 - 2.5)
        if p0 is None or p_pre is None:
            continue
        v_pre = (p0 - p_pre) / 2.5
        spd0 = float(np.linalg.norm(v_pre))
        if spd0 < 1.5 or spd0 > 18.0:
            continue

        fwd_pre = v_pre / spd0
        right_pre = np.array([fwd_pre[1], -fwd_pre[0]], dtype=float)
        sgn = 1.0 if ep["dir"] == "RIGHT" else -1.0
        lat_axis = sgn * right_pre

        lat_curve: list[float] = []
        ang_curve: list[float] = []
        for dt_s in t_grid:
            pt = _interp_xy(s_ts, s_east, s_north, t0 + float(dt_s))
            pt_b = _interp_xy(s_ts, s_east, s_north, t0 + float(dt_s) - 1.0)
            if pt is None or pt_b is None:
                lat_curve.append(np.nan)
                ang_curve.append(np.nan)
                continue
            lat_curve.append(float(np.dot(pt - p0, lat_axis)))
            dv = pt - pt_b
            if float(np.linalg.norm(dv)) > 0.8:
                vn = dv / float(np.linalg.norm(dv))
                ang_curve.append(
                    math.degrees(math.atan2(float(np.dot(vn, lat_axis)), float(np.dot(vn, fwd_pre))))
                )
            else:
                ang_curve.append(np.nan)

        p_after = _interp_xy(s_ts, s_east, s_north, t1 + 2.5)
        if p_after is None:
            continue
        lat_after = float(np.dot(p_after - p0, lat_axis))

        if ep["n_bumps"] == 1 and ep["active_dur_s"] < 0.55:
            etype = "quick_bump"
        elif ep["n_bumps"] == 1:
            etype = "long_hold"
        elif ep["n_bumps"] == 2:
            etype = "multi_2"
        else:
            etype = "multi_3plus"

        tier_key = (
            "shakedown" if ep["run_tier"] == "shakedown_noisy" else "clean"
        )
        analyzed.append(
            {
                "segment": ep["segment"],
                "tier": tier_key,
                "mode": ep["mode"],
                "dir": ep["dir"],
                "time": ep["wtime"],
                "n_bumps": ep["n_bumps"],
                "active_ms": int(round(ep["active_dur_s"] * 1000)),
                "etype": etype,
                "spd_mps": round(spd0, 1),
                "lat_end_m": round(lat_after, 2),
                "lat_curve": lat_curve,
                "ang_curve": ang_curve,
            }
        )

    def summarize_curves(recs: list[dict[str, Any]], key: str) -> tuple[list[float], list[float], list[float]]:
        mat = np.array([r[key] for r in recs], dtype=float)
        return (
            [round(float(x), 2) for x in np.nanmedian(mat, axis=0)],
            [round(float(x), 2) for x in np.nanpercentile(mat, 25, axis=0)],
            [round(float(x), 2) for x in np.nanpercentile(mat, 75, axis=0)],
        )

    curves: dict[str, dict[str, Any]] = {}
    for tier_key in ("clean", "shakedown"):
        sub_t = [r for r in analyzed if r["tier"] == tier_key]
        curves[tier_key] = {}
        for gkey in ("quick_bump", "multi_2", "multi_3plus", "long_hold"):
            grp = [r for r in sub_t if r["etype"] == gkey]
            if len(grp) >= 2:
                l_med, l_25, l_75 = summarize_curves(grp, "lat_curve")
                a_med, a_25, a_75 = summarize_curves(grp, "ang_curve")
                curves[tier_key][gkey] = {
                    "n": len(grp),
                    "lat_med": l_med,
                    "lat_q25": l_25,
                    "lat_q75": l_75,
                    "ang_med": a_med,
                    "ang_q25": a_25,
                    "ang_q75": a_75,
                    "lat_end_med": round(float(np.median([r["lat_end_m"] for r in grp])), 2),
                }

    return {"t_grid": [float(x) for x in t_grid], "episodes": analyzed, "curves": curves}


def analyze_joystick_directionality(steer_rows: list[dict[str, str]]) -> dict[str, dict[str, float]]:
    """Quantify `(peak_x, mean_y)` droop and opposite-motor bleed before vs. after `+Y`-only fix."""
    stats: dict[str, dict[str, float]] = {}
    for d in ("LEFT", "RIGHT"):
        sub = [e for e in steer_rows if e.get("subtype") == d]
        if not sub:
            continue
        kvs = [parse_detail_kv(e.get("detail", "")) for e in sub]
        kvs = [kv for kv in kvs if "peak_x" in kv and "mean_y" in kv and "mean_x" in kv]
        if not kvs:
            continue
        sgn = -1.0 if d == "LEFT" else 1.0
        pk_x = np.array([float(kv["peak_x"]) for kv in kvs])
        mn_x = np.array([float(kv["mean_x"]) for kv in kvs])
        mn_y = np.array([float(kv["mean_y"]) for kv in kvs])

        old_dist: list[float] = []
        new_peak_dist: list[float] = []
        for px, mx, my in zip(pk_x, mn_x, mn_y):
            _, u_old, _ = compute_steer_vector_legacy(sgn * float(mx), float(my))
            _, u_new_pk, _ = compute_steer_vector_pos_y(sgn * float(px), float(my))
            old_dist.append(u_old if d == "LEFT" else (1.0 - u_old))
            new_peak_dist.append(u_new_pk if d == "LEFT" else (1.0 - u_new_pk))

        od = np.array(old_dist)
        nd = np.array(new_peak_dist)
        stats[d] = {
            "n": float(len(kvs)),
            "peak_x_med": float(np.median(pk_x)),
            "pct_full_x_95": float(100.0 * np.mean(pk_x >= 0.95)),
            "mean_y_med": float(np.median(mn_y)),
            "mean_y_p90": float(np.percentile(mn_y, 90)),
            "pct_neg_y_25": float(100.0 * np.mean(mn_y < -0.25)),
            "pct_pos_y_15": float(100.0 * np.mean(mn_y > 0.15)),
            "old_bleed_rabbit_pct": float(100.0 * np.mean(od >= 0.17)),
            "old_bleed_dynpan_pct": float(100.0 * np.mean(od > 0.08)),
            "new_bleed_on_full_push_pct": float(
                100.0 * np.mean((pk_x >= 0.95) & (mn_y <= 0.15) & (nd > 0.08))
            ),
        }
    return stats


def generate_all_charts(
    log_dir: Path,
    events: list[dict[str, str]],
    skier_raw_gps: np.ndarray,
    run_turn_rows: list[dict[str, Any]],
    traj_data: dict[str, Any],
) -> list[Path]:
    """Generate `runs_alignment_and_turns.png`, `bump_vs_hold_response.png`, and
    `joystick_droop_and_mapping.png` into `log_dir`.
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    saved: list[Path] = []
    tz = asl.DEFAULT_TZ

    # --- Chart 1: runs_alignment_and_turns.png ---
    if len(skier_raw_gps) > 0 and run_turn_rows:
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.0, 5.4), gridspec_kw={"width_ratios": [1.38, 1.0]})
        fig.patch.set_facecolor("#FFFFFF")

        t_first_run = min(r["intervals"][0][0] for r in run_turn_rows)
        t_last_run = max(r["intervals"][-1][1] for r in run_turn_rows)
        t_base = t_first_run - 360.0
        # Cap post-ski tail at +45 min after the final ski run (covers full gondola download without hours of hotel idle)
        t_end = min(float(skier_raw_gps[-1, 0]), t_last_run + 2700.0)
        gps_sub = skier_raw_gps[
            (skier_raw_gps[:, 0] >= t_base - 400)
            & (skier_raw_gps[:, 0] <= t_end + 300)
            & (skier_raw_gps[:, 3] > 50.0)
        ]
        ax1.plot((gps_sub[:, 0] - t_base) / 3600.0, gps_sub[:, 3], color="#0F172A", lw=1.8,
                 label="Skier Slopes GPS Altitude (m)")

        tier_colors = {
            "shakedown_noisy": ("#F59E0B", "Runs 1–2: Shakedown (false triggers / droop)"),
            "unlinked_base_glide": ("#9CA3AF", "Run 1: Unlinked Base Glide to Gondola (46 s)"),
            "clean_chest_dynpan": ("#10B981", "Clean Chest Steering (DYN-PAN)"),
            "clean_chest_rabbit": ("#7C3AED", "Clean Chest Steering (RABBIT)"),
            "clean_chest_rabbit2": ("#10B981", "Clean Chest Steering (RABBIT2 + 2-MTR_SPLIT)"),
            "clean_chest_rabbit2_race": ("#7C3AED", "Race Course Runs 3–6 (RABBIT2 Slalom)"),
            "clean_2arm_backup": ("#2563EB", "Runs 4–6: Clean 2-Arm Backup Steering"),
            "physical_guiding_exclude": ("#9CA3AF", "Run 7a: Physical Guiding to Gondola (79 s)"),
            "clean_run": ("#10B981", "Guided Downhill Run"),
        }
        seen_labels: set[str] = set()
        ymax_alt = float(np.max(gps_sub[:, 3])) if len(gps_sub) else 2300.0
        for idx, r in enumerate(run_turn_rows, start=1):
            col, lbl = tier_colors.get(r["tier"], ("#10B981", "Downhill Run"))
            t0 = r["intervals"][0][0]
            t1 = r["intervals"][-1][1]
            ax1.axvspan((t0 - t_base) / 3600.0, (t1 - t_base) / 3600.0, color=col, alpha=0.22,
                        label=lbl if lbl not in seen_labels else None)
            seen_labels.add(lbl)
            tag = (
                "R5a"
                if "5a" in r["seg"]
                else ("R7a" if "7a" in r["seg"] else ("R9a" if "9a" in r["seg"] else f"R{idx}"))
            )
            ax1.text(((t0 + t1) / 2.0 - t_base) / 3600.0, ymax_alt + 55, tag,
                     ha="center", va="top", fontsize=8.2, fontweight="bold", color="#334155")

        for e in events:
            if not e.get("aligned_unix_s") or e.get("category") != "run":
                continue
            flags = int(e.get("flags") or 0)
            if e["type"] == "ESTOP" and (flags & 0x80) == 0 and e.get("signal_validity") == "valid_estop_moving":
                tu = float(e["aligned_unix_s"])
                alt = float(e.get("skier_alt_m") or ymax_alt * 0.8)
                ax1.scatter((tu - t_base) / 3600.0, alt, color="#DC2626", s=34, zorder=5,
                            edgecolor="white", linewidth=0.6,
                            label="Verified Moving E-Stop (-> 0 m/s)" if "estop" not in seen_labels else None)
                seen_labels.add("estop")
            elif e["type"] == "STOP" and e.get("signal_validity") == "valid_stop_moving":
                tu = float(e["aligned_unix_s"])
                alt = float(e.get("skier_alt_m") or ymax_alt * 0.8)
                ax1.scatter((tu - t_base) / 3600.0, alt, color="#EA580C", marker="^", s=32, zorder=5,
                            edgecolor="white", linewidth=0.5,
                            label="Verified Moving Stop (-> 0 m/s)" if "vstop" not in seen_labels else None)
                seen_labels.add("vstop")

        span_hrs = max(1.0, (t_end - t_base) / 3600.0)
        tick_step = 1.0 if span_hrs > 5.5 else 0.5
        tick_hrs = list(np.arange(0.0, span_hrs + 0.25, tick_step))
        ax1.set_xticks(tick_hrs)
        ax1.set_xticklabels([dt.datetime.fromtimestamp(t_base + h * 3600.0, tz=tz).strftime("%H:%M") for h in tick_hrs])
        ax1.set_xlabel("Aligned Wall-Clock Time (±2 s GPS sync)", fontsize=10, fontweight="bold")
        ax1.set_ylabel("Elevation (m)", fontsize=10, fontweight="bold")
        ax1.set_title("A. Aligned Ski Day: Downhill Runs vs. Other", fontsize=11, fontweight="bold")
        ax1.grid(True, linestyle="--", alpha=0.3)
        ax1.legend(loc="lower left", fontsize=7.6, framealpha=0.93)

        x = np.arange(len(run_turn_rows))
        totals = np.array([r["turns"] for r in run_turn_rows])
        cue_win = np.array([r["cue_win"] for r in run_turn_rows])
        cue_match = np.array([r["cue_match"] for r in run_turn_rows])
        ax2.bar(x, cue_match, width=0.60, color="#10B981", label="Cue-Matched Turns (carved in signaled dir <= 3.5 s)")
        ax2.bar(x, cue_win - cue_match, width=0.60, bottom=cue_match, color="#F59E0B",
                label="Setup / Opposite Edge inside 3.5 s Cue Window")
        ax2.bar(x, totals - cue_win, width=0.60, bottom=cue_win, color="#CBD5E1",
                label="Autonomous Linked Rhythm Turns (no cue needed)")
        for idx, r in enumerate(run_turn_rows):
            ax2.text(idx, r["turns"] + 1.8, f"{r['turns']}\n({r['cue_win']}w/{r['cue_match']}m)",
                     ha="center", va="bottom", fontsize=7.8, fontweight="bold", color="#1E293B")
        ax2.set_xticks(x)
        ax2.set_xticklabels([r["label"] for r in run_turn_rows], fontsize=8.3)
        ax2.set_ylim(0, max(20, int(np.max(totals) * 1.29)))
        ax2.set_ylabel("Physical Skier Turns (>= 10° GPS heading swing)", fontsize=10, fontweight="bold")
        tot_all = int(np.sum(totals))
        clean_rows = [
            r
            for r in run_turn_rows
            if r["tier"]
            in (
                "clean_chest_dynpan",
                "clean_chest_rabbit",
                "clean_chest_rabbit2",
                "clean_chest_rabbit2_race",
                "clean_2arm_backup",
                "clean_run",
            )
        ]
        c_tot = sum(r["turns"] for r in clean_rows)
        c_win = sum(r["cue_win"] for r in clean_rows)
        ax2.set_title(
            f"B. Physical Ski Turns: {tot_all} Total\n(Clean Runs: {c_tot} Total = {c_win} Cued + {c_tot - c_win} Autonomous)",
            fontsize=10.2, fontweight="bold",
        )
        ax2.grid(True, axis="y", linestyle="--", alpha=0.3)
        ax2.legend(loc="upper right", fontsize=7.7, framealpha=0.93)

        plt.tight_layout()
        p1 = log_dir / "runs_alignment_and_turns.png"
        fig.savefig(p1, dpi=200)
        plt.close(fig)
        saved.append(p1)

    # --- Chart 2: bump_vs_hold_response.png ---
    clean_curves = traj_data.get("curves", {}).get("clean", {})
    clean_eps = [r for r in traj_data.get("episodes", []) if r["tier"] == "clean"]
    if clean_curves and clean_eps:
        t_grid = np.array(traj_data["t_grid"], dtype=float)
        fig, axes = plt.subplots(1, 3, figsize=(15.5, 5.0), dpi=200)
        fig.patch.set_facecolor("#FFFFFF")
        palette = {
            "quick_bump": ("#0284C7", "Quick Bump (1x <0.55s)"),
            "multi_2": ("#D97706", "2 Bumps"),
            "multi_3plus": ("#DC2626", "3+ Bumps"),
            "long_hold": ("#7C3AED", "1 Long Hold (>=0.55s)"),
        }
        ax = axes[0]
        ax.axhline(0, color="#94A3B8", lw=1, ls="--")
        ax.axvline(0, color="#64748B", lw=1, ls=":")
        for gkey in ("quick_bump", "multi_2", "multi_3plus", "long_hold"):
            if gkey not in clean_curves:
                continue
            ci = clean_curves[gkey]
            col, lbl = palette[gkey]
            ls = "--" if gkey == "long_hold" else "-"
            ax.plot(t_grid, ci["ang_med"], color=col, lw=2.3, ls=ls, label=f"{lbl} (n={ci['n']})")
            if gkey != "long_hold":
                ax.fill_between(t_grid, ci["ang_q25"], ci["ang_q75"], color=col, alpha=0.13)
        ax.set_title("A. Skier Heading Response Over Time", fontsize=11, fontweight="bold")
        ax.set_xlabel("Seconds from 1st Bump (s)", fontsize=9.5)
        ax.set_ylabel("Heading Change in Commanded Dir (°)", fontsize=9.5)
        ax.set_xlim(float(t_grid[0]), float(t_grid[-1]))
        ax.grid(True, color="#F1F5F9", lw=0.8)
        ax.legend(loc="upper left", fontsize=8.0)

        ax = axes[1]
        ax.axhline(0, color="#94A3B8", lw=1, ls="--")
        ax.axvline(0, color="#64748B", lw=1, ls=":")
        ax.axhspan(1.5, 3.5, color="#E0F2FE", alpha=0.55, label="~1 lane / turn shift (1.5–3.5 m)")
        for gkey in ("quick_bump", "multi_2", "multi_3plus", "long_hold"):
            if gkey not in clean_curves:
                continue
            ci = clean_curves[gkey]
            col, _ = palette[gkey]
            ls = "--" if gkey == "long_hold" else "-"
            ax.plot(t_grid, ci["lat_med"], color=col, lw=2.3, ls=ls)
            if gkey != "long_hold":
                ax.fill_between(t_grid, ci["lat_q25"], ci["lat_q75"], color=col, alpha=0.13)
        ax.set_title("B. Lateral Cross-Track Shift Over Time", fontsize=11, fontweight="bold")
        ax.set_xlabel("Seconds from 1st Bump (s)", fontsize=9.5)
        ax.set_ylabel("Lateral Shift in Commanded Dir (m)", fontsize=9.5)
        ax.set_xlim(float(t_grid[0]), float(t_grid[-1]))
        ax.grid(True, color="#F1F5F9", lw=0.8)
        ax.legend(loc="upper left", fontsize=8.0)

        ax = axes[2]
        order = [g for g in ("quick_bump", "long_hold", "multi_2", "multi_3plus") if any(r["etype"] == g for r in clean_eps)]
        ax.axhline(0, color="#94A3B8", lw=1, ls="--")
        rng = np.random.default_rng(42)
        xlabels = []
        for idx, gkey in enumerate(order):
            vals = [r["lat_end_m"] for r in clean_eps if r["etype"] == gkey]
            col, lbl = palette[gkey]
            xlabels.append(f"{lbl}\nn={len(vals)}")
            med = float(np.median(vals))
            q25, q75 = np.percentile(vals, [25, 75])
            ax.bar(idx, q75 - q25, bottom=q25, width=0.46, color=col, alpha=0.18, edgecolor=col, lw=1.4)
            ax.plot([idx - 0.25, idx + 0.25], [med, med], color=col, lw=3.0)
            jit = rng.uniform(-0.14, 0.14, size=len(vals))
            ax.scatter(idx + jit, vals, color=col, s=38, alpha=0.85, edgecolors="white", linewidths=0.6, zorder=4)
        ax.set_xticks(range(len(order)))
        ax.set_xticklabels(xlabels, fontsize=8.0)
        ax.set_ylabel("Lateral Shift at Cue End + 2.5 s (m)", fontsize=9.5)
        ax.set_title("C. Total Shift by Signal Type (Clean Runs)", fontsize=11, fontweight="bold")
        ax.grid(True, axis="y", color="#F1F5F9", lw=0.8)

        plt.tight_layout()
        p2 = log_dir / "bump_vs_hold_response.png"
        fig.savefig(p2, dpi=200)
        plt.close(fig)
        saved.append(p2)

    # --- Chart 3: joystick_droop_and_mapping.png ---
    steers = [
        e for e in events
        if e.get("type") == "STEER" and e.get("category") == "run" and e.get("run_tier") != "physical_guiding_exclude"
    ]
    if steers:
        lx, ly, rx, ry = [], [], [], []
        for e in steers:
            kv = parse_detail_kv(e.get("detail", ""))
            if "peak_x" not in kv or "mean_y" not in kv:
                continue
            if e["subtype"] == "LEFT":
                lx.append(-float(kv["peak_x"]))
                ly.append(float(kv["mean_y"]))
            elif e["subtype"] == "RIGHT":
                rx.append(float(kv["peak_x"]))
                ry.append(float(kv["mean_y"]))

        fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(15.8, 5.2))
        fig.patch.set_facecolor("#FFFFFF")
        theta = np.linspace(0, 2 * np.pi, 200)
        ax1.plot(np.cos(theta), np.sin(theta), color="#94A3B8", lw=1.2, ls="--")
        ax1.axhspan(-1.12, 0.15, color="#FEF3C7", alpha=0.45, label="Natural push zone (y <= +0.15)")
        ax1.axhspan(0.15, 1.12, color="#DBEAFE", alpha=0.45, label="Upper +Y rim (y > +0.15): 'a little L/R'")
        ax1.axvspan(-0.20, 0.20, color="#F1F5F9", alpha=0.85)
        ax1.axhline(0, color="#64748B", lw=0.8)
        ax1.axvline(0, color="#64748B", lw=0.8)
        if lx:
            ax1.scatter(lx, ly, color="#DC2626", alpha=0.72, s=34, edgecolor="white", linewidth=0.4,
                        label=f"LEFT (n={len(lx)}, med y={np.median(ly):.2f})")
        if rx:
            ax1.scatter(rx, ry, color="#2563EB", alpha=0.72, s=34, edgecolor="white", linewidth=0.4,
                        label=f"RIGHT (n={len(rx)}, med y={np.median(ry):.2f})")
        ax1.set_xlim(-1.12, 1.12)
        ax1.set_ylim(-1.12, 1.12)
        ax1.set_aspect("equal")
        ax1.set_xlabel("Signed Peak X (-1 = Full Left, +1 = Full Right)", fontsize=9.5, fontweight="bold")
        ax1.set_ylabel("Mean Y During Push (-1 = Down, +1 = Up)", fontsize=9.5, fontweight="bold")
        ax1.set_title("A. Measured Joystick Pushes\nFull |X|=1.0 reached, but thumb droops -Y!", fontsize=10.5, fontweight="bold")
        ax1.legend(loc="upper center", fontsize=7.4, framealpha=0.94)

        phis_deg = np.linspace(102, 240, 300)
        phis = np.deg2rad(phis_deg)
        cx, sy = np.cos(phis), np.sin(phis)
        scale = np.maximum(np.abs(cx), np.abs(sy))
        xs, ys = cx / scale, sy / scale
        old_p = [100.0 * (1.0 - 2.0 * compute_steer_vector_legacy(float(xv), float(yv))[1]) for xv, yv in zip(xs, ys)]
        new_p = [100.0 * compute_steer_vector_pos_y(float(xv), float(yv))[2] for xv, yv in zip(xs, ys)]
        elev_deg = 180.0 - phis_deg
        ax2.axvspan(-60, 8.6, color="#DCFCE7", alpha=0.5, label="7:00–9:15 o'clock (natural push): 100% Pure Left")
        ax2.axvspan(8.6, 78, color="#DBEAFE", alpha=0.45, label="9:15–11:30 o'clock (+Y upper rim): 'A Little Left'")
        ax2.plot(elev_deg, old_p, color="#EF4444", lw=2.4, ls="--", label="Old: atan2(x, |y|) -> bleeds Right motor on -Y!")
        ax2.plot(elev_deg, new_p, color="#059669", lw=2.8, label="New: +Y-only vector (100% pure across all -Y)")
        ax2.set_xlim(-60, 78)
        ax2.set_ylim(0, 108)
        ax2.set_xlabel("Left-Side Thumb Angle (-60° = 7 o'clock, 0° = 9 o'clock, +60° = 11 o'clock)", fontsize=9, fontweight="bold")
        ax2.set_ylabel("Steering Amount |s| (% Single-Side Left)", fontsize=9.5, fontweight="bold")
        ax2.set_title("B. Why Hard-Left Buzzed Right & How +Y-Only Fixes It", fontsize=10.5, fontweight="bold")
        ax2.grid(True, linestyle="--", alpha=0.3)
        ax2.legend(loc="lower left", fontsize=7.4, framealpha=0.94)

        ax3.set_xlim(0, 1150)
        ax3.set_ylim(-0.4, 5.8)
        modes = [
            ("1 / 6. RABBIT / 2", [(0, 40), (80, 120), (160, 200), (340, 380), (420, 460), (500, 540), (680, 720), (760, 800), (840, 880)],
             "Hard: {L,L,L} fast  |  +Y soft: {R,R,L} gentle"),
            ("2. SWIPE", [(0, 100), (170, 270), (340, 440), (510, 610), (680, 780), (850, 950)],
             "Hard: d11->d13 fast  |  +Y soft: d10->d12 slow"),
            ("3. 2-ARM", [(0, 220), (380, 600), (760, 980)], "Hard: d13 pulsed beats  |  +Y soft: d10 gentle beats"),
            ("4. PHANTOM", [(0, 220), (380, 600), (760, 980)], "Hard: pure L pulsed  |  +Y soft: L>R spatial pulse"),
            ("5. DYN-PAN", [(0, 220), (380, 600), (760, 980)], "Hard: pure L pulsed  |  +Y soft: 600 ms L-heavy rock"),
        ]
        colors = ["#7C3AED", "#0284C7", "#2563EB", "#0D9488", "#059669"]
        yticks, ylabels = [], []
        for idx, (mname, bars, desc) in enumerate(reversed(modes)):
            y0 = idx * 1.15
            yticks.append(y0 + 0.23)
            ylabels.append(mname)
            col = colors[len(modes) - 1 - idx]
            ax3.broken_barh([(b0, b1 - b0) for b0, b1 in bars], (y0, 0.44), facecolors=col, alpha=0.88, edgecolor="#1E293B", lw=0.6)
            ax3.text(10, y0 + 0.54, desc, fontsize=7.6, color="#334155")
        ax3.set_yticks(yticks)
        ax3.set_yticklabels(ylabels, fontsize=8.5, fontweight="bold")
        ax3.set_xlabel("Hold Time (ms) — Countable Beats on Every Long Hold", fontsize=9.5, fontweight="bold")
        ax3.set_title("C. Unified Steering Vocabulary Across All Modes", fontsize=10.5, fontweight="bold")
        ax3.grid(True, axis="x", linestyle="--", alpha=0.3)

        plt.tight_layout()
        p3 = log_dir / "joystick_droop_and_mapping.png"
        fig.savefig(p3, dpi=200)
        plt.close(fig)
        saved.append(p3)

    return saved


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("log_dir", nargs="?", help="Directory containing events_aligned.csv and *.slopes")
    parser.add_argument("--guide-slopes", help="Explicit path to guide .slopes zip archive")
    parser.add_argument("--skier-slopes", help="Explicit path to skier .slopes zip archive")
    parser.add_argument("--turn-deg", type=float, default=10.0, help="Minimum heading swing (deg) per ski turn (default: 10)")
    parser.add_argument("--plots", action="store_true", help="Regenerate PNG charts in LOG_DIR")
    args = parser.parse_args()

    log_dir = Path(args.log_dir) if args.log_dir else asl.find_latest_slopes_log_dir(repo_root)
    if log_dir is None or not (log_dir / "events_aligned.csv").is_file():
        print("Error: events_aligned.csv not found. Run `python3 data/align_slopes.py` first.", file=sys.stderr)
        return 1

    try:
        guide_p, skier_p = asl.resolve_slopes_files(log_dir, args.guide_slopes, args.skier_slopes)
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    with (log_dir / "events_aligned.csv").open(newline="", encoding="utf-8") as f:
        events = list(csv.DictReader(f))

    skier_raw = asl.load_slopes_gps(skier_p, "RawGPS.csv")
    skier_gps = asl.load_slopes_gps(skier_p, "GPS.csv")
    guide_gps = asl.load_slopes_gps(guide_p, "GPS.csv")
    slopes_actions = asl.load_slopes_actions(skier_p)
    is_dec23 = "2026-12-23_162837" in log_dir.name
    is_dec24 = "2026-12-24_180129" in log_dir.name
    is_dec26 = "2026-12-26_165248" in log_dir.name

    run_defs = extract_run_intervals(events, slopes_actions, is_dec23=is_dec23, is_dec24=is_dec24, is_dec26=is_dec26)

    # 1. Physical ski turns per run
    print(f"=== 1. PHYSICAL SKI TURNS (>= {args.turn_deg:.0f} deg GPS HEADING SWING, SPEED >= 1.5 m/s) ===")
    run_turn_rows: list[dict[str, Any]] = []
    tot_skier = tot_guide = tot_cwin = tot_cmatch = 0
    clean_skier = clean_cwin = clean_cmatch = 0
    for seg, label, tier, ivs in run_defs:
        seg_steers = [
            e
            for e in events
            if e.get("segment") == seg
            and (
                (e.get("type") == "STEER" and e.get("signal_validity") != "unplugged_motor_no_haptic")
                or e.get("signal_validity") == "repurposed_stop_as_right"
            )
        ]
        seg_eps = build_steering_episodes(seg_steers)
        s_turns = detect_turns_hysteresis(skier_raw, ivs, min_angle_deg=args.turn_deg)
        g_turns = detect_turns_hysteresis(guide_gps, ivs, min_angle_deg=args.turn_deg)
        cwin, cmatch = match_guided_turns(s_turns, seg_eps, cue_window_s=3.5)
        run_turn_rows.append(
            {
                "seg": seg,
                "label": label,
                "tier": tier,
                "intervals": ivs,
                "steers": len(seg_steers),
                "episodes": len(seg_eps),
                "turns": len(s_turns),
                "guide_turns": len(g_turns),
                "cue_win": cwin,
                "cue_match": cmatch,
            }
        )
        tot_skier += len(s_turns)
        tot_guide += len(g_turns)
        tot_cwin += cwin
        tot_cmatch += cmatch
        if tier in (
            "clean_chest_dynpan",
            "clean_chest_rabbit",
            "clean_chest_rabbit2",
            "clean_chest_rabbit2_race",
            "clean_2arm_backup",
            "clean_run",
        ):
            clean_skier += len(s_turns)
            clean_cwin += cwin
            clean_cmatch += cmatch
        lbl_1line = label.replace("\n", " ")
        print(
            f"  {lbl_1line:24s} [{tier:24s}] steers={len(seg_steers):2d} ({len(seg_eps):2d} ep) | "
            f"skier_turns={len(s_turns):3d} (guide={len(g_turns):3d}) | cued_window={cwin:2d} cue_matched={cmatch:2d}"
        )
    print(
        f"  {'CLEAN RUNS SUBTOTAL':24s} {'':26s} skier_turns={clean_skier:3d} | "
        f"cued_window={clean_cwin:2d} ({(100*clean_cwin/max(1,clean_skier)):.0f}%) cue_matched={clean_cmatch:2d}"
    )
    print(
        f"  {'ALL RUNS TOTAL':24s} {'':26s} skier_turns={tot_skier:3d} (guide={tot_guide:3d}) | "
        f"cued_window={tot_cwin:3d} cue_matched={tot_cmatch:2d}"
    )

    # 2. Bump vs Hold trajectory response
    haptic_steers = [
        e
        for e in events
        if e.get("category") == "run"
        and e.get("run_tier") != "physical_guiding_exclude"
        and (
            (e.get("type") == "STEER" and e.get("signal_validity") != "unplugged_motor_no_haptic")
            or e.get("signal_validity") == "repurposed_stop_as_right"
        )
    ]
    all_eps = build_steering_episodes(haptic_steers, max_gap_s=2.5)
    traj = analyze_episode_trajectories(all_eps, skier_gps)
    print("\n=== 2. BUMP-VS-HOLD TRAJECTORY RESPONSE (CLEAN RUNS) ===")
    for gkey, title in [
        ("quick_bump", "Quick Bump (1x <0.55s)"),
        ("multi_2", "2 Bumps"),
        ("multi_3plus", "3+ Bumps"),
        ("long_hold", "1 Long Hold (>=0.55s)"),
    ]:
        ci = traj["curves"].get("clean", {}).get(gkey)
        if not ci:
            continue
        # t_grid indices: 2 -> 0.0s, 7 -> +2.5s, 8 -> +3.0s, 14 -> +6.0s
        print(
            f"  {title:24s} (n={ci['n']:2d}): heading @2.5s={ci['ang_med'][7]:+5.1f} deg -> @6.0s={ci['ang_med'][14]:+5.1f} deg | "
            f"lat_shift @3.0s={ci['lat_med'][8]:+5.2f} m, @6.0s={ci['lat_med'][14]:+5.2f} m, end+2.5s={ci['lat_end_med']:+5.2f} m"
        )

    # 3. Joystick directionality & -Y thumb droop audit (joystick STEER commands only)
    print("\n=== 3. JOYSTICK DIRECTIONALITY, -Y DROOP & OPPOSITE-MOTOR BLEED AUDIT ===")
    joy_steers = [
        e
        for e in events
        if e.get("category") == "run"
        and e.get("run_tier") != "physical_guiding_exclude"
        and e.get("type") == "STEER"
    ]
    jstats = analyze_joystick_directionality(joy_steers)
    for d, st in jstats.items():
        print(
            f"  {d:5s} (n={int(st['n']):2d}): peak_x med={st['peak_x_med']:.2f} (>=0.95: {st['pct_full_x_95']:.0f}%) | "
            f"mean_y med={st['mean_y_med']:+.2f} (<-0.25: {st['pct_neg_y_25']:.0f}%, >+0.15: {st['pct_pos_y_15']:.0f}%) | "
            f"Old bleed: RABBIT={st['old_bleed_rabbit_pct']:.0f}% DYN-PAN={st['old_bleed_dynpan_pct']:.0f}% -> "
            f"New +Y-only bleed on full push: {st['new_bleed_on_full_push_pct']:.0f}%"
        )

    glitches = [
        e
        for e in events
        if e.get("type") == "FAULT"
        and e.get("subtype") == "STICK_GLITCH"
        and e.get("segment") != "prior_day_flash_carryover"
    ]
    print(f"  Logged STICK_GLITCH events across day: {len(glitches)}")

    if args.plots:
        saved = generate_all_charts(log_dir, events, skier_raw, run_turn_rows, traj)
        for p in saved:
            print(f"Saved chart: {p}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
