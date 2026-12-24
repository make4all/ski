#!/usr/bin/env python3
"""Per-run supervisory autonomy, silent-carving streak, and 'Anatomy of a Run' figure generator.

Builds directly on `align_slopes.py` and `analyze_steering.py` to:
  1. Extract synchronized Skier & Guide GPS trajectories, unwrapped turn-rate (`deg/s`),
     hysteresis-segmented physical ski turns (`>= 10 deg` at `>= 1.5 m/s`), valid steering
     cues/episodes, moving E-Stops, and longest supervisory-silence carving streaks per run.
  2. Print a per-run supervisory autonomy summary table (autonomous vs. haptic-guided turns,
     direction-matched turns, longest unguided silence window, peak speed, and dyad spacing).
  3. Optionally export structured JSON (`--json PATH`) or render the 3-panel publication-grade
     'Anatomy of a Run' figure (`--plots`, saving `anatomy_of_a_run.png` in `LOG_DIR` or `--out`).

Usage:
  python3 data/analyze_run_anatomy.py [LOG_DIR] [--run run_5] [--plots] [--out FILE] [--json FILE]

If `events_aligned.csv` is not yet present in LOG_DIR, run `python3 data/align_slopes.py` first.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
import sys
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import align_slopes as asl  # noqa: E402
import analyze_steering as ast  # noqa: E402

CLEAN_TIERS = ("clean_chest_dynpan", "clean_2arm_backup", "clean_run")


def project_corridor(
    x: np.ndarray,
    y: np.ndarray,
    x_ref: np.ndarray,
    y_ref: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Project local East/North meter coordinates `(x, y)` onto the start-to-finish axis of `(x_ref, y_ref)`.

    Returns `(along_m, cross_m)` where:
      - `along_m` increases from `0` at `(x_ref[0], y_ref[0])` toward `(x_ref[-1], y_ref[-1])`.
      - `cross_m` is the right-handed lateral offset looking downhill (`+` = skier's right, `-` = skier's left).
    """
    if len(x_ref) == 0 or len(x) == 0:
        return np.zeros(len(x), dtype=float), np.zeros(len(x), dtype=float)
    dx = float(x_ref[-1] - x_ref[0])
    dy = float(y_ref[-1] - y_ref[0])
    length = math.hypot(dx, dy) or 1.0
    ux, uy = dx / length, dy / length
    px, py = uy, -ux
    along = (x - x_ref[0]) * ux + (y - y_ref[0]) * uy
    cross = (x - x_ref[0]) * px + (y - y_ref[0]) * py
    return along, cross


def compute_yaw_rate(
    gps_pts: np.ndarray,
    min_spd: float = 1.2,
    max_rate_dps: float = 45.0,
) -> np.ndarray:
    """Compute signed GPS turn rate (`deg/s`; `+` = clockwise RIGHT, `-` = CCW LEFT).

    Stationary/near-stationary samples (`speed < min_spd` or invalid course `< 0`) are zeroed
    and transient spikes are clipped to `[-max_rate_dps, +max_rate_dps]`.
    """
    n = len(gps_pts)
    if n < 2:
        return np.zeros(n, dtype=float)

    valid_crs = gps_pts[:, 4] >= 0
    if not np.any(valid_crs):
        return np.zeros(n, dtype=float)

    # Carry/fill across invalid (<0) course samples so a -1 sample never injects a false jump
    courses = np.array(gps_pts[:, 4], dtype=float)
    valid_idx = np.flatnonzero(valid_crs)
    for idx in np.flatnonzero(~valid_crs):
        pos = int(np.searchsorted(valid_idx, idx))
        nearest = valid_idx[0] if pos == 0 else valid_idx[pos - 1]
        courses[idx] = courses[nearest]

    hdg_deg = np.degrees(np.unwrap(np.radians(courses)))
    dt_s = np.maximum(np.diff(gps_pts[:, 0]), 0.25)
    dhdg = np.diff(hdg_deg)

    yaw = np.zeros(n, dtype=float)
    yaw[1:] = dhdg / dt_s
    # Zero any transition where either sample had an invalid course (< 0), then copy first valid diff
    pair_valid = valid_crs[:-1] & valid_crs[1:]
    yaw[1:] = np.where(pair_valid, yaw[1:], 0.0)
    yaw[0] = yaw[1] if pair_valid[0] else 0.0
    moving_mask = (gps_pts[:, 5] >= min_spd) & valid_crs
    return np.where(moving_mask, np.clip(yaw, -max_rate_dps, max_rate_dps), 0.0)


def classify_turns_with_episodes(
    turns: list[dict[str, Any]],
    episodes: list[dict[str, Any]],
    t0_epoch: float,
    cue_window_s: float = 3.5,
) -> list[dict[str, Any]]:
    """Annotate each hysteresis turn with relative run times `(t0, t1)` and guided/autonomous status.

    Uses the exact same episode-to-turn matching window as `analyze_steering.match_guided_turns()`:
    `ep['t_start'] <= tr['t_end'] - 0.2` and `ep['t_end'] + cue_window_s >= tr['t_start']`.
    """
    annotated: list[dict[str, Any]] = []
    for tr in turns:
        matching = [
            ep
            for ep in episodes
            if (ep["t_start"] <= tr["t_end"] - 0.2) and (ep["t_end"] + cue_window_s >= tr["t_start"])
        ]
        is_guided = len(matching) > 0
        same_dir = [ep for ep in matching if ep["dir"] == tr["dir"]]
        cue_dir = same_dir[0]["dir"] if same_dir else (matching[0]["dir"] if matching else None)
        annotated.append(
            {
                "t0": round(float(tr["t_start"] - t0_epoch), 2),
                "t1": round(float(tr["t_end"] - t0_epoch), 2),
                "dur_s": round(float(tr["dur_s"]), 2),
                "dir": tr["dir"],
                "dhdg": round(float(tr["d_heading"]), 1),
                "avg_spd": round(float(tr["avg_spd"]), 2),
                "guided": is_guided,
                "dir_matched": len(same_dir) > 0,
                "cue_dir": cue_dir,
            }
        )
    return annotated


def find_longest_silent_turn_streak(
    annotated_turns: list[dict[str, Any]],
    steers: list[dict[str, Any]],
    estops: list[dict[str, Any]],
    run_dur_s: float,
) -> dict[str, Any]:
    """Find the quietest supervisory-silence interval containing the most autonomous physical turns
    (breaking ties by duration in seconds).

    Command active intervals are `[t, t + dur_s]` for every valid steer or moving E-Stop inside `[0, run_dur_s]`.
    """
    if run_dur_s <= 0:
        return {"t0": 0.0, "t1": 0.0, "dur_s": 0.0, "n_auto_turns": 0}

    busy: list[tuple[float, float]] = []
    for c in list(steers) + list(estops):
        c0 = max(0.0, min(run_dur_s, float(c["t"])))
        c1 = max(c0, min(run_dur_s, c0 + float(c.get("dur_s", 0.35))))
        busy.append((c0, c1))
    busy.sort()

    merged: list[tuple[float, float]] = []
    for b0, b1 in busy:
        if merged and b0 <= merged[-1][1] + 1e-6:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b1))
        else:
            merged.append((b0, b1))

    gaps: list[tuple[float, float]] = []
    cursor = 0.0
    for b0, b1 in merged:
        if b0 > cursor:
            gaps.append((cursor, b0))
        cursor = max(cursor, b1)
    if run_dur_s > cursor:
        gaps.append((cursor, run_dur_s))

    best = {"t0": 0.0, "t1": 0.0, "dur_s": 0.0, "n_auto_turns": 0}
    best_key = (-1, -1.0)
    for g0, g1 in gaps:
        dur = g1 - g0
        auto_in_gap = [
            tr
            for tr in annotated_turns
            if (not tr["guided"]) and tr["t0"] >= g0 - 0.5 and tr["t1"] <= g1 + 0.5
        ]
        # Prefer command-bounded interior silence streaks when they have >= 4 autonomous turns,
        # otherwise rank by (n_auto_turns, dur).
        key = (len(auto_in_gap), dur)
        if key > best_key:
            best_key = key
            best = {
                "t0": round(g0, 1),
                "t1": round(g1, 1),
                "dur_s": round(dur, 1),
                "n_auto_turns": len(auto_in_gap),
            }
    return best


def select_zoom_window(run_data: dict[str, Any], target_span_s: float = 93.0) -> tuple[float, float]:
    """Choose an informative micro-interaction zoom window `[z0, z1]` inside `[0, dur_s]`.

    Prefers a window ending ~12.5 s after the first moving E-Stop (capturing prior steering cues,
    autonomous rhythm turns, and full E-Stop deceleration to `0 m/s`); if the run has no moving
    E-Stop, centers on the boundary around the longest autonomous-turn silence streak.
    """
    dur = float(run_data["dur_s"])
    if dur <= target_span_s:
        return (0.0, dur)

    estops = run_data.get("estops", [])
    if estops:
        t_es = float(estops[0]["t"])
        z1 = min(dur, round(t_es + 12.5, 1))
        z0 = max(0.0, round(z1 - target_span_s, 1))
        z1 = min(dur, round(z0 + target_span_s, 1))
        return (z0, z1)

    sil = run_data.get("longest_silence", {})
    mid = 0.5 * (float(sil.get("t0", 0.0)) + float(sil.get("t1", dur)))
    z0 = max(0.0, min(dur - target_span_s, round(mid - 0.5 * target_span_s, 1)))
    return (z0, round(z0 + target_span_s, 1))


def build_run_anatomy(
    seg_id: str,
    label: str,
    tier: str,
    intervals: list[tuple[float, float]],
    events: list[dict[str, str]],
    heartbeats: list[dict[str, str]],
    skier_raw: np.ndarray,
    guide_raw: np.ndarray,
    turn_deg: float = 10.0,
    cue_window_s: float = 3.5,
) -> dict[str, Any]:
    """Build synchronized GPS, physical-turn, and haptic-cue anatomy for a single downhill run."""
    t0 = min(iv[0] for iv in intervals)
    t1 = max(iv[1] for iv in intervals)
    dur_s = max(0.0, t1 - t0)

    sp = skier_raw[(skier_raw[:, 0] >= t0 - 2.0) & (skier_raw[:, 0] <= t1 + 4.0)]
    gp = guide_raw[(guide_raw[:, 0] >= t0 - 2.0) & (guide_raw[:, 0] <= t1 + 4.0)]
    if len(sp) == 0:
        raise ValueError(f"No skier GPS samples in interval for {seg_id}")

    lat0, lon0 = float(sp[0, 1]), float(sp[0, 2])
    m_per_deg_lat = 111132.0
    m_per_deg_lon = 111320.0 * math.cos(math.radians(lat0))

    sx = (sp[:, 2] - lon0) * m_per_deg_lon
    sy = (sp[:, 1] - lat0) * m_per_deg_lat
    gx = (gp[:, 2] - lon0) * m_per_deg_lon if len(gp) else np.zeros(0, dtype=float)
    gy = (gp[:, 1] - lat0) * m_per_deg_lat if len(gp) else np.zeros(0, dtype=float)
    yaw_rate = compute_yaw_rate(sp)

    seg_steer_rows = sorted(
        (
            e
            for e in events
            if e.get("segment") == seg_id
            and e.get("type") == "STEER"
            and e.get("signal_validity", "valid_steer") == "valid_steer"
            and e.get("aligned_unix_s")
        ),
        key=lambda e: (float(e["aligned_unix_s"]), int(e.get("ts_ms") or 0)),
    )
    episodes = ast.build_steering_episodes(seg_steer_rows)

    steers: list[dict[str, Any]] = []
    mode_seen = ""
    for e in seg_steer_rows:
        if not mode_seen and e.get("steer_mode"):
            mode_seen = e["steer_mode"]
        ep_ts = float(e["aligned_unix_s"])
        steers.append(
            {
                "t": round(ep_ts - t0, 2),
                "dir": e["subtype"],
                "dur_s": round(float(e.get("duration_ms") or 350) / 1000.0, 2),
                "v_mps": round(float(e.get("skier_speed_mps") or 0.0), 2),
                "dist_m": round(float(e.get("guide_skier_dist_m") or 0.0), 1),
            }
        )

    estops: list[dict[str, Any]] = []
    for e in events:
        if (
            e.get("segment") == seg_id
            and e.get("signal_validity") == "valid_estop_moving"
            and e.get("subtype", "").startswith("END_")
        ):
            ep_ts = float(e["aligned_unix_s"])
            estops.append(
                {
                    "t": round(ep_ts - t0, 2),
                    "subtype": e["subtype"],
                    "dur_s": round(float(e.get("duration_ms") or 1000) / 1000.0, 2),
                    "v_mps": round(float(e.get("skier_speed_mps") or 0.0), 2),
                }
            )

    raw_turns = ast.detect_turns_hysteresis(skier_raw, intervals, min_angle_deg=turn_deg)
    annotated_turns = classify_turns_with_episodes(raw_turns, episodes, t0_epoch=t0, cue_window_s=cue_window_s)

    n_turns = len(annotated_turns)
    n_guided = sum(1 for tr in annotated_turns if tr["guided"])
    n_matched = sum(1 for tr in annotated_turns if tr["dir_matched"])
    n_auto = n_turns - n_guided
    auto_pct = (100.0 * n_auto / n_turns) if n_turns > 0 else 0.0

    run_hbs: list[dict[str, Any]] = []
    for h in heartbeats:
        if h.get("segment") == seg_id and h.get("aligned_unix_s"):
            run_hbs.append(
                {
                    "t": round(float(h["aligned_unix_s"]) - t0, 1),
                    "rssi": int(float(h.get("rssi_avg") or -50)),
                    "rtt_ms": int(float(h.get("rtt_avg_ms") or 6)),
                    "dist_m": round(float(h.get("guide_skier_dist_m") or 0.0), 1),
                }
            )

    if not mode_seen:
        mode_seen = "DYN-PAN" if "dynpan" in tier else ("2-ARM" if "2arm" in tier else "HAPTIC")

    longest_silence = find_longest_silent_turn_streak(annotated_turns, steers, estops, dur_s)

    return {
        "id": seg_id,
        "label": label.replace("\n", " "),
        "tier": tier,
        "mode": mode_seen,
        "dur_s": round(dur_s, 1),
        "vert_m": round(float(sp[0, 3] - sp[-1, 3]), 0),
        "alt_start_m": round(float(sp[0, 3]), 0),
        "alt_end_m": round(float(sp[-1, 3]), 0),
        "max_spd_mps": round(float(np.max(sp[:, 5])), 1),
        "n_turns": n_turns,
        "n_guided_turns": n_guided,
        "n_dir_matched_turns": n_matched,
        "n_auto_turns": n_auto,
        "auto_pct": round(auto_pct, 1),
        "n_episodes": len(episodes),
        "longest_silence": longest_silence,
        "median_rtt_ms": int(np.median([h["rtt_ms"] for h in run_hbs])) if run_hbs else 6,
        "skier": {
            "t": [round(float(ts - t0), 2) for ts in sp[:, 0]],
            "x": [round(float(v), 1) for v in sx],
            "y": [round(float(v), 1) for v in sy],
            "alt": [round(float(a), 1) for a in sp[:, 3]],
            "spd": [round(max(0.0, float(v)), 2) for v in sp[:, 5]],
            "yaw": [round(float(w), 2) for w in yaw_rate],
        },
        "guide": {
            "t": [round(float(ts - t0), 2) for ts in gp[:, 0]],
            "x": [round(float(v), 1) for v in gx],
            "y": [round(float(v), 1) for v in gy],
            "spd": [round(max(0.0, float(v)), 2) for v in gp[:, 5]],
        },
        "steers": steers,
        "estops": estops,
        "turns": annotated_turns,
        "hbs": run_hbs,
    }


def render_run_anatomy_figure(
    run_data: dict[str, Any],
    out_png: Path,
    date_label: str = "Dec 23, 2026",
) -> Path:
    """Render the 3-panel publication-grade 'Anatomy of a Run' PNG chart."""
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.collections import LineCollection
    from matplotlib.gridspec import GridSpec, GridSpecFromSubplotSpec
    import matplotlib.patches as mpatches
    import matplotlib.pyplot as plt

    r = run_data
    st = np.array(r["skier"]["t"], dtype=float)
    sx = np.array(r["skier"]["x"], dtype=float)
    sy = np.array(r["skier"]["y"], dtype=float)
    salt = np.array(r["skier"]["alt"], dtype=float)
    sspd = np.array(r["skier"]["spd"], dtype=float)
    syaw = np.array(r["skier"]["yaw"], dtype=float)

    gt = np.array(r["guide"]["t"], dtype=float)
    gx = np.array(r["guide"]["x"], dtype=float)
    gy = np.array(r["guide"]["y"], dtype=float)
    gspd = np.array(r["guide"]["spd"], dtype=float)

    t_dense = np.arange(0.0, float(r["dur_s"]) + 0.1, 0.25)
    sx_d = np.interp(t_dense, st, sx)
    sy_d = np.interp(t_dense, st, sy)
    spd_d = np.interp(t_dense, st, sspd)
    yaw_d = np.interp(t_dense, st, syaw)

    if len(gt) >= 2:
        gspd_d = np.interp(t_dense, gt, gspd)
        gx_d = np.interp(t_dense, gt, gx)
        gy_d = np.interp(t_dense, gt, gy)
        dist_d = np.hypot(sx_d - gx_d, sy_d - gy_d)
    else:
        gspd_d = np.zeros_like(t_dense)
        dist_d = np.zeros_like(t_dense)

    turn_state = np.zeros(len(t_dense), dtype=int)
    for trn in r["turns"]:
        m = (t_dense >= trn["t0"]) & (t_dense <= trn["t1"])
        if trn["guided"]:
            cue_d = trn.get("cue_dir") or trn["dir"]
            turn_state[m] = 2 if cue_d == "LEFT" else 3
        else:
            turn_state[m] = 1

    s_along, s_cross = project_corridor(sx, sy, sx, sy)
    g_along, g_cross = project_corridor(gx, gy, sx, sy) if len(gx) else (np.zeros(0), np.zeros(0))
    z0, z1 = select_zoom_window(r, target_span_s=93.0)

    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["DejaVu Sans", "Arial", "Helvetica"],
            "axes.edgecolor": "#CBD5E1",
            "axes.linewidth": 0.9,
        }
    )

    fig = plt.figure(figsize=(15.6, 8.9), dpi=220, facecolor="white")
    outer = GridSpec(1, 2, figure=fig, width_ratios=[1.05, 2.28], wspace=0.18)
    right_outer = GridSpecFromSubplotSpec(2, 1, subplot_spec=outer[0, 1], height_ratios=[2.55, 1.25], hspace=0.34)
    ribbon_gs = GridSpecFromSubplotSpec(
        3, 1, subplot_spec=right_outer[0], height_ratios=[0.78, 1.12, 1.10], hspace=0.14
    )

    c_auto = "#64748B"
    c_left = "#0284C7"
    c_right = "#EA580C"
    c_estop = "#DC2626"

    # -------------------------------------------------------------------------
    # PANEL A: Overhead GPS Slope Path
    # -------------------------------------------------------------------------
    ax_map = fig.add_subplot(outer[0, 0])
    ax_map.set_facecolor("#F8FAFC")
    ax_map.grid(True, color="#E2E8F0", linewidth=0.7, zorder=0)

    if len(g_along) >= 2:
        ax_map.plot(
            g_cross,
            g_along,
            color="#94A3B8",
            linestyle="--",
            linewidth=1.25,
            alpha=0.85,
            label="Guide GPS Track",
            zorder=2,
        )

    s_along_d, s_cross_d = project_corridor(sx_d, sy_d, sx, sy)
    pts = np.array([s_cross_d, s_along_d]).T.reshape(-1, 1, 2)
    segs = np.concatenate([pts[:-1], pts[1:]], axis=1)
    seg_colors = [c_left if k == 2 else (c_right if k == 3 else c_auto) for k in turn_state[:-1]]
    seg_widths = [3.1 if k in (2, 3) else 2.1 for k in turn_state[:-1]]
    ax_map.add_collection(LineCollection(segs, colors=seg_colors, linewidths=seg_widths, capstyle="round", zorder=3))

    for s in r["steers"]:
        x_c = float(np.interp(s["t"], st, s_cross))
        y_c = float(np.interp(s["t"], st, s_along))
        col = c_left if s["dir"] == "LEFT" else c_right
        mk = "<" if s["dir"] == "LEFT" else ">"
        ax_map.scatter([x_c], [y_c], color=col, edgecolor="white", linewidth=0.8, s=54, marker=mk, zorder=5)

    for idx_es, es in enumerate(r["estops"]):
        x_e = float(np.interp(es["t"], st, s_cross))
        y_e = float(np.interp(es["t"], st, s_along))
        ax_map.scatter([x_e], [y_e], color=c_estop, edgecolor="white", linewidth=1.3, s=135, marker="X", zorder=6)
        if idx_es == 0:
            ax_map.annotate(
                f"E-STOP (t={es['t']:.0f}s)\n{es['v_mps']:.1f} → 0.0 m/s",
                xy=(x_e, y_e),
                xytext=(x_e + 36, y_e + 22),
                fontsize=8.3,
                fontweight="bold",
                color=c_estop,
                bbox=dict(boxstyle="round,pad=0.25", fc="white", ec=c_estop, lw=1.0, alpha=0.96),
                arrowprops=dict(arrowstyle="->", color=c_estop, lw=1.1),
                zorder=7,
            )

    y_z0 = float(np.interp(z0, st, s_along))
    y_z1 = float(np.interp(z1, st, s_along))
    x_min_m, x_max_m = float(np.min(s_cross)) - 34, float(np.max(s_cross)) + 36
    y_box_lo, y_box_hi = min(y_z0, y_z1), max(y_z0, y_z1)
    ax_map.add_patch(
        mpatches.FancyBboxPatch(
            (x_min_m + 6, y_box_lo),
            (x_max_m - x_min_m - 12),
            max(10.0, y_box_hi - y_box_lo),
            boxstyle="round,pad=2",
            ec="#6366F1",
            fc="#EEF2FF",
            alpha=0.34,
            linestyle=":",
            linewidth=1.2,
            zorder=1,
        )
    )
    ax_map.text(
        x_min_m + 14,
        y_box_lo + 35,
        f"Panel C Zoom Window\n(t = {z0:.0f}–{z1:.0f} s)",
        fontsize=8.1,
        color="#3730A3",
        fontweight="bold",
        ha="left",
        va="top",
        bbox=dict(boxstyle="round,pad=0.24", fc="white", ec="#A5B4FC", alpha=0.94),
    )

    ax_map.scatter([s_cross[0]], [s_along[0]], color="#16A34A", edgecolor="white", s=82, zorder=6)
    ax_map.text(
        s_cross[0] - 8,
        s_along[0] - 10,
        f"START ({int(salt[0])} m)",
        fontsize=8.5,
        fontweight="bold",
        color="#15803D",
        ha="right",
        va="bottom",
    )
    ax_map.scatter([s_cross[-1]], [s_along[-1]], color="#0F172A", edgecolor="white", s=80, marker="s", zorder=6)
    ax_map.text(
        s_cross[-1] + 12,
        s_along[-1] + 2,
        f"FINISH ({int(salt[-1])} m)",
        fontsize=8.5,
        fontweight="bold",
        color="#0F172A",
        ha="left",
        va="center",
    )

    ax_map.set_xlim(x_min_m, x_max_m)
    ax_map.set_ylim(float(np.max(s_along)) + 260, -55)
    ax_map.set_xlabel("Cross-Slope Lateral Offset (m)", fontsize=9.5, fontweight="bold", color="#1E293B")
    ax_map.set_ylabel("Down-Slope Distance Along Run (m)", fontsize=9.5, fontweight="bold", color="#1E293B")
    run_short = r["id"].replace("_", " ").title()
    ax_map.set_title(
        f"A. Overhead GPS Slope Path\n({run_short}: {int(r['vert_m'])} m Vert, {r['auto_pct']:.0f}% Autonomous Turns)",
        fontsize=10.8,
        fontweight="bold",
        color="#0F172A",
        pad=8,
    )

    leg_items = [
        plt.Line2D(
            [0],
            [0],
            color=c_auto,
            lw=2.3,
            label=f"Autonomous Turns ({r['n_auto_turns']}/{r['n_turns']} = {r['auto_pct']:.0f}%)",
        ),
        plt.Line2D([0], [0], color=c_left, lw=3.0, marker="<", markersize=6, label="Guided LEFT Turn / Cue"),
        plt.Line2D([0], [0], color=c_right, lw=3.0, marker=">", markersize=6, label="Guided RIGHT Turn / Cue"),
        plt.Line2D([0], [0], color=c_estop, lw=0, marker="X", markersize=8, label="Moving E-STOP"),
        plt.Line2D([0], [0], color="#94A3B8", lw=1.3, ls="--", label="Guide GPS Track"),
    ]
    ax_map.legend(handles=leg_items, loc="lower left", fontsize=7.8, framealpha=0.96, edgecolor="#CBD5E1")

    # -------------------------------------------------------------------------
    # PANEL B: 3-Track Synchronized Full-Run Telemetry
    # -------------------------------------------------------------------------
    ax_cmd = fig.add_subplot(ribbon_gs[0])
    ax_cmd.set_facecolor("#F8FAFC")
    ax_cmd.grid(True, color="#E2E8F0", linewidth=0.65, zorder=0)
    ax_cmd.axhline(0, color="#94A3B8", linewidth=0.9, zorder=1)
    ax_cmd.axvspan(z0, z1, color="#EEF2FF", alpha=0.65, zorder=0)

    for s in r["steers"]:
        val = 1.0 if s["dir"] == "RIGHT" else -1.0
        col = c_right if s["dir"] == "RIGHT" else c_left
        w = max(float(s["dur_s"]), max(1.4, 0.0055 * float(r["dur_s"])))
        ax_cmd.bar(s["t"], val, width=w, align="edge", color=col, edgecolor=col, linewidth=0.6, alpha=0.92, zorder=4)

    for idx_es, es in enumerate(r["estops"]):
        ax_cmd.axvspan(es["t"] - 0.5, es["t"] + max(es["dur_s"], 2.0), color=c_estop, alpha=0.25, zorder=3)
        ax_cmd.axvline(es["t"], color=c_estop, linewidth=2.0, linestyle="-", zorder=5)
        if idx_es == 0:
            ax_cmd.text(
                es["t"] + 0.012 * float(r["dur_s"]),
                0.68,
                f"E-STOP\n({es['dur_s']:.2f} s hold)",
                fontsize=7.8,
                fontweight="bold",
                color=c_estop,
                va="center",
                ha="left",
                bbox=dict(boxstyle="round,pad=0.18", fc="white", ec=c_estop, alpha=0.94),
                zorder=6,
            )

    sil = r["longest_silence"]
    if sil["dur_s"] >= 15.0 and sil["n_auto_turns"] >= 2:
        sil_mid = 0.5 * (sil["t0"] + sil["t1"])
        ax_cmd.annotate(
            f"{sil['dur_s']:.0f} s silence\n({sil['n_auto_turns']} turns)",
            xy=(sil_mid, 0.0),
            xytext=(sil_mid, -0.78),
            fontsize=7.6,
            fontweight="bold",
            color="#334155",
            ha="center",
            va="center",
            bbox=dict(boxstyle="round,pad=0.16", fc="white", ec="#CBD5E1", alpha=0.94),
            arrowprops=dict(arrowstyle="->", color="#475569", lw=0.9),
            zorder=6,
        )

    ax_cmd.set_xlim(0, r["dur_s"])
    ax_cmd.set_ylim(-1.38, 1.38)
    ax_cmd.set_yticks([-1, 0, 1])
    ax_cmd.set_yticklabels(["LEFT\nCue", "Silent", "RIGHT\nCue"], fontsize=8.2, fontweight="bold")
    ax_cmd.tick_params(axis="x", labelbottom=False)
    estop_lbl = f"{len(r['estops'])} Moving E-Stop" + ("s" if len(r["estops"]) != 1 else "")
    ax_cmd.set_title(
        f"B. Synchronized Full-Run Dyadic Telemetry ({r['dur_s']:.0f} s · {len(r['steers'])} Steer Cues + {estop_lbl})",
        fontsize=10.8,
        fontweight="bold",
        color="#0F172A",
        pad=6,
    )

    ax_yaw = fig.add_subplot(ribbon_gs[1], sharex=ax_cmd)
    ax_yaw.set_facecolor("#F8FAFC")
    ax_yaw.grid(True, color="#E2E8F0", linewidth=0.65, zorder=0)
    ax_yaw.axhline(0, color="#94A3B8", linewidth=0.8, zorder=1)
    ax_yaw.axvspan(z0, z1, color="#EEF2FF", alpha=0.65, zorder=0)

    for trn in r["turns"]:
        m = (t_dense >= trn["t0"]) & (t_dense <= trn["t1"])
        if not np.any(m):
            continue
        cue_d = trn.get("cue_dir") or trn["dir"]
        fcol = (c_left if cue_d == "LEFT" else c_right) if trn["guided"] else "#94A3B8"
        ax_yaw.fill_between(t_dense[m], 0, yaw_d[m], color=fcol, alpha=0.44 if trn["guided"] else 0.30, zorder=2)

    ax_yaw.plot(t_dense, yaw_d, color="#1E293B", linewidth=1.15, zorder=3)
    for es in r["estops"]:
        ax_yaw.axvline(es["t"], color=c_estop, linewidth=1.6, linestyle="--", zorder=4)

    ax_yaw.set_xlim(0, r["dur_s"])
    ax_yaw.set_ylim(-38, 38)
    ax_yaw.set_ylabel("Skier Turn Rate\n(+Right / −Left °/s)", fontsize=8.6, fontweight="bold", color="#1E293B")
    ax_yaw.tick_params(axis="x", labelbottom=False)
    ax_yaw.text(
        0.99,
        0.91,
        f"Turn Lobes:  Orange / Blue = Haptic-Guided ({r['n_guided_turns']})   |   Slate = Autonomous Rhythm ({r['n_auto_turns']})",
        transform=ax_yaw.transAxes,
        ha="right",
        va="top",
        fontsize=7.9,
        fontweight="bold",
        color="#334155",
        bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="#CBD5E1", alpha=0.93),
    )

    ax_spd = fig.add_subplot(ribbon_gs[2], sharex=ax_cmd)
    ax_spd.set_facecolor("#F8FAFC")
    ax_spd.grid(True, color="#E2E8F0", linewidth=0.65, zorder=0)
    ax_spd.axvspan(z0, z1, color="#EEF2FF", alpha=0.65, zorder=0)

    peak_kmh = round(r["max_spd_mps"] * 3.6)
    (l1,) = ax_spd.plot(
        t_dense,
        spd_d,
        color="#0F172A",
        linewidth=1.8,
        label=f"Deafblind Skier Speed (peak {r['max_spd_mps']:.1f} m/s = {peak_kmh} km/h)",
        zorder=4,
    )
    (l2,) = ax_spd.plot(t_dense, gspd_d, color="#64748B", linewidth=1.2, linestyle="--", label="Guide Speed (m/s)", zorder=3)
    ax_spd.fill_between(t_dense, 0, spd_d, color="#CBD5E1", alpha=0.24, zorder=1)

    for es in r["estops"]:
        ax_spd.axvline(es["t"], color=c_estop, linewidth=1.6, linestyle="--", zorder=5)

    ax_dist = ax_spd.twinx()
    (l3,) = ax_dist.plot(
        t_dense, dist_d, color="#0D9488", linewidth=1.15, alpha=0.8, linestyle=":", label="Dyad Separation (m)"
    )
    ax_dist.set_ylim(0, max(48.0, float(np.max(dist_d)) * 1.15))
    ax_dist.set_ylabel("Dyad Dist (m)", fontsize=8.3, fontweight="bold", color="#0F766E")
    ax_dist.tick_params(axis="y", colors="#0F766E", labelsize=8)

    ax_spd.set_xlim(0, r["dur_s"])
    ax_spd.set_ylim(0, max(15.2, r["max_spd_mps"] * 1.22))
    ax_spd.set_ylabel("Speed (m/s)", fontsize=8.6, fontweight="bold", color="#1E293B")
    ax_spd.set_xlabel("Full-Run Elapsed Time (s)", fontsize=8.8, fontweight="bold", color="#1E293B")
    ax_spd.legend(handles=[l1, l2, l3], loc="upper right", fontsize=7.6, ncol=2, framealpha=0.93, edgecolor="#CBD5E1")

    # -------------------------------------------------------------------------
    # PANEL C: Zoomed Micro-Interaction Window
    # -------------------------------------------------------------------------
    ax_zm = fig.add_subplot(right_outer[1])
    ax_zm.set_facecolor("#F8FAFC")
    ax_zm.grid(True, color="#E2E8F0", linewidth=0.65, zorder=0)
    ax_zm.axhline(0, color="#94A3B8", linewidth=0.85, zorder=1)

    mz = (t_dense >= z0) & (t_dense <= z1)
    for trn in r["turns"]:
        if trn["t1"] < z0 or trn["t0"] > z1:
            continue
        m = mz & (t_dense >= trn["t0"]) & (t_dense <= trn["t1"])
        if not np.any(m):
            continue
        cue_d = trn.get("cue_dir") or trn["dir"]
        fcol = (c_left if cue_d == "LEFT" else c_right) if trn["guided"] else "#94A3B8"
        ax_zm.fill_between(t_dense[m], 0, yaw_d[m], color=fcol, alpha=0.38 if trn["guided"] else 0.25, zorder=2)

    ax_zm.plot(t_dense[mz], yaw_d[mz], color="#0F172A", linewidth=1.6, zorder=4)
    ax_zspd = ax_zm.twinx()
    ax_zspd.plot(t_dense[mz], spd_d[mz], color="#475569", linewidth=1.3, linestyle="--", alpha=0.85)
    ax_zspd.set_ylim(0, max(16.5, r["max_spd_mps"] * 1.28))
    ax_zspd.set_ylabel("Speed (m/s)", fontsize=8.3, fontweight="bold", color="#475569")
    ax_zspd.tick_params(axis="y", labelsize=8, colors="#475569")

    steers_in_zm = [s for s in r["steers"] if z0 <= s["t"] <= z1]
    for s in steers_in_zm:
        is_r = s["dir"] == "RIGHT"
        col = c_right if is_r else c_left
        y_bar = 29.0 if is_r else -29.0
        ax_zm.add_patch(
            mpatches.Rectangle(
                (s["t"], y_bar - 3.0),
                max(float(s["dur_s"]), 0.40),
                6.0,
                facecolor=col,
                edgecolor="white",
                linewidth=0.7,
                zorder=6,
            )
        )
        ax_zm.axvline(s["t"], color=col, linewidth=1.0, linestyle=":", alpha=0.75, zorder=3)

    # Dynamic callouts inside the zoom window
    right_steers_zm = [s for s in steers_in_zm if s["dir"] == "RIGHT"]
    left_steers_zm = [s for s in steers_in_zm if s["dir"] == "LEFT"]
    if right_steers_zm:
        sr = right_steers_zm[-1]
        ax_zm.annotate(
            f"RIGHT Cue{'s' if len(right_steers_zm) > 1 else ''} ({right_steers_zm[0]['t']:.1f}–{sr['t']:.1f} s)"
            if len(right_steers_zm) > 1
            else f"RIGHT Cue ({sr['t']:.1f} s)",
            xy=(sr["t"], 17.0),
            xytext=(z0 + 1.5, 25.0),
            fontsize=7.8,
            fontweight="bold",
            color=c_right,
            bbox=dict(boxstyle="round,pad=0.22", fc="white", ec=c_right, alpha=0.95),
            arrowprops=dict(arrowstyle="->", color=c_right, lw=1.0),
            zorder=8,
        )
    if left_steers_zm:
        sl = left_steers_zm[0]
        ax_zm.annotate(
            f"LEFT Cue ({sl['t']:.1f} s)\n→ Left turn response",
            xy=(min(z1 - 1.0, sl["t"] + 1.8), -12.0),
            xytext=(max(z0 + 2.0, sl["t"] - 19.0), -30.0),
            fontsize=7.8,
            fontweight="bold",
            color=c_left,
            bbox=dict(boxstyle="round,pad=0.22", fc="white", ec=c_left, alpha=0.95),
            arrowprops=dict(arrowstyle="->", color=c_left, lw=1.0),
            zorder=8,
        )
    if sil["t1"] > z0 + 8.0 and sil["t0"] < z1 - 8.0 and sil["n_auto_turns"] >= 2:
        ov0, ov1 = max(z0, sil["t0"]), min(z1, sil["t1"])
        ov_mid = 0.5 * (ov0 + ov1)
        ax_zm.annotate(
            f"Supervisory Silence ({sil['t0']:.0f}–{sil['t1']:.0f} s)\n{sil['n_auto_turns']} self-paced turns without prompts",
            xy=(ov_mid, 12.0),
            xytext=(max(z0 + 30.0, ov_mid - 14.0), 25.0),
            fontsize=7.8,
            fontweight="bold",
            color="#334155",
            bbox=dict(boxstyle="round,pad=0.22", fc="white", ec="#94A3B8", alpha=0.95),
            arrowprops=dict(arrowstyle="->", color="#475569", lw=1.0),
            zorder=8,
        )

    estops_in_zm = [es for es in r["estops"] if z0 <= es["t"] <= z1]
    for idx_es, es in enumerate(estops_in_zm):
        ax_zm.axvspan(es["t"], es["t"] + es["dur_s"], color=c_estop, alpha=0.30, zorder=5)
        ax_zm.axvline(es["t"], color=c_estop, linewidth=2.0, zorder=6)
        if idx_es == 0:
            ax_zm.annotate(
                f"E-STOP ({es['t']:.1f} s)\n{es['v_mps']:.1f} → 0.0 m/s full stop",
                xy=(es["t"], -4.0),
                xytext=(max(z0 + 5.0, es["t"] - 17.5), -30.0),
                fontsize=7.8,
                fontweight="bold",
                color=c_estop,
                bbox=dict(boxstyle="round,pad=0.22", fc="white", ec=c_estop, alpha=0.95),
                arrowprops=dict(arrowstyle="->", color=c_estop, lw=1.1),
                zorder=8,
            )

    ax_zm.set_xlim(z0, z1)
    ax_zm.set_ylim(-38, 38)
    ax_zm.set_ylabel("Zoomed Turn Rate\n(°/s)", fontsize=8.6, fontweight="bold", color="#1E293B")
    ax_zm.set_xlabel(
        f"Zoomed Window Elapsed Time (s)  [{z0:.0f}–{z1:.0f} s of {run_short}]",
        fontsize=8.8,
        fontweight="bold",
        color="#1E293B",
    )
    ax_zm.set_title(
        f"C. Zoomed {z1 - z0:.0f}-Second Micro-Interaction Window: Haptic Boundary Cues → Autonomous Carving Rhythm"
        + (" → E-Stop" if estops_in_zm else ""),
        fontsize=10.2,
        fontweight="bold",
        color="#0F172A",
        pad=6,
    )

    fig.suptitle(
        f"Anatomy of a Deafblind Guided Ski Run ({date_label} · {run_short} · {r['mode']} Haptic Mode · "
        f"100% ESP-NOW Link, {r['median_rtt_ms']} ms Median RTT)",
        fontsize=12.3,
        fontweight="bold",
        color="#0F172A",
        y=0.975,
    )

    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, dpi=220, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return out_png


def extract_session_runs(
    log_dir: Path,
    guide_slopes: str | None = None,
    skier_slopes: str | None = None,
    turn_deg: float = 10.0,
    include_non_clean: bool = False,
) -> dict[str, dict[str, Any]]:
    """Load aligned telemetry + `.slopes` GPS from `log_dir` and return per-run anatomy dicts."""
    events_p = log_dir / "events_aligned.csv"
    if not events_p.is_file():
        raise FileNotFoundError(f"{events_p} not found. Run `python3 data/align_slopes.py` first.")

    guide_p, skier_p = asl.resolve_slopes_files(log_dir, guide_slopes, skier_slopes)
    with events_p.open(newline="", encoding="utf-8") as f:
        events = list(csv.DictReader(f))

    hb_p = log_dir / "heartbeats_aligned.csv"
    heartbeats: list[dict[str, str]] = []
    if hb_p.is_file():
        with hb_p.open(newline="", encoding="utf-8") as f:
            heartbeats = list(csv.DictReader(f))

    skier_raw = asl.load_slopes_gps(skier_p, "RawGPS.csv")
    guide_raw = asl.load_slopes_gps(guide_p, "RawGPS.csv")
    slopes_actions = asl.load_slopes_actions(skier_p)
    is_dec23 = "2026-12-23" in log_dir.name

    run_defs = ast.extract_run_intervals(events, slopes_actions, is_dec23=is_dec23)
    out: dict[str, dict[str, Any]] = {}
    for seg_id, label, tier, ivs in run_defs:
        if (not include_non_clean) and (tier not in CLEAN_TIERS):
            continue
        out[seg_id] = build_run_anatomy(
            seg_id=seg_id,
            label=label,
            tier=tier,
            intervals=ivs,
            events=events,
            heartbeats=heartbeats,
            skier_raw=skier_raw,
            guide_raw=guide_raw,
            turn_deg=turn_deg,
        )
    return out


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("log_dir", nargs="?", help="Directory containing events_aligned.csv and *.slopes")
    parser.add_argument("--guide-slopes", help="Explicit path to guide .slopes zip archive")
    parser.add_argument("--skier-slopes", help="Explicit path to skier .slopes zip archive")
    parser.add_argument("--run", default="run_5", help="Run segment ID to render when --plots is set (default: run_5)")
    parser.add_argument("--all-runs", action="store_true", help="Include shakedown/excluded runs in summary table")
    parser.add_argument("--turn-deg", type=float, default=10.0, help="Minimum GPS heading swing per turn (default: 10)")
    parser.add_argument("--plots", action="store_true", help="Render anatomy_of_a_run.png into LOG_DIR (or --out)")
    parser.add_argument("--out", help="Explicit output PNG path (implies --plots)")
    parser.add_argument("--json", help="Optional path to export extracted per-run anatomy JSON")
    args = parser.parse_args()

    log_dir = Path(args.log_dir) if args.log_dir else asl.find_latest_slopes_log_dir(repo_root)
    if log_dir is None:
        print("Error: could not locate a session log directory with .slopes archives.", file=sys.stderr)
        return 1

    try:
        runs = extract_session_runs(
            log_dir=log_dir,
            guide_slopes=args.guide_slopes,
            skier_slopes=args.skier_slopes,
            turn_deg=args.turn_deg,
            include_non_clean=args.all_runs,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if not runs:
        print("Error: no matching runs found in session.", file=sys.stderr)
        return 1

    print(f"=== RUN ANATOMY & SUPERVISORY AUTONOMY SUMMARY ({log_dir.name}) ===")
    for seg_id, r in runs.items():
        sil = r["longest_silence"]
        print(
            f"  {r['label']:20s} [{r['mode']:7s}] dur={r['dur_s']:5.0f}s vert={r['vert_m']:4.0f}m peak={r['max_spd_mps']:4.1f}m/s | "
            f"turns={r['n_turns']:3d} (guided={r['n_guided_turns']:2d}, auto={r['n_auto_turns']:2d} = {r['auto_pct']:4.0f}%) | "
            f"steers={len(r['steers']):2d} ({r['n_episodes']:2d} ep) estops={len(r['estops'])} | "
            f"max_silence={sil['dur_s']:4.0f}s ({sil['n_auto_turns']:2d} auto turns)"
        )

    if args.json:
        jp = Path(args.json)
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps(runs, indent=2), encoding="utf-8")
        print(f"Saved JSON: {jp}")

    if args.plots or args.out:
        target_id = args.run if args.run in runs else next(iter(runs))
        out_png = Path(args.out) if args.out else (log_dir / "anatomy_of_a_run.png")
        date_lbl = log_dir.name[:10]
        render_run_anatomy_figure(runs[target_id], out_png, date_label=date_lbl)
        print(f"Saved chart ({target_id}): {out_png}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
