#!/usr/bin/env python3
"""Export analysis-ready, non-destructive behavioral tables (`commands.csv` and `turns.csv`).

Design principles:
  - Zero data deletion: every guide command (`STEER`, `SPEED`, `STOP`, and merged `ESTOP` press)
    across the entire day (both downhill runs and off-run bench/lodge/lift/gondola segments) is
    preserved in `commands.csv` with unpacked numeric columns and explicit quality/exclusion flags.
  - Every detected physical ski turn (`>= 10 deg` monotonic Doppler GPS heading swing while moving
    `>= 1.5 m/s`, configurable via `--turn-deg`) across all downhill runs is exported in `turns.csv`,
    covering both guided (`cue_matched`, `cue_window_opposite`) and unguided (`unguided_autonomous`)
    turns in identical turn-level columns.
  - Relational keys (`command_id`, `episode_id`, `is_episode_primary`, `matched_turn_id` <->
    `turn_id`, `triggering_episode_id`, `triggering_command_ids`) link commands, multi-bump
    steering episodes, and physical ski turns without double-counting.

Usage:
  python3 data/export_clean_tables.py [LOG_DIR] [--turn-deg 10.0] [--no-write]
"""

from __future__ import annotations

import argparse
from collections import Counter
import csv
import math
from pathlib import Path
import sys
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import align_slopes as asl  # noqa: E402
import analyze_steering as ast  # noqa: E402

COMMAND_FIELDS = [
    "command_id",
    "session_id",
    "ts_ms",
    "aligned_wall_time",
    "aligned_unix_s",
    "time_source",
    "is_downhill_run",
    "category",
    "segment",
    "run_id",
    "run_tier",
    "slopes_action",
    "cmd_type",
    "cmd_subtype",
    "effective_cmd_type",
    "effective_cmd_subtype",
    "cue_duration_ms",
    "button_hold_ms",
    "steer_mode",
    "speed_mode",
    "stop_btn",
    "estop_mode",
    "fall_mode",
    "link_connected",
    "rssi_dbm",
    "rtt_ms",
    "peak_x",
    "mean_x",
    "peak_y",
    "mean_y",
    "with_speed",
    "with_steer",
    "legacy_u",
    "legacy_opposite_motor_bleed",
    "fixed_pos_y_s",
    "episode_id",
    "bump_index",
    "episode_bump_count",
    "episode_active_ms",
    "episode_span_s",
    "episode_type",
    "is_episode_primary",
    "skier_alt_m",
    "guide_alt_m",
    "skier_speed_pre_mps",
    "skier_speed_min_post_mps",
    "skier_speed_delta_mps",
    "guide_speed_pre_mps",
    "guide_skier_dist_m",
    "heading_change_2p5s_deg",
    "heading_change_6s_deg",
    "lateral_shift_3s_m",
    "lateral_shift_6s_m",
    "lateral_shift_end_plus_2p5s_m",
    "matched_turn_id",
    "matched_turn_dir_agrees",
    "exclude_recommended",
    "is_shakedown",
    "is_accidental_trigger",
    "signal_validity",
    "quality_flags",
]

TURN_FIELDS = [
    "turn_id",
    "run_id",
    "segment",
    "run_tier",
    "start_wall_time",
    "start_unix_s",
    "end_unix_s",
    "duration_s",
    "turn_dir",
    "heading_swing_deg",
    "abs_heading_swing_deg",
    "lateral_disp_m",
    "along_track_dist_m",
    "alt_drop_m",
    "skier_speed_mean_mps",
    "skier_speed_peak_mps",
    "guide_speed_mean_mps",
    "guide_skier_dist_m",
    "steer_mode",
    "speed_mode",
    "stop_btn",
    "estop_mode",
    "is_guided",
    "turn_guidance_class",
    "triggering_episode_id",
    "triggering_command_ids",
    "episode_bump_count",
    "episode_type",
    "cue_lead_time_s",
    "exclude_recommended",
    "is_shakedown",
    "quality_flags",
]


def _run_id_from_segment(seg: str) -> str:
    if not seg.startswith("run_"):
        return ""
    tok = seg[4:].split("_", 1)[0]  # "1".."6" or "7a"
    return tok


def _fmt_opt(val: float | None, decimals: int = 2) -> str:
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return ""
    return f"{val:.{decimals}f}"


def _bool_str(val: bool) -> str:
    return "True" if val else "False"


def _legacy_bleed_occurred(steer_mode: str, cmd_dir: str, legacy_u: float) -> bool:
    """Did legacy `atan2(x, |y|)` activate the opposite-side chest motor during this steer?"""
    dist = legacy_u if cmd_dir == "LEFT" else (1.0 - legacy_u)
    if steer_mode in ("RABBIT", "RABBIT2"):
        return dist >= 0.17
    if steer_mode in ("PHANTOM", "DYN-PAN"):
        return dist > 0.08
    if steer_mode == "SWIPE":
        return True  # SWIPE intentionally leads on opposite chest motor
    return False  # 2-ARM is strictly single-arm


def _merge_command_events(events: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Extract all STEER, SPEED, STOP, and merged ESTOP (START_* + END_*) commands sorted by onset."""
    raw_cmds: list[dict[str, Any]] = []
    pending_estop: dict[tuple[str, str], dict[str, Any]] = {}
    session_rank: dict[str, int] = {}

    for seq_idx, e in enumerate(events):
        sid = e["session_id"]
        if sid not in session_rank:
            session_rank[sid] = len(session_rank)
        etype = e.get("type", "")
        sub = e.get("subtype", "")
        if etype in ("STEER", "SPEED", "STOP"):
            raw_cmds.append({"ev": e, "start_ev": e, "end_ev": None, "seq": seq_idx})
        elif etype == "ESTOP":
            key = (sid, e["ts_ms"])
            if sub.startswith("START_"):
                rec = {"ev": e, "start_ev": e, "end_ev": None, "seq": seq_idx}
                pending_estop[key] = rec
                raw_cmds.append(rec)
            elif sub.startswith("END_"):
                if key in pending_estop and pending_estop[key]["end_ev"] is None:
                    pending_estop[key]["end_ev"] = e
                else:
                    raw_cmds.append({"ev": e, "start_ev": None, "end_ev": e, "seq": seq_idx})

    raw_cmds.sort(key=lambda r: (session_rank[r["ev"]["session_id"]], int(r["ev"]["ts_ms"]), r["seq"]))
    return raw_cmds


def _compute_local_trajectory_metrics(
    skier_gps: np.ndarray,
    t0: float,
    t1: float,
    cmd_dir: str,
) -> dict[str, float | None]:
    """Compute heading changes (@2.5s, @6.0s) and lateral shifts (@3.0s, @6.0s, @end+2.5s)
    signed in `cmd_dir` relative to the skier's `[-2.5 s .. 0 s]` pre-cue velocity vector.
    """
    empty: dict[str, float | None] = {
        "hdg_2p5": None,
        "hdg_6p0": None,
        "lat_3p0": None,
        "lat_6p0": None,
        "lat_end_2p5": None,
    }
    if len(skier_gps) < 3:
        return empty

    lat0 = math.radians(float(skier_gps[0, 1]))
    ts = skier_gps[:, 0]
    east = np.radians(skier_gps[:, 2] - skier_gps[0, 2]) * ast.R_EARTH_M * math.cos(lat0)
    north = np.radians(skier_gps[:, 1] - skier_gps[0, 1]) * ast.R_EARTH_M

    p0 = ast._interp_xy(ts, east, north, t0)
    p_pre = ast._interp_xy(ts, east, north, t0 - 2.5)
    if p0 is None or p_pre is None:
        return empty
    v_pre = (p0 - p_pre) / 2.5
    spd0 = float(np.linalg.norm(v_pre))
    if spd0 < 1.5 or spd0 > 18.0:
        return empty

    fwd = v_pre / spd0
    right = np.array([fwd[1], -fwd[0]], dtype=float)
    lat_axis = right if cmd_dir == "RIGHT" else -right

    def sample_at(t_eval: float) -> tuple[float | None, float | None]:
        pt = ast._interp_xy(ts, east, north, t_eval)
        pt_b = ast._interp_xy(ts, east, north, t_eval - 1.0)
        if pt is None:
            return None, None
        lat_val = float(np.dot(pt - p0, lat_axis))
        ang_val = None
        if pt_b is not None:
            dv = pt - pt_b
            if float(np.linalg.norm(dv)) > 0.8:
                vn = dv / float(np.linalg.norm(dv))
                ang_val = math.degrees(math.atan2(float(np.dot(vn, lat_axis)), float(np.dot(vn, fwd))))
        return lat_val, ang_val

    _, hdg_2p5 = sample_at(t0 + 2.5)
    lat_3p0, _ = sample_at(t0 + 3.0)
    lat_6p0, hdg_6p0 = sample_at(t0 + 6.0)
    lat_end_2p5, _ = sample_at(t1 + 2.5)
    return {
        "hdg_2p5": hdg_2p5,
        "hdg_6p0": hdg_6p0,
        "lat_3p0": lat_3p0,
        "lat_6p0": lat_6p0,
        "lat_end_2p5": lat_end_2p5,
    }


def build_clean_tables(
    events: list[dict[str, str]],
    hbs: list[dict[str, str]],
    guide_gps: np.ndarray,
    skier_gps: np.ndarray,
    skier_raw_gps: np.ndarray,
    slopes_actions: list[tuple[float, float, str]],
    *,
    turn_deg: float = 10.0,
    episode_gap_s: float = 2.5,
    cue_window_s: float = 3.5,
    is_dec23: bool = False,
    is_dec24: bool = False,
    is_dec26: bool = False,
    same_phone: bool | None = None,
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Construct `(command_rows, turn_rows)` from aligned events, heartbeats, and Slopes GPS."""
    if same_phone is None:
        same_phone = guide_gps is skier_raw_gps or guide_gps is skier_gps
    # Index heartbeats by session for nearest RSSI / mode lookup on turns
    hb_epochs = np.array([float(h["aligned_unix_s"]) for h in hbs if h.get("aligned_unix_s")], dtype=float)
    hb_anchored = [h for h in hbs if h.get("aligned_unix_s")]

    # Index firmware tag per session_id from BOOT records (fw <= 20261221 had legacy atan2(x,|y|) & 4-read wrap cap)
    fw_by_sid: dict[str, int] = {}
    for e in events:
        if e.get("type") == "BOOT":
            kv_b = ast.parse_detail_kv(e.get("detail", ""))
            if "fw" in kv_b:
                fw_by_sid[e["session_id"]] = int(kv_b["fw"])

    # Index STICK_GLITCH wrap events by (session_id, ts_ms)
    wrap_times_by_sid: dict[str, list[int]] = {}
    for e in events:
        if e.get("type") == "FAULT" and e.get("subtype") == "STICK_GLITCH":
            kv = ast.parse_detail_kv(e.get("detail", ""))
            if float(kv.get("wrap_delta", 0)) > 0:
                wrap_times_by_sid.setdefault(e["session_id"], []).append(int(e["ts_ms"]))

    # Index ESTOP timestamps by session_id for counter-squeeze / stagger detection
    estop_both_times: dict[str, list[int]] = {}
    estop_any_times: dict[str, list[int]] = {}
    for e in events:
        if e.get("type") == "ESTOP" and e.get("subtype", "").startswith("START_"):
            sid = e["session_id"]
            t_ms = int(e["ts_ms"])
            estop_any_times.setdefault(sid, []).append(t_ms)
            if "BOTH_BACK" in e.get("subtype", ""):
                estop_both_times.setdefault(sid, []).append(t_ms)

    merged_cmds = _merge_command_events(events)

    # First pass: build base command records and group STEER commands into episodes
    cmd_work: list[dict[str, Any]] = []
    episodes: list[dict[str, Any]] = []

    for idx, item in enumerate(merged_cmds, start=1):
        cmd_id = f"CMD{idx:04d}"
        ev = item["ev"]
        st_ev = item["start_ev"] or ev
        en_ev = item["end_ev"]

        sid = ev["session_id"]
        ts_ms = int(ev["ts_ms"])
        ep = float(ev["aligned_unix_s"]) if ev.get("aligned_unix_s") else None
        cat = ev.get("category", "other")
        seg = ev.get("segment", "other_unclassified")
        tier = ev.get("run_tier", "non_run")
        run_id = _run_id_from_segment(seg)
        is_run = cat == "run"

        etype = ev["type"]
        raw_sub = (en_ev or st_ev).get("subtype", "")
        unclosed_estop = False
        if etype == "ESTOP":
            sub = raw_sub.replace("START_", "").replace("END_", "")
            if en_ev and en_ev.get("duration_ms"):
                cue_dur_ms: int | None = int(en_ev["duration_ms"])
                hold_ms: int | None = cue_dur_ms
            else:
                unclosed_estop = True
                cue_dur_ms = None
                hold_ms = None
            kv = ast.parse_detail_kv(st_ev.get("detail", ""))
        else:
            sub = raw_sub
            cue_dur_ms = int(ev.get("duration_ms") or 0)
            kv = ast.parse_detail_kv(ev.get("detail", ""))
            hold_ms = int(kv["hold_ms"]) if "hold_ms" in kv else cue_dur_ms

        conn = int(kv.get("conn", 1)) == 1
        rssi_str = str(int(kv["rssi"])) if "rssi" in kv else ""
        rtt_str = str(int(kv["rtt_ms"])) if "rtt_ms" in kv else ""
        if not rssi_str and ep is not None and len(hb_epochs) > 0:
            hi = int(np.argmin(np.abs(hb_epochs - ep)))
            if abs(float(hb_epochs[hi]) - ep) <= 6.0:
                rssi_str = hb_anchored[hi].get("rssi_avg", "")
                rtt_str = hb_anchored[hi].get("rtt_avg_ms", "")

        peak_x = float(kv["peak_x"]) if "peak_x" in kv else None
        mean_x = float(kv["mean_x"]) if "mean_x" in kv else None
        peak_y = float(kv["peak_y"]) if "peak_y" in kv else None
        mean_y = float(kv["mean_y"]) if "mean_y" in kv else None
        with_speed = bool(int(kv["with_speed"])) if "with_speed" in kv else False
        with_steer = bool(int(kv["with_steer"])) if "with_steer" in kv else False

        legacy_u: float | None = None
        bleed = False
        fixed_s: float | None = None
        session_fw = fw_by_sid.get(sid, 20261221)
        is_legacy_fw = session_fw <= 20261221
        if etype == "STEER" and mean_x is not None and mean_y is not None and peak_x is not None:
            sgn = -1.0 if sub == "LEFT" else 1.0
            _, legacy_u, _ = ast.compute_steer_vector_legacy(sgn * mean_x, mean_y)
            bleed = is_legacy_fw and _legacy_bleed_occurred(ev.get("steer_mode", ""), sub, legacy_u)
            fixed_s, _, _ = ast.compute_steer_vector_pos_y(sgn * peak_x, mean_y)

        # Group consecutive same-direction STEERs (plus repurposed STOP-as-RIGHT cues, excluding
        # unplugged no-haptic STEERs) within same session + segment and <= episode_gap_s
        sig_val_pre = ev.get("signal_validity", "")
        is_repurposed_right = etype == "STOP" and sig_val_pre == "repurposed_stop_as_right"
        is_unplugged_steer = etype == "STEER" and sig_val_pre == "unplugged_motor_no_haptic"
        eff_steer_dir: str | None = (
            "RIGHT" if is_repurposed_right else (sub if (etype == "STEER" and not is_unplugged_steer) else None)
        )
        ep_obj: dict[str, Any] | None = None
        t_cmd_s = ep if ep is not None else (ts_ms / 1000.0)
        dur_ms_num = cue_dur_ms if cue_dur_ms is not None else 0
        dur_s = dur_ms_num / 1000.0
        if eff_steer_dir is not None:
            if (
                episodes
                and episodes[-1]["session_id"] == sid
                and episodes[-1]["segment"] == seg
                and episodes[-1]["dir"] == eff_steer_dir
                and (t_cmd_s - episodes[-1]["t_end_rel"]) <= episode_gap_s
            ):
                ep_obj = episodes[-1]
                ep_obj["t_end_rel"] = max(ep_obj["t_end_rel"], t_cmd_s + dur_s)
                if ep is not None and ep_obj["t_end_unix"] is not None:
                    ep_obj["t_end_unix"] = max(ep_obj["t_end_unix"], ep + dur_s)
                ep_obj["n_bumps"] += 1
                ep_obj["active_ms"] += dur_ms_num
                ep_obj["cmd_ids"].append(cmd_id)
                ep_obj["has_bleed"] = ep_obj["has_bleed"] or bleed
                bump_idx = ep_obj["n_bumps"]
            else:
                ep_id = f"EP{len(episodes) + 1:04d}"
                ep_obj = {
                    "episode_id": ep_id,
                    "session_id": sid,
                    "segment": seg,
                    "run_tier": tier,
                    "dir": eff_steer_dir,
                    "t_start_rel": t_cmd_s,
                    "t_end_rel": t_cmd_s + dur_s,
                    "t_start_unix": ep,
                    "t_end_unix": (ep + dur_s) if ep is not None else None,
                    "n_bumps": 1,
                    "active_ms": dur_ms_num,
                    "cmd_ids": [cmd_id],
                    "has_bleed": bleed,
                    "near_wrap": False,
                    "is_legacy_fw": is_legacy_fw,
                    "repurposed_stop": is_repurposed_right,
                    "matched_turn_ids": [],
                }
                episodes.append(ep_obj)
                bump_idx = 1
        else:
            bump_idx = 0

        near_wrap = any(abs(ts_ms - wt) <= 2000 for wt in wrap_times_by_sid.get(sid, []))
        if ep_obj is not None and near_wrap:
            ep_obj["near_wrap"] = True

        cmd_work.append(
            {
                "command_id": cmd_id,
                "ev": ev,
                "sid": sid,
                "ts_ms": ts_ms,
                "ep": ep,
                "is_run": is_run,
                "cat": cat,
                "seg": seg,
                "run_id": run_id,
                "tier": tier,
                "etype": etype,
                "sub": sub,
                "cue_dur_ms": cue_dur_ms,
                "hold_ms": hold_ms,
                "unclosed_estop": unclosed_estop,
                "is_legacy_fw": is_legacy_fw,
                "conn": conn,
                "rssi_str": rssi_str,
                "rtt_str": rtt_str,
                "peak_x": peak_x,
                "mean_x": mean_x,
                "peak_y": peak_y,
                "mean_y": mean_y,
                "with_speed": with_speed,
                "with_steer": with_steer,
                "legacy_u": legacy_u,
                "bleed": bleed,
                "fixed_s": fixed_s,
                "ep_obj": ep_obj,
                "bump_idx": bump_idx,
                "near_wrap": near_wrap,
            }
        )

    # Finalize episode types
    for ep_obj in episodes:
        if ep_obj["n_bumps"] == 1 and ep_obj["active_ms"] < 550:
            ep_obj["etype"] = "quick_bump"
        elif ep_obj["n_bumps"] == 1:
            ep_obj["etype"] = "long_hold"
        elif ep_obj["n_bumps"] == 2:
            ep_obj["etype"] = "multi_2"
        else:
            ep_obj["etype"] = "multi_3plus"
        ep_obj["span_s"] = max(0.0, ep_obj["t_end_rel"] - ep_obj["t_start_rel"])

    # Second pass: detect physical ski turns across all downhill runs and link to episodes
    run_defs = ast.extract_run_intervals(
        events, slopes_actions, is_dec23=is_dec23, is_dec24=is_dec24, is_dec26=is_dec26
    )
    turn_rows: list[dict[str, str]] = []
    lat0_rad = math.radians(float(skier_raw_gps[0, 1])) if len(skier_raw_gps) else 0.0
    s_ts = skier_raw_gps[:, 0] if len(skier_raw_gps) else np.zeros(0)
    s_east = (
        np.radians(skier_raw_gps[:, 2] - skier_raw_gps[0, 2]) * ast.R_EARTH_M * math.cos(lat0_rad)
        if len(skier_raw_gps)
        else np.zeros(0)
    )
    s_north = (
        np.radians(skier_raw_gps[:, 1] - skier_raw_gps[0, 1]) * ast.R_EARTH_M
        if len(skier_raw_gps)
        else np.zeros(0)
    )

    turn_counter = 0
    turn_dir_by_id: dict[str, str] = {}
    for seg, _, tier, ivs in run_defs:
        run_id = _run_id_from_segment(seg)
        seg_turns = ast.detect_turns_hysteresis(skier_raw_gps, ivs, min_angle_deg=turn_deg)
        seg_eps = [
            ep_o
            for ep_o in episodes
            if ep_o["segment"] == seg and ep_o["t_start_unix"] is not None and ep_o["t_end_unix"] is not None
        ]

        for tr in seg_turns:
            turn_counter += 1
            t_id = f"T{turn_counter:04d}"
            t_s, t_e = tr["t_start"], tr["t_end"]
            t_dir = tr["dir"]
            turn_dir_by_id[t_id] = t_dir

            m_sub = skier_raw_gps[(skier_raw_gps[:, 0] >= t_s) & (skier_raw_gps[:, 0] <= t_e)]
            s_peak = float(np.max(np.maximum(0.0, m_sub[:, 5]))) if len(m_sub) else tr["avg_spd"]

            # Lateral & along-track displacement relative to turn-entry heading
            p_start = ast._interp_xy(s_ts, s_east, s_north, t_s, max_gap_s=20.0)
            p_end = ast._interp_xy(s_ts, s_east, s_north, t_e, max_gap_s=20.0)
            p_pre = ast._interp_xy(s_ts, s_east, s_north, t_s - 2.0, max_gap_s=12.0)
            lat_disp: float | None = None
            along_dist: float | None = None
            if p_start is not None and p_end is not None:
                disp = p_end - p_start
                if p_pre is not None and float(np.linalg.norm(p_start - p_pre)) > 0.5:
                    fwd = (p_start - p_pre) / float(np.linalg.norm(p_start - p_pre))
                    right = np.array([fwd[1], -fwd[0]], dtype=float)
                    along_dist = float(np.dot(disp, fwd))
                    lat_disp = abs(float(np.dot(disp, right)))
                else:
                    # Turn started immediately from a stop: use current turn's GPS entry course at t_s
                    si_crs = m_sub[0, 4] if (len(m_sub) and m_sub[0, 4] >= 0) else 0.0
                    rad_c = math.radians(float(si_crs))
                    fwd = np.array([math.sin(rad_c), math.cos(rad_c)], dtype=float)
                    right = np.array([fwd[1], -fwd[0]], dtype=float)
                    along_dist = float(np.dot(disp, fwd))
                    lat_disp = abs(float(np.dot(disp, right)))

            si0 = asl.interp_gps_at(skier_raw_gps, t_s)
            si1 = asl.interp_gps_at(skier_raw_gps, t_e)
            alt_drop = (si0[2] - si1[2]) if (si0 and si1) else None

            g_sub = guide_gps[(guide_gps[:, 0] >= t_s) & (guide_gps[:, 0] <= t_e)] if len(guide_gps) else np.zeros((0, 6))
            g_mean = float(np.mean(np.maximum(0.0, g_sub[:, 5]))) if len(g_sub) else None
            t_mid = 0.5 * (t_s + t_e)
            gi_mid = asl.interp_gps_at(guide_gps, t_mid)
            si_mid = asl.interp_gps_at(skier_raw_gps, t_mid)
            gs_dist = (
                asl.haversine_m(gi_mid[0], gi_mid[1], si_mid[0], si_mid[1])
                if (not same_phone and gi_mid is not None and si_mid is not None)
                else None
            )

            # Active controller modes from nearest aligned heartbeat
            s_mode = sp_mode = st_btn = es_mode = ""
            if len(hb_epochs) > 0:
                hi = int(np.argmin(np.abs(hb_epochs - t_s)))
                hb_near = hb_anchored[hi]
                s_mode = hb_near.get("steer_mode", "")
                sp_mode = hb_near.get("speed_mode", "")
                st_btn = hb_near.get("stop_btn", "")
                es_mode = hb_near.get("estop_mode", "")

            # Match against steering episodes in [t_s - cue_window_s .. t_e - 0.2]
            matching = [
                ep_o
                for ep_o in seg_eps
                if (ep_o["t_start_unix"] <= t_e - 0.2) and (ep_o["t_end_unix"] + cue_window_s >= t_s)
            ]
            if matching:
                is_guided = True
                same_dir = [ep_o for ep_o in matching if ep_o["dir"] == t_dir]
                chosen = same_dir[0] if same_dir else matching[0]
                g_class = "cue_matched" if same_dir else "cue_window_opposite"
                trig_ep_id = chosen["episode_id"]
                trig_cmds = "|".join(chosen["cmd_ids"])
                ep_bumps = str(chosen["n_bumps"])
                ep_type = chosen["etype"]
                lead_s = _fmt_opt(t_s - float(chosen["t_start_unix"]), 2)
                for ep_o in matching:
                    ep_o["matched_turn_ids"].append(t_id)
            else:
                is_guided = False
                g_class = "unguided_autonomous"
                trig_ep_id = ""
                trig_cmds = ""
                ep_bumps = ""
                ep_type = ""
                lead_s = ""

            is_shakedown = tier == "shakedown_noisy"
            is_phys = tier == "physical_guiding_exclude"
            is_unlinked = tier == "unlinked_base_glide"
            qflags: list[str] = []
            if is_phys:
                qflags.append("physical_guiding")
            if is_unlinked:
                qflags.append("unlinked_pre_pairing")
            if is_shakedown:
                qflags.append("shakedown_run")
            if matching and any(ep_o.get("repurposed_stop") for ep_o in matching):
                qflags.append("cued_via_repurposed_stop_btn")
            if matching and any(ep_o["has_bleed"] for ep_o in matching):
                qflags.append("cued_with_neg_y_bleed")
            if matching and any(ep_o["near_wrap"] and ep_o["is_legacy_fw"] for ep_o in matching):
                qflags.append("cued_near_stick_wrap")
            elif matching and any(ep_o["near_wrap"] for ep_o in matching):
                qflags.append("cued_with_stick_rail_clamp")

            turn_rows.append(
                {
                    "turn_id": t_id,
                    "run_id": run_id,
                    "segment": seg,
                    "run_tier": tier,
                    "start_wall_time": asl.fmt_iso(t_s),
                    "start_unix_s": f"{t_s:.3f}",
                    "end_unix_s": f"{t_e:.3f}",
                    "duration_s": f"{tr['dur_s']:.2f}",
                    "turn_dir": t_dir,
                    "heading_swing_deg": f"{tr['d_heading']:.1f}",
                    "abs_heading_swing_deg": f"{abs(tr['d_heading']):.1f}",
                    "lateral_disp_m": _fmt_opt(lat_disp, 2),
                    "along_track_dist_m": _fmt_opt(along_dist, 2),
                    "alt_drop_m": _fmt_opt(alt_drop, 1),
                    "skier_speed_mean_mps": f"{tr['avg_spd']:.2f}",
                    "skier_speed_peak_mps": f"{s_peak:.2f}",
                    "guide_speed_mean_mps": _fmt_opt(g_mean, 2),
                    "guide_skier_dist_m": _fmt_opt(gs_dist, 1),
                    "steer_mode": s_mode,
                    "speed_mode": sp_mode,
                    "stop_btn": st_btn,
                    "estop_mode": es_mode,
                    "is_guided": _bool_str(is_guided),
                    "turn_guidance_class": g_class,
                    "triggering_episode_id": trig_ep_id,
                    "triggering_command_ids": trig_cmds,
                    "episode_bump_count": ep_bumps,
                    "episode_type": ep_type,
                    "cue_lead_time_s": lead_s,
                    "exclude_recommended": _bool_str(is_phys or is_unlinked),
                    "is_shakedown": _bool_str(is_shakedown),
                    "quality_flags": "|".join(qflags) if qflags else "ok",
                }
            )

    # Third pass: finalize all command rows with kinematic outcomes, matched turn IDs, and quality flags
    traj_gps = skier_gps if len(skier_gps) else skier_raw_gps
    ep_traj_cache: dict[str, dict[str, float | None]] = {}
    command_rows: list[dict[str, str]] = []

    for cw in cmd_work:
        ev = cw["ev"]
        ep = cw["ep"]
        sid = cw["sid"]
        ts_ms = cw["ts_ms"]
        etype = cw["etype"]
        sub = cw["sub"]
        seg = cw["seg"]
        tier = cw["tier"]
        is_run = cw["is_run"]
        ep_obj = cw["ep_obj"]

        v_pre = asl.speed_mean_before(skier_raw_gps, ep) if ep is not None else None
        v_post = asl.speed_min_after(skier_raw_gps, ep, 1.0, 10.0) if ep is not None else None
        v_delta = (v_post - v_pre) if (v_pre is not None and v_post is not None) else None
        g_pre = asl.speed_mean_before(guide_gps, ep) if (ep is not None and len(guide_gps)) else None

        hdg_2p5 = hdg_6p0 = lat_3p0 = lat_6p0 = lat_end_2p5 = None
        matched_t_id = ""
        matched_agrees = ""

        if ep_obj is not None:
            eid = ep_obj["episode_id"]
            eff_dir = ep_obj["dir"]
            if eid not in ep_traj_cache:
                if ep_obj["t_start_unix"] is not None and ep_obj["t_end_unix"] is not None:
                    ep_traj_cache[eid] = _compute_local_trajectory_metrics(
                        traj_gps, float(ep_obj["t_start_unix"]), float(ep_obj["t_end_unix"]), eff_dir
                    )
                else:
                    ep_traj_cache[eid] = {
                        "hdg_2p5": None, "hdg_6p0": None, "lat_3p0": None, "lat_6p0": None, "lat_end_2p5": None
                    }
            tm = ep_traj_cache[eid]
            hdg_2p5 = tm["hdg_2p5"]
            hdg_6p0 = tm["hdg_6p0"]
            lat_3p0 = tm["lat_3p0"]
            lat_6p0 = tm["lat_6p0"]
            lat_end_2p5 = tm["lat_end_2p5"]

            if ep_obj["matched_turn_ids"]:
                # Prefer a turn matching the commanded direction if one occurred in the cue window
                same_t = [tid for tid in ep_obj["matched_turn_ids"] if turn_dir_by_id.get(tid) == eff_dir]
                matched_t_id = same_t[0] if same_t else ep_obj["matched_turn_ids"][0]
                matched_agrees = _bool_str(turn_dir_by_id.get(matched_t_id) == eff_dir)

        # Build detailed, non-destructive quality_flags + booleans
        sig_val = ev.get("signal_validity", "")
        is_shakedown = tier == "shakedown_noisy"
        is_phys = tier == "physical_guiding_exclude"
        qflags = []

        if not is_run:
            if seg == "prior_day_flash_carryover":
                qflags.append("prior_day_flash_carryover")
            elif "test" in seg or "setup" in seg or seg == "pre_ski_bench_or_sleep":
                qflags.append("off_run_testing")
            elif "lift" in seg:
                qflags.append("off_run_lift")
            elif "gondola_download" in seg:
                qflags.append("off_run_gondola")
            elif "unstrap" in seg or "village" in seg or "transition" in seg:
                qflags.append("off_run_gear_carry")
            elif ep is None:
                qflags.append("unanchored_boot")
            else:
                qflags.append("off_run_other")

        if not cw["conn"]:
            qflags.append("link_disconnected")
        if is_phys:
            qflags.append("physical_guiding")
        if is_shakedown:
            qflags.append("shakedown_run")
        if cw["bleed"] and ev.get("steer_mode") != "SWIPE":
            qflags.append("neg_y_droop_bleed")
        if cw["near_wrap"]:
            qflags.append("near_stick_wrap_glitch" if cw["is_legacy_fw"] else "stick_rail_wrap_clamped")
        if cw["unclosed_estop"]:
            qflags.append("unclosed_estop_no_end")

        is_accidental = False
        if sig_val == "unplugged_motor_no_haptic":
            is_accidental = True
            qflags.append("right_chest_unplugged_no_haptic")
        elif etype == "SPEED" and sig_val == "accidental_speed":
            is_accidental = True
            qflags.append("accidental_speed_unintelligible")
            if any(0 <= (et_ms - ts_ms) <= 350 for et_ms in estop_both_times.get(sid, [])):
                qflags.append("both_back_squeeze_stagger")
            elif cw["hold_ms"] is not None and cw["hold_ms"] <= 150:
                qflags.append("brief_paddle_brush")
        elif etype == "STOP":
            if sig_val == "repurposed_stop_as_right":
                qflags.append("repurposed_stop_as_right")
                if any(0 <= (et_ms - ts_ms) <= 1500 for et_ms in estop_any_times.get(sid, [])):
                    qflags.append("overridden_by_estop")
            elif sig_val == "accidental_front_m5_stop":
                is_accidental = True
                qflags.append("accidental_front_m5_stop")
                if any(abs(et_ms - ts_ms) <= 1500 for et_ms in estop_any_times.get(sid, [])):
                    qflags.append("counter_squeeze_with_estop")
            elif sig_val == "attempted_stop_followed_by_estop":
                qflags.append("attempted_stop_overridden_by_estop")
            elif sig_val == "unverified_stop_gps_gap":
                qflags.append("unverified_gps_gap")
        elif etype == "ESTOP" and is_run:
            if sig_val == "stationary_or_repeat_estop":
                qflags.append("stationary_or_repeat_estop")
            elif sig_val == "unverified_estop_gps_gap":
                qflags.append("unverified_gps_gap")

        if not is_run and ("off_run_gear_carry" in qflags or "off_run_lift" in qflags or "off_run_gondola" in qflags):
            # Commands while carrying skis or riding lifts/gondola (outside intentional mode tests)
            if "test" not in seg:
                is_accidental = True

        exclude_rec = (
            (not is_run)
            or (not cw["conn"])
            or is_phys
            or is_accidental
            or ("overridden_by_estop" in qflags)
            or (
                sig_val
                in (
                    "unplugged_motor_no_haptic",
                    "stationary_or_repeat_estop",
                    "attempted_stop_followed_by_estop",
                    "unverified_estop_gps_gap",
                    "unverified_stop_gps_gap",
                )
            )
        )

        if not cw["conn"]:
            eff_type = "NONE"
            eff_sub = "LINK_DISCONNECTED"
        elif sig_val == "unplugged_motor_no_haptic":
            eff_type = "NONE"
            eff_sub = "UNPLUGGED_MOTOR"
        elif sig_val == "repurposed_stop_as_right":
            eff_type = "STEER"
            eff_sub = "RIGHT"
        else:
            eff_type = etype
            eff_sub = sub

        command_rows.append(
            {
                "command_id": cw["command_id"],
                "session_id": sid,
                "ts_ms": str(ts_ms),
                "aligned_wall_time": ev.get("aligned_wall_time", ""),
                "aligned_unix_s": ev.get("aligned_unix_s", ""),
                "time_source": ev.get("time_source", ""),
                "is_downhill_run": _bool_str(is_run),
                "category": cw["cat"],
                "segment": seg,
                "run_id": cw["run_id"],
                "run_tier": tier,
                "slopes_action": ev.get("slopes_action", ""),
                "cmd_type": etype,
                "cmd_subtype": sub,
                "effective_cmd_type": eff_type,
                "effective_cmd_subtype": eff_sub,
                "cue_duration_ms": str(cw["cue_dur_ms"]) if cw["cue_dur_ms"] is not None else "",
                "button_hold_ms": str(cw["hold_ms"]) if cw["hold_ms"] is not None else "",
                "steer_mode": ev.get("steer_mode", ""),
                "speed_mode": ev.get("speed_mode", ""),
                "stop_btn": ev.get("stop_btn", ""),
                "estop_mode": ev.get("estop_mode", ""),
                "fall_mode": ev.get("fall_mode", ""),
                "link_connected": _bool_str(cw["conn"]),
                "rssi_dbm": cw["rssi_str"],
                "rtt_ms": cw["rtt_str"],
                "peak_x": _fmt_opt(cw["peak_x"], 2),
                "mean_x": _fmt_opt(cw["mean_x"], 2),
                "peak_y": _fmt_opt(cw["peak_y"], 2),
                "mean_y": _fmt_opt(cw["mean_y"], 2),
                "with_speed": _bool_str(cw["with_speed"]) if etype == "STEER" else "",
                "with_steer": _bool_str(cw["with_steer"]) if etype == "SPEED" else "",
                "legacy_u": _fmt_opt(cw["legacy_u"], 3),
                "legacy_opposite_motor_bleed": _bool_str(cw["bleed"]) if etype == "STEER" else "",
                "fixed_pos_y_s": _fmt_opt(cw["fixed_s"], 3),
                "episode_id": ep_obj["episode_id"] if ep_obj else "",
                "bump_index": str(cw["bump_idx"]) if ep_obj else "",
                "episode_bump_count": str(ep_obj["n_bumps"]) if ep_obj else "",
                "episode_active_ms": str(ep_obj["active_ms"]) if ep_obj else "",
                "episode_span_s": f"{ep_obj['span_s']:.2f}" if ep_obj else "",
                "episode_type": ep_obj["etype"] if ep_obj else "",
                "is_episode_primary": _bool_str(cw["bump_idx"] == 1) if ep_obj else "",
                "skier_alt_m": ev.get("skier_alt_m", ""),
                "guide_alt_m": ev.get("guide_alt_m", ""),
                "skier_speed_pre_mps": _fmt_opt(v_pre, 2) if ep is not None else "",
                "skier_speed_min_post_mps": _fmt_opt(v_post, 2) if ep is not None else "",
                "skier_speed_delta_mps": _fmt_opt(v_delta, 2) if ep is not None else "",
                "guide_speed_pre_mps": _fmt_opt(g_pre, 2) if ep is not None else "",
                "guide_skier_dist_m": ev.get("guide_skier_dist_m", ""),
                "heading_change_2p5s_deg": _fmt_opt(hdg_2p5, 1),
                "heading_change_6s_deg": _fmt_opt(hdg_6p0, 1),
                "lateral_shift_3s_m": _fmt_opt(lat_3p0, 2),
                "lateral_shift_6s_m": _fmt_opt(lat_6p0, 2),
                "lateral_shift_end_plus_2p5s_m": _fmt_opt(lat_end_2p5, 2),
                "matched_turn_id": matched_t_id,
                "matched_turn_dir_agrees": matched_agrees,
                "exclude_recommended": _bool_str(exclude_rec),
                "is_shakedown": _bool_str(is_shakedown),
                "is_accidental_trigger": _bool_str(is_accidental),
                "signal_validity": sig_val,
                "quality_flags": "|".join(qflags) if qflags else "ok",
            }
        )

    return command_rows, turn_rows


def print_export_summary(cmd_rows: list[dict[str, str]], turn_rows: list[dict[str, str]]) -> None:
    carry = [r for r in cmd_rows if "prior_day_flash_carryover" in r["quality_flags"]]
    day_cmds = [r for r in cmd_rows if "prior_day_flash_carryover" not in r["quality_flags"]]
    carry_note = f" ({len(day_cmds)} active-day + {len(carry)} flagged prior-day carryover)" if carry else ""
    print(f"=== 1. COMMANDS TABLE (`commands.csv`: {len(cmd_rows)} total rows, 0 deleted{carry_note}) ===")
    by_type = Counter(r["cmd_type"] for r in day_cmds)
    print("  Active-day by cmd_type:", dict(by_type))
    in_run = [r for r in day_cmds if r["is_downhill_run"] == "True"]
    keep_all = [r for r in day_cmds if r["exclude_recommended"] == "False"]
    keep_clean = [r for r in keep_all if r["is_shakedown"] == "False"]
    keep_ep = [r for r in keep_clean if r["is_episode_primary"] == "True"]
    print(
        f"  Downhill-run rows: {len(in_run)} | Recommended valid (`exclude_recommended == False`): {len(keep_all)} "
        f"| Clean runs only (`& ~is_shakedown`): {len(keep_clean)} ({len(keep_ep)} primary steer episodes)"
    )

    print(f"\n=== 2. PHYSICAL TURNS TABLE (`turns.csv`: {len(turn_rows)} total >=10 deg turns) ===")
    by_class = Counter(r["turn_guidance_class"] for r in turn_rows)
    print("  All runs by guidance class:", dict(by_class))
    clean_turns = [r for r in turn_rows if r["exclude_recommended"] == "False" and r["is_shakedown"] == "False"]
    by_clean_class = Counter(r["turn_guidance_class"] for r in clean_turns)
    print(f"  Clean guided runs (n={len(clean_turns)}):", dict(by_clean_class))


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("log_dir", nargs="?", help="Directory containing events_aligned.csv, heartbeats_aligned.csv, and *.slopes")
    parser.add_argument("--guide-slopes", help="Explicit path to guide .slopes zip archive")
    parser.add_argument("--skier-slopes", help="Explicit path to skier .slopes zip archive")
    parser.add_argument("--turn-deg", type=float, default=10.0, help="Minimum GPS heading swing (deg) per physical ski turn (default: 10)")
    parser.add_argument("--no-write", action="store_true", help="Print table summary without writing commands.csv / turns.csv")
    args = parser.parse_args()

    log_dir = Path(args.log_dir) if args.log_dir else asl.find_latest_slopes_log_dir(repo_root)
    if log_dir is None or not (log_dir / "events_aligned.csv").is_file() or not (log_dir / "heartbeats_aligned.csv").is_file():
        print("Error: aligned CSVs not found. Run `python3 data/align_slopes.py` first.", file=sys.stderr)
        return 1

    try:
        guide_p, skier_p = asl.resolve_slopes_files(log_dir, args.guide_slopes, args.skier_slopes)
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    with (log_dir / "events_aligned.csv").open(newline="", encoding="utf-8") as f:
        events = list(csv.DictReader(f))
    with (log_dir / "heartbeats_aligned.csv").open(newline="", encoding="utf-8") as f:
        hbs = list(csv.DictReader(f))

    same_phone = guide_p.resolve() == skier_p.resolve()
    skier_raw = asl.load_slopes_gps(skier_p, "RawGPS.csv")
    guide_gps = skier_raw if same_phone else asl.load_slopes_gps(guide_p, "RawGPS.csv")
    skier_gps = asl.load_slopes_gps(skier_p, "GPS.csv")
    slopes_actions = asl.load_slopes_actions(skier_p)
    is_dec23 = "2026-12-23_162837" in log_dir.name
    is_dec24 = "2026-12-24_180129" in log_dir.name
    is_dec26 = "2026-12-26_165248" in log_dir.name

    cmd_rows, turn_rows = build_clean_tables(
        events,
        hbs,
        guide_gps,
        skier_gps,
        skier_raw,
        slopes_actions,
        turn_deg=args.turn_deg,
        is_dec23=is_dec23,
        is_dec24=is_dec24,
        is_dec26=is_dec26,
        same_phone=same_phone,
    )

    print(f"Built clean behavioral tables for: {log_dir}\n")
    print_export_summary(cmd_rows, turn_rows)

    if not args.no_write:
        cmd_path = log_dir / "commands.csv"
        turn_path = log_dir / "turns.csv"
        with cmd_path.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=COMMAND_FIELDS)
            w.writeheader()
            w.writerows(cmd_rows)
        with turn_path.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=TURN_FIELDS)
            w.writeheader()
            w.writerows(turn_rows)
        print(f"\nWrote {len(cmd_rows)} rows to {cmd_path}")
        print(f"Wrote {len(turn_rows)} rows to {turn_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
