#!/usr/bin/env python3
"""Visualize which buzzers were buzzing on the skier's body, the signal sent above the skier,
and the Front & Back of the guide's joystick handheld (lighting up what was pressed) for ANY
guide telemetry log (`ski_log.bin`, `events.csv`, `events_aligned.csv`, or log folder).

Features:
  - Accepts any log directory, decoded CSV (`events_aligned.csv` or `events.csv`), or raw binary
    dump (`ski_log.bin` via `firmware/tools/pull_logs.py`).
  - Reconstructs exact 5-motor VibraForge duty (`d0..d15`) and physical LRA sine amplitude (`0..100%`)
    across all firmware generations (`fw <= 20261221`, `fw == 20261224`, and `fw >= 20261226` with
    all 7 steering modes and spatially split left-arm speed/stop cues):
      * `chest_left`     (CN1 addr 0 — upper-left chest)
      * `chest_right`    (CN1 addr 1 — upper-right chest)
      * `left_arm`       (CN3 addr 0 — left upper forearm / elbow)
      * `left_arm_2`     (CN3 addr 1 — left lower forearm / wrist)
      * `right_arm`      (CN2 addr 0 — right lower forearm / wrist)
  - Reconstructs the Guide Handheld **Front** (2D thumb joystick deflection, Joystick Center Click
    `STICK_CLK`, M5 screen, Front `M5` button `FRONT_M5`, Side `BtnB`) and **Back** (Top `Blue`
    `FASTER` paddle + Bottom `Red` `SLOWER` paddle, including `BOTH_BACK` E-Stop dual squeeze),
    distinguishing physical button hold (`hold_ms`) vs. tap-latched continuation (`active_ms`).
  - Generates a self-contained, offline interactive HTML player (`skier_haptic_viz.html`), optional
    publication-grade static PNG figure (`--png`, `skier_haptic_snapshot.png`), standalone `.mp4` /
    ProRes-4444 alpha `.mov` movie (`--movie [--transparent]`), or direct HUD video overlay composited
    onto an existing camera `.MOV` / `.MP4` (`--overlay-video CLIP.MOV [--movie OUT.mp4]`).

Usage:
  python3 data/visualize_skier_haptics.py [LOG_PATH] [--session SID] [--png [OUT.png]] \
      [--movie [OUT.mp4] [--start-ms T0 --end-ms T1] [--transparent]] \
      [--overlay-video CLIP.MOV [--overlay-pos bottom-right] [--video-t0-ms MS]]
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
from typing import Any

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(REPO_ROOT / "firmware" / "tools"))

import analyze_steering as ast  # noqa: E402

# Calibrated physical LRA sine amplitude (%) for VibraForge duty 0..15 (from ski_config.h)
AMPLITUDE_PCT: tuple[int, ...] = (0, 1, 2, 3, 5, 6, 9, 12, 16, 21, 27, 35, 46, 59, 77, 100)

MOTOR_SLOTS: tuple[str, ...] = (
    "chest_left",
    "chest_right",
    "left_arm",
    "left_arm_2",
    "right_arm",
)

MOTOR_LABELS: dict[str, str] = {
    "chest_left": "Chest Left (CN1:0)",
    "chest_right": "Chest Right (CN1:1)",
    "left_arm": "Left Arm Upper (CN3:0)",
    "left_arm_2": "Left Arm Lower (CN3:1)",
    "right_arm": "Right Arm Wrist (CN2:0)",
}


def pct_to_duty(amp: float) -> int:
    """Nearest VibraForge duty index `0..15` for normalized physical amplitude `amp in [0..1]`."""
    if amp <= 0.005:
        return 0
    if amp >= 1.0:
        return 15
    pct = amp * 100.0
    best_idx = 0
    best_err = pct
    for idx in range(1, 16):
        err = abs(float(AMPLITUDE_PCT[idx]) - pct)
        if err < best_err:
            best_err = err
            best_idx = idx
    return best_idx


def duty_to_pct(duty: int) -> int:
    return AMPLITUDE_PCT[max(0, min(15, int(duty)))]


def tactile_brush_soa_ms(dur_ms: int) -> int:
    return int(0.32 * float(dur_ms) + 47.3 + 0.5)


def _swipe_envelope(elapsed_ms: float, dur_ms: float, ramp_frac: float = 0.25) -> float:
    if elapsed_ms < 0.0 or elapsed_ms >= dur_ms or dur_ms <= 0.0:
        return 0.0
    u = elapsed_ms / dur_ms
    if ramp_frac > 0.0 and u < ramp_frac:
        return math.sin(0.5 * math.pi * (u / ramp_frac))
    if ramp_frac > 0.0 and u > (1.0 - ramp_frac):
        return math.sin(0.5 * math.pi * ((1.0 - u) / ramp_frac))
    return 1.0


def find_latest_any_log_path(repo_root: Path = REPO_ROOT) -> Path | None:
    """Discover the newest guide log folder across `data/` and `firmware/logs/`."""
    candidates: list[Path] = []
    for base in (repo_root / "data", repo_root / "December-26 data", repo_root / "firmware" / "logs"):
        if not base.is_dir():
            continue
        for child in base.iterdir():
            if not child.is_dir():
                continue
            if any((child / fn).is_file() for fn in ("events_aligned.csv", "events.csv", "ski_log.bin")):
                candidates.append(child)
            for grand in child.iterdir():
                if grand.is_dir() and any(
                    (grand / fn).is_file() for fn in ("events_aligned.csv", "events.csv", "ski_log.bin")
                ):
                    candidates.append(grand)
    return max(candidates, key=lambda p: p.name) if candidates else None


def load_any_guide_log(
    log_path: Path,
) -> tuple[list[dict[str, str]], list[dict[str, str]], Path, str]:
    """Load `(events, heartbeats, out_dir, source_label)` from a folder, `.csv`, or `.bin`."""
    if log_path.is_dir():
        out_dir = log_path
        ev_p = (
            log_path / "events_aligned.csv"
            if (log_path / "events_aligned.csv").is_file()
            else (log_path / "events.csv")
        )
        hb_p = (
            log_path / "heartbeats_aligned.csv"
            if (log_path / "heartbeats_aligned.csv").is_file()
            else (log_path / "heartbeats.csv")
        )
        if ev_p.is_file():
            with ev_p.open(newline="", encoding="utf-8") as f:
                evs = list(csv.DictReader(f))
            hbs: list[dict[str, str]] = []
            if hb_p.is_file():
                with hb_p.open(newline="", encoding="utf-8") as f:
                    hbs = list(csv.DictReader(f))
            return evs, hbs, out_dir, ev_p.name
        bin_p = log_path / "ski_log.bin"
        if bin_p.is_file():
            return _decode_bin_file(bin_p, out_dir)
        raise FileNotFoundError(f"No events_aligned.csv, events.csv, or ski_log.bin found in {log_path}")

    if not log_path.is_file():
        raise FileNotFoundError(f"Log path does not exist: {log_path}")

    out_dir = log_path.parent
    if log_path.suffix.lower() == ".bin":
        return _decode_bin_file(log_path, out_dir)

    with log_path.open(newline="", encoding="utf-8") as f:
        evs = list(csv.DictReader(f))
    hb_cand = (
        out_dir / "heartbeats_aligned.csv"
        if "aligned" in log_path.name and (out_dir / "heartbeats_aligned.csv").is_file()
        else (out_dir / "heartbeats.csv")
    )
    hbs = []
    if hb_cand.is_file():
        with hb_cand.open(newline="", encoding="utf-8") as f:
            hbs = list(csv.DictReader(f))
    return evs, hbs, out_dir, log_path.name


def _decode_bin_file(
    bin_path: Path, out_dir: Path
) -> tuple[list[dict[str, str]], list[dict[str, str]], Path, str]:
    import pull_logs  # type: ignore

    ev_raw, hb_raw, _ = pull_logs.decode_records(bin_path.read_bytes())
    evs = [{k: str(v) for k, v in r.items()} for r in ev_raw]
    hbs = [{k: str(v) for k, v in r.items()} for r in hb_raw]
    return evs, hbs, out_dir, bin_path.name


def _speed_phrase_duration_ms(speed_mode: str, faster: bool, hold_ms: int) -> int:
    """Compute effective tap-latched duration (ms) for a SPEED cue matching `PlanEngine::step()`."""
    sm = (speed_mode or "").upper()
    if "SPLIT" in sm and "2-MTR" in sm:
        latched = 460 if faster else 320
    elif "SWIPE" in sm:
        latched = 580 if faster else 260
    elif "RAMP" in sm:
        latched = 1080 if faster else 480
    elif "PULSE" in sm:
        latched = 1560 if faster else 680
    else:
        latched = 520 if faster else 400
    return max(int(hold_ms), latched)


def extract_haptic_cues(
    events: list[dict[str, str]],
    heartbeats: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Convert raw or aligned events into per-session structured haptic cue intervals & metadata."""
    hbs = heartbeats or []
    fw_by_sid: dict[str, int] = {}
    for e in events:
        if e.get("type") == "BOOT":
            kv = ast.parse_detail_kv(e.get("detail", ""))
            if "fw" in kv:
                try:
                    fw_by_sid[str(e["session_id"])] = int(kv["fw"])
                except ValueError:
                    pass

    sids_seen: list[str] = []
    ev_by_sid: dict[str, list[tuple[int, dict[str, str]]]] = {}
    for idx, e in enumerate(events):
        sid = str(e.get("session_id", "0"))
        if sid not in ev_by_sid:
            sids_seen.append(sid)
            ev_by_sid[sid] = []
        ev_by_sid[sid].append((idx, e))

    hb_by_sid: dict[str, list[dict[str, str]]] = {}
    for h in hbs:
        sid = str(h.get("session_id", "0"))
        hb_by_sid.setdefault(sid, []).append(h)

    sessions_out: list[dict[str, Any]] = []
    for sid in sids_seen:
        raw_list = ev_by_sid[sid]
        shbs = hb_by_sid.get(sid, [])
        has_modern_mode = any(
            (e.get("steer_mode") == "1-SIDE")
            or str(e.get("speed_mode", "")).startswith("SPLIT_")
            or ("2-MTR_SPLIT" in str(e.get("speed_mode", "")))
            for _, e in raw_list
        )
        raw_fw = fw_by_sid.get(sid, 20261226 if has_modern_mode else 20261224)
        fw = max(raw_fw, 20261226) if has_modern_mode else raw_fw

        is_carryover = any(e.get("segment") == "prior_day_flash_carryover" for _, e in raw_list)
        ts0_samples: list[float] = []
        if not is_carryover:
            for _, e in raw_list:
                u_str = e.get("aligned_unix_s") or e.get("unix_s") or ""
                if u_str and e.get("ts_ms"):
                    try:
                        ts0_samples.append(float(u_str) - int(e["ts_ms"]) / 1000.0)
                    except ValueError:
                        pass
            if not ts0_samples:
                for h in shbs:
                    u_str = h.get("aligned_unix_s") or h.get("unix_s") or ""
                    if u_str and h.get("ts_ms"):
                        try:
                            ts0_samples.append(float(u_str) - int(h["ts_ms"]) / 1000.0)
                        except ValueError:
                            pass
        session_ts0_unix_s = float(np.median(ts0_samples)) if ts0_samples else None
        cues: list[dict[str, Any]] = []
        pending_estop: dict[int, dict[str, Any]] = {}
        pending_fall: dict[str, Any] | None = None
        pending_link_lost: dict[str, Any] | None = None
        sleep_spans: list[list[int]] = []
        sleep_start_ms: int | None = None

        max_ts_ms = max(
            [int(e.get("ts_ms") or 0) for _, e in raw_list] + [int(h.get("ts_ms") or 0) for h in shbs],
            default=0,
        )

        for seq_idx, e in raw_list:
            etype = e.get("type", "")
            sub = e.get("subtype", "")
            ts_ms = int(e.get("ts_ms") or 0)
            dur_raw = int(e.get("duration_ms") or 0)
            kv = ast.parse_detail_kv(e.get("detail", ""))
            wtime = e.get("aligned_wall_time") or e.get("wall_time") or ""
            seg = e.get("segment") or ""
            cat = e.get("category") or ""
            sig_val = e.get("signal_validity") or ""
            steer_mode = e.get("steer_mode") or "RABBIT"
            speed_mode = e.get("speed_mode") or "SPLIT_HI/LO"
            stop_btn = e.get("stop_btn") or "FRONT_M5"
            conn = int(kv.get("conn", 1)) == 1

            if etype == "SLEEP":
                if sub == "SLEEP_GUIDE" and sleep_start_ms is None:
                    sleep_start_ms = ts_ms
                elif sub == "WAKE_GUIDE" and sleep_start_ms is not None:
                    sleep_spans.append([sleep_start_ms, ts_ms])
                    sleep_start_ms = None
                continue

            if etype == "STEER":
                dur_ms = max(45, dur_raw)
                sgn = -1.0 if sub == "LEFT" else 1.0
                px = float(kv.get("peak_x", 0.95))
                mx = float(kv.get("mean_x", px))
                py = float(kv.get("peak_y", 0.0))
                my = float(kv.get("mean_y", 0.0))
                unplugged_r = sig_val == "unplugged_motor_no_haptic"
                eff_label = (
                    "NONE (Right Chest Unplugged)"
                    if unplugged_r
                    else ("NONE (Link Disconnected)" if not conn else f"STEER {sub}")
                )
                cues.append(
                    {
                        "seq": seq_idx,
                        "kind": "STEER",
                        "sub": sub,
                        "t0_ms": ts_ms,
                        "t1_ms": ts_ms + dur_ms,
                        "hold_ms": max(45, dur_raw),
                        "active_ms": dur_ms,
                        "steer_mode": steer_mode,
                        "speed_mode": speed_mode,
                        "stop_btn": stop_btn,
                        "fw": fw,
                        "conn": conn,
                        "unplugged_right_chest": unplugged_r,
                        "repurposed_right": False,
                        "x": round(sgn * px, 3),
                        "mean_x": round(sgn * mx, 3),
                        "y": round(my, 3),
                        "peak_y": round(py, 3),
                        "both_arms": steer_mode == "2-ARM",
                        "signal_text": f"STEER {sub}",
                        "effective_text": eff_label,
                        "wall_time": wtime,
                        "segment": seg,
                        "category": cat,
                        "speed_mps": e.get("skier_speed_mps") or e.get("guide_speed_mps") or "",
                    }
                )

            elif etype == "SPEED":
                faster = sub == "FASTER"
                hold_ms = max(40, int(kv.get("hold_ms", dur_raw or 150)))
                act_ms = _speed_phrase_duration_ms(speed_mode, faster, max(hold_ms, dur_raw))
                cues.append(
                    {
                        "seq": seq_idx,
                        "kind": "SPEED",
                        "sub": sub,
                        "t0_ms": ts_ms,
                        "t1_ms": ts_ms + act_ms,
                        "hold_ms": hold_ms,
                        "active_ms": act_ms,
                        "steer_mode": steer_mode,
                        "speed_mode": speed_mode,
                        "stop_btn": stop_btn,
                        "fw": fw,
                        "conn": conn,
                        "unplugged_right_chest": False,
                        "repurposed_right": False,
                        "x": 0.0,
                        "mean_x": 0.0,
                        "y": 0.0,
                        "peak_y": 0.0,
                        "both_arms": False,
                        "signal_text": sub,
                        "effective_text": "NONE (Link Disconnected)" if not conn else sub,
                        "wall_time": wtime,
                        "segment": seg,
                        "category": cat,
                        "speed_mps": e.get("skier_speed_mps") or e.get("guide_speed_mps") or "",
                    }
                )

            elif etype == "STOP":
                hold_ms = max(60, int(kv.get("hold_ms", dur_raw or 220)))
                act_ms = max(1050, dur_raw, hold_ms)
                rep_r = sig_val == "repurposed_stop_as_right"
                eff_txt = (
                    "NONE (Link Disconnected)"
                    if not conn
                    else ("STEER RIGHT (via STOP)" if rep_r else "STOP")
                )
                cues.append(
                    {
                        "seq": seq_idx,
                        "kind": "STOP",
                        "sub": "STOP",
                        "t0_ms": ts_ms,
                        "t1_ms": ts_ms + act_ms,
                        "hold_ms": hold_ms,
                        "active_ms": act_ms,
                        "steer_mode": steer_mode,
                        "speed_mode": speed_mode,
                        "stop_btn": str(kv.get("btn", stop_btn)),
                        "fw": fw,
                        "conn": conn,
                        "unplugged_right_chest": False,
                        "repurposed_right": rep_r,
                        "x": 0.0,
                        "mean_x": 0.0,
                        "y": 0.0,
                        "peak_y": 0.0,
                        "both_arms": False,
                        "signal_text": "STOP",
                        "effective_text": eff_txt,
                        "wall_time": wtime,
                        "segment": seg,
                        "category": cat,
                        "speed_mps": e.get("skier_speed_mps") or e.get("guide_speed_mps") or "",
                    }
                )

            elif etype == "ESTOP":
                src = sub.replace("START_", "").replace("END_", "")
                both_arms = bool(int(kv.get("both_arms", 1 if steer_mode == "2-ARM" else 0)))
                if sub.startswith("START_"):
                    rec = {
                        "seq": seq_idx,
                        "kind": "ESTOP",
                        "sub": src,
                        "t0_ms": ts_ms,
                        "t1_ms": ts_ms + 1000,
                        "hold_ms": 1000,
                        "active_ms": 1000,
                        "steer_mode": steer_mode,
                        "speed_mode": speed_mode,
                        "stop_btn": stop_btn,
                        "fw": fw,
                        "conn": conn,
                        "unplugged_right_chest": False,
                        "repurposed_right": False,
                        "x": 0.0,
                        "mean_x": 0.0,
                        "y": 0.0,
                        "peak_y": 0.0,
                        "both_arms": both_arms,
                        "signal_text": f"E-STOP ({src})",
                        "effective_text": "NONE (Link Disconnected)" if not conn else f"E-STOP ({src})",
                        "wall_time": wtime,
                        "segment": seg,
                        "category": cat,
                        "speed_mps": e.get("skier_speed_mps") or e.get("guide_speed_mps") or "",
                    }
                    pending_estop[ts_ms] = rec
                    cues.append(rec)
                elif sub.startswith("END_"):
                    act_ms = max(1000, dur_raw)
                    if ts_ms in pending_estop:
                        pending_estop[ts_ms]["t1_ms"] = ts_ms + act_ms
                        pending_estop[ts_ms]["hold_ms"] = dur_raw or act_ms
                        pending_estop[ts_ms]["active_ms"] = act_ms
                    else:
                        cues.append(
                            {
                                "seq": seq_idx,
                                "kind": "ESTOP",
                                "sub": src,
                                "t0_ms": ts_ms,
                                "t1_ms": ts_ms + act_ms,
                                "hold_ms": dur_raw or act_ms,
                                "active_ms": act_ms,
                                "steer_mode": steer_mode,
                                "speed_mode": speed_mode,
                                "stop_btn": stop_btn,
                                "fw": fw,
                                "conn": conn,
                                "unplugged_right_chest": False,
                                "repurposed_right": False,
                                "x": 0.0,
                                "mean_x": 0.0,
                                "y": 0.0,
                                "peak_y": 0.0,
                                "both_arms": both_arms,
                                "signal_text": f"E-STOP ({src})",
                                "effective_text": "NONE (Link Disconnected)" if not conn else f"E-STOP ({src})",
                                "wall_time": wtime,
                                "segment": seg,
                                "category": cat,
                                "speed_mps": e.get("skier_speed_mps") or e.get("guide_speed_mps") or "",
                            }
                        )

            elif etype == "FAULT" and sub == "FALL_START":
                rec_f = {
                    "seq": seq_idx,
                    "kind": "FALL",
                    "sub": str(kv.get("mode", "FALL")),
                    "t0_ms": ts_ms,
                    "t1_ms": ts_ms + 5000,
                    "hold_ms": 5000,
                    "active_ms": 5000,
                    "steer_mode": steer_mode,
                    "speed_mode": speed_mode,
                    "stop_btn": stop_btn,
                    "fw": fw,
                    "conn": True,
                    "unplugged_right_chest": False,
                    "repurposed_right": False,
                    "x": 0.0,
                    "mean_x": 0.0,
                    "y": 0.0,
                    "peak_y": 0.0,
                    "both_arms": True,
                    "signal_text": f"FALL ALARM ({kv.get('peak_g', '?')}g)",
                    "effective_text": f"FALL ALARM ({kv.get('peak_g', '?')}g)",
                    "wall_time": wtime,
                    "segment": seg,
                    "category": cat,
                    "speed_mps": e.get("skier_speed_mps") or e.get("guide_speed_mps") or "",
                }
                pending_fall = rec_f
                cues.append(rec_f)
            elif etype == "FAULT" and sub == "FALL_END" and pending_fall is not None:
                if dur_raw > 0:
                    pending_fall["t1_ms"] = pending_fall["t0_ms"] + dur_raw
                    pending_fall["active_ms"] = dur_raw
                pending_fall = None

            elif etype == "CHECK" and sub == "OK":
                cues.append(
                    {
                        "seq": seq_idx,
                        "kind": "CHECK",
                        "sub": "SWEEP",
                        "t0_ms": ts_ms,
                        "t1_ms": ts_ms + 900,
                        "hold_ms": 300,
                        "active_ms": 900,
                        "steer_mode": steer_mode,
                        "speed_mode": speed_mode,
                        "stop_btn": stop_btn,
                        "fw": fw,
                        "conn": True,
                        "unplugged_right_chest": False,
                        "repurposed_right": False,
                        "x": 0.0,
                        "mean_x": 0.0,
                        "y": 0.0,
                        "peak_y": 0.0,
                        "both_arms": False,
                        "signal_text": "CHECK SWEEP",
                        "effective_text": "CHECK SWEEP (5 Motors)",
                        "wall_time": wtime,
                        "segment": seg,
                        "category": cat,
                        "speed_mps": e.get("skier_speed_mps") or e.get("guide_speed_mps") or "",
                    }
                )

            elif etype == "LINK" and sub == "LINK_LOST":
                # Hold pending until LINK_UP or end of session: brief (< 2000 ms) packet glitches that
                # reconnect via LINK_UP before the skier's 2 s watchdog threshold never fire the local
                # watchdog siren and must not mask subsequent STEER/SPEED/STOP cues.
                if pending_link_lost is None:
                    pending_link_lost = {
                        "seq": seq_idx,
                        "kind": "LINK_LOST",
                        "sub": "WATCHDOG",
                        "t0_ms": ts_ms,
                        "t1_ms": ts_ms + 2000,
                        "hold_ms": 2000,
                        "active_ms": 2000,
                        "steer_mode": steer_mode,
                        "speed_mode": speed_mode,
                        "stop_btn": stop_btn,
                        "fw": fw,
                        "conn": False,
                        "unplugged_right_chest": False,
                        "repurposed_right": False,
                        "x": 0.0,
                        "mean_x": 0.0,
                        "y": 0.0,
                        "peak_y": 0.0,
                        "both_arms": True,
                        "signal_text": "LINK LOST (Skier 2s Watchdog)",
                        "effective_text": "SKIER LOCAL WATCHDOG SIREN",
                        "wall_time": wtime,
                        "segment": seg,
                        "category": cat,
                        "speed_mps": e.get("skier_speed_mps") or e.get("guide_speed_mps") or "",
                    }

            elif etype == "LINK" and sub == "LINK_UP":
                if pending_link_lost is not None:
                    outage_ms = ts_ms - int(pending_link_lost["t0_ms"])
                    if outage_ms >= 2000:
                        w_t0 = int(pending_link_lost["t0_ms"]) + 2000
                        w_dur = max(400, min(4000, ts_ms - w_t0))
                        pending_link_lost["t0_ms"] = w_t0
                        pending_link_lost["t1_ms"] = w_t0 + w_dur
                        pending_link_lost["hold_ms"] = w_dur
                        pending_link_lost["active_ms"] = w_dur
                        cues.append(pending_link_lost)
                    pending_link_lost = None

        if pending_link_lost is not None:
            cues.append(pending_link_lost)
            pending_link_lost = None

        if sleep_start_ms is not None and max_ts_ms > sleep_start_ms:
            sleep_spans.append([sleep_start_ms, max_ts_ms])

        cues.sort(key=lambda c: (int(c["t0_ms"]), int(c["seq"])))
        for idx_c, c in enumerate(cues, start=1):
            c["cue_num"] = idx_c
            max_ts_ms = max(max_ts_ms, int(c["t1_ms"]))

        first_wtime = next((c["wall_time"] for c in cues if c["wall_time"]), "")
        sessions_out.append(
            {
                "session_id": sid,
                "fw": fw,
                "is_carryover": is_carryover,
                "session_ts0_unix_s": session_ts0_unix_s,
                "max_ts_ms": max_ts_ms,
                "cue_count": len(cues),
                "first_wall_time": first_wtime,
                "sleep_spans": sleep_spans,
                "cues": cues,
            }
        )

    non_carry = [s for s in sessions_out if not s["is_carryover"] and s["cue_count"] > 0]
    pool = non_carry if non_carry else [s for s in sessions_out if s["cue_count"] > 0]
    default_sid = (
        max(pool, key=lambda s: (s["cue_count"], s["max_ts_ms"]))["session_id"]
        if pool
        else (sessions_out[-1]["session_id"] if sessions_out else "0")
    )

    return {
        "default_session_id": default_sid,
        "sessions": sessions_out,
    }


def _eval_steer_cue(cue: dict[str, Any], el_ms: float) -> tuple[list[int], str]:
    """Evaluate 5-motor duty `[chest_l, chest_r, left_arm, left_arm_2, right_arm]` at `el_ms` into a STEER cue."""
    duty = [0, 0, 0, 0, 0]
    fw = int(cue.get("fw", 20261226))
    mode = str(cue.get("steer_mode", "RABBIT")).upper()
    x = float(cue.get("x", 0.0))
    mx = float(cue.get("mean_x", x))
    y = float(cue.get("y", 0.0))
    going_left = cue.get("sub") == "LEFT" or x < 0.0
    target_m = 0 if going_left else 1
    opp_m = 1 if going_left else 0

    if fw <= 20261221:
        s, u, amount = ast.compute_steer_vector_legacy(mx, y)
    elif fw == 20261224:
        s, u, amount = ast.compute_steer_vector_pos_y(x, y)
    else:
        ax = min(1.0, abs(x))
        amount = max(0.0, min(1.0, (ax - 0.20) / 0.80)) if ax >= 0.20 else 0.0
        s = -amount if going_left else amount
        u = 0.5 * (1.0 + s)

    if amount <= 0.0:
        return duty, "CENTRED"

    if mode == "2-ARM":
        on = True if fw <= 20261221 else ((int(el_ms) % 380) < 220)
        arm_d = 13 if amount >= 0.50 else 10
        if on:
            if going_left:
                use_la2 = "SWIPE" in str(cue.get("speed_mode", "")).upper()
                duty[3 if use_la2 else 2] = arm_d
            else:
                duty[4] = arm_d
        lbl = ("LEFT" if amount >= 0.50 else "GENTLE L") if going_left else ("RIGHT" if amount >= 0.50 else "GENTLE R")
        return duty, lbl

    if mode in ("RABBIT", "RABBIT2"):
        v2 = mode == "RABBIT2"
        tap_on = 25 if v2 else 40
        gap = 10 if v2 else 40
        step_ms = tap_on + gap
        if fw <= 20261221:
            dist = u if going_left else (1.0 - u)
            opp_taps = 3 if dist >= 0.34 else (2 if dist >= 0.17 else 0)
            tgt_taps = 3
            cycle_ms = (opp_taps + tgt_taps) * step_ms + 140
            ce = int(el_ms) % cycle_ms
            si = ce // step_ms
            if si < (opp_taps + tgt_taps) and (ce % step_ms) < tap_on:
                duty[opp_m if si < opp_taps else target_m] = 13 if v2 else 15
            return duty, ("SHARP L" if going_left else "SHARP R")

        pause_ms = int(round(160 - 80 * amount)) if (v2 and fw > 20261224) else (140 if fw == 20261224 else 150)
        if amount >= 0.85:
            cycle_ms = 3 * step_ms + pause_ms
            ce = int(el_ms) % cycle_ms
            si = ce // step_ms
            if si < 3 and (ce % step_ms) < tap_on:
                duty[target_m] = (13 + si) if (v2 and fw > 20261224) else (13 if v2 else 15)
            return duty, ("SHARP L" if going_left else "SHARP R")

        norm = amount / 0.85
        if fw == 20261224:
            opp_taps, tgt_taps = 2, 1
        else:
            tgt_taps = 2 if norm >= 0.45 else 1
            opp_taps = 1 if v2 else tgt_taps
        cycle_ms = (opp_taps + tgt_taps) * step_ms + pause_ms
        ce = int(el_ms) % cycle_ms
        si = ce // step_ms
        if si < (opp_taps + tgt_taps) and (ce % step_ms) < tap_on:
            if si < opp_taps:
                duty[opp_m] = pct_to_duty(0.35 - 0.19 * norm) if (v2 and fw > 20261224) else (11 if v2 else 14)
            else:
                duty[target_m] = 15 if not v2 else (14 if (si - opp_taps) == 0 and tgt_taps == 2 else 15)
        return duty, (("GENTLE L" if tgt_taps == 1 else "LEFT") if going_left else ("GENTLE R" if tgt_taps == 1 else "RIGHT"))

    if mode == "SWIPE":
        if fw > 20261224 and amount >= 0.85:
            stroke_ms = 55 + tactile_brush_soa_ms(55)
            ce = float(int(el_ms) % (stroke_ms + 90))
            duty[target_m] = pct_to_duty(_swipe_envelope(ce, float(stroke_ms), 0.25))
            return duty, ("SHARP L" if going_left else "SHARP R")
        norm = min(1.0, amount / 0.85)
        dur_s = int(round(120 - 65 * norm)) if fw > 20261224 else 60
        soa_s = tactile_brush_soa_ms(dur_s) if fw > 20261224 else 40
        rest_s = int(round(180 - 90 * norm)) if fw > 20261224 else 70
        ce = float(int(el_ms) % (soa_s + dur_s + rest_s))
        a1 = _swipe_envelope(ce, float(dur_s), 0.25)
        a2 = _swipe_envelope(ce - float(soa_s), float(dur_s), 0.25) if ce >= soa_s else 0.0
        en = math.hypot(a1, a2)
        if en > 1.0:
            a1, a2 = a1 / en, a2 / en
        duty[opp_m] = pct_to_duty(a1) if fw > 20261224 else (11 if a1 > 0.2 else 0)
        duty[target_m] = pct_to_duty(a2) if fw > 20261224 else (13 if a2 > 0.2 else 0)
        return duty, ("SWIPE L" if going_left else "SWIPE R")

    if mode == "PHANTOM":
        if fw <= 20261224:
            on = True if fw <= 20261221 else ((int(el_ms) % 380) < 220)
            if on:
                a_l = math.sqrt(max(0.0, 1.0 - u))
                a_r = math.sqrt(max(0.0, u))
                duty[0] = pct_to_duty(a_l) if a_l > 0.28 else 0
                duty[1] = pct_to_duty(a_r) if a_r > 0.28 else 0
        else:
            edge = 0.35 * (1.0 - amount)
            beta = edge if going_left else (1.0 - edge)
            av = 0.75 + 0.25 * amount
            duty[0] = pct_to_duty(av * math.sqrt(max(0.0, 1.0 - beta)))
            duty[1] = pct_to_duty(av * math.sqrt(max(0.0, beta)))
        return duty, (("SHARP L" if amount >= 0.85 else "PAN L") if going_left else ("SHARP R" if amount >= 0.85 else "PAN R"))

    if mode == "DYN-PAN":
        if fw == 20261224 and amount >= 0.85:
            if (int(el_ms) % 380) < 220:
                duty[target_m] = 13
            return duty, ("SHARP L" if going_left else "SHARP R")
        if fw > 20261224 and amount >= 0.92:
            duty[target_m] = 15
            return duty, ("SHARP L" if going_left else "SHARP R")

        period_ms = 1000 if fw > 20261224 else 600
        ramp_ms = 100 if fw > 20261224 else 60
        if fw <= 20261221:
            near_dist = u if going_left else (1.0 - u)
            if near_dist <= 0.08:
                duty[target_m] = 13
                return duty, ("SHARP L" if going_left else "SHARP R")
        else:
            norm = min(1.0, amount / (0.92 if fw > 20261224 else 0.85))
            near_dist = 0.35 - (0.35 - 0.12) * norm
        dwell_tot = period_ms - 2 * ramp_ms
        dwell_near = int(round((1.0 - near_dist) * dwell_tot))
        dwell_far = dwell_tot - dwell_near
        ce = int(el_ms) % period_ms
        if ce < dwell_near:
            unf = 0.0
        elif ce < dwell_near + ramp_ms:
            unf = (ce - dwell_near) / float(ramp_ms)
        elif ce < dwell_near + ramp_ms + dwell_far:
            unf = 1.0
        else:
            unf = 1.0 - (ce - (dwell_near + ramp_ms + dwell_far)) / float(ramp_ms)
        span = 60.0
        theta = (span * unf) if going_left else (span * (1.0 - unf))
        yl = 0.0 if theta >= span else (1.0 - math.exp(-(span - theta) / 15.0))
        yr = 0.0 if theta <= 0.0 else (1.0 - math.exp(-theta / 15.0))
        duty[0] = pct_to_duty(max(0.0, yl))
        duty[1] = pct_to_duty(max(0.0, yr))
        return duty, ("DYN L" if going_left else "DYN R")

    if mode == "1-SIDE":
        freq = 2.2 + (10.0 - 2.2) * amount
        period_ms = max(70, int(round(1000.0 / freq)))
        amp = 0.27 + (1.0 - 0.27) * amount
        if (int(el_ms) % period_ms) < 55:
            duty[target_m] = pct_to_duty(amp)
        return duty, (("SHARP L" if amount >= 0.85 else "PULSE L") if going_left else ("SHARP R" if amount >= 0.85 else "PULSE R"))

    duty[target_m] = 15
    return duty, ("LEFT" if going_left else "RIGHT")


def _eval_speed_cue(cue: dict[str, Any], el_ms: float) -> list[int]:
    """Evaluate `[chest_l, chest_r, left_arm, left_arm_2, right_arm]` for a SPEED cue."""
    duty = [0, 0, 0, 0, 0]
    faster = cue.get("sub") == "FASTER"
    sm = str(cue.get("speed_mode", "SPLIT_HI/LO")).upper()
    fw = int(cue.get("fw", 20261226))
    split_arms = fw > 20261224 or sm.startswith("SPLIT_") or "2-MTR_SPLIT" in sm
    tgt = (3 if faster else 2) if split_arms else 2

    if "2-MTR_SWIPE" in sm and not split_arms:
        ce = int(el_ms) % 360
        first_m, last_m = (2, 3) if faster else (3, 2)
        if ce < 140:
            duty[first_m] = 11
        if 80 <= ce < 240:
            duty[last_m] = 15
        return duty

    if "2-MTR_SPLIT" in sm:
        on_ms = 160 if faster else 320
        ce = int(el_ms) % (on_ms + 140)
        if ce < on_ms:
            duty[tgt] = 15
        return duty

    if "RAMP" in sm:
        ce = int(el_ms) % 600
        if ce < 480:
            idx = min(15, ce // 30)
            duty[tgt] = idx if faster else (15 - idx)
        return duty

    if "PULSE" in sm:
        gaps = (180, 125, 80, 45) if faster else (45, 80, 125, 180)
        phrase_ms = 5 * 50 + sum(gaps)
        ce = int(el_ms) % (phrase_ms + 200)
        if ce < phrase_ms:
            cur = 0
            for i in range(5):
                if cur <= ce < cur + 50:
                    duty[tgt] = 15
                    break
                cur += 50 + (gaps[i] if i < 4 else 0)
        return duty

    if faster:
        duty[tgt] = 0 if (200 <= int(el_ms) < 320) else 10
    else:
        duty[tgt] = 15
    return duty


def evaluate_controller_inputs(active_cues: list[dict[str, Any]], t_ms: float) -> dict[str, Any]:
    """Determine which physical controls on the FRONT and BACK of the guide handheld are pressed
    (or tap-latched) at `t_ms`.

    Front controls:
      - `stick_pushed`: 2D thumbstick deflected (`stick_x`, `stick_y`, `stick_dir` in LEFT/RIGHT/NONE)
      - `stick_click`:  pressing straight down on the joystick center (`STICK_CLK`)
      - `front_m5`:     lower front `M5` button (`FRONT_M5` / `BtnA`)
      - `stick_fault`:  I2C joystick hardware fault (flashes fault ring on stick)
    Back controls:
      - `back_top_blue`:  upper back paddle (`Blue` / `G10` = `FASTER`, or `BOTH_BACK` E-Stop)
      - `back_bot_red`:   lower back paddle (`Red` / `G9` = `SLOWER`, or `BOTH_BACK` E-Stop)
      - `both_back_estop`: simultaneous squeeze of both back paddles
    """
    ctrl: dict[str, Any] = {
        "stick_x": 0.0,
        "stick_y": 0.0,
        "stick_pushed": False,
        "stick_dir": "",
        "stick_click": "off",       # "off" | "pressed" | "latched"
        "front_m5": "off",          # "off" | "pressed" | "latched"
        "back_top_blue": "off",     # "off" | "pressed" | "latched"
        "back_bot_red": "off",      # "off" | "pressed" | "latched"
        "both_back_estop": False,
        "stick_fault": False,
        "pressed_labels": [],
    }
    labels: list[str] = []

    for c in active_cues:
        kind = c["kind"]
        sub = c.get("sub", "")
        el = t_ms - float(c["t0_ms"])
        hold_ms = float(c.get("hold_ms") or c.get("active_ms") or 150)
        state = "pressed" if el <= hold_ms else "latched"
        stop_cfg = str(c.get("stop_btn", "FRONT_M5")).upper()

        if kind == "STEER":
            ctrl["stick_x"] = float(c.get("x", 0.0))
            ctrl["stick_y"] = float(c.get("y", 0.0))
            ctrl["stick_pushed"] = True
            ctrl["stick_dir"] = sub
            labels.append(f"Front Stick {sub}")

        elif kind == "SPEED":
            if sub == "FASTER":
                if ctrl["back_top_blue"] != "pressed":
                    ctrl["back_top_blue"] = state
                labels.append("Back Top (Blue: FASTER)" + (" [latched]" if state == "latched" else ""))
            else:
                if ctrl["back_bot_red"] != "pressed":
                    ctrl["back_bot_red"] = state
                labels.append("Back Bottom (Red: SLOWER)" + (" [latched]" if state == "latched" else ""))

        elif kind == "STOP":
            if "STICK" in stop_cfg:
                ctrl["stick_click"] = state
                labels.append("Front Stick Click (STOP)" + (" [latched]" if state == "latched" else ""))
            else:
                ctrl["front_m5"] = state
                labels.append("Front M5 Btn (STOP)" + (" [latched]" if state == "latched" else ""))

        elif kind == "CHECK":
            if "STICK" in stop_cfg:
                ctrl["stick_click"] = state
                labels.append("Front Stick 2x-Click (CHECK)")
            else:
                ctrl["front_m5"] = state
                labels.append("Front M5 2x-Click (CHECK)")

        elif kind == "ESTOP":
            if "BOTH_BACK" in sub:
                ctrl["back_top_blue"] = "pressed"
                ctrl["back_bot_red"] = "pressed"
                ctrl["both_back_estop"] = True
                labels.append("Back Top + Bottom Squeeze (E-STOP)")
            elif "STICK_FAULT" in sub:
                ctrl["stick_fault"] = True
                labels.append("Front Stick I2C Fault (Auto E-STOP)")
            else:
                # DEDICATED_BTN is whichever front button is NOT assigned to normal Stop!
                if "FRONT_M5" in stop_cfg:
                    ctrl["stick_click"] = state
                    labels.append("Front Stick Click (E-STOP)")
                else:
                    ctrl["front_m5"] = state
                    labels.append("Front M5 Btn (E-STOP)")

    ctrl["pressed_labels"] = labels
    return ctrl


def evaluate_haptics_at_ms(session_data: dict[str, Any], t_ms: float) -> dict[str, Any]:
    """Evaluate exact 5-motor duty (`0..15`), amplitude (`0..100%`), signal banner, and Front/Back
    handheld controller button/stick state at `t_ms`.
    """
    duty = [0, 0, 0, 0, 0]
    active = [c for c in session_data.get("cues", []) if float(c["t0_ms"]) <= t_ms < float(c["t1_ms"])]
    ctrl = evaluate_controller_inputs(active, t_ms)

    sleeping = any(s0 <= t_ms < s1 for s0, s1 in session_data.get("sleep_spans", []))
    if not active:
        return {
            "t_ms": t_ms,
            "duty": duty,
            "amp_pct": [0, 0, 0, 0, 0],
            "signal_banner": "ASLEEP (0 Hz Radio)" if sleeping else "IDLE",
            "sub_banner": "Auto-sleep active" if sleeping else "No signal sent",
            "engine_label": "SLEEP" if sleeping else "IDLE",
            "active_cues": [],
            "disconnected": False,
            "unplugged_right_chest": False,
            "repurposed_right": False,
            "stick_x": 0.0,
            "stick_y": 0.0,
            "controller": ctrl,
        }

    fall_or_lost = next((c for c in active if c["kind"] in ("FALL", "LINK_LOST")), None)
    if fall_or_lost is not None:
        el = t_ms - float(fall_or_lost["t0_ms"])
        fw = int(fall_or_lost.get("fw", 20261226))
        if fw <= 20261221:
            duty = [15, 15, 15, 15, 15]
        elif (int(el) % 200) < 160:
            chest_beat = ((int(el) // 200) % 2) == 0
            duty[4] = 15
            if chest_beat:
                duty[0], duty[1] = 15, 15
            else:
                duty[2], duty[3] = 15, 15
        return {
            "t_ms": t_ms,
            "duty": duty,
            "amp_pct": [duty_to_pct(d) for d in duty],
            "signal_banner": fall_or_lost["signal_text"],
            "sub_banner": fall_or_lost["effective_text"],
            "engine_label": fall_or_lost["kind"],
            "active_cues": [fall_or_lost],
            "disconnected": fall_or_lost["kind"] == "LINK_LOST",
            "unplugged_right_chest": False,
            "repurposed_right": False,
            "stick_x": ctrl["stick_x"],
            "stick_y": ctrl["stick_y"],
            "controller": ctrl,
        }

    estop = next((c for c in active if c["kind"] == "ESTOP"), None)
    if estop is not None:
        el = t_ms - float(estop["t0_ms"])
        conn = bool(estop.get("conn", True))
        if conn and (int(el) % 160) < 110:
            duty[4] = 15
            if estop.get("both_arms"):
                duty[2], duty[3] = 15, 15
        return {
            "t_ms": t_ms,
            "duty": duty,
            "amp_pct": [duty_to_pct(d) for d in duty],
            "signal_banner": estop["signal_text"],
            "sub_banner": "LINK DISCONNECTED — 0% Delivered" if not conn else f"Emergency Stop ({estop['active_ms']} ms)",
            "engine_label": "E-STOP",
            "active_cues": [estop],
            "disconnected": not conn,
            "unplugged_right_chest": False,
            "repurposed_right": False,
            "stick_x": ctrl["stick_x"],
            "stick_y": ctrl["stick_y"],
            "controller": ctrl,
        }

    steer_c = next((c for c in active if c["kind"] == "STEER"), None)
    stop_c = next((c for c in active if c["kind"] == "STOP"), None)
    speed_c = next((c for c in active if c["kind"] == "SPEED"), None)
    check_c = next((c for c in active if c["kind"] == "CHECK"), None)

    banners: list[str] = []
    subs: list[str] = []
    eng_labels: list[str] = []
    unplugged_r = False
    rep_r = False
    any_disc = False

    if steer_c is not None:
        s_duty, s_lbl = _eval_steer_cue(steer_c, t_ms - float(steer_c["t0_ms"]))
        eng_labels.append(s_lbl)
        banners.append(steer_c["signal_text"])
        subs.append(f"{steer_c['steer_mode']} ({s_lbl})")
        if not steer_c.get("conn", True):
            any_disc = True
            s_duty = [0, 0, 0, 0, 0]
        elif steer_c.get("unplugged_right_chest"):
            unplugged_r = True
            s_duty[1] = 0
        for i in range(5):
            duty[i] = s_duty[i]

    if stop_c is not None:
        el = t_ms - float(stop_c["t0_ms"])
        fw = int(stop_c.get("fw", 20261226))
        rep_r = bool(stop_c.get("repurposed_right", False))
        banners.append("STOP -> STEER RIGHT" if rep_r else "STOP")
        subs.append("Repurposed Front Stop = Turn Right" if rep_r else f"Stop ({stop_c['stop_btn']})")
        eng_labels.append("STOP->R" if rep_r else "STOP")
        if not stop_c.get("conn", True):
            any_disc = True
        else:
            d_on = 15 if (int(el) % 400) < 200 else 0
            duty[2] = d_on
            duty[3] = d_on if fw > 20261224 else 0
    elif speed_c is not None:
        sp_duty = _eval_speed_cue(speed_c, t_ms - float(speed_c["t0_ms"]))
        banners.append(speed_c["signal_text"])
        subs.append(f"{speed_c['speed_mode']}")
        eng_labels.append(speed_c["sub"])
        if not speed_c.get("conn", True):
            any_disc = True
        else:
            duty[2] = sp_duty[2]
            duty[3] = sp_duty[3]

    if not banners and check_c is not None:
        el = int(t_ms - float(check_c["t0_ms"]))
        slot = el // 180
        if 0 <= slot < 5:
            duty[slot] = 13
        banners.append("CHECK SWEEP")
        subs.append("Sequential 5-motor test")
        eng_labels.append("CHECK")

    if unplugged_r:
        subs.append("Right Chest Unplugged (0% R-Chest)")
    if any_disc:
        subs.append("LINK DISCONNECTED (0% Delivered)")

    return {
        "t_ms": t_ms,
        "duty": duty,
        "amp_pct": [duty_to_pct(d) for d in duty],
        "signal_banner": " + ".join(banners),
        "sub_banner": " | ".join(subs),
        "engine_label": " + ".join(eng_labels),
        "active_cues": active,
        "disconnected": any_disc,
        "unplugged_right_chest": unplugged_r,
        "repurposed_right": rep_r,
        "stick_x": ctrl["stick_x"],
        "stick_y": ctrl["stick_y"],
        "controller": ctrl,
    }


def _pick_showcase_cues(session_data: dict[str, Any], max_panels: int = 6) -> list[tuple[dict[str, Any], float]]:
    """Select up to `max_panels` diverse, representative `(cue, sample_t_ms)` moments for `--png`."""
    cues = session_data.get("cues", [])
    if not cues:
        return []

    in_run = [c for c in cues if c.get("category") == "run"]
    pool = in_run if len(in_run) >= 3 else cues

    wanted_buckets = [
        lambda c: c["kind"] == "STEER" and c["sub"] == "LEFT" and c.get("conn", True) and c.get("hold_ms", 0) >= 150 and abs(float(c.get("x", 0.0))) >= 0.25,
        lambda c: c["kind"] == "STEER" and c["sub"] == "RIGHT" and c.get("conn", True) and not c.get("unplugged_right_chest") and c.get("hold_ms", 0) >= 150 and abs(float(c.get("x", 0.0))) >= 0.25,
        lambda c: c.get("repurposed_right") or c.get("unplugged_right_chest"),
        lambda c: c["kind"] == "SPEED" and c["sub"] == "SLOWER" and c.get("conn", True),
        lambda c: c["kind"] == "SPEED" and c["sub"] == "FASTER" and c.get("conn", True),
        lambda c: c["kind"] == "ESTOP" and c.get("conn", True),
        lambda c: c["kind"] == "STOP" and not c.get("repurposed_right") and c.get("conn", True),
        lambda c: c["kind"] in ("FALL", "CHECK"),
    ]

    chosen: list[dict[str, Any]] = []
    used_seqs: set[int] = set()
    for pred in wanted_buckets:
        if len(chosen) >= max_panels:
            break
        match = next((c for c in pool if c["seq"] not in used_seqs and pred(c)), None)
        if match is None:
            match = next((c for c in cues if c["seq"] not in used_seqs and pred(c)), None)
        if match is not None:
            chosen.append(match)
            used_seqs.add(match["seq"])

    for c in pool:
        if len(chosen) >= max_panels:
            break
        if c["seq"] not in used_seqs:
            chosen.append(c)
            used_seqs.add(c["seq"])

    chosen.sort(key=lambda c: int(c["t0_ms"]))
    out: list[tuple[dict[str, Any], float]] = []
    for c in chosen:
        t0, t1 = float(c["t0_ms"]), float(c["t1_ms"])
        # Sample inside physical button hold_ms first so the pressed button is visibly depressed!
        hold_end = min(t1, t0 + max(45.0, float(c.get("hold_ms") or 200.0)))
        probe_ts = np.arange(t0 + 10.0, hold_end, 15.0)
        if len(probe_ts) == 0:
            probe_ts = np.array([t0 + 15.0])
        best_t = float(probe_ts[0])
        best_sum = -1
        for pt in probe_ts:
            st = evaluate_haptics_at_ms(session_data, float(pt))
            tot = sum(st["amp_pct"])
            if tot > best_sum:
                best_sum = tot
                best_t = float(pt)
        out.append((c, best_t))
    return out


def _draw_controller_front_back_mpl(ax_b: Any, ctrl: dict[str, Any], engine_lbl: str) -> None:
    """Draw the Guide Handheld FRONT (thumb side) & BACK (finger triggers) on the right side of `ax_b`
    (`x in [0.64..0.98], y in [0.05..0.79]`), lighting up whichever controls are pressed.
    """
    import matplotlib.patches as mpatches

    # Divider separating Skier Body (left) and Handheld Front/Back (right)
    ax_b.plot([0.625, 0.625], [0.04, 0.80], color="#1E293B", lw=1.2)
    ax_b.text(0.805, 0.775, "GUIDE HANDHELD", ha="center", va="center", color="#CBD5E1", fontsize=7.3, fontweight="bold")

    # --- 1. FRONT SHELL (x: 0.645..0.795, y: 0.14..0.72) ---
    ax_b.text(0.72, 0.735, "FRONT", ha="center", va="center", color="#94A3B8", fontsize=6.7, fontweight="bold")
    f_shell = mpatches.FancyBboxPatch(
        (0.65, 0.15), 0.14, 0.56,
        boxstyle="round,pad=0.006,rounding_size=0.028",
        facecolor="#431407", edgecolor="#EA580C", lw=1.3,
    )
    ax_b.add_patch(f_shell)

    # Front Top: Thumb Joystick well (center 0.72, 0.605)
    j_cx, j_cy, j_r = 0.72, 0.605, 0.056
    stick_pushed = bool(ctrl["stick_pushed"])
    stick_click = ctrl["stick_click"]
    stick_fault = bool(ctrl["stick_fault"])
    well_edge = "#EF4444" if stick_fault else ("#38BDF8" if stick_pushed else "#9A3412")
    well_lw = 2.0 if (stick_pushed or stick_fault) else 1.1
    j_well = mpatches.Circle((j_cx, j_cy), j_r, facecolor="#0F172A", edgecolor=well_edge, lw=well_lw)
    ax_b.add_patch(j_well)
    ax_b.plot([j_cx - j_r * 0.8, j_cx + j_r * 0.8], [j_cy, j_cy], color="#1E293B", lw=0.8)
    ax_b.plot([j_cx, j_cx], [j_cy - j_r * 0.8, j_cy + j_r * 0.8], color="#1E293B", lw=0.8)

    sx = float(ctrl["stick_x"])
    sy = float(ctrl["stick_y"])
    cap_x = j_cx + sx * 0.033
    cap_y = j_cy + sy * 0.033
    if stick_click != "off":
        ring = mpatches.Circle((cap_x, cap_y), 0.033, facecolor="none", edgecolor="#FACC15", lw=1.8)
        ax_b.add_patch(ring)
    cap_col = (
        "#EF4444"
        if stick_fault
        else ("#FACC15" if stick_click == "pressed" else ("#38BDF8" if stick_pushed else "#F97316"))
    )
    if stick_pushed or stick_click == "pressed":
        glow = mpatches.Circle((cap_x, cap_y), 0.034, facecolor=cap_col, edgecolor="none", alpha=0.35)
        ax_b.add_patch(glow)
    j_cap = mpatches.Circle((cap_x, cap_y), 0.021, facecolor=cap_col, edgecolor="#FFFFFF", lw=1.2, zorder=6)
    ax_b.add_patch(j_cap)

    # Front Middle: M5StickS3 OLED Screen
    scr = mpatches.FancyBboxPatch(
        (0.672, 0.345), 0.096, 0.165,
        boxstyle="round,pad=0.003,rounding_size=0.01",
        facecolor="#020617", edgecolor="#334155", lw=0.9,
    )
    ax_b.add_patch(scr)
    ax_b.text(0.72, 0.428, engine_lbl[:8], ha="center", va="center", color="#38BDF8", fontsize=5.8, fontweight="bold")

    # Front Bottom: Front M5 Button (BtnA)
    m5_state = ctrl["front_m5"]
    m5_on = m5_state != "off"
    if m5_on:
        m5_glow = mpatches.FancyBboxPatch(
            (0.666, 0.182), 0.108, 0.116,
            boxstyle="round,pad=0.004,rounding_size=0.018",
            facecolor="#F97316", edgecolor="none", alpha=0.38 if m5_state == "pressed" else 0.18,
        )
        ax_b.add_patch(m5_glow)
    m5_btn = mpatches.FancyBboxPatch(
        (0.674, 0.19), 0.092, 0.10,
        boxstyle="round,pad=0.003,rounding_size=0.015",
        facecolor="#FB923C" if m5_state == "pressed" else ("#7C2D12" if m5_state == "latched" else "#1E293B"),
        edgecolor="#FFFFFF" if m5_on else "#64748B",
        lw=1.6 if m5_on else 1.0,
    )
    ax_b.add_patch(m5_btn)
    ax_b.text(
        0.72, 0.24, "M5\nSTOP", ha="center", va="center",
        color="#FFFFFF" if m5_on else "#94A3B8", fontsize=5.8, fontweight="bold",
    )

    # --- 2. BACK SHELL (x: 0.825..0.965, y: 0.14..0.72) ---
    ax_b.text(0.895, 0.735, "BACK", ha="center", va="center", color="#94A3B8", fontsize=6.7, fontweight="bold")
    b_shell = mpatches.FancyBboxPatch(
        (0.825, 0.15), 0.14, 0.56,
        boxstyle="round,pad=0.006,rounding_size=0.028",
        facecolor="#431407", edgecolor="#EA580C", lw=1.3,
    )
    ax_b.add_patch(b_shell)

    # Dual-squeeze E-Stop outer halo
    if ctrl["both_back_estop"]:
        es_halo = mpatches.FancyBboxPatch(
            (0.833, 0.205), 0.124, 0.455,
            boxstyle="round,pad=0.005,rounding_size=0.022",
            facecolor="#EF4444", edgecolor="#FCA5A5", lw=1.6, alpha=0.35,
        )
        ax_b.add_patch(es_halo)

    # Back Top Paddle (Blue = FASTER)
    bt_state = ctrl["back_top_blue"]
    bt_on = bt_state != "off"
    if bt_on:
        bt_glow = mpatches.FancyBboxPatch(
            (0.838, 0.445), 0.114, 0.21,
            boxstyle="round,pad=0.004,rounding_size=0.018",
            facecolor="#EF4444" if ctrl["both_back_estop"] else "#38BDF8",
            edgecolor="none", alpha=0.40 if bt_state == "pressed" else 0.18,
        )
        ax_b.add_patch(bt_glow)
    bt_col = (
        "#DC2626"
        if ctrl["both_back_estop"]
        else ("#0284C7" if bt_state == "pressed" else ("#075985" if bt_state == "latched" else "#1E293B"))
    )
    bt_btn = mpatches.FancyBboxPatch(
        (0.845, 0.455), 0.10, 0.19,
        boxstyle="round,pad=0.003,rounding_size=0.016",
        facecolor=bt_col,
        edgecolor="#FFFFFF" if bt_on else "#38BDF8",
        lw=1.7 if bt_on else 1.0,
    )
    ax_b.add_patch(bt_btn)
    ax_b.text(
        0.895, 0.55, "TOP\nFAST", ha="center", va="center",
        color="#FFFFFF" if bt_on else "#7DD3FC", fontsize=6.0, fontweight="bold",
    )

    # Back Bottom Paddle (Red = SLOWER)
    bb_state = ctrl["back_bot_red"]
    bb_on = bb_state != "off"
    if bb_on:
        bb_glow = mpatches.FancyBboxPatch(
            (0.838, 0.215), 0.114, 0.21,
            boxstyle="round,pad=0.004,rounding_size=0.018",
            facecolor="#EF4444", edgecolor="none", alpha=0.40 if bb_state == "pressed" else 0.18,
        )
        ax_b.add_patch(bb_glow)
    bb_col = (
        "#DC2626"
        if bb_state == "pressed"
        else ("#7F1D1D" if bb_state == "latched" else "#1E293B")
    )
    bb_btn = mpatches.FancyBboxPatch(
        (0.845, 0.225), 0.10, 0.19,
        boxstyle="round,pad=0.003,rounding_size=0.016",
        facecolor=bb_col,
        edgecolor="#FFFFFF" if bb_on else "#FB7185",
        lw=1.7 if bb_on else 1.0,
    )
    ax_b.add_patch(bb_btn)
    ax_b.text(
        0.895, 0.32, "BOT\nSLOW", ha="center", va="center",
        color="#FFFFFF" if bb_on else "#FDA4AF", fontsize=6.0, fontweight="bold",
    )

    # Active pressed summary caption beneath Front & Back controllers
    pressed_txt = " + ".join(ctrl["pressed_labels"]) if ctrl["pressed_labels"] else "Hands off (no button pressed)"
    ax_b.text(
        0.805, 0.085, pressed_txt[:34],
        ha="center", va="center",
        color="#FDE047" if ctrl["pressed_labels"] else "#64748B",
        fontsize=6.4, fontweight="bold",
    )


def render_snapshot_png(
    extracted: dict[str, Any],
    out_png: Path,
    *,
    session_id: str | None = None,
    at_ms: float | None = None,
    title_prefix: str = "",
) -> Path:
    """Render a static publication-grade PNG showing the signal banner above the skier, the skier body
    with active buzzers, the Guide Handheld Front & Back lighting up what was pressed, and 5-channel
    motor pulse traces.
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.patches as mpatches
    import matplotlib.pyplot as plt

    sid = str(session_id or extracted["default_session_id"])
    sdata = next((s for s in extracted["sessions"] if s["session_id"] == sid), None)
    if sdata is None:
        raise ValueError(f"Session {sid} not found in log")

    if at_ms is not None:
        dummy_cue = {"t0_ms": max(0.0, at_ms - 300.0), "t1_ms": at_ms + 700.0}
        moments = [(dummy_cue, float(at_ms))]
    else:
        moments = _pick_showcase_cues(sdata, max_panels=6)
        if not moments:
            moments = [({"t0_ms": 0.0, "t1_ms": 1000.0}, 0.0)]

    n_panels = len(moments)
    cols = min(3, n_panels)
    rows = (n_panels + cols - 1) // cols
    fig = plt.figure(figsize=(6.2 * cols, 6.7 * rows), dpi=180)
    fig.patch.set_facecolor("#0B1120")

    # Skier body occupies x in [0.02..0.61], Handheld Front & Back occupy x in [0.63..0.98]
    motor_xy = [
        (0.245, 0.59, "Chest L", "#38BDF8"),     # chest_left
        (0.395, 0.59, "Chest R", "#A78BFA"),     # chest_right
        (0.125, 0.49, "L-Arm Up", "#34D399"),    # left_arm (elbow)
        (0.080, 0.36, "L-Arm Low", "#2DD4BF"),   # left_arm_2 (wrist)
        (0.555, 0.36, "R-Arm", "#FB7185"),       # right_arm (wrist)
    ]

    banner_palette = {
        "LEFT": "#0284C7",
        "RIGHT": "#7C3AED",
        "FASTER": "#10B981",
        "SLOWER": "#F59E0B",
        "STOP": "#EA580C",
        "E-STOP": "#DC2626",
        "FALL": "#DC2626",
        "CHECK": "#14B8A6",
        "IDLE": "#334155",
    }

    for p_idx, (cue_ref, t_sample) in enumerate(moments):
        r_i, c_i = divmod(p_idx, cols)
        left = (c_i + 0.05) / cols
        width = 0.90 / cols
        top_y = 1.0 - (r_i + 0.08) / rows
        cell_h = 0.86 / rows
        body_h = cell_h * 0.68
        wave_h = cell_h * 0.25

        ax_b = fig.add_axes([left, top_y - body_h, width, body_h])
        ax_w = fig.add_axes([left + 0.10 / cols, top_y - body_h - wave_h - 0.02 / rows, width - 0.11 / cols, wave_h])

        st = evaluate_haptics_at_ms(sdata, t_sample)
        ax_b.set_facecolor("#0F172A")
        ax_b.set_xlim(0, 1)
        ax_b.set_ylim(0, 1.05)
        ax_b.set_xticks([])
        ax_b.set_yticks([])
        for sp in ax_b.spines.values():
            sp.set_edgecolor("#1E293B")
            sp.set_linewidth(1.2)

        btxt = st["signal_banner"]
        bcol = "#334155"
        for k, col in banner_palette.items():
            if k in btxt:
                bcol = col
                if k in ("E-STOP", "FALL"):
                    break
        if st["disconnected"] or (st["unplugged_right_chest"] and sum(st["amp_pct"]) == 0):
            bcol = "#64748B"

        # 1. SIGNAL SENT BANNER ABOVE THE SKIER
        banner_box = mpatches.FancyBboxPatch(
            (0.03, 0.865), 0.94, 0.145,
            boxstyle="round,pad=0.015,rounding_size=0.032",
            facecolor=bcol, edgecolor="#F8FAFC", linewidth=1.3, alpha=0.94,
        )
        ax_b.add_patch(banner_box)
        arrow_txt = btxt
        if "LEFT" in btxt and "RIGHT" not in btxt:
            arrow_txt = f"<<<  {btxt}"
        elif "RIGHT" in btxt:
            arrow_txt = f"{btxt}  >>>"
        ax_b.text(0.50, 0.955, arrow_txt, ha="center", va="center", color="#FFFFFF", fontsize=10.8, fontweight="bold")
        ax_b.text(0.50, 0.895, st["sub_banner"][:62], ha="center", va="center", color="#E2E8F0", fontsize=7.4)

        wtime = cue_ref.get("wall_time", "")
        wt_short = wtime[11:22] if len(wtime) >= 22 else f"t={t_sample/1000.0:.2f}s"
        seg_lbl = cue_ref.get("segment") or f"S{sid}"
        ax_b.text(0.03, 0.82, f"SKIER (Guide POV) | {seg_lbl[:22]}", color="#94A3B8", fontsize=7.1, fontweight="bold")
        ax_b.text(0.60, 0.82, wt_short, ha="right", color="#CBD5E1", fontsize=7.1, family="monospace")
        ax_b.text(0.055, 0.74, "L", ha="center", color="#64748B", fontsize=8.0, fontweight="bold")
        ax_b.text(0.585, 0.74, "R", ha="center", color="#64748B", fontsize=8.0, fontweight="bold")

        # 2. SKIER SILHOUETTE (centered at x = 0.32)
        ax_b.plot([0.22, 0.265], [0.03, 0.16], color="#475569", lw=3.8, solid_capstyle="round")
        ax_b.plot([0.42, 0.375], [0.03, 0.16], color="#475569", lw=3.8, solid_capstyle="round")
        ax_b.plot([0.28, 0.25], [0.33, 0.08], color="#334155", lw=8.0, solid_capstyle="round")
        ax_b.plot([0.36, 0.39], [0.33, 0.08], color="#334155", lw=8.0, solid_capstyle="round")
        ax_b.plot([0.215, 0.125, 0.08], [0.64, 0.49, 0.35], color="#334155", lw=7.8, solid_capstyle="round")
        ax_b.plot([0.425, 0.515, 0.555], [0.64, 0.49, 0.35], color="#334155", lw=7.8, solid_capstyle="round")
        torso = mpatches.FancyBboxPatch(
            (0.215, 0.33), 0.21, 0.32,
            boxstyle="round,pad=0.008,rounding_size=0.04",
            facecolor="#1E293B", edgecolor="#475569", linewidth=1.3,
        )
        bib = mpatches.FancyBboxPatch(
            (0.232, 0.39), 0.176, 0.23,
            boxstyle="round,pad=0.004,rounding_size=0.025",
            facecolor="#EA580C", edgecolor="#FB923C", linewidth=1.0, alpha=0.30,
        )
        ax_b.add_patch(torso)
        ax_b.add_patch(bib)
        head = mpatches.Circle((0.32, 0.735), 0.050, facecolor="#EA580C", edgecolor="#FDBA74", lw=1.2, alpha=0.84)
        ax_b.add_patch(head)
        cu = mpatches.FancyBboxPatch(
            (0.19, 0.645), 0.044, 0.04,
            boxstyle="round,pad=0.003,rounding_size=0.008",
            facecolor="#0F172A", edgecolor="#94A3B8", lw=0.9,
        )
        ax_b.add_patch(cu)
        ax_b.text(0.212, 0.665, "CU", ha="center", va="center", color="#CBD5E1", fontsize=5.3, fontweight="bold")
        ax_b.plot([0.212, 0.245, 0.395], [0.645, 0.59, 0.59], color="#64748B", lw=0.9, ls=":", alpha=0.8)
        ax_b.plot([0.195, 0.125, 0.08], [0.645, 0.49, 0.36], color="#64748B", lw=0.9, ls=":", alpha=0.8)
        ax_b.plot([0.234, 0.43, 0.555], [0.66, 0.65, 0.36], color="#64748B", lw=0.9, ls=":", alpha=0.8)

        # 3. FIVE BUZZERS ON SKIER
        for m_idx, (mx, my, mlbl, mcol) in enumerate(motor_xy):
            amp = st["amp_pct"][m_idx]
            d_val = st["duty"][m_idx]
            is_unplug = (m_idx == 1) and st["unplugged_right_chest"]
            if amp > 0:
                scale = 0.4 + 0.6 * (amp / 100.0)
                for r_mult, r_alpha in ((0.072 * scale, 0.18), (0.048 * scale, 0.35)):
                    ring = mpatches.Circle((mx, my), r_mult, facecolor=mcol, edgecolor=mcol, lw=1.3, alpha=r_alpha)
                    ax_b.add_patch(ring)
                pod = mpatches.Circle((mx, my), 0.025, facecolor=mcol, edgecolor="#FFFFFF", lw=1.5, zorder=6)
                ax_b.add_patch(pod)
                ax_b.text(
                    mx, my - 0.055, f"{mlbl}\n{amp}% (d{d_val})",
                    ha="center", va="top", color="#F8FAFC", fontsize=6.3, fontweight="bold",
                    bbox={"boxstyle": "round,pad=0.15", "facecolor": "#0F172A", "edgecolor": mcol, "alpha": 0.92},
                    zorder=7,
                )
            elif is_unplug:
                pod = mpatches.Circle((mx, my), 0.023, facecolor="#1E293B", edgecolor="#EF4444", lw=1.4, ls="--", zorder=6)
                ax_b.add_patch(pod)
                ax_b.text(mx, my, "X", ha="center", va="center", color="#EF4444", fontsize=7.5, fontweight="bold", zorder=7)
                ax_b.text(mx, my - 0.052, f"{mlbl}\nUNPLUG", ha="center", va="top", color="#FCA5A5", fontsize=5.9, fontweight="bold")
            else:
                pod = mpatches.Circle((mx, my), 0.019, facecolor="#1E293B", edgecolor="#475569", lw=1.0, zorder=5)
                ax_b.add_patch(pod)
                ax_b.text(mx, my - 0.045, mlbl, ha="center", va="top", color="#64748B", fontsize=5.8)

        # 4. CONTROLLER FRONT & BACK LIGHTING UP WHAT WAS PRESSED
        _draw_controller_front_back_mpl(ax_b, st["controller"], st["engine_label"])

        # 5. 5-CHANNEL MOTOR WAVEFORM STRIP
        w0 = float(cue_ref.get("t0_ms", t_sample - 200.0)) - 120.0
        w1 = max(w0 + 900.0, min(float(cue_ref.get("t1_ms", t_sample + 500.0)) + 160.0, w0 + 2200.0))
        ts_grid = np.arange(w0, w1 + 1.0, 10.0)
        traces = np.zeros((len(ts_grid), 5), dtype=float)
        for ti, tv in enumerate(ts_grid):
            traces[ti] = evaluate_haptics_at_ms(sdata, float(tv))["amp_pct"]

        ax_w.set_facecolor("#0F172A")
        short_names = ["Chest L", "Chest R", "L-Arm Up", "L-Arm Low", "R-Arm"]
        for m_idx in range(5):
            y_base = (4 - m_idx) * 1.15
            col = motor_xy[m_idx][3]
            y_vals = y_base + 0.85 * (traces[:, m_idx] / 100.0)
            ax_w.fill_between((ts_grid - w0) / 1000.0, y_base, y_vals, color=col, alpha=0.28)
            ax_w.plot((ts_grid - w0) / 1000.0, y_vals, color=col, lw=1.3)
        ax_w.axvline((t_sample - w0) / 1000.0, color="#F8FAFC", lw=1.2, ls="--")
        ax_w.set_yticks([(4 - i) * 1.15 + 0.35 for i in range(5)])
        ax_w.set_yticklabels(short_names, fontsize=6.6, color="#CBD5E1")
        ax_w.set_xlim(0, (w1 - w0) / 1000.0)
        ax_w.set_ylim(-0.15, 5.75)
        ax_w.tick_params(axis="x", colors="#94A3B8", labelsize=6.8)
        ax_w.set_xlabel("Cue Waveform Window (s)  [dashed = body & controller snapshot]", fontsize=7.0, color="#94A3B8")
        for sp in ax_w.spines.values():
            sp.set_edgecolor("#1E293B")

    sup = f"{title_prefix} — " if title_prefix else ""
    fig.suptitle(
        f"{sup}Skier Body Buzzers, Sent Signals & Guide Handheld Front/Back Inputs (Session {sid}, fw={sdata['fw']})",
        color="#F8FAFC", fontsize=13.0, fontweight="bold", y=0.985,
    )
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, dpi=180, facecolor=fig.get_facecolor())
    plt.close(fig)
    return out_png


def probe_video_metadata(video_path: Path) -> dict[str, Any]:
    """Parse QuickTime / MP4 ISO-BMFF boxes (`moov`, `mvhd`, `meta`, `udta`) without external tools.

    Returns `{"duration_s": float | None, "creation_unix_s": float | None, "creation_iso": str | None}`.
    """
    out: dict[str, Any] = {"duration_s": None, "creation_unix_s": None, "creation_iso": None}
    if not video_path.is_file():
        return out
    qt_epoch_offset = 2082844800  # seconds between 1904-01-01 and 1970-01-01
    iso_re = re.compile(rb"(202\d-\d\d-\d\dT\d\d:\d\d:\d\d(?:[.,]\d+)?(?:Z|[+-]\d\d:?\d\d))")

    with video_path.open("rb") as f:
        f.seek(0, 2)
        file_sz = f.tell()

        def _walk(start: int, end: int, depth: int = 0) -> None:
            if depth > 6:
                return
            pos = start
            while pos + 8 <= end:
                f.seek(pos)
                hdr = f.read(16)
                if len(hdr) < 8:
                    break
                bsz, btype = struct.unpack(">I4s", hdr[:8])
                hlen = 8
                if bsz == 1:
                    if len(hdr) < 16:
                        break
                    bsz = struct.unpack(">Q", hdr[8:16])[0]
                    hlen = 16
                elif bsz == 0:
                    bsz = end - pos
                if bsz < hlen or pos + bsz > end:
                    break
                tname = btype.decode("latin1", errors="ignore")
                if tname in ("moov", "udta", "trak", "mdia"):
                    _walk(pos + hlen, pos + bsz, depth + 1)
                elif tname == "meta":
                    # QuickTime `meta` has no 4-byte version header; ISO-BMFF `meta` has 4 zero bytes.
                    f.seek(pos + hlen)
                    peek = f.read(8)
                    extra = 4 if (len(peek) >= 4 and peek[:4] == b"\x00\x00\x00\x00") else 0
                    _walk(pos + hlen + extra, pos + bsz, depth + 1)
                    if out["creation_iso"] is None and bsz - hlen <= 262144:
                        f.seek(pos + hlen)
                        m = iso_re.search(f.read(bsz - hlen))
                        if m:
                            out["creation_iso"] = m.group(1).decode("ascii")
                elif tname == "mvhd" and out["duration_s"] is None:
                    f.seek(pos + hlen)
                    buf = f.read(min(128, bsz - hlen))
                    if buf:
                        ver = buf[0]
                        ctime = scale = dur = 0
                        if ver == 0 and len(buf) >= 20:
                            ctime, _, scale, dur = struct.unpack(">IIII", buf[4:20])
                        elif ver == 1 and len(buf) >= 32:
                            ctime, _, scale, dur = struct.unpack(">QQIQ", buf[4:32])
                        if scale > 0:
                            out["duration_s"] = float(dur) / float(scale)
                        if ctime > qt_epoch_offset and out["creation_unix_s"] is None:
                            out["creation_unix_s"] = float(ctime - qt_epoch_offset)
                elif tname == "ilst" and out["creation_iso"] is None and bsz - hlen <= 262144:
                    f.seek(pos + hlen)
                    m = iso_re.search(f.read(bsz - hlen))
                    if m:
                        out["creation_iso"] = m.group(1).decode("ascii")
                pos += bsz

        _walk(0, file_sz, 0)

    if out["creation_iso"]:
        iso_s = str(out["creation_iso"]).replace(",", ".")
        if re.search(r"[+-]\d{4}$", iso_s):
            iso_s = iso_s[:-2] + ":" + iso_s[-2:]
        try:
            out["creation_unix_s"] = dt.datetime.fromisoformat(iso_s).timestamp()
        except ValueError:
            pass
    return out


def _banner_colors_for_state(st: dict[str, Any]) -> tuple[str, str]:
    """Return `(fill_hex_no_hash, border_hex_no_hash)` matching `render_snapshot_png`."""
    btxt = st["signal_banner"]
    if st["disconnected"] or (st["unplugged_right_chest"] and sum(st["amp_pct"]) == 0):
        return ("475569", "94A3B8")
    if "E-STOP" in btxt or "FALL" in btxt or "LINK LOST" in btxt:
        return ("DC2626", "FCA5A5")
    if "LEFT" in btxt and "RIGHT" not in btxt:
        return ("0284C7", "38BDF8")
    if "RIGHT" in btxt:
        return ("7C3AED", "C084FC")
    if "FASTER" in btxt:
        return ("059669", "34D399")
    if "SLOWER" in btxt:
        return ("D97706", "FBBF24")
    if "STOP" in btxt:
        return ("EA580C", "FDBA74")
    if "CHECK" in btxt:
        return ("0D9488", "2DD4BF")
    return ("1E293B", "475569")


def _clean_tsv_field(s: str) -> str:
    return (s or "").replace("\t", " ").replace("\n", " ").replace("\r", " ").strip()


def build_movie_frames_tsv(
    session_data: dict[str, Any],
    tsv_path: Path,
    *,
    start_ms: float,
    end_ms: float,
    sample_hz: float = 60.0,
    lead_s: float = 2.5,
    video_t0_ts_ms: float | None = None,
    front_pov: bool = False,
) -> int:
    """Pre-evaluate `evaluate_haptics_at_ms()` across `[start_ms - lead_s .. end_ms + lead_s]` at `sample_hz`
    into a compact 25-column TSV file consumed by `_macos_haptic_movie.m`. Returns `lead_frames`.
    """
    lead_frames = max(1, int(round(lead_s * sample_hz)))
    active_dur_s = max(0.0, (end_ms - start_ms) / 1000.0)
    active_steps = max(1, int(round(active_dur_s * sample_hz)) + 1)
    total_rows = active_steps + 2 * lead_frames

    ts0_unix = session_data.get("session_ts0_unix_s")
    tz = dt.timezone(dt.timedelta(hours=-7))
    state_code = {"off": 0, "pressed": 1, "latched": 2}

    lines: list[str] = []
    ringdown_amp = [0.0, 0.0, 0.0, 0.0, 0.0]
    dt_ms = 1000.0 / sample_hz
    decay = math.exp(-dt_ms / 55.0)  # ~55 ms LRA mechanical ring-down prevents 30 fps beat aliasing on 25 ms taps

    for i in range(total_rows):
        rel_step = i - lead_frames
        t_ms = start_ms + (rel_step / sample_hz) * 1000.0
        st = evaluate_haptics_at_ms(session_data, t_ms)
        # Sub-sample +-6 ms inside the 16.7 ms window so 25 ms RABBIT2 taps never fall between samples
        st_m = evaluate_haptics_at_ms(session_data, t_ms - 6.0)
        st_p = evaluate_haptics_at_ms(session_data, t_ms + 6.0)
        ctrl = st["controller"]

        vis_amp = [0, 0, 0, 0, 0]
        has_active = bool(st["active_cues"]) and not st["disconnected"]
        for m in range(5):
            peak_inst = max(st["amp_pct"][m], st_m["amp_pct"][m], st_p["amp_pct"][m])
            if not has_active:
                ringdown_amp[m] = 0.0
            else:
                ringdown_amp[m] = max(float(peak_inst), ringdown_amp[m] * decay)
                if ringdown_amp[m] < 8.0:
                    ringdown_amp[m] = 0.0
            vis_amp[m] = int(round(ringdown_amp[m]))

        flags = 0
        if st["disconnected"]:
            flags |= 1
        if st["unplugged_right_chest"]:
            flags |= 2
        if st["repurposed_right"]:
            flags |= 4
        if ctrl["stick_pushed"]:
            flags |= 8
        if ctrl["both_back_estop"]:
            flags |= 16
        if ctrl["stick_fault"]:
            flags |= 32

        fill_hex, border_hex = _banner_colors_for_state(st)
        btxt = st["signal_banner"]
        if "LEFT" in btxt and "RIGHT" not in btxt:
            btxt = f"{btxt}  >>>" if front_pov else f"<<<  {btxt}"
        elif "RIGHT" in btxt:
            btxt = f"<<<  {btxt}" if front_pov else f"{btxt}  >>>"

        sub_parts: list[str] = [st["sub_banner"]] if st["sub_banner"] else []
        act_cues = st["active_cues"]
        if act_cues:
            c0 = act_cues[0]
            if c0.get("segment"):
                sub_parts.append(str(c0["segment"]))
            if c0.get("speed_mps"):
                try:
                    sub_parts.append(f"{float(c0['speed_mps']):.1f} m/s")
                except ValueError:
                    pass
        sub_txt = "  |  ".join(p for p in sub_parts if p) or "Ready"

        pressed_txt = " + ".join(ctrl["pressed_labels"]) if ctrl["pressed_labels"] else "None"

        time_bits: list[str] = []
        if ts0_unix is not None:
            ep = float(ts0_unix) + t_ms / 1000.0
            time_bits.append(dt.datetime.fromtimestamp(ep, tz=tz).strftime("%H:%M:%S.%f")[:-5])
        else:
            time_bits.append(f"t={t_ms / 1000.0:.1f}s")
        if video_t0_ts_ms is not None:
            vid_s = (t_ms - video_t0_ts_ms) / 1000.0
            if vid_s >= -0.05:
                time_bits.append(f"vid {max(0.0, vid_s):.1f}s")
        time_bits.append(f"S{session_data['session_id']}")
        time_txt = "  |  ".join(time_bits)

        d = st["duty"]
        a = vis_amp
        row_cols = [
            f"{t_ms:.1f}",
            str(d[0]), str(d[1]), str(d[2]), str(d[3]), str(d[4]),
            str(a[0]), str(a[1]), str(a[2]), str(a[3]), str(a[4]),
            str(flags),
            f"{float(ctrl['stick_x']):.3f}",
            f"{float(ctrl['stick_y']):.3f}",
            str(state_code.get(ctrl["stick_click"], 0)),
            str(state_code.get(ctrl["front_m5"], 0)),
            str(state_code.get(ctrl["back_top_blue"], 0)),
            str(state_code.get(ctrl["back_bot_red"], 0)),
            fill_hex,
            border_hex,
            _clean_tsv_field(btxt),
            _clean_tsv_field(sub_txt),
            _clean_tsv_field(st["engine_label"]),
            _clean_tsv_field(pressed_txt),
            _clean_tsv_field(time_txt),
        ]
        lines.append("\t".join(row_cols))

    tsv_path.parent.mkdir(parents=True, exist_ok=True)
    tsv_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return lead_frames


def ensure_macos_movie_tool() -> Path:
    """Compile `data/_macos_haptic_movie.m` with `/usr/bin/clang` if missing or out of date."""
    src_p = Path(__file__).resolve().parent / "_macos_haptic_movie.m"
    bin_p = Path(tempfile.gettempdir()) / "ski_haptic_movie_tool"
    if not src_p.is_file():
        raise FileNotFoundError(f"Missing Objective-C renderer source: {src_p}")
    need_build = (not bin_p.is_file()) or (src_p.stat().st_mtime > bin_p.stat().st_mtime)
    if need_build:
        cmd = [
            "/usr/bin/clang",
            "-O2",
            "-Wno-deprecated-declarations",
            "-fobjc-arc",
            str(src_p),
            "-o",
            str(bin_p),
            "-framework", "Foundation",
            "-framework", "AVFoundation",
            "-framework", "CoreMedia",
            "-framework", "CoreVideo",
            "-framework", "CoreGraphics",
            "-framework", "CoreText",
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            raise RuntimeError(f"Failed to compile {src_p}:\n{res.stderr}")
    return bin_p


def _default_movie_window_ms(session_data: dict[str, Any], max_default_s: float = 20.0) -> tuple[float, float]:
    """Choose a sensible default `[start_ms, end_ms]` window when rendering a standalone movie."""
    cues = session_data.get("cues", [])
    max_ts = float(session_data.get("max_ts_ms") or 10000.0)
    if not cues:
        return (0.0, min(max_ts, max_default_s * 1000.0))
    run_cues = [c for c in cues if c.get("category") == "run" and c.get("conn", True)]
    first_c = run_cues[0] if run_cues else cues[0]
    t0 = max(0.0, float(first_c["t0_ms"]) - 1000.0)
    t1 = min(max_ts, t0 + max_default_s * 1000.0)
    if t1 <= t0 + 500.0:
        t1 = t0 + 5000.0
    return (t0, t1)


def resolve_video_t0_ts_ms(
    session_data: dict[str, Any],
    video_path: Path,
    out_dir: Path,
    explicit_t0_ms: int | None = None,
) -> tuple[float, str]:
    """Determine `session ts_ms` corresponding to `video t = 0.000 s`.

    Priority:
      1. Explicit `--video-t0-ms`
      2. Canonical per-clip sync table (`video_sync.py` + `video_sync_overrides.json` for Dec 26 Session 83,
         plus `IMG_9777.MOV` button-press calibration on Dec 24 Session 58)
      3. QuickTime `creationdate` / `mvhd` UTC epoch minus aligned `session_ts0_unix_s`
         (with audio-calibrated `+3.261 s` GoPro `mvhd` offset on Dec 26 Session 83)
    """
    if explicit_t0_ms is not None:
        return (float(explicit_t0_ms), "explicit --video-t0-ms")
    if video_path.name == "IMG_9777.MOV" and "2026-12-24_180129" in out_dir.name and session_data["session_id"] == "58":
        return (14765210.0, "calibrated Dec 24 button-press sync (+-15 ms)")
    if "2026-12-26_165248" in out_dir.name and session_data["session_id"] == "83":
        import video_sync as vs
        stem = video_path.stem.upper()
        if stem in vs.CLIPS:
            info = vs.clip_info(stem)
            t0_ms = float(info["t0_ts_ms"]) + float(info["offset_ms"])
            off_note = f" + override {info['offset_ms']:+.0f} ms" if info["offset_ms"] else ""
            return (t0_ms, f"video_sync.py ({info['basis']}{off_note})")

    meta = probe_video_metadata(video_path)
    v_unix = meta.get("creation_unix_s")
    s_ts0 = session_data.get("session_ts0_unix_s")
    if v_unix is not None and s_ts0 is not None:
        c_iso = str(meta.get("creation_iso") or "")
        is_dec26_gopro = (
            "2026-12-26_165248" in out_dir.name
            and session_data["session_id"] == "83"
            and video_path.name.upper().startswith(("GX", "GL"))
            and not c_iso
        )
        if is_dec26_gopro:
            # Audio cross-correlated GoPro mvhd-to-IMG_9786 clock offset (+3.261 s, data/audio_sync.py:
            # GX010005 vs IMG_9786 across six 20 s windows over 300 s, spread 4.6 ms).
            t0_ms = (float(v_unix) + 3.261 - float(s_ts0)) * 1000.0
            src = "GoPro mvhd + audio-calibrated +3.261s GoPro-to-IMG_9786 clock offset"
            return (t0_ms, src)
        # Apple QuickTime `com.apple.quicktime.creationdate` truncates sub-second capture start to integer
        # seconds (`YYYY-MM-DDTHH:MM:SS-0700`); add +0.45 s midpoint when no fractional seconds are present.
        subsec_adj = 0.45 if (c_iso and "." not in c_iso and "," not in c_iso) else 0.0
        t0_ms = (float(v_unix) + subsec_adj - float(s_ts0)) * 1000.0
        src = f"QuickTime metadata ({c_iso or 'mvhd'}) vs aligned session ts0"
        return (t0_ms, src)

    raise ValueError(
        f"Cannot auto-align {video_path.name}: session {session_data['session_id']} has no aligned Unix timestamps. "
        f"Run `python3 data/align_slopes.py` first or pass `--video-t0-ms <MS>`."
    )


def render_haptic_movie(
    extracted: dict[str, Any],
    out_movie: Path,
    *,
    out_dir: Path,
    session_id: str | None = None,
    start_ms: float | None = None,
    end_ms: float | None = None,
    duration_s: float | None = None,
    fps: float = 30.0,
    width: int = 1280,
    height: int = 720,
    transparent: bool = False,
    front_pov: bool = False,
    overlay_video: Path | None = None,
    video_t0_ts_ms: int | None = None,
    overlay_pos: str = "bottom-right",
    overlay_scale: float = 0.42,
    max_dim: int = 1920,
    trim_start_s: float = 0.0,
    trim_duration_s: float = -1.0,
    sample_hz: float = 60.0,
) -> Path:
    """Render either a standalone `.mp4` / ProRes-4444 alpha `.mov` haptic animation or composite the
    live Skier Body + Signal Banner + Front/Back Handheld HUD directly onto `overlay_video`.
    """
    sid = str(session_id or extracted["default_session_id"])
    sdata = next((s for s in extracted["sessions"] if s["session_id"] == sid), None)
    if sdata is None:
        raise ValueError(f"Session {sid} not found in log")

    tool_bin = ensure_macos_movie_tool()
    out_movie.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="ski_haptic_movie_") as tmp_d:
        tsv_p = Path(tmp_d) / "frames.tsv"

        if overlay_video is not None:
            if not overlay_video.is_file():
                raise FileNotFoundError(f"Overlay input video not found: {overlay_video}")
            t0_ms, sync_src = resolve_video_t0_ts_ms(sdata, overlay_video, out_dir, video_t0_ts_ms)
            meta = probe_video_metadata(overlay_video)
            vid_dur = float(meta.get("duration_s") or 60.0)
            t_start_s = max(0.0, float(trim_start_s))
            eff_dur_s = (
                min(float(trim_duration_s), max(0.1, vid_dur - t_start_s))
                if trim_duration_s > 0.0
                else max(0.1, vid_dur - t_start_s)
            )
            win_t0_ms = t0_ms + t_start_s * 1000.0
            win_t1_ms = win_t0_ms + eff_dur_s * 1000.0 + 250.0

            lead_frames = build_movie_frames_tsv(
                sdata,
                tsv_p,
                start_ms=win_t0_ms,
                end_ms=win_t1_ms,
                sample_hz=sample_hz,
                video_t0_ts_ms=t0_ms,
                front_pov=front_pov,
            )
            print(
                f"Compositing HUD overlay onto {overlay_video.name} "
                f"(video t={t_start_s:.1f}..{t_start_s + eff_dur_s:.1f}s <-> ts_ms={win_t0_ms:.0f}..{win_t1_ms - 250:.0f}, "
                f"sync: {sync_src}, pos={overlay_pos})"
            )
            cmd = [
                str(tool_bin),
                "--mode", "overlay",
                "--frames-tsv", str(tsv_p),
                "--input-video", str(overlay_video),
                "--out", str(out_movie),
                "--sample-hz", f"{sample_hz:.3f}",
                "--lead-frames", str(lead_frames),
                "--trim-start-s", f"{t_start_s:.4f}",
                "--trim-duration-s", f"{trim_duration_s:.4f}",
                "--overlay-pos", overlay_pos,
                "--overlay-scale", f"{overlay_scale:.3f}",
                "--max-dim", str(int(max_dim)),
                "--front-pov", "1" if front_pov else "0",
            ]
        else:
            def_t0, def_t1 = _default_movie_window_ms(sdata)
            w_t0 = float(start_ms) if start_ms is not None else def_t0
            if end_ms is not None:
                w_t1 = float(end_ms)
            elif duration_s is not None:
                w_t1 = w_t0 + float(duration_s) * 1000.0
            else:
                w_t1 = def_t1
            if w_t1 <= w_t0:
                raise ValueError(f"Invalid movie window: start_ms={w_t0} >= end_ms={w_t1}")

            lead_frames = build_movie_frames_tsv(
                sdata,
                tsv_p,
                start_ms=w_t0,
                end_ms=w_t1,
                sample_hz=sample_hz,
                video_t0_ts_ms=float(video_t0_ts_ms) if video_t0_ts_ms is not None else None,
                front_pov=front_pov,
            )
            codec_lbl = "ProRes 4444 + Alpha" if transparent else "H.264"
            print(
                f"Rendering standalone haptic movie ({codec_lbl}, {width}x{height} @ {fps:.1f} fps, "
                f"ts_ms={w_t0:.0f}..{w_t1:.0f} [{(w_t1 - w_t0)/1000.0:.1f}s])"
            )
            cmd = [
                str(tool_bin),
                "--mode", "standalone",
                "--frames-tsv", str(tsv_p),
                "--out", str(out_movie),
                "--fps", f"{fps:.3f}",
                "--sample-hz", f"{sample_hz:.3f}",
                "--lead-frames", str(lead_frames),
                "--width", str(int(width)),
                "--height", str(int(height)),
                "--transparent", "1" if transparent else "0",
                "--front-pov", "1" if front_pov else "0",
            ]

        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            raise RuntimeError(
                f"Haptic movie encode failed (exit {res.returncode}):\n{res.stderr.strip()}"
            )
    return out_movie


def render_interactive_html(
    extracted: dict[str, Any],
    out_html: Path,
    *,
    source_label: str = "",
    video_rel_path: str | None = None,
    video_session_id: str | None = None,
    video_t0_ts_ms: int | None = None,
) -> Path:
    """Write a self-contained, offline interactive HTML5 Skier Body + Signal Banner + Front/Back Handheld visualizer."""
    payload = {
        "source": source_label,
        "default_session_id": extracted["default_session_id"],
        "video": (
            {
                "src": video_rel_path,
                "session_id": str(video_session_id or extracted["default_session_id"]),
                "t0_ts_ms": int(video_t0_ts_ms or 0),
            }
            if video_rel_path
            else None
        ),
        "sessions": extracted["sessions"],
    }
    json_blob = json.dumps(payload, separators=(",", ":"))

    html = _HTML_TEMPLATE.replace("__LOG_PAYLOAD_JSON__", json_blob).replace(
        "__PAGE_TITLE__", f"Skier Haptic & Controller Visualizer — {source_label}"
    )
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(html, encoding="utf-8")
    return out_html


_HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>__PAGE_TITLE__</title>
<style>
  :root {
    --bg: #0b1120;
    --panel: #111827;
    --panel2: #1e293b;
    --border: #334155;
    --text: #f8fafc;
    --muted: #94a3b8;
    --cl: #38bdf8;
    --cr: #a78bfa;
    --la1: #34d399;
    --la2: #2dd4bf;
    --ra: #fb7185;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: var(--bg); color: var(--text);
  }
  header {
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
    gap: 10px; padding: 10px 16px; background: var(--panel); border-bottom: 1px solid var(--border);
  }
  header h1 { margin: 0; font-size: 16px; font-weight: 700; letter-spacing: 0.2px; }
  .toolbar { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; font-size: 12.5px; }
  select, button, input[type="number"] {
    background: var(--panel2); color: var(--text); border: 1px solid var(--border);
    border-radius: 6px; padding: 5px 9px; font-size: 12.5px; cursor: pointer;
  }
  button:hover, select:hover { border-color: #64748b; }
  button.primary { background: #2563eb; border-color: #3b82f6; font-weight: 600; }
  .layout {
    display: grid; grid-template-columns: minmax(460px, 1.38fr) minmax(300px, 0.92fr);
    gap: 12px; padding: 12px 16px; max-width: 1620px; margin: 0 auto;
  }
  @media (max-width: 1020px) { .layout { grid-template-columns: 1fr; } }
  .card {
    background: var(--panel); border: 1px solid var(--border); border-radius: 12px;
    padding: 12px; display: flex; flex-direction: column; gap: 10px;
  }
  .signal-banner {
    border-radius: 10px; padding: 10px 14px; text-align: center;
    background: #1e293b; border: 2px solid #475569; transition: background 0.08s, border-color 0.08s;
    min-height: 68px; display: flex; flex-direction: column; justify-content: center;
  }
  .signal-main { font-size: 22px; font-weight: 800; letter-spacing: 0.6px; line-height: 1.15; }
  .signal-sub { font-size: 12.5px; color: #e2e8f0; margin-top: 3px; opacity: 0.92; }
  .stage-row {
    display: grid; grid-template-columns: 1fr 242px; gap: 10px; align-items: stretch;
  }
  @media (max-width: 680px) { .stage-row { grid-template-columns: 1fr; } }
  .skier-wrap {
    background: #0f172a; border: 1px solid #1e293b; border-radius: 10px;
    position: relative; display: flex; align-items: center; justify-content: center;
    min-height: 395px;
  }
  .pov-badge {
    position: absolute; top: 8px; left: 10px; font-size: 11px; color: var(--muted);
    background: rgba(15,23,42,0.85); padding: 3px 7px; border-radius: 5px; border: 1px solid #1e293b;
  }
  .time-badge {
    position: absolute; top: 8px; right: 10px; font-size: 11.5px; font-family: ui-monospace, monospace;
    color: #e2e8f0; background: rgba(15,23,42,0.85); padding: 3px 7px; border-radius: 5px; border: 1px solid #1e293b;
  }
  .hud-col {
    display: flex; flex-direction: column; gap: 8px; justify-content: space-between;
  }
  .mini-card {
    background: #0f172a; border: 1px solid #1e293b; border-radius: 9px; padding: 8px; font-size: 11.5px;
  }
  .mini-title { font-weight: 700; color: var(--muted); margin-bottom: 5px; font-size: 11px; text-transform: uppercase; display:flex; justify-content:space-between; }
  .meter-row { display: flex; flex-direction: column; gap: 5px; }
  .meter { display: grid; grid-template-columns: 62px 1fr 34px; align-items: center; gap: 5px; font-size: 11px; }
  .bar-bg { height: 8px; background: #1e293b; border-radius: 4px; overflow: hidden; }
  .bar-fill { height: 100%; width: 0%; transition: width 0.04s linear; }
  .transport {
    display: flex; flex-wrap: wrap; gap: 8px; align-items: center; padding-top: 2px;
  }
  input[type="range"] { flex: 1; min-width: 160px; accent-color: #3b82f6; }
  canvas#waveCanvas {
    width: 100%; height: 145px; background: #0f172a; border: 1px solid #1e293b; border-radius: 8px; cursor: pointer;
  }
  .right-col { display: flex; flex-direction: column; gap: 12px; }
  .video-box { display: none; flex-direction: column; gap: 6px; }
  .video-box.active { display: flex; }
  video { width: 100%; max-height: 290px; background: #000; border-radius: 8px; }
  .cue-list {
    max-height: 520px; overflow-y: auto; display: flex; flex-direction: column; gap: 4px;
    padding-right: 4px;
  }
  .cue-item {
    display: grid; grid-template-columns: 68px 1fr auto; gap: 8px; align-items: center;
    padding: 6px 9px; border-radius: 7px; background: #0f172a; border: 1px solid #1e293b;
    font-size: 12px; cursor: pointer;
  }
  .cue-item:hover { border-color: #475569; }
  .cue-item.current { border-color: #3b82f6; background: #172554; }
  .pill {
    font-size: 10.5px; font-weight: 700; padding: 2px 6px; border-radius: 4px;
    background: #1e293b; color: #e2e8f0;
  }
</style>
</head>
<body>
<header>
  <h1>Skier Body Buzzer, Sent Signal &amp; Guide Handheld Visualizer</h1>
  <div class="toolbar">
    <label>Session: <select id="sessionSel"></select></label>
    <label>Segment: <select id="segSel"><option value="ALL">All Segments</option></select></label>
    <button id="povBtn" title="Flip Left/Right between Guide POV (behind skier) and Front Mirror POV">POV: Guide (Behind)</button>
    <label style="display:flex;align-items:center;gap:4px;">
      <input type="checkbox" id="skipIdleChk" checked /> Auto-skip idle &gt;2.5s
    </label>
    <label>Video: <input type="file" id="videoFileIn" accept="video/*" style="font-size:11px;max-width:175px;" /></label>
  </div>
</header>

<div class="layout">
  <div class="card">
    <!-- SIGNAL SENT BANNER ABOVE THE SKIER -->
    <div class="signal-banner" id="sigBanner">
      <div class="signal-main" id="sigMain">IDLE</div>
      <div class="signal-sub" id="sigSub">Press Play or click any command on the right</div>
    </div>

    <div class="stage-row">
      <div class="skier-wrap">
        <div class="pov-badge" id="povBadge">Guide POV (Behind Skier): Left = Skier's Left</div>
        <div class="time-badge" id="timeBadge">t = 0.00 s</div>

        <svg id="skierSvg" viewBox="0 0 400 420" width="100%" height="388" style="max-width:410px;">
          <text id="lblSideL" x="34" y="80" fill="#64748b" font-size="11" font-weight="700" text-anchor="middle">SKIER'S LEFT</text>
          <text id="lblSideR" x="366" y="80" fill="#64748b" font-size="11" font-weight="700" text-anchor="middle">SKIER'S RIGHT</text>

          <g id="bodyGroup">
            <line x1="145" y1="406" x2="165" y2="352" stroke="#475569" stroke-width="8" stroke-linecap="round"/>
            <line x1="255" y1="406" x2="235" y2="352" stroke="#475569" stroke-width="8" stroke-linecap="round"/>
            <line x1="175" y1="275" x2="158" y2="380" stroke="#334155" stroke-width="22" stroke-linecap="round"/>
            <line x1="225" y1="275" x2="242" y2="380" stroke="#334155" stroke-width="22" stroke-linecap="round"/>
            <polyline points="142,140 92,202 64,262" fill="none" stroke="#334155" stroke-width="20" stroke-linecap="round" stroke-linejoin="round"/>
            <polyline points="258,140 308,202 336,262" fill="none" stroke="#334155" stroke-width="20" stroke-linecap="round" stroke-linejoin="round"/>
            <rect x="140" y="128" width="120" height="152" rx="22" fill="#1e293b" stroke="#475569" stroke-width="2.5"/>
            <rect x="150" y="142" width="100" height="114" rx="12" fill="#ea580c" fill-opacity="0.28" stroke="#fb923c" stroke-width="1.5"/>
            <text x="200" y="218" fill="#fdba74" fill-opacity="0.55" font-size="11" font-weight="800" text-anchor="middle">BLIND SKIER</text>
            <circle cx="200" cy="92" r="26" fill="#ea580c" fill-opacity="0.85" stroke="#fdba74" stroke-width="2"/>
            <rect x="128" y="120" width="26" height="20" rx="4" fill="#0f172a" stroke="#94a3b8" stroke-width="1.5"/>
            <text x="141" y="134" fill="#cbd5e1" font-size="9" font-weight="700" text-anchor="middle">CU</text>
            <polyline points="141,140 162,166 238,166" fill="none" stroke="#64748b" stroke-width="1.5" stroke-dasharray="3,3"/>
            <polyline points="130,136 92,202 64,255" fill="none" stroke="#64748b" stroke-width="1.5" stroke-dasharray="3,3"/>
            <polyline points="154,130 262,134 336,255" fill="none" stroke="#64748b" stroke-width="1.5" stroke-dasharray="3,3"/>

            <g id="m0" transform="translate(162,166)">
              <circle class="r2" r="12" fill="#38bdf8" fill-opacity="0" stroke="#38bdf8" stroke-opacity="0" stroke-width="2"/>
              <circle class="r1" r="12" fill="#38bdf8" fill-opacity="0" stroke="#38bdf8" stroke-opacity="0" stroke-width="2"/>
              <circle class="pod" r="11" fill="#1e293b" stroke="#475569" stroke-width="2"/>
              <text class="plbl" y="25" fill="#94a3b8" font-size="10" font-weight="700" text-anchor="middle">Chest L</text>
            </g>
            <g id="m1" transform="translate(238,166)">
              <circle class="r2" r="12" fill="#a78bfa" fill-opacity="0" stroke="#a78bfa" stroke-opacity="0" stroke-width="2"/>
              <circle class="r1" r="12" fill="#a78bfa" fill-opacity="0" stroke="#a78bfa" stroke-opacity="0" stroke-width="2"/>
              <circle class="pod" r="11" fill="#1e293b" stroke="#475569" stroke-width="2"/>
              <text class="plbl" y="25" fill="#94a3b8" font-size="10" font-weight="700" text-anchor="middle">Chest R</text>
            </g>
            <g id="m2" transform="translate(92,202)">
              <circle class="r2" r="12" fill="#34d399" fill-opacity="0" stroke="#34d399" stroke-opacity="0" stroke-width="2"/>
              <circle class="r1" r="12" fill="#34d399" fill-opacity="0" stroke="#34d399" stroke-opacity="0" stroke-width="2"/>
              <circle class="pod" r="11" fill="#1e293b" stroke="#475569" stroke-width="2"/>
              <text class="plbl" y="-16" fill="#94a3b8" font-size="10" font-weight="700" text-anchor="middle">L-Arm Up</text>
            </g>
            <g id="m3" transform="translate(64,255)">
              <circle class="r2" r="12" fill="#2dd4bf" fill-opacity="0" stroke="#2dd4bf" stroke-opacity="0" stroke-width="2"/>
              <circle class="r1" r="12" fill="#2dd4bf" fill-opacity="0" stroke="#2dd4bf" stroke-opacity="0" stroke-width="2"/>
              <circle class="pod" r="11" fill="#1e293b" stroke="#475569" stroke-width="2"/>
              <text class="plbl" y="25" fill="#94a3b8" font-size="10" font-weight="700" text-anchor="middle">L-Arm Low</text>
            </g>
            <g id="m4" transform="translate(336,255)">
              <circle class="r2" r="12" fill="#fb7185" fill-opacity="0" stroke="#fb7185" stroke-opacity="0" stroke-width="2"/>
              <circle class="r1" r="12" fill="#fb7185" fill-opacity="0" stroke="#fb7185" stroke-opacity="0" stroke-width="2"/>
              <circle class="pod" r="11" fill="#1e293b" stroke="#475569" stroke-width="2"/>
              <text class="plbl" y="25" fill="#94a3b8" font-size="10" font-weight="700" text-anchor="middle">R-Arm</text>
            </g>
          </g>
        </svg>
      </div>

      <div class="hud-col">
        <!-- GUIDE HANDHELD FRONT & BACK (LIGHTS UP WHAT WAS PRESSED!) -->
        <div class="mini-card">
          <div class="mini-title">
            <span>Guide Handheld</span>
            <span style="color:#fb923c;font-size:10px;">Front &amp; Back</span>
          </div>
          <svg viewBox="0 0 220 205" width="100%" height="186">
            <!-- FRONT SHELL (Thumb Side: Stick + Stick Click + Screen + Front M5) -->
            <text x="54" y="13" fill="#94a3b8" font-size="10" font-weight="700" text-anchor="middle">FRONT (Thumb)</text>
            <rect x="14" y="20" width="80" height="164" rx="16" fill="#431407" stroke="#ea580c" stroke-width="2"/>
            <!-- Joystick Well -->
            <circle id="joyWell" cx="54" cy="56" r="26" fill="#0f172a" stroke="#9a3412" stroke-width="2"/>
            <circle cx="54" cy="56" r="6" fill="none" stroke="#475569" stroke-dasharray="2,2"/>
            <line x1="30" y1="56" x2="78" y2="56" stroke="#1e293b"/>
            <line x1="54" y1="32" x2="54" y2="80" stroke="#1e293b"/>
            <!-- Joystick Cap + Stick-Click Halo -->
            <circle id="stickGlow" cx="54" cy="56" r="14" fill="#38bdf8" fill-opacity="0"/>
            <circle id="stickClickRing" cx="54" cy="56" r="13" fill="none" stroke="#facc15" stroke-width="2.5" stroke-opacity="0"/>
            <circle id="stickDot" cx="54" cy="56" r="9" fill="#f97316" stroke="#ffffff" stroke-width="1.5"/>
            <!-- M5StickS3 Screen -->
            <rect x="27" y="90" width="54" height="44" rx="5" fill="#020617" stroke="#334155" stroke-width="1.2"/>
            <text id="scrLbl" x="54" y="115" fill="#38bdf8" font-size="8.5" font-weight="700" text-anchor="middle">IDLE</text>
            <!-- Front M5 Button (BtnA) -->
            <rect id="frontM5Glow" x="23" y="140" width="62" height="36" rx="9" fill="#fb923c" fill-opacity="0"/>
            <rect id="frontM5Btn" x="27" y="144" width="54" height="28" rx="7" fill="#1e293b" stroke="#64748b" stroke-width="1.5"/>
            <text id="frontM5Txt" x="54" y="161" fill="#94a3b8" font-size="9" font-weight="700" text-anchor="middle">M5 / STOP</text>

            <!-- BACK SHELL (Finger Triggers: Top Blue FASTER + Bottom Red SLOWER) -->
            <text x="166" y="13" fill="#94a3b8" font-size="10" font-weight="700" text-anchor="middle">BACK (Fingers)</text>
            <rect x="126" y="20" width="80" height="164" rx="16" fill="#431407" stroke="#ea580c" stroke-width="2"/>
            <!-- Both-Back Dual Squeeze E-Stop Halo -->
            <rect id="bothBackHalo" x="131" y="31" width="70" height="142" rx="12" fill="#ef4444" fill-opacity="0" stroke="#fca5a5" stroke-width="2" stroke-opacity="0"/>
            <!-- Back Top Paddle (Blue = FASTER) -->
            <rect id="backTopGlow" x="134" y="34" width="64" height="64" rx="10" fill="#38bdf8" fill-opacity="0"/>
            <rect id="backTopBtn" x="138" y="38" width="56" height="56" rx="8" fill="#1e293b" stroke="#38bdf8" stroke-width="1.5"/>
            <text id="backTopTxt" x="166" y="64" fill="#7dd3fc" font-size="9.5" font-weight="800" text-anchor="middle">TOP (BLUE)</text>
            <text x="166" y="77" fill="#bae6fd" font-size="8.5" font-weight="600" text-anchor="middle">FASTER</text>
            <!-- Back Bottom Paddle (Red = SLOWER) -->
            <rect id="backBotGlow" x="134" y="106" width="64" height="64" rx="10" fill="#ef4444" fill-opacity="0"/>
            <rect id="backBotBtn" x="138" y="110" width="56" height="56" rx="8" fill="#1e293b" stroke="#fb7185" stroke-width="1.5"/>
            <text id="backBotTxt" x="166" y="136" fill="#fda4af" font-size="9.5" font-weight="800" text-anchor="middle">BOT (RED)</text>
            <text x="166" y="149" fill="#fecdd3" font-size="8.5" font-weight="600" text-anchor="middle">SLOWER</text>

            <!-- Active Pressed Input Readout -->
            <text id="pressedReadout" x="110" y="199" fill="#64748b" font-size="9.5" font-weight="700" text-anchor="middle">Hands off (no input pressed)</text>
          </svg>
        </div>

        <div class="mini-card">
          <div class="mini-title"><span>Skier Buzzers</span><span>Duty</span></div>
          <div class="meter-row">
            <div class="meter"><span>Chest L</span><div class="bar-bg"><div id="b0" class="bar-fill" style="background:var(--cl)"></div></div><span id="v0">0%</span></div>
            <div class="meter"><span>Chest R</span><div class="bar-bg"><div id="b1" class="bar-fill" style="background:var(--cr)"></div></div><span id="v1">0%</span></div>
            <div class="meter"><span>L-Arm Up</span><div class="bar-bg"><div id="b2" class="bar-fill" style="background:var(--la1)"></div></div><span id="v2">0%</span></div>
            <div class="meter"><span>L-Arm Lo</span><div class="bar-bg"><div id="b3" class="bar-fill" style="background:var(--la2)"></div></div><span id="v3">0%</span></div>
            <div class="meter"><span>R-Arm</span><div class="bar-bg"><div id="b4" class="bar-fill" style="background:var(--ra)"></div></div><span id="v4">0%</span></div>
          </div>
        </div>

        <div class="mini-card" id="metaBox" style="line-height:1.4;color:var(--muted);">
          Steer: — | Speed: —<br/>Segment: —
        </div>
      </div>
    </div>

    <!-- 5-Channel Rolling Oscilloscope Strip -->
    <canvas id="waveCanvas" width="780" height="145" title="Click anywhere on waveform to scrub"></canvas>

    <!-- Transport Controls -->
    <div class="transport">
      <button id="prevBtn" title="Previous Command (Left Arrow)">&#9664;&#9664; Prev</button>
      <button id="playBtn" class="primary" title="Play / Pause (Space)">&#9654; Play</button>
      <button id="nextBtn" title="Next Command (Right Arrow)">Next &#9654;&#9654;</button>
      <label>Speed:
        <select id="rateSel">
          <option value="0.25">0.25x (Slow-Mo)</option>
          <option value="0.5">0.5x</option>
          <option value="1" selected>1.0x</option>
          <option value="2">2.0x</option>
          <option value="5">5.0x</option>
        </select>
      </label>
      <input type="range" id="scrubBar" min="0" max="1000" value="0" step="1" />
    </div>
  </div>

  <div class="right-col">
    <div class="card video-box" id="videoCard">
      <div style="display:flex;justify-content:space-between;align-items:center;font-size:12px;">
        <strong>Synced Run Video</strong>
        <label>Video t=0 at ts_ms:
          <input type="number" id="vidOffsetIn" value="14765210" style="width:98px;" />
        </label>
      </div>
      <video id="runVideo" controls playsinline></video>
    </div>

    <div class="card" style="flex:1;">
      <div style="display:flex;justify-content:space-between;align-items:center;">
        <strong style="font-size:13.5px;">Logged Guide Signals (<span id="cueCountLbl">0</span>)</strong>
        <span style="font-size:11.5px;color:var(--muted);">Click any row to jump &amp; play</span>
      </div>
      <div class="cue-list" id="cueList"></div>
    </div>
  </div>
</div>

<script>
const DATA = __LOG_PAYLOAD_JSON__;
const AMP_PCT = [0,1,2,3,5,6,9,12,16,21,27,35,46,59,77,100];
const M_COLORS = ["#38bdf8","#a78bfa","#34d399","#2dd4bf","#fb7185"];
const M_NAMES  = ["Chest L","Chest R","L-Arm Up","L-Arm Low","R-Arm"];

function pctToDuty(amp) {
  if (amp <= 0.005) return 0;
  if (amp >= 1.0) return 15;
  const pct = amp * 100.0;
  let best = 0, bestErr = pct;
  for (let i = 1; i < 16; i++) {
    const err = Math.abs(AMP_PCT[i] - pct);
    if (err < bestErr) { bestErr = err; best = i; }
  }
  return best;
}
function tactileSoa(d) { return Math.floor(0.32 * d + 47.3 + 0.5); }
function swipeEnv(el, dur, rf) {
  if (el < 0 || el >= dur || dur <= 0) return 0;
  const u = el / dur;
  if (rf > 0 && u < rf) return Math.sin(0.5 * Math.PI * (u / rf));
  if (rf > 0 && u > 1 - rf) return Math.sin(0.5 * Math.PI * ((1 - u) / rf));
  return 1.0;
}

function evalSteer(c, el) {
  const duty = [0,0,0,0,0];
  const fw = c.fw || 20261226;
  const mode = (c.steer_mode || "RABBIT").toUpperCase();
  const x = c.x || 0, mx = c.mean_x || x, y = c.y || 0;
  const left = (c.sub === "LEFT") || (x < 0);
  const tgt = left ? 0 : 1, opp = left ? 1 : 0;
  let s = 0, u = 0.5, amount = 0;
  if (fw <= 20261221) {
    const mag = Math.min(1, Math.hypot(mx, y));
    if (mag >= 0.20) { u = (Math.atan2(mx, Math.abs(y)) + 0.5*Math.PI)/Math.PI; s = 2*u - 1; amount = Math.abs(s); }
  } else if (fw === 20261224) {
    if (Math.abs(x) >= 0.20) {
      const yp = y > 0.15 ? (y - 0.15)/0.85 : 0;
      const rad = Math.min(1, Math.hypot(x, yp));
      const rm = Math.max(0, Math.min(1, (rad - 0.20)/0.80));
      s = Math.max(-1, Math.min(1, rm * (Math.atan2(x, yp)/(0.5*Math.PI))));
      u = 0.5*(1 + s); amount = Math.abs(s);
    }
  } else {
    const ax = Math.min(1, Math.abs(x));
    if (ax >= 0.20) { amount = (ax - 0.20)/0.80; s = left ? -amount : amount; u = 0.5*(1 + s); }
  }
  if (amount <= 0) return [duty, "CENTRED"];

  if (mode === "2-ARM") {
    const on = (fw <= 20261221) ? true : ((Math.floor(el) % 380) < 220);
    if (on) {
      const d = amount >= 0.5 ? 13 : 10;
      if (left) duty[((c.speed_mode||"").toUpperCase().includes("SWIPE")) ? 3 : 2] = d;
      else duty[4] = d;
    }
    return [duty, left ? (amount>=0.5?"LEFT":"GENTLE L") : (amount>=0.5?"RIGHT":"GENTLE R")];
  }
  if (mode === "RABBIT" || mode === "RABBIT2") {
    const v2 = mode === "RABBIT2";
    const ton = v2 ? 25 : 40, gap = v2 ? 10 : 40, step = ton + gap;
    if (fw <= 20261221) {
      const dist = left ? u : (1 - u);
      const ot = dist >= 0.34 ? 3 : (dist >= 0.17 ? 2 : 0), tt = 3;
      const ce = Math.floor(el) % ((ot + tt)*step + 140);
      const si = Math.floor(ce / step);
      if (si < ot + tt && (ce % step) < ton) duty[si < ot ? opp : tgt] = v2 ? 13 : 15;
      return [duty, left ? "SHARP L" : "SHARP R"];
    }
    const pause = (v2 && fw > 20261224) ? Math.round(160 - 80*amount) : (fw===20261224 ? 140 : 150);
    if (amount >= 0.85) {
      const ce = Math.floor(el) % (3*step + pause);
      const si = Math.floor(ce / step);
      if (si < 3 && (ce % step) < ton) duty[tgt] = (v2 && fw > 20261224) ? (13 + si) : (v2 ? 13 : 15);
      return [duty, left ? "SHARP L" : "SHARP R"];
    }
    const norm = amount / 0.85;
    const tt = fw === 20261224 ? 1 : (norm >= 0.45 ? 2 : 1);
    const ot = fw === 20261224 ? 2 : (v2 ? 1 : tt);
    const ce = Math.floor(el) % ((ot + tt)*step + pause);
    const si = Math.floor(ce / step);
    if (si < ot + tt && (ce % step) < ton) {
      if (si < ot) duty[opp] = (v2 && fw > 20261224) ? pctToDuty(0.35 - 0.19*norm) : (v2 ? 11 : 14);
      else duty[tgt] = !v2 ? 15 : ((si - ot === 0 && tt === 2) ? 14 : 15);
    }
    return [duty, left ? (tt===1?"GENTLE L":"LEFT") : (tt===1?"GENTLE R":"RIGHT")];
  }
  if (mode === "SWIPE") {
    if (fw > 20261224 && amount >= 0.85) {
      const st = 55 + tactileSoa(55);
      const ce = Math.floor(el) % (st + 90);
      duty[tgt] = pctToDuty(swipeEnv(ce, st, 0.25));
      return [duty, left ? "SHARP L" : "SHARP R"];
    }
    const norm = Math.min(1, amount / 0.85);
    const dur = fw > 20261224 ? Math.round(120 - 65*norm) : 60;
    const soa = fw > 20261224 ? tactileSoa(dur) : 40;
    const rest = fw > 20261224 ? Math.round(180 - 90*norm) : 70;
    const ce = Math.floor(el) % (soa + dur + rest);
    let a1 = swipeEnv(ce, dur, 0.25), a2 = ce >= soa ? swipeEnv(ce - soa, dur, 0.25) : 0;
    const en = Math.hypot(a1, a2);
    if (en > 1) { a1 /= en; a2 /= en; }
    duty[opp] = fw > 20261224 ? pctToDuty(a1) : (a1 > 0.2 ? 11 : 0);
    duty[tgt] = fw > 20261224 ? pctToDuty(a2) : (a2 > 0.2 ? 13 : 0);
    return [duty, left ? "SWIPE L" : "SWIPE R"];
  }
  if (mode === "PHANTOM") {
    if (fw <= 20261224) {
      if (fw <= 20261221 || (Math.floor(el) % 380) < 220) {
        const al = Math.sqrt(Math.max(0, 1 - u)), ar = Math.sqrt(Math.max(0, u));
        duty[0] = al > 0.28 ? pctToDuty(al) : 0; duty[1] = ar > 0.28 ? pctToDuty(ar) : 0;
      }
    } else {
      const edge = 0.35 * (1 - amount), beta = left ? edge : (1 - edge), av = 0.75 + 0.25*amount;
      duty[0] = pctToDuty(av * Math.sqrt(Math.max(0, 1 - beta)));
      duty[1] = pctToDuty(av * Math.sqrt(Math.max(0, beta)));
    }
    return [duty, left ? (amount>=0.85?"SHARP L":"PAN L") : (amount>=0.85?"SHARP R":"PAN R")];
  }
  if (mode === "DYN-PAN") {
    if (fw === 20261224 && amount >= 0.85) {
      if ((Math.floor(el) % 380) < 220) duty[tgt] = 13;
      return [duty, left ? "SHARP L" : "SHARP R"];
    }
    if (fw > 20261224 && amount >= 0.92) {
      duty[tgt] = 15; return [duty, left ? "SHARP L" : "SHARP R"];
    }
    const per = fw > 20261224 ? 1000 : 600, rmp = fw > 20261224 ? 100 : 60;
    let nd = 0.2;
    if (fw <= 20261221) {
      nd = left ? u : (1 - u);
      if (nd <= 0.08) { duty[tgt] = 13; return [duty, left ? "SHARP L" : "SHARP R"]; }
    } else {
      const norm = Math.min(1, amount / (fw > 20261224 ? 0.92 : 0.85));
      nd = 0.35 - (0.35 - 0.12)*norm;
    }
    const dtot = per - 2*rmp, dn = Math.round((1 - nd)*dtot), df = dtot - dn;
    const ce = Math.floor(el) % per;
    let unf = 0;
    if (ce < dn) unf = 0;
    else if (ce < dn + rmp) unf = (ce - dn)/rmp;
    else if (ce < dn + rmp + df) unf = 1;
    else unf = 1 - (ce - (dn + rmp + df))/rmp;
    const th = left ? 60*unf : 60*(1 - unf);
    duty[0] = pctToDuty(th >= 60 ? 0 : (1 - Math.exp(-(60 - th)/15)));
    duty[1] = pctToDuty(th <= 0 ? 0 : (1 - Math.exp(-th/15)));
    return [duty, left ? "DYN L" : "DYN R"];
  }
  if (mode === "1-SIDE") {
    const per = Math.max(70, Math.round(1000 / (2.2 + 7.8*amount)));
    if ((Math.floor(el) % per) < 55) duty[tgt] = pctToDuty(0.27 + 0.73*amount);
    return [duty, left ? (amount>=0.85?"SHARP L":"PULSE L") : (amount>=0.85?"SHARP R":"PULSE R")];
  }
  duty[tgt] = 15;
  return [duty, left ? "LEFT" : "RIGHT"];
}

function evalSpeed(c, el) {
  const duty = [0,0,0,0,0];
  const faster = c.sub === "FASTER";
  const sm = (c.speed_mode || "SPLIT_HI/LO").toUpperCase();
  const fw = c.fw || 20261226;
  const split = fw > 20261224 || sm.startsWith("SPLIT_") || sm.includes("2-MTR_SPLIT");
  const tgt = split ? (faster ? 3 : 2) : 2;
  if (sm.includes("2-MTR_SWIPE") && !split) {
    const ce = Math.floor(el) % 360;
    const f = faster ? 2 : 3, l = faster ? 3 : 2;
    if (ce < 140) duty[f] = 11;
    if (ce >= 80 && ce < 240) duty[l] = 15;
    return duty;
  }
  if (sm.includes("2-MTR_SPLIT")) {
    const on = faster ? 160 : 320;
    if ((Math.floor(el) % (on + 140)) < on) duty[tgt] = 15;
    return duty;
  }
  if (sm.includes("RAMP")) {
    const ce = Math.floor(el) % 600;
    if (ce < 480) { const idx = Math.min(15, Math.floor(ce/30)); duty[tgt] = faster ? idx : (15 - idx); }
    return duty;
  }
  if (sm.includes("PULSE")) {
    const gaps = faster ? [180,125,80,45] : [45,80,125,180];
    const ph = 680;
    const ce = Math.floor(el) % (ph + 200);
    if (ce < ph) {
      let cur = 0;
      for (let i = 0; i < 5; i++) {
        if (ce >= cur && ce < cur + 50) { duty[tgt] = 15; break; }
        cur += 50 + (i < 4 ? gaps[i] : 0);
      }
    }
    return duty;
  }
  duty[tgt] = faster ? ((el >= 200 && el < 320) ? 0 : 10) : 15;
  return duty;
}

function evalController(active, tMs) {
  const ctrl = {
    x: 0, y: 0, stickPushed: false,
    stickClick: "off", frontM5: "off",
    backTop: "off", backBot: "off",
    bothBack: false, stickFault: false, labels: []
  };
  active.forEach(c => {
    const el = tMs - c.t0_ms;
    const hold = c.hold_ms || c.active_ms || 150;
    const st = el <= hold ? "pressed" : "latched";
    const stopCfg = (c.stop_btn || "FRONT_M5").toUpperCase();
    if (c.kind === "STEER") {
      ctrl.x = c.x || 0; ctrl.y = c.y || 0; ctrl.stickPushed = true;
      ctrl.labels.push(`Front Stick ${c.sub}`);
    } else if (c.kind === "SPEED") {
      if (c.sub === "FASTER") {
        if (ctrl.backTop !== "pressed") ctrl.backTop = st;
        ctrl.labels.push(`Back Top FASTER${st==="latched"?" (latched)":""}`);
      } else {
        if (ctrl.backBot !== "pressed") ctrl.backBot = st;
        ctrl.labels.push(`Back Bot SLOWER${st==="latched"?" (latched)":""}`);
      }
    } else if (c.kind === "STOP") {
      if (stopCfg.includes("STICK")) {
        ctrl.stickClick = st; ctrl.labels.push(`Stick Click STOP${st==="latched"?" (latched)":""}`);
      } else {
        ctrl.frontM5 = st; ctrl.labels.push(`Front M5 STOP${st==="latched"?" (latched)":""}`);
      }
    } else if (c.kind === "CHECK") {
      if (stopCfg.includes("STICK")) { ctrl.stickClick = st; ctrl.labels.push("Stick 2x-Click CHECK"); }
      else { ctrl.frontM5 = st; ctrl.labels.push("Front M5 2x-Click CHECK"); }
    } else if (c.kind === "ESTOP") {
      const sub = (c.sub || "").toUpperCase();
      if (sub.includes("BOTH_BACK")) {
        ctrl.backTop = "pressed"; ctrl.backBot = "pressed"; ctrl.bothBack = true;
        ctrl.labels.push("Back Top+Bot Squeeze (E-STOP)");
      } else if (sub.includes("STICK_FAULT")) {
        ctrl.stickFault = true; ctrl.labels.push("Stick I2C Fault (Auto E-STOP)");
      } else if (stopCfg.includes("FRONT_M5")) {
        ctrl.stickClick = st; ctrl.labels.push("Stick Click (E-STOP)");
      } else {
        ctrl.frontM5 = st; ctrl.labels.push("Front M5 (E-STOP)");
      }
    }
  });
  return ctrl;
}

function evalAt(sdata, tMs) {
  const duty = [0,0,0,0,0];
  if (!sdata) return {duty, amp:[0,0,0,0,0], main:"IDLE", sub:"", eng:"IDLE", color:"#1e293b", cues:[], unp:false, ctrl:evalController([],0)};
  const active = sdata.cues.filter(c => tMs >= c.t0_ms && tMs < c.t1_ms);
  const ctrl = evalController(active, tMs);
  const sleeping = (sdata.sleep_spans || []).some(sp => tMs >= sp[0] && tMs < sp[1]);
  if (!active.length) {
    return {
      duty, amp:[0,0,0,0,0],
      main: sleeping ? "ASLEEP (0 Hz Radio)" : "IDLE",
      sub: sleeping ? "Controller & skier in low-power auto-sleep" : "No active guide signal",
      eng: sleeping ? "SLEEP" : "IDLE", color: "#1e293b", cues:[], unp:false, ctrl
    };
  }
  const fl = active.find(c => c.kind === "FALL" || c.kind === "LINK_LOST");
  if (fl) {
    const el = tMs - fl.t0_ms;
    if ((fl.fw || 20261226) <= 20261221) duty.fill(15);
    else if ((Math.floor(el) % 200) < 160) {
      duty[4] = 15;
      if ((Math.floor(el / 200) % 2) === 0) { duty[0]=15; duty[1]=15; } else { duty[2]=15; duty[3]=15; }
    }
    return {duty, amp:duty.map(d=>AMP_PCT[d]), main:fl.signal_text, sub:fl.effective_text, eng:fl.kind, color:"#dc2626", cues:[fl], unp:false, ctrl};
  }
  const es = active.find(c => c.kind === "ESTOP");
  if (es) {
    const el = tMs - es.t0_ms;
    if (es.conn !== false && (Math.floor(el) % 160) < 110) {
      duty[4] = 15;
      if (es.both_arms) { duty[2]=15; duty[3]=15; }
    }
    return {
      duty, amp:duty.map(d=>AMP_PCT[d]), main:es.signal_text,
      sub: es.conn===false ? "LINK DISCONNECTED — 0% Delivered" : `Urgent Right-Arm 6.25 Hz Pulse (${es.active_ms} ms)`,
      eng:"E-STOP", color: es.conn===false ? "#475569" : "#dc2626", cues:[es], unp:false, ctrl
    };
  }
  const stC = active.find(c => c.kind === "STEER");
  const spC = active.find(c => c.kind === "STOP");
  const sdC = active.find(c => c.kind === "SPEED");
  const ckC = active.find(c => c.kind === "CHECK");
  const mains = [], subs = [], engs = [];
  let unp = false, disc = false, col = "#2563eb";

  if (stC) {
    const [sd, slbl] = evalSteer(stC, tMs - stC.t0_ms);
    mains.push(stC.sub === "LEFT" ? `<<< STEER LEFT` : `STEER RIGHT >>>`);
    subs.push(`${stC.steer_mode} (${slbl})`);
    engs.push(slbl);
    col = stC.sub === "LEFT" ? "#0284c7" : "#7c3aed";
    if (stC.conn === false) { disc = true; }
    else {
      for (let i=0;i<5;i++) duty[i] = sd[i];
      if (stC.unplugged_right_chest) { unp = true; duty[1] = 0; subs.push("Right Chest Unplugged (0%)"); }
    }
  }
  if (spC) {
    const el = tMs - spC.t0_ms;
    mains.push(spC.repurposed_right ? "STOP  ➜  STEER RIGHT >>>" : "■ STOP");
    subs.push(spC.repurposed_right ? "Repurposed Front Stop = Turn Right" : `Stop (${spC.stop_btn})`);
    engs.push(spC.repurposed_right ? "STOP->R" : "STOP");
    col = spC.repurposed_right ? "#7c3aed" : "#ea580c";
    if (spC.conn === false) disc = true;
    else {
      const d = (Math.floor(el) % 400) < 200 ? 15 : 0;
      duty[2] = d; duty[3] = (spC.fw || 20261226) > 20261224 ? d : 0;
    }
  } else if (sdC) {
    const sdd = evalSpeed(sdC, tMs - sdC.t0_ms);
    mains.push(sdC.sub === "FASTER" ? "▲ FASTER" : "▼ SLOWER");
    subs.push(sdC.speed_mode);
    engs.push(sdC.sub);
    if (!stC) col = sdC.sub === "FASTER" ? "#059669" : "#d97706";
    if (sdC.conn === false) disc = true;
    else { duty[2] = sdd[2]; duty[3] = sdd[3]; }
  }
  if (!mains.length && ckC) {
    const sl = Math.floor((tMs - ckC.t0_ms) / 180);
    if (sl >= 0 && sl < 5) duty[sl] = 13;
    mains.push("✓ CHECK SWEEP"); subs.push("Sequential 5-motor check"); engs.push("CHECK"); col = "#0d9488";
  }
  if (disc) { subs.push("LINK DISCONNECTED (0% Delivered)"); col = "#475569"; }
  return {duty, amp:duty.map(d=>AMP_PCT[d]), main:mains.join("  +  "), sub:subs.join(" | "), eng:engs.join("+"), color:col, cues:active, unp, ctrl};
}

let curSession = null, filteredCues = [], curMs = 0, playing = false, lastRaf = 0, frontMirror = false;
const sessionSel = document.getElementById("sessionSel");
const segSel = document.getElementById("segSel");
const scrubBar = document.getElementById("scrubBar");
const playBtn = document.getElementById("playBtn");
const cueListEl = document.getElementById("cueList");
const waveCanvas = document.getElementById("waveCanvas");
const wctx = waveCanvas.getContext("2d");
const videoCard = document.getElementById("videoCard");
const runVideo = document.getElementById("runVideo");
const vidOffsetIn = document.getElementById("vidOffsetIn");
const BASE_POS = [[162,166],[238,166],[92,202],[64,255],[336,255]];

function init() {
  DATA.sessions.forEach(s => {
    const opt = document.createElement("option");
    opt.value = s.session_id;
    const tag = s.is_carryover ? " [prior-day carryover]" : "";
    opt.textContent = `Session ${s.session_id} (${s.cue_count} cues, ${(s.max_ts_ms/60000).toFixed(1)}m, fw=${s.fw})${tag}`;
    if (s.session_id === DATA.default_session_id) opt.selected = true;
    sessionSel.appendChild(opt);
  });
  if (DATA.video && DATA.video.src) {
    vidOffsetIn.value = DATA.video.t0_ts_ms || 0;
    runVideo.src = DATA.video.src;
    videoCard.classList.add("active");
  }
  loadSession(DATA.default_session_id);
}

function loadSession(sid) {
  curSession = DATA.sessions.find(s => s.session_id === String(sid)) || DATA.sessions[0];
  segSel.innerHTML = '<option value="ALL">All Segments</option>';
  if (curSession) {
    const segs = [...new Set(curSession.cues.map(c => c.segment).filter(Boolean))];
    segs.forEach(sg => {
      const o = document.createElement("option");
      o.value = sg; o.textContent = sg; segSel.appendChild(o);
    });
  }
  applyFilter();
}

function applyFilter() {
  if (!curSession) return;
  const sg = segSel.value;
  filteredCues = sg === "ALL" ? curSession.cues : curSession.cues.filter(c => c.segment === sg);
  document.getElementById("cueCountLbl").textContent = filteredCues.length;
  cueListEl.innerHTML = "";
  filteredCues.forEach((c, idx) => {
    const row = document.createElement("div");
    row.className = "cue-item";
    const wt = c.wall_time ? c.wall_time.slice(11, 19) : `${(c.t0_ms/1000).toFixed(1)}s`;
    const badge = c.repurposed_right ? "STOP->R" : (c.unplugged_right_chest ? "UNPLUG" : c.steer_mode);
    row.innerHTML = `<span style="font-family:ui-monospace,monospace;color:#94a3b8">${wt}</span>
                     <span><strong>${c.signal_text}</strong> <span style="color:#94a3b8;font-size:11px">(${c.active_ms}ms)</span></span>
                     <span class="pill">${badge}</span>`;
    row.onclick = () => {
      curMs = Math.max(0, c.t0_ms - 40);
      syncVideoToCurMs();
      playing = true; lastRaf = 0; updatePlayBtn();
    };
    cueListEl.appendChild(row);
  });
  curMs = filteredCues.length ? Math.max(0, filteredCues[0].t0_ms - 150) : 0;
  scrubBar.min = filteredCues.length ? Math.max(0, filteredCues[0].t0_ms - 1000) : 0;
  scrubBar.max = filteredCues.length ? (filteredCues[filteredCues.length - 1].t1_ms + 1000) : (curSession.max_ts_ms || 1000);
  renderFrame();
}

function updatePlayBtn() { playBtn.innerHTML = playing ? "&#10074;&#10074; Pause" : "&#9654; Play"; }

function syncVideoToCurMs() {
  if (!videoCard.classList.contains("active") || !runVideo.src) return;
  const v0 = Number(vidOffsetIn.value || 0);
  const vt = (curMs - v0) / 1000.0;
  if (vt >= 0 && (!runVideo.duration || vt <= runVideo.duration)) {
    if (Math.abs(runVideo.currentTime - vt) > 0.12) runVideo.currentTime = vt;
  }
}

function renderControllerHUD(ctrl, engLbl) {
  const cx = (54 + ctrl.x * 16).toFixed(1);
  const cy = (56 - ctrl.y * 16).toFixed(1);
  const dot = document.getElementById("stickDot");
  const sGlow = document.getElementById("stickGlow");
  const sRing = document.getElementById("stickClickRing");
  const jWell = document.getElementById("joyWell");

  dot.setAttribute("cx", cx); dot.setAttribute("cy", cy);
  sGlow.setAttribute("cx", cx); sGlow.setAttribute("cy", cy);
  sRing.setAttribute("cx", cx); sRing.setAttribute("cy", cy);

  if (ctrl.stickFault) {
    jWell.setAttribute("stroke", "#ef4444"); jWell.setAttribute("stroke-width", "3");
    dot.setAttribute("fill", "#ef4444");
    sGlow.setAttribute("fill", "#ef4444"); sGlow.setAttribute("fill-opacity", "0.45");
  } else if (ctrl.stickClick !== "off") {
    jWell.setAttribute("stroke", "#facc15"); jWell.setAttribute("stroke-width", "2.5");
    dot.setAttribute("fill", ctrl.stickClick === "pressed" ? "#facc15" : "#ca8a04");
    sRing.setAttribute("stroke-opacity", ctrl.stickClick === "pressed" ? "1" : "0.55");
    sGlow.setAttribute("fill", "#facc15");
    sGlow.setAttribute("fill-opacity", ctrl.stickClick === "pressed" ? "0.42" : "0.18");
  } else if (ctrl.stickPushed) {
    const col = ctrl.x < 0 ? "#38bdf8" : "#a78bfa";
    jWell.setAttribute("stroke", col); jWell.setAttribute("stroke-width", "2.5");
    dot.setAttribute("fill", col);
    sRing.setAttribute("stroke-opacity", "0");
    sGlow.setAttribute("fill", col); sGlow.setAttribute("fill-opacity", "0.40");
  } else {
    jWell.setAttribute("stroke", "#9a3412"); jWell.setAttribute("stroke-width", "2");
    dot.setAttribute("fill", "#f97316");
    sRing.setAttribute("stroke-opacity", "0");
    sGlow.setAttribute("fill-opacity", "0");
  }

  document.getElementById("scrLbl").textContent = (engLbl || "IDLE").slice(0, 8);

  // Front M5 Button
  const m5Btn = document.getElementById("frontM5Btn");
  const m5Glow = document.getElementById("frontM5Glow");
  const m5Txt = document.getElementById("frontM5Txt");
  if (ctrl.frontM5 === "pressed") {
    m5Btn.setAttribute("fill", "#fb923c"); m5Btn.setAttribute("stroke", "#ffffff");
    m5Glow.setAttribute("fill-opacity", "0.45"); m5Txt.setAttribute("fill", "#ffffff");
  } else if (ctrl.frontM5 === "latched") {
    m5Btn.setAttribute("fill", "#7c2d12"); m5Btn.setAttribute("stroke", "#fdba74");
    m5Glow.setAttribute("fill-opacity", "0.20"); m5Txt.setAttribute("fill", "#fed7aa");
  } else {
    m5Btn.setAttribute("fill", "#1e293b"); m5Btn.setAttribute("stroke", "#64748b");
    m5Glow.setAttribute("fill-opacity", "0"); m5Txt.setAttribute("fill", "#94a3b8");
  }

  // Back Both-Squeeze Halo
  const bbHalo = document.getElementById("bothBackHalo");
  bbHalo.setAttribute("fill-opacity", ctrl.bothBack ? "0.32" : "0");
  bbHalo.setAttribute("stroke-opacity", ctrl.bothBack ? "0.95" : "0");

  // Back Top (Blue = FASTER)
  const btBtn = document.getElementById("backTopBtn");
  const btGlow = document.getElementById("backTopGlow");
  const btTxt = document.getElementById("backTopTxt");
  if (ctrl.bothBack) {
    btBtn.setAttribute("fill", "#dc2626"); btBtn.setAttribute("stroke", "#ffffff");
    btGlow.setAttribute("fill", "#ef4444"); btGlow.setAttribute("fill-opacity", "0.45");
    btTxt.setAttribute("fill", "#ffffff");
  } else if (ctrl.backTop === "pressed") {
    btBtn.setAttribute("fill", "#0284c7"); btBtn.setAttribute("stroke", "#ffffff");
    btGlow.setAttribute("fill", "#38bdf8"); btGlow.setAttribute("fill-opacity", "0.45");
    btTxt.setAttribute("fill", "#ffffff");
  } else if (ctrl.backTop === "latched") {
    btBtn.setAttribute("fill", "#075985"); btBtn.setAttribute("stroke", "#7dd3fc");
    btGlow.setAttribute("fill", "#38bdf8"); btGlow.setAttribute("fill-opacity", "0.20");
    btTxt.setAttribute("fill", "#e0f2fe");
  } else {
    btBtn.setAttribute("fill", "#1e293b"); btBtn.setAttribute("stroke", "#38bdf8");
    btGlow.setAttribute("fill-opacity", "0"); btTxt.setAttribute("fill", "#7dd3fc");
  }

  // Back Bottom (Red = SLOWER)
  const bbBtn = document.getElementById("backBotBtn");
  const bbGlow = document.getElementById("backBotGlow");
  const bbTxt = document.getElementById("backBotTxt");
  if (ctrl.backBot === "pressed") {
    bbBtn.setAttribute("fill", "#dc2626"); bbBtn.setAttribute("stroke", "#ffffff");
    bbGlow.setAttribute("fill-opacity", "0.45"); bbTxt.setAttribute("fill", "#ffffff");
  } else if (ctrl.backBot === "latched") {
    bbBtn.setAttribute("fill", "#7f1d1d"); bbBtn.setAttribute("stroke", "#fda4af");
    bbGlow.setAttribute("fill-opacity", "0.20"); bbTxt.setAttribute("fill", "#ffe4e6");
  } else {
    bbBtn.setAttribute("fill", "#1e293b"); bbBtn.setAttribute("stroke", "#fb7185");
    bbGlow.setAttribute("fill-opacity", "0"); bbTxt.setAttribute("fill", "#fda4af");
  }

  const pr = document.getElementById("pressedReadout");
  if (ctrl.labels.length) {
    pr.textContent = ctrl.labels.join(" + ").slice(0, 38);
    pr.setAttribute("fill", "#fde047");
  } else {
    pr.textContent = "Hands off (no input pressed)";
    pr.setAttribute("fill", "#64748b");
  }
}

function renderFrame() {
  if (!curSession) return;
  const st = evalAt(curSession, curMs);
  const banner = document.getElementById("sigBanner");
  banner.style.background = st.color;
  banner.style.borderColor = st.cues.length ? "#f8fafc" : "#475569";
  document.getElementById("sigMain").textContent = st.main;
  document.getElementById("sigSub").textContent = st.sub;

  const nearCue = st.cues[0] || filteredCues.find(c => c.t0_ms >= curMs) || filteredCues[filteredCues.length - 1];
  const wtStr = (nearCue && nearCue.wall_time)
    ? nearCue.wall_time.slice(11, 19) + ` (t=${(curMs/1000).toFixed(2)}s)`
    : `t = ${(curMs/1000).toFixed(2)} s`;
  document.getElementById("timeBadge").textContent = wtStr;
  scrubBar.value = Math.round(curMs);

  const phase = (curMs % 120) / 120.0;
  for (let i = 0; i < 5; i++) {
    const amp = st.amp[i], d = st.duty[i];
    const g = document.getElementById("m" + i);
    const [bx, by] = BASE_POS[i];
    const jx = amp > 0 ? Math.sin(curMs * 0.18 + i) * 1.8 * (amp / 100) : 0;
    const jy = amp > 0 ? Math.cos(curMs * 0.22 + i) * 1.8 * (amp / 100) : 0;
    g.setAttribute("transform", `translate(${(bx + jx).toFixed(1)},${(by + jy).toFixed(1)})`);
    const pod = g.querySelector(".pod"), r1 = g.querySelector(".r1"), r2 = g.querySelector(".r2"), pl = g.querySelector(".plbl");
    if (amp > 0) {
      const sc = 0.45 + 0.55 * (amp / 100);
      pod.setAttribute("fill", M_COLORS[i]);
      pod.setAttribute("stroke", "#ffffff");
      r1.setAttribute("r", (13 + 18 * phase * sc).toFixed(1));
      r1.setAttribute("stroke-opacity", ((1 - phase) * 0.85).toFixed(2));
      r1.setAttribute("fill-opacity", ((1 - phase) * 0.28).toFixed(2));
      const p2 = (phase + 0.5) % 1.0;
      r2.setAttribute("r", (13 + 22 * p2 * sc).toFixed(1));
      r2.setAttribute("stroke-opacity", ((1 - p2) * 0.65).toFixed(2));
      pl.textContent = `${M_NAMES[i]} ${amp}%`;
      pl.setAttribute("fill", "#f8fafc");
    } else if (i === 1 && st.unp) {
      pod.setAttribute("fill", "#450a0a"); pod.setAttribute("stroke", "#ef4444");
      r1.setAttribute("stroke-opacity", "0"); r1.setAttribute("fill-opacity", "0");
      r2.setAttribute("stroke-opacity", "0");
      pl.textContent = "Chest R UNPLUG"; pl.setAttribute("fill", "#fca5a5");
    } else {
      pod.setAttribute("fill", "#1e293b"); pod.setAttribute("stroke", "#475569");
      r1.setAttribute("stroke-opacity", "0"); r1.setAttribute("fill-opacity", "0");
      r2.setAttribute("stroke-opacity", "0");
      pl.textContent = M_NAMES[i]; pl.setAttribute("fill", "#94a3b8");
    }
    document.getElementById("b" + i).style.width = amp + "%";
    document.getElementById("v" + i).textContent = amp > 0 ? `d${d}` : "0%";
  }

  renderControllerHUD(st.ctrl, st.eng);

  if (nearCue) {
    document.getElementById("metaBox").innerHTML =
      `Steer: <b style="color:#e2e8f0">${nearCue.steer_mode}</b> | Speed: <b style="color:#e2e8f0">${nearCue.speed_mode}</b><br/>` +
      `Seg: <b style="color:#e2e8f0">${nearCue.segment || "raw"}</b>` +
      (nearCue.speed_mps ? ` | GPS: <b style="color:#e2e8f0">${nearCue.speed_mps} m/s</b>` : "");
  }

  const activeIdx = filteredCues.findIndex(c => curMs >= c.t0_ms && curMs < c.t1_ms);
  document.querySelectorAll(".cue-item.current").forEach(el => el.classList.remove("current"));
  if (activeIdx >= 0 && cueListEl.children[activeIdx]) {
    cueListEl.children[activeIdx].classList.add("current");
  }

  drawWaveforms();
}

function drawWaveforms() {
  const W = waveCanvas.width, H = waveCanvas.height;
  wctx.clearRect(0, 0, W, H);
  const spanMs = 5000;
  const tStart = curMs - spanMs * 0.45;
  const laneH = H / 5;
  for (let m = 0; m < 5; m++) {
    const y0 = m * laneH;
    wctx.strokeStyle = "#1e293b";
    wctx.beginPath(); wctx.moveTo(0, y0 + laneH - 2); wctx.lineTo(W, y0 + laneH - 2); wctx.stroke();
    wctx.fillStyle = "#94a3b8"; wctx.font = "10.5px sans-serif";
    wctx.fillText(M_NAMES[m], 6, y0 + 13);

    wctx.strokeStyle = M_COLORS[m];
    wctx.fillStyle = M_COLORS[m] + "33";
    wctx.lineWidth = 1.5;
    wctx.beginPath();
    wctx.moveTo(0, y0 + laneH - 3);
    for (let px = 0; px <= W; px += 3) {
      const tm = tStart + (px / W) * spanMs;
      const amp = evalAt(curSession, tm).amp[m];
      const py = y0 + laneH - 3 - (laneH - 8) * (amp / 100.0);
      wctx.lineTo(px, py);
    }
    wctx.lineTo(W, y0 + laneH - 3);
    wctx.fill();
    wctx.stroke();
  }
  const cx = 0.45 * W;
  wctx.strokeStyle = "#f8fafc"; wctx.lineWidth = 1.5;
  wctx.beginPath(); wctx.moveTo(cx, 0); wctx.lineTo(cx, H); wctx.stroke();
}

function tick(ts) {
  if (playing && curSession) {
    if (!runVideo.paused && videoCard.classList.contains("active")) {
      curMs = Number(vidOffsetIn.value || 0) + runVideo.currentTime * 1000.0;
    } else {
      const dt = lastRaf ? Math.min(80, ts - lastRaf) : 16;
      const rate = Number(document.getElementById("rateSel").value || 1);
      curMs += dt * rate;
      if (document.getElementById("skipIdleChk").checked && filteredCues.length) {
        const activeHere = filteredCues.some(c => curMs >= c.t0_ms - 400 && curMs <= c.t1_ms + 900);
        if (!activeHere) {
          const nxt = filteredCues.find(c => c.t0_ms > curMs);
          if (nxt && (nxt.t0_ms - curMs) > 2500) {
            curMs = nxt.t0_ms - 250;
            syncVideoToCurMs();
          } else if (!nxt) {
            playing = false; updatePlayBtn();
          }
        }
      }
    }
    lastRaf = ts;
    renderFrame();
  }
  requestAnimationFrame(tick);
}

playBtn.onclick = () => {
  playing = !playing; lastRaf = 0; updatePlayBtn();
  if (videoCard.classList.contains("active") && runVideo.src) {
    if (playing) { syncVideoToCurMs(); runVideo.play().catch(()=>{}); }
    else runVideo.pause();
  }
};
document.getElementById("prevBtn").onclick = () => {
  const prev = [...filteredCues].reverse().find(c => c.t0_ms < curMs - 150);
  if (prev) { curMs = Math.max(0, prev.t0_ms - 40); syncVideoToCurMs(); renderFrame(); }
};
document.getElementById("nextBtn").onclick = () => {
  const nxt = filteredCues.find(c => c.t0_ms > curMs + 60);
  if (nxt) { curMs = Math.max(0, nxt.t0_ms - 40); syncVideoToCurMs(); renderFrame(); }
};
scrubBar.oninput = () => { curMs = Number(scrubBar.value); syncVideoToCurMs(); renderFrame(); };
sessionSel.onchange = () => { playing = false; updatePlayBtn(); loadSession(sessionSel.value); };
segSel.onchange = () => { playing = false; updatePlayBtn(); applyFilter(); };
waveCanvas.onclick = (ev) => {
  const rect = waveCanvas.getBoundingClientRect();
  const frac = (ev.clientX - rect.left) / rect.width;
  curMs += (frac - 0.45) * 5000;
  syncVideoToCurMs(); renderFrame();
};
document.getElementById("povBtn").onclick = (ev) => {
  frontMirror = !frontMirror;
  const bg = document.getElementById("bodyGroup");
  bg.setAttribute("transform", frontMirror ? "translate(400,0) scale(-1,1)" : "");
  document.querySelectorAll("#bodyGroup .plbl").forEach(t => {
    t.setAttribute("transform", frontMirror ? "scale(-1,1)" : "");
  });
  ev.target.textContent = frontMirror ? "POV: Front (Mirrored)" : "POV: Guide (Behind)";
  document.getElementById("povBadge").textContent = frontMirror
    ? "Front View (Facing Skier): Left = Skier's Right"
    : "Guide POV (Behind Skier): Left = Skier's Left";
  document.getElementById("lblSideL").textContent = frontMirror ? "SKIER'S RIGHT" : "SKIER'S LEFT";
  document.getElementById("lblSideR").textContent = frontMirror ? "SKIER'S LEFT" : "SKIER'S RIGHT";
};
document.getElementById("videoFileIn").onchange = (ev) => {
  const file = ev.target.files && ev.target.files[0];
  if (file) {
    runVideo.src = URL.createObjectURL(file);
    videoCard.classList.add("active");
  }
};
runVideo.onplay = () => { playing = true; lastRaf = 0; updatePlayBtn(); };
runVideo.onpause = () => { playing = false; updatePlayBtn(); };
runVideo.onseeked = () => {
  curMs = Number(vidOffsetIn.value || 0) + runVideo.currentTime * 1000.0;
  renderFrame();
};
window.addEventListener("keydown", (ev) => {
  if (ev.target.tagName === "INPUT" || ev.target.tagName === "SELECT") return;
  if (ev.code === "Space") { ev.preventDefault(); playBtn.click(); }
  else if (ev.code === "ArrowRight") { ev.preventDefault(); document.getElementById("nextBtn").click(); }
  else if (ev.code === "ArrowLeft") { ev.preventDefault(); document.getElementById("prevBtn").click(); }
});

init();
requestAnimationFrame(tick);
</script>
</body>
</html>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "log_path",
        nargs="?",
        help="Path to guide log folder, events_aligned.csv, events.csv, or ski_log.bin (default: newest log)",
    )
    parser.add_argument("--session", help="Default session_id to select (auto-selects main active session if omitted)")
    parser.add_argument("--html", help="Explicit output path for interactive HTML player (default: <log_dir>/skier_haptic_viz.html)")
    parser.add_argument("--no-html", action="store_true", help="Skip generating interactive HTML player")
    parser.add_argument(
        "--png",
        nargs="?",
        const="__AUTO__",
        help="Also render static PNG figure (optional path; defaults to <log_dir>/skier_haptic_snapshot.png)",
    )
    parser.add_argument("--at-ms", type=float, help="Render single snapshot at exact session ts_ms for --png")
    parser.add_argument(
        "--movie",
        nargs="?",
        const="__AUTO__",
        help="Render standalone .mp4/.mov animation (or output path when combined with --overlay-video)",
    )
    parser.add_argument("--start-ms", type=float, help="Start session ts_ms for standalone --movie")
    parser.add_argument("--end-ms", type=float, help="End session ts_ms for standalone --movie")
    parser.add_argument("--duration-s", type=float, help="Duration in seconds from --start-ms for standalone --movie")
    parser.add_argument("--fps", type=float, default=30.0, help="Frame rate for standalone --movie (default: 30)")
    parser.add_argument("--width", type=int, default=1280, help="Canvas width for standalone --movie (default: 1280)")
    parser.add_argument("--height", type=int, default=720, help="Canvas height for standalone --movie (default: 720)")
    parser.add_argument(
        "--transparent",
        action="store_true",
        help="Export standalone --movie as Apple ProRes 4444 .mov with transparent alpha channel for video editors",
    )
    parser.add_argument(
        "--overlay-video",
        help="Composite the live Skier + Signal + Front/Back Handheld HUD directly onto an existing .MOV/.MP4 video",
    )
    parser.add_argument(
        "--overlay-pos",
        choices=("bottom-right", "top-right", "bottom-left", "top-left", "side-by-side"),
        default="bottom-right",
        help="Placement of HUD card when using --overlay-video (default: bottom-right)",
    )
    parser.add_argument("--overlay-scale", type=float, default=0.42, help="Relative HUD card size on video (default: 0.42)")
    parser.add_argument("--max-dim", type=int, default=1920, help="Max output pixel width/height for 4K+ --overlay-video (default: 1920, 0=native)")
    parser.add_argument("--trim-start-s", type=float, default=0.0, help="Start offset (s) in --overlay-video (default: 0)")
    parser.add_argument("--trim-duration-s", type=float, default=-1.0, help="Clip duration (s) in --overlay-video (default: full video)")
    parser.add_argument("--front-pov", action="store_true", help="Mirror skier body to Front View (camera facing skier's chest)")
    parser.add_argument("--video", help="Optional video filename/path to sync in HTML player (auto-detects IMG_9777.MOV on Dec 24)")
    parser.add_argument("--video-t0-ms", type=int, help="Session ts_ms corresponding to video t=0.000s (auto-computed from QuickTime metadata if aligned)")
    args = parser.parse_args()

    target = Path(args.log_path) if args.log_path else find_latest_any_log_path(REPO_ROOT)
    if target is None:
        print("Error: no guide log directory found. Pass a path to events.csv, ski_log.bin, or a log folder.", file=sys.stderr)
        return 1

    try:
        events, hbs, out_dir, src_label = load_any_guide_log(target)
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    extracted = extract_haptic_cues(events, hbs)
    if args.session:
        extracted["default_session_id"] = str(args.session)

    vid_rel = args.video
    vid_t0 = args.video_t0_ms
    vid_sid = args.session
    if vid_rel is None and (out_dir / "IMG_9777.MOV").is_file():
        vid_rel = "IMG_9777.MOV"
        if vid_t0 is None and "2026-12-24_180129" in out_dir.name:
            vid_t0 = 14765210
            vid_sid = "58"
    elif vid_rel is None and (out_dir / "third party video" / "IMG_9786.MOV").is_file():
        vid_rel = "third party video/IMG_9786.MOV"
        if vid_t0 is None and "2026-12-26_165248" in out_dir.name:
            vid_t0 = 4972830
            vid_sid = "83"

    def_sid = extracted["default_session_id"]
    sdata = next((s for s in extracted["sessions"] if s["session_id"] == def_sid), None)
    cue_n = sdata["cue_count"] if sdata else 0
    print(
        f"Loaded {len(events)} events ({len(extracted['sessions'])} sessions) from {out_dir / src_label} "
        f"-> default Session {def_sid} ({cue_n} haptic cues)"
    )

    if not args.no_html:
        html_p = Path(args.html) if args.html else (out_dir / "skier_haptic_viz.html")
        render_interactive_html(
            extracted,
            html_p,
            source_label=f"{out_dir.name}/{src_label}",
            video_rel_path=vid_rel,
            video_session_id=vid_sid,
            video_t0_ts_ms=vid_t0,
        )
        print(f"Wrote interactive HTML player: {html_p}")

    if args.png is not None:
        png_p = (out_dir / "skier_haptic_snapshot.png") if args.png == "__AUTO__" else Path(args.png)
        render_snapshot_png(
            extracted,
            png_p,
            session_id=def_sid,
            at_ms=args.at_ms,
            title_prefix=out_dir.name,
        )
        print(f"Wrote static PNG figure: {png_p}")

    if args.movie is not None or args.overlay_video is not None:
        ov_p = Path(args.overlay_video) if args.overlay_video else None
        if args.movie is None or args.movie == "__AUTO__":
            if ov_p is not None:
                movie_p = out_dir / f"{ov_p.stem}_haptic_overlay.mp4"
            elif args.transparent:
                movie_p = out_dir / "skier_haptic_overlay_alpha.mov"
            else:
                movie_p = out_dir / "skier_haptic_movie.mp4"
        else:
            movie_p = Path(args.movie)
            if args.transparent and movie_p.suffix.lower() != ".mov":
                movie_p = movie_p.with_suffix(".mov")

        render_haptic_movie(
            extracted,
            movie_p,
            out_dir=out_dir,
            session_id=def_sid,
            start_ms=args.start_ms,
            end_ms=args.end_ms,
            duration_s=args.duration_s,
            fps=args.fps,
            width=args.width,
            height=args.height,
            transparent=args.transparent,
            front_pov=args.front_pov,
            overlay_video=ov_p,
            video_t0_ts_ms=args.video_t0_ms,
            overlay_pos=args.overlay_pos,
            overlay_scale=args.overlay_scale,
            max_dim=args.max_dim,
            trim_start_s=args.trim_start_s,
            trim_duration_s=args.trim_duration_s,
        )
        print(f"Wrote haptic movie: {movie_p}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
