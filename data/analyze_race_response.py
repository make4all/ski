#!/usr/bin/env python3
"""
Compare blind skier turn-response dynamics in timed Slalom Race Gates vs. Other Skiing.

Separates:
  1. Timed On-Course Slalom Race Gates (Start Hut -> Finish Scoreboard stop),
  2. Race-Run Approach / Runout connector skiing (chairlift -> Start Hut and Finish -> chairlift on race runs),
  3. Non-Race Free-Skiing runs (open groomers / trees / bowls), and
  4. All Other Skiing combined (2 + 3: everything outside the race gates).

Computes event-triggered Skier GPS signed turn-rate (°/s), cumulative heading change (°),
and lateral trajectory (m) relative to heading at STEER cue onset, plus turn autonomy vs.
compliance, cue lead-time distributions, joystick hold durations, and physical kinematics.

Usage:
    python3 data/analyze_race_response.py [LOG_DIR] [--plots] [--json OUT.json]
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
from pathlib import Path
import sys
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import align_slopes as al  # noqa: E402
import analyze_battery as ab  # noqa: E402


def _parse_ts(ts_str: str) -> float:
    return dt.datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S %z").timestamp()


# Empirically verified Start-Gate -> Finish-Scoreboard slalom course windows on Dec 26, 2026
DEC26_RACE_COURSE_WINDOWS: list[tuple[str, float, float]] = [
    ("Lap 1 (Run 3)", _parse_ts("2026-12-26 10:57:34 -0700"), _parse_ts("2026-12-26 10:58:42 -0700")),
    ("Lap 2 (Run 4)", _parse_ts("2026-12-26 11:19:56 -0700"), _parse_ts("2026-12-26 11:20:42 -0700")),
    ("Lap 3 (Run 5)", _parse_ts("2026-12-26 11:43:07 -0700"), _parse_ts("2026-12-26 11:43:52 -0700")),
    ("Lap 4 (Run 6)", _parse_ts("2026-12-26 12:02:06 -0700"), _parse_ts("2026-12-26 12:03:12 -0700")),
]


def detect_race_course_windows(
    log_dir: Path,
    commands: list[dict[str, str]],
    turns: list[dict[str, str]],
) -> tuple[list[tuple[str, float, float]], set[str]]:
    """Return `(race_course_windows, race_run_ids)`.

    Uses exact `DEC26_RACE_COURSE_WINDOWS` for `2026-12-26_165248`. On other days, looks for
    `*_race_start_gate_wait` segments in `commands` (taking the active STEER bout immediately
    following each gate wait up to the first >= 30 s finish-area pause), falling back to full
    runs whose `run_tier` contains `'race'`.
    """
    race_run_ids = {
        t["run_id"]
        for t in turns
        if "race" in (t.get("run_tier") or "").lower() and t.get("run_id")
    } | {
        c["run_id"]
        for c in commands
        if "race" in (c.get("run_tier") or "").lower() and c.get("run_id")
    }

    if "2026-12-26_165248" in log_dir.name:
        return list(DEC26_RACE_COURSE_WINDOWS), (race_run_ids or {"3", "4", "5", "6"})

    # Generic auto-detection from `*_race_start_gate_wait` segments if present
    gate_waits: dict[str, float] = {}
    for c in commands:
        seg = c.get("segment") or ""
        if "race_start_gate_wait" in seg and c.get("aligned_unix_s"):
            u = float(c["aligned_unix_s"])
            gate_waits[seg] = max(gate_waits.get(seg, u), u)

    if gate_waits:
        wins: list[tuple[str, float, float]] = []
        downhill_steers = sorted(
            (
                c
                for c in commands
                if c.get("cmd_type") == "STEER"
                and c.get("is_downhill_run") == "True"
                and c.get("aligned_unix_s")
            ),
            key=lambda r: float(r["aligned_unix_s"]),
        )
        for idx, (_, wait_end_u) in enumerate(sorted(gate_waits.items(), key=lambda kv: kv[1]), start=1):
            post = [
                float(c["aligned_unix_s"])
                for c in downhill_steers
                if wait_end_u - 2.0 <= float(c["aligned_unix_s"]) <= wait_end_u + 300.0
            ]
            if not post:
                continue
            end_u = post[-1] + 5.0
            for i in range(1, len(post)):
                if post[i] - post[i - 1] >= 30.0:
                    end_u = post[i - 1] + 6.0
                    break
            wins.append((f"Lap {idx}", wait_end_u - 2.0, end_u))
        if wins:
            return wins, race_run_ids

    # Fallback: entire run spans for runs tagged with `race` in `run_tier`
    wins_fallback: list[tuple[str, float, float]] = []
    for rid in sorted(race_run_ids):
        us = [float(t["start_unix_s"]) for t in turns if t.get("run_id") == rid and t.get("start_unix_s")]
        ue = [float(t["end_unix_s"]) for t in turns if t.get("run_id") == rid and t.get("end_unix_s")]
        if us and ue:
            wins_fallback.append((f"Race Run {rid}", min(us) - 2.0, max(ue) + 2.0))
    return wins_fallback, race_run_ids


def build_continuous_yaw_and_speed(
    skier_gps: np.ndarray,
    dt_grid: float = 0.05,
    min_speed_mps: float = 1.2,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Interpolate unwrapped 1 Hz GPS Doppler course onto a uniform `dt_grid` (s) grid.

    Returns `(grid_unix_s, unwrapped_heading_deg, yaw_rate_deg_per_s, speed_mps)`.
    """
    if len(skier_gps) < 4:
        empty = np.zeros(0, dtype=float)
        return empty, empty, empty, empty

    grid = np.arange(float(skier_gps[0, 0]) - 10.0, float(skier_gps[-1, 0]) + 10.0, dt_grid, dtype=float)
    valid = (skier_gps[:, 5] >= min_speed_mps) & (skier_gps[:, 4] >= 0.0)
    if int(np.sum(valid)) < 3:
        zeros = np.zeros_like(grid)
        return grid, zeros, zeros, zeros

    vgps = skier_gps[valid]
    cu = np.zeros(len(vgps), dtype=float)
    cu[0] = float(vgps[0, 4])
    for i in range(1, len(vgps)):
        cu[i] = cu[i - 1] + ((float(vgps[i, 4]) - float(vgps[i - 1, 4]) + 180.0) % 360.0 - 180.0)

    hdg_grid = np.interp(grid, vgps[:, 0], cu)
    spd_grid = np.interp(grid, skier_gps[:, 0], np.maximum(0.0, skier_gps[:, 5]), left=0.0, right=0.0)
    om_grid = np.gradient(hdg_grid, dt_grid)
    om_grid[spd_grid < min_speed_mps] = 0.0
    return grid, hdg_grid, om_grid, spd_grid


def compute_event_triggered_curves(
    primary_steers: list[dict[str, str]],
    grid: np.ndarray,
    hdg_grid: np.ndarray,
    om_grid: np.ndarray,
    spd_grid: np.ndarray,
    taus: np.ndarray,
    min_mean_speed_mps: float = 1.5,
) -> dict[str, Any]:
    """Compute signed yaw-rate (`°/s`), heading change (`°`), and lateral trajectory (`m`) across `taus`."""
    if len(grid) == 0 or len(primary_steers) == 0:
        z = [0.0 for _ in taus]
        return {"n": 0, "om_mean": z, "om_sem": z, "dh_mean": z, "dh_sem": z, "lat_mean": z, "lat_sem": z}

    om_mat: list[np.ndarray] = []
    dh_mat: list[np.ndarray] = []
    lat_mat: list[np.ndarray] = []
    dt_t = float(taus[1] - taus[0]) if len(taus) > 1 else 0.1
    zero_idx = int(round((0.0 - float(taus[0])) / dt_t))
    zero_idx = max(0, min(len(taus) - 1, zero_idx))
    post_mask = (taus >= 0.0) & (taus <= 3.0)

    for c in primary_steers:
        if not c.get("aligned_unix_s"):
            continue
        sub = c.get("effective_cmd_subtype") or c.get("cmd_subtype") or ""
        if sub not in ("LEFT", "RIGHT"):
            continue
        t0 = float(c["aligned_unix_s"])
        sgn = 1.0 if sub == "RIGHT" else -1.0
        ts = t0 + taus
        spds = np.interp(ts, grid, spd_grid)
        if np.any(post_mask) and float(np.mean(spds[post_mask])) < min_mean_speed_mps:
            continue

        oms = np.interp(ts, grid, om_grid) * sgn
        hdgs = np.interp(ts, grid, hdg_grid)
        h_ref = float(np.interp(t0, grid, hdg_grid))
        dhs = (hdgs - h_ref) * sgn

        rads = np.deg2rad(dhs)
        v_lat = spds * np.sin(rads)
        lat = np.cumsum(v_lat) * dt_t
        lat = lat - lat[zero_idx]

        om_mat.append(oms)
        dh_mat.append(dhs)
        lat_mat.append(lat)

    if not om_mat:
        z = [0.0 for _ in taus]
        return {"n": 0, "om_mean": z, "om_sem": z, "dh_mean": z, "dh_sem": z, "lat_mean": z, "lat_sem": z}

    om_arr = np.asarray(om_mat, dtype=float)
    dh_arr = np.asarray(dh_mat, dtype=float)
    lat_arr = np.asarray(lat_mat, dtype=float)
    n = len(om_arr)
    denom = np.sqrt(max(1, n))
    return {
        "n": n,
        "om_mean": np.mean(om_arr, axis=0).tolist(),
        "om_sem": (np.std(om_arr, axis=0) / denom).tolist(),
        "dh_mean": np.mean(dh_arr, axis=0).tolist(),
        "dh_sem": (np.std(dh_arr, axis=0) / denom).tolist(),
        "lat_mean": np.mean(lat_arr, axis=0).tolist(),
        "lat_sem": (np.std(lat_arr, axis=0) / denom).tolist(),
    }


def summarize_regime(
    turns_sub: list[dict[str, str]],
    steers_sub: list[dict[str, str]],
    curves: dict[str, Any],
) -> dict[str, Any]:
    """Compute summary statistics for one skiing regime."""
    n_turns = len(turns_sub)
    guided = [t for t in turns_sub if t.get("is_guided") == "True"]
    matched = [t for t in turns_sub if t.get("turn_guidance_class") == "cue_matched"]
    opp = [t for t in turns_sub if t.get("turn_guidance_class") == "cue_window_opposite"]
    auto = [t for t in turns_sub if t.get("turn_guidance_class") == "unguided_autonomous"]

    leads = [float(t["cue_lead_time_s"]) for t in matched if t.get("cue_lead_time_s") not in ("", None)]
    durs = [float(t["duration_s"]) for t in turns_sub if t.get("duration_s") not in ("", None)]
    swings = [float(t["abs_heading_swing_deg"]) for t in turns_sub if t.get("abs_heading_swing_deg") not in ("", None)]
    lats = [abs(float(t["lateral_disp_m"])) for t in turns_sub if t.get("lateral_disp_m") not in ("", None)]
    spds = [float(t["skier_speed_mean_mps"]) for t in turns_sub if t.get("skier_speed_mean_mps") not in ("", None)]
    dists = [float(t["guide_skier_dist_m"]) for t in turns_sub if t.get("guide_skier_dist_m") not in ("", None)]

    prim = [c for c in steers_sub if c.get("is_episode_primary") == "True"]
    holds = [
        float(c["cue_duration_ms"]) / 1000.0
        for c in steers_sub
        if c.get("cue_duration_ms") not in ("", None)
    ]
    ep_counts: dict[str, int] = {}
    for c in prim:
        et = c.get("episode_type") or "unknown"
        ep_counts[et] = ep_counts.get(et, 0) + 1
    ep_followed = [
        c for c in prim if c.get("matched_turn_id") not in ("", None) and c.get("matched_turn_dir_agrees") == "True"
    ]

    def _med(xs: list[float]) -> float | None:
        return round(float(np.median(xs)), 3) if xs else None

    def _iqr(xs: list[float]) -> list[float] | None:
        if not xs:
            return None
        return [round(float(np.percentile(xs, 25)), 3), round(float(np.percentile(xs, 75)), 3)]

    peak_om = round(float(max(curves["om_mean"])), 2) if curves["n"] > 0 else None
    min_om = round(float(min(curves["om_mean"])), 2) if curves["n"] > 0 else None

    return {
        "n_turns": n_turns,
        "n_guided_turns": len(guided),
        "pct_guided": round(100.0 * len(guided) / n_turns, 1) if n_turns else 0.0,
        "n_cue_matched_turns": len(matched),
        "pct_cue_matched_of_all": round(100.0 * len(matched) / n_turns, 1) if n_turns else 0.0,
        "pct_cue_matched_of_guided": round(100.0 * len(matched) / len(guided), 1) if guided else 0.0,
        "n_cue_opposite_turns": len(opp),
        "n_autonomous_turns": len(auto),
        "pct_autonomous": round(100.0 * len(auto) / n_turns, 1) if n_turns else 0.0,
        "cue_lead_median_s": _med(leads),
        "cue_lead_iqr_s": _iqr(leads),
        "turn_duration_median_s": _med(durs),
        "heading_swing_median_deg": _med(swings),
        "lateral_sweep_median_m": _med(lats),
        "skier_speed_median_mps": _med(spds),
        "skier_speed_median_kmh": round(float(np.median(spds)) * 3.6, 2) if spds else None,
        "guide_skier_dist_median_m": _med(dists),
        "n_steer_commands": len(steers_sub),
        "n_primary_episodes": len(prim),
        "pct_episodes_followed": round(100.0 * len(ep_followed) / len(prim), 1) if prim else 0.0,
        "hold_duration_median_s": _med(holds),
        "episode_mix": ep_counts,
        "peak_signed_yaw_rate_dps": peak_om,
        "prior_gate_trough_yaw_rate_dps": min_om,
        "curves": curves,
    }


def analyze_session_race_vs_other(
    log_dir: Path,
    skier_gps: np.ndarray | None = None,
) -> dict[str, Any]:
    """Load `turns.csv`, `commands.csv`, and `.slopes` GPS in `log_dir` and compare Races vs. Other Skiing."""
    turns_p = log_dir / "turns.csv"
    cmds_p = log_dir / "commands.csv"
    if not turns_p.is_file() or not cmds_p.is_file():
        raise FileNotFoundError(
            f"Missing turns.csv or commands.csv in {log_dir}. Run align_slopes.py and export_clean_tables.py first."
        )

    with turns_p.open(newline="", encoding="utf-8") as f:
        turns = [t for t in csv.DictReader(f) if t.get("exclude_recommended") != "True"]
    with cmds_p.open(newline="", encoding="utf-8") as f:
        all_cmds_aligned = [c for c in csv.DictReader(f) if c.get("aligned_unix_s") not in ("", None)]
    cmds = [
        c
        for c in all_cmds_aligned
        if c.get("exclude_recommended") != "True" and c.get("is_downhill_run") == "True"
    ]

    if skier_gps is None:
        g_p, s_p = al.resolve_slopes_files(log_dir, None, None)
        gps_path = s_p or g_p
        if gps_path is None:
            raise FileNotFoundError(f"No .slopes GPS archive found in {log_dir}")
        skier_gps = al.load_slopes_gps(gps_path)

    race_wins, race_run_ids = detect_race_course_windows(log_dir, all_cmds_aligned, turns)

    def in_race_course(u: float) -> bool:
        return any(u0 <= u <= u1 for _, u0, u1 in race_wins)

    grid, hdg_grid, om_grid, spd_grid = build_continuous_yaw_and_speed(skier_gps, dt_grid=0.05)
    taus = np.round(np.arange(-1.5, 5.51, 0.1), 2)

    all_steers = [
        c
        for c in cmds
        if (c.get("effective_cmd_type") or c.get("cmd_type")) == "STEER"
    ]
    s_race = [c for c in all_steers if in_race_course(float(c["aligned_unix_s"]))]
    s_conn = [
        c
        for c in all_steers
        if c.get("run_id") in race_run_ids and not in_race_course(float(c["aligned_unix_s"]))
    ]
    s_free = [
        c
        for c in all_steers
        if c.get("run_id") not in race_run_ids and not in_race_course(float(c["aligned_unix_s"]))
    ]
    s_other = [c for c in all_steers if not in_race_course(float(c["aligned_unix_s"]))]

    t_race = [t for t in turns if in_race_course(float(t["start_unix_s"]))]
    t_conn = [
        t
        for t in turns
        if t.get("run_id") in race_run_ids and not in_race_course(float(t["start_unix_s"]))
    ]
    t_free = [
        t
        for t in turns
        if t.get("run_id") not in race_run_ids and not in_race_course(float(t["start_unix_s"]))
    ]
    t_other = [t for t in turns if not in_race_course(float(t["start_unix_s"]))]

    def _curves(cs: list[dict[str, str]]) -> dict[str, Any]:
        prim = [c for c in cs if c.get("is_episode_primary") == "True"]
        return compute_event_triggered_curves(prim, grid, hdg_grid, om_grid, spd_grid, taus)

    return {
        "log_dir": str(log_dir),
        "race_windows": [{"label": lbl, "start_unix_s": u0, "end_unix_s": u1} for lbl, u0, u1 in race_wins],
        "race_run_ids": sorted(race_run_ids),
        "taus": taus.tolist(),
        "regimes": {
            "race_gates": summarize_regime(t_race, s_race, _curves(s_race)),
            "race_approach": summarize_regime(t_conn, s_conn, _curves(s_conn)),
            "free_skiing": summarize_regime(t_free, s_free, _curves(s_free)),
            "all_other": summarize_regime(t_other, s_other, _curves(s_other)),
        },
        "_raw": {
            "t_race": t_race,
            "t_conn": t_conn,
            "t_free": t_free,
            "t_other": t_other,
            "s_race": s_race,
            "s_other": s_other,
        },
    }


def render_race_vs_other_figure(result: dict[str, Any], out_png: Path) -> Path:
    """Render the 6-panel Slalom Race Gates vs. Other Skiing visual analysis PNG."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    taus = np.asarray(result["taus"], dtype=float)
    reg = result["regimes"]
    cur_race = reg["race_gates"]["curves"]
    cur_conn = reg["race_approach"]["curves"]
    cur_free = reg["free_skiing"]["curves"]
    raw = result["_raw"]
    t_race, t_conn, t_free, t_other = raw["t_race"], raw["t_conn"], raw["t_free"], raw["t_other"]
    s_race, s_other = raw["s_race"], raw["s_other"]

    plt.rcParams.update({
        "font.sans-serif": ["DejaVu Sans", "Arial", "Helvetica"],
        "axes.edgecolor": "#CBD5E1",
        "axes.linewidth": 0.9,
    })
    fig = plt.figure(figsize=(17.5, 11.2), dpi=170, facecolor="#F8FAFC")
    gs = fig.add_gridspec(2, 3, hspace=0.34, wspace=0.25, left=0.055, right=0.975, top=0.89, bottom=0.07)

    col_race = "#DC2626"
    col_conn = "#D97706"
    col_free = "#0284C7"
    col_oth = "#2563EB"

    folder_name = Path(result["log_dir"]).name
    fig.suptitle(
        f"Blind Skier Turn Response: Slalom Race Gates vs. Other Skiing ({folder_name})",
        fontsize=15.5, fontweight="bold", color="#0F172A", y=0.962,
    )
    fig.text(
        0.5, 0.928,
        f"On-Course Race Gates (n={reg['race_gates']['n_turns']} turns) vs. "
        f"Race-Run Approach/Runout (n={reg['race_approach']['n_turns']} turns) & "
        f"Non-Race Free-Skiing (n={reg['free_skiing']['n_turns']} turns)",
        ha="center", fontsize=10.5, color="#475569",
    )

    # Panel A: Event-Triggered Signed Yaw Rate (deg/s)
    axA = fig.add_subplot(gs[0, 0], facecolor="#FFFFFF")
    series_a = [
        (cur_race, col_race, f"Slalom Race Gates (n={cur_race['n']})", 2.6, "-"),
        (cur_conn, col_conn, f"Race Approach/Runout (n={cur_conn['n']})", 1.9, "--"),
        (cur_free, col_free, f"Non-Race Free-Skiing (n={cur_free['n']})", 2.2, "-"),
    ]
    y_hi, y_lo = 10.0, -10.0
    for cur, col, lbl, lw, ls in series_a:
        if cur["n"] == 0:
            continue
        m = np.asarray(cur["om_mean"], dtype=float)
        s = np.asarray(cur["om_sem"], dtype=float)
        axA.plot(taus, m, color=col, lw=lw, ls=ls, label=lbl)
        axA.fill_between(taus, m - s, m + s, color=col, alpha=0.15)
        y_hi = max(y_hi, float(np.max(m + s)))
        y_lo = min(y_lo, float(np.min(m - s)))
    axA.axhline(0, color="#64748B", lw=0.9, ls=":")
    axA.axvline(0, color="#0F172A", lw=1.2, ls="--")
    med_rh = reg["race_gates"]["hold_duration_median_s"] or 1.8
    if cur_race["n"] > 0:
        axA.axvspan(0.0, med_rh, color=col_race, alpha=0.06, label=f"Median Race Hold ({med_rh:.2f} s)")
    axA.set_title("A. Skier Signed Turn-Rate Response (±1 SEM)", fontsize=11.5, fontweight="bold", color="#0F172A", pad=8)
    axA.set_xlabel("Time from Guide STEER Onset τ (s)", fontsize=9.8, color="#334155")
    axA.set_ylabel("Signed Skier Yaw Rate (°/s in cued dir)", fontsize=9.8, color="#334155")
    axA.set_xlim(float(taus[0]), float(taus[-1]))
    axA.set_ylim(y_lo - 3.0, y_hi + 4.0)
    axA.grid(True, color="#E2E8F0", lw=0.7)
    axA.legend(loc="upper left", fontsize=8.1, frameon=True, facecolor="#F8FAFC")

    # Panel B: Lateral Trajectory Relative to Heading at Cue Onset
    axB = fig.add_subplot(gs[0, 1], facecolor="#FFFFFF")
    l_hi, l_lo = 2.0, -1.5
    for cur, col, lbl, lw, ls in [
        (cur_race, col_race, "Slalom Race Gates (gate-to-gate swing)", 2.6, "-"),
        (cur_conn, col_conn, "Race Approach/Runout", 1.9, "--"),
        (cur_free, col_free, "Non-Race Free-Skiing (sustained line shift)", 2.2, "-"),
    ]:
        if cur["n"] == 0:
            continue
        m = np.asarray(cur["lat_mean"], dtype=float)
        s = np.asarray(cur["lat_sem"], dtype=float)
        axB.plot(taus, m, color=col, lw=lw, ls=ls, label=lbl)
        axB.fill_between(taus, m - s, m + s, color=col, alpha=0.15)
        l_hi = max(l_hi, float(np.max(m + s)))
        l_lo = min(l_lo, float(np.min(m - s)))
    axB.axhline(0, color="#64748B", lw=0.9, ls=":")
    axB.axvline(0, color="#0F172A", lw=1.2, ls="--")
    axB.set_title("B. Lateral Trajectory Relative to Heading at Cue Onset", fontsize=11.5, fontweight="bold", color="#0F172A", pad=8)
    axB.set_xlabel("Time from Guide STEER Onset τ (s)", fontsize=9.8, color="#334155")
    axB.set_ylabel("Lateral Displacement in Cued Dir (m)", fontsize=9.8, color="#334155")
    axB.set_xlim(float(taus[0]), float(taus[-1]))
    axB.set_ylim(l_lo - 0.5, l_hi + 0.6)
    axB.grid(True, color="#E2E8F0", lw=0.7)
    axB.legend(loc="upper left", fontsize=8.1, frameon=True, facecolor="#F8FAFC")

    # Panel C: Skier Turn Autonomy vs. Cued Compliance
    axC = fig.add_subplot(gs[0, 2], facecolor="#FFFFFF")
    cats = [
        ("Race Gates", t_race),
        ("Race Approach", t_conn),
        ("Free-Skiing", t_free),
        ("All Other", t_other),
    ]
    cats = [(lbl, tl) for lbl, tl in cats if len(tl) > 0]
    x_pos = np.arange(len(cats))
    p_match, p_opp, p_auto, counts = [], [], [], []
    for _, tlist in cats:
        n = max(1, len(tlist))
        counts.append(len(tlist))
        m_c = sum(1 for t in tlist if t.get("turn_guidance_class") == "cue_matched")
        o_c = sum(1 for t in tlist if t.get("turn_guidance_class") == "cue_window_opposite")
        a_c = sum(1 for t in tlist if t.get("turn_guidance_class") == "unguided_autonomous")
        p_match.append(100.0 * m_c / n)
        p_opp.append(100.0 * o_c / n)
        p_auto.append(100.0 * a_c / n)

    if len(cats) > 0:
        axC.bar(x_pos, p_match, width=0.56, color="#16A34A", label="Cued & Direction-Matched")
        axC.bar(x_pos, p_opp, width=0.56, bottom=p_match, color="#F59E0B", label="Cued Window (Opposite Turn)")
        axC.bar(
            x_pos,
            p_auto,
            width=0.56,
            bottom=np.asarray(p_match) + np.asarray(p_opp),
            color="#94A3B8",
            label="Autonomous (Unguided Rhythm)",
        )
        for i, (pm, po, pa, cnt) in enumerate(zip(p_match, p_opp, p_auto, counts)):
            if pm >= 12.0:
                axC.text(i, pm * 0.5, f"{pm:.1f}%", ha="center", va="center", color="white", fontweight="bold", fontsize=9.5)
            if pa >= 10.0:
                axC.text(i, pm + po + pa * 0.5, f"{pa:.1f}%", ha="center", va="center", color="#0F172A", fontweight="bold", fontsize=9.0)
            axC.text(i, 102.5, f"n={cnt}", ha="center", va="bottom", color="#334155", fontsize=8.8, fontweight="bold")
        axC.set_xticks(x_pos)
        axC.set_xticklabels([c[0] for c in cats], fontsize=9.0)
    axC.set_ylim(0, 113)
    axC.set_ylabel("Share of Physical Skier Turns (%)", fontsize=9.8, color="#334155")
    axC.set_title("C. Skier Turn Autonomy vs. Cued Compliance", fontsize=11.5, fontweight="bold", color="#0F172A", pad=8)
    axC.grid(True, axis="y", color="#E2E8F0", lw=0.7)
    axC.legend(loc="lower right", fontsize=8.2, frameon=True, facecolor="#F8FAFC")

    # Panel D: Cue-to-Turn Lead Time Distribution
    axD = fig.add_subplot(gs[1, 0], facecolor="#FFFFFF")
    leads_race = [float(t["cue_lead_time_s"]) for t in t_race if t.get("turn_guidance_class") == "cue_matched" and t.get("cue_lead_time_s") not in ("", None)]
    leads_oth = [float(t["cue_lead_time_s"]) for t in t_other if t.get("turn_guidance_class") == "cue_matched" and t.get("cue_lead_time_s") not in ("", None)]
    bins = np.arange(-1.5, 5.25, 0.45)
    if leads_oth:
        axD.hist(
            leads_oth, bins=bins, density=True, color=col_oth, alpha=0.35, edgecolor=col_oth, lw=1.1,
            label=f"Other Skiing (med +{np.median(leads_oth):.2f} s)",
        )
        axD.axvline(float(np.median(leads_oth)), color=col_oth, lw=1.8, ls=":")
    if leads_race:
        axD.hist(
            leads_race, bins=bins, density=True, color=col_race, alpha=0.50, edgecolor=col_race, lw=1.4,
            label=f"Slalom Races (med +{np.median(leads_race):.2f} s)",
        )
        axD.axvline(float(np.median(leads_race)), color=col_race, lw=2.0, ls="--")
    axD.axvline(0.0, color="#0F172A", lw=1.0)
    axD.set_title("D. Cue Lead Time Before Skier Turn Initiation", fontsize=11.5, fontweight="bold", color="#0F172A", pad=8)
    axD.set_xlabel("Cue Lead Time: t_turn_start − t_cue_onset (s)", fontsize=9.8, color="#334155")
    axD.set_ylabel("Probability Density", fontsize=9.8, color="#334155")
    axD.grid(True, color="#E2E8F0", lw=0.7)
    if leads_oth or leads_race:
        axD.legend(loc="upper right", fontsize=8.3, frameon=True, facecolor="#F8FAFC")

    # Panel E: Guide Joystick Hold Duration
    axE = fig.add_subplot(gs[1, 1], facecolor="#FFFFFF")
    h_race = [min(4.0, float(c["cue_duration_ms"]) / 1000.0) for c in s_race if c.get("cue_duration_ms") not in ("", None)]
    h_oth = [min(4.0, float(c["cue_duration_ms"]) / 1000.0) for c in s_other if c.get("cue_duration_ms") not in ("", None)]
    hbins = np.arange(0.0, 4.05, 0.25)
    if h_oth:
        axE.hist(
            h_oth, bins=hbins, density=True, color=col_oth, alpha=0.35, edgecolor=col_oth, lw=1.1,
            label=f"Other Skiing (med {np.median(h_oth):.2f} s)",
        )
        axE.axvline(float(np.median(h_oth)), color=col_oth, lw=1.8, ls=":")
    if h_race:
        axE.hist(
            h_race, bins=hbins, density=True, color=col_race, alpha=0.50, edgecolor=col_race, lw=1.4,
            label=f"Slalom Races (med {np.median(h_race):.2f} s)",
        )
        axE.axvline(float(np.median(h_race)), color=col_race, lw=2.0, ls="--")
    axE.set_title("E. Guide Joystick Hold Duration", fontsize=11.5, fontweight="bold", color="#0F172A", pad=8)
    axE.set_xlabel("STEER Cue Hold Duration (s, clipped at 4 s)", fontsize=9.8, color="#334155")
    axE.set_ylabel("Probability Density", fontsize=9.8, color="#334155")
    axE.grid(True, color="#E2E8F0", lw=0.7)
    if h_oth or h_race:
        axE.legend(loc="upper right", fontsize=8.3, frameon=True, facecolor="#F8FAFC")

    # Panel F: Physical Turn Kinematics & Dyad Spacing
    axF = fig.add_subplot(gs[1, 2], facecolor="#FFFFFF")
    metrics = [
        ("Skier Speed\n(km/h)", [float(t["skier_speed_mean_mps"]) * 3.6 for t in t_race if t.get("skier_speed_mean_mps")],
                                [float(t["skier_speed_mean_mps"]) * 3.6 for t in t_other if t.get("skier_speed_mean_mps")]),
        ("Heading Swing\n(deg / turn)", [float(t["abs_heading_swing_deg"]) for t in t_race if t.get("abs_heading_swing_deg")],
                                        [float(t["abs_heading_swing_deg"]) for t in t_other if t.get("abs_heading_swing_deg")]),
        ("Lateral Sweep\n(m / turn)", [abs(float(t["lateral_disp_m"])) for t in t_race if t.get("lateral_disp_m")],
                                      [abs(float(t["lateral_disp_m"])) for t in t_other if t.get("lateral_disp_m")]),
        ("Dyad Spacing\n(Guide–Skier m)", [float(t["guide_skier_dist_m"]) for t in t_race if t.get("guide_skier_dist_m")],
                                          [float(t["guide_skier_dist_m"]) for t in t_other if t.get("guide_skier_dist_m")]),
        ("Turn Duration\n(s × 5 scaled)", [float(t["duration_s"]) * 5.0 for t in t_race if t.get("duration_s")],
                                          [float(t["duration_s"]) * 5.0 for t in t_other if t.get("duration_s")]),
    ]
    y_idx = np.arange(len(metrics))
    max_x = 40.0
    for i, (mlbl, vr, vo) in enumerate(metrics):
        scale_div = 5.0 if "× 5" in mlbl else 1.0
        unit_s = "s" if scale_div == 5.0 else ""
        if vr:
            mr, qr25, qr75 = float(np.median(vr)), float(np.percentile(vr, 25)), float(np.percentile(vr, 75))
            axF.plot([qr25, qr75], [i - 0.14, i - 0.14], color=col_race, lw=4.0, solid_capstyle="round")
            axF.scatter([mr], [i - 0.14], color=col_race, s=55, zorder=5, label="Slalom Races" if i == 0 else "")
            axF.text(qr75 + 1.0, i - 0.14, f"{mr/scale_div:.1f}{unit_s}", va="center", fontsize=8.4, color=col_race, fontweight="bold")
            max_x = max(max_x, qr75 + 8.0)
        if vo:
            mo, qo25, qo75 = float(np.median(vo)), float(np.percentile(vo, 25)), float(np.percentile(vo, 75))
            axF.plot([qo25, qo75], [i + 0.14, i + 0.14], color=col_oth, lw=4.0, solid_capstyle="round")
            axF.scatter([mo], [i + 0.14], color=col_oth, s=55, zorder=5, label="Other Skiing" if i == 0 else "")
            axF.text(qo75 + 1.0, i + 0.14, f"{mo/scale_div:.1f}{unit_s}", va="center", fontsize=8.4, color=col_oth, fontweight="bold")
            max_x = max(max_x, qo75 + 8.0)

    axF.set_yticks(y_idx)
    axF.set_yticklabels([m[0] for m in metrics], fontsize=8.8)
    axF.invert_yaxis()
    axF.set_xlim(0, max_x)
    axF.set_xlabel("Median & Interquartile Range (25th–75th pct)", fontsize=9.5, color="#334155")
    axF.set_title("F. Physical Turn Kinematics & Dyad Spacing", fontsize=11.5, fontweight="bold", color="#0F172A", pad=8)
    axF.grid(True, axis="x", color="#E2E8F0", lw=0.7)
    axF.legend(loc="lower right", fontsize=8.5, frameon=True, facecolor="#F8FAFC")

    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, dpi=170)
    plt.close(fig)
    return out_png


def print_summary(result: dict[str, Any]) -> None:
    """Print human-readable comparison table across skiing regimes."""
    print(f"=== Skier Turn Response: Races vs. Other Skiing ({Path(result['log_dir']).name}) ===")
    labels = [
        ("race_gates", "1. Slalom Race Gates (On-Course)"),
        ("race_approach", "2. Race Approach / Runout"),
        ("free_skiing", "3. Non-Race Free-Skiing"),
        ("all_other", "All Other Skiing (2 + 3)"),
    ]
    for key, title in labels:
        r = result["regimes"][key]
        print(f"\n--- {title} ---")
        print(
            f"  Turns: n={r['n_turns']:3d} | Guided={r['n_guided_turns']:3d} ({r['pct_guided']:5.1f}%) | "
            f"Dir-Matched={r['n_cue_matched_turns']:3d} ({r['pct_cue_matched_of_all']:5.1f}% all / "
            f"{r['pct_cue_matched_of_guided']:5.1f}% guided) | Auto={r['n_autonomous_turns']:3d} ({r['pct_autonomous']:4.1f}%)"
        )
        print(
            f"  Timing & Hold: Lead med={r['cue_lead_median_s']} s (IQR {r['cue_lead_iqr_s']}) | "
            f"STEER cmds={r['n_steer_commands']} (hold med={r['hold_duration_median_s']} s, "
            f"episodes={r['n_primary_episodes']}, followed={r['pct_episodes_followed']:.1f}%)"
        )
        print(
            f"  Kinematics:    Peak yaw={r['peak_signed_yaw_rate_dps']} °/s (prior trough={r['prior_gate_trough_yaw_rate_dps']} °/s) | "
            f"Turn dur={r['turn_duration_median_s']} s | Swing={r['heading_swing_median_deg']}° | "
            f"Lat={r['lateral_sweep_median_m']} m | Speed={r['skier_speed_median_kmh']} km/h | "
            f"Dyad={r['guide_skier_dist_median_m']} m"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Analyze blind skier turn response in Races vs. Other Skiing.")
    parser.add_argument("log_dir", nargs="?", help="Aligned session folder containing turns.csv, commands.csv, and .slopes")
    parser.add_argument("--plots", action="store_true", help="Write skier_turn_response_races_vs_other.png into log_dir")
    parser.add_argument("--json", dest="json_out", help="Optional path to export structured JSON metrics and curves")
    args = parser.parse_args(argv)

    if args.log_dir:
        log_dir = Path(args.log_dir).expanduser().resolve()
    else:
        found = ab.find_latest_log_dir()
        if found is None:
            print("Error: could not locate a session log directory.", file=sys.stderr)
            return 1
        log_dir = found

    if not log_dir.is_dir():
        print(f"Error: directory not found: {log_dir}", file=sys.stderr)
        return 1

    res = analyze_session_race_vs_other(log_dir)
    print_summary(res)

    if args.plots:
        out_png = log_dir / "skier_turn_response_races_vs_other.png"
        render_race_vs_other_figure(res, out_png)
        print(f"\nWrote figure: {out_png}")

    if args.json_out:
        export = {k: v for k, v in res.items() if k != "_raw"}
        jp = Path(args.json_out).expanduser().resolve()
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps(export, indent=2), encoding="utf-8")
        print(f"Wrote JSON: {jp}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
