#!/usr/bin/env python3
"""Render per-run 2-skier GPS track videos, simple pressed-log strip videos, and aligned camera composites.

For every downhill run in a ski-day folder (`2026-12-23_162837`, `2026-12-24_180129`, `2026-12-26_165248`),
renders H.264 `.mp4` videos into `<DAY_DIR>/run_videos/` at native 1.0x speed:
  1. `<run_id>_combined.mp4` (1280x720, 16:9) — 2-skier GPS tracks on top + simple pressed-log strip below
     (exact 16:9 aspect ratio so iMovie Picture-in-Picture / Split Screen / main track never crops top or bottom).
  2. `<run_id>_tracks.mp4`   (1280x720, 16:9) — standalone 2-skier GPS tracks animation (moving local window
     oriented downhill-up from Guide POV so Left = Skier's Left, plus North-up full-run overview inset).
  3. `<run_id>_strip.mp4`    (1280x270)       — standalone simple pressed-log strip (matching render_review_videos.py:
     no motor-pulse simulation, only logged button/stick holds, 2D stick dot, and steady body-location figure).
  4. `<run_id>_<CLIP>.mp4`   (1920x1080, 16:9) — on Day 2 Run 4 (`run_4_IMG_9777.mp4`), aligns `IMG_9777.MOV`
     (1280x720 top-left, with original audio) against the overlapping window of `run_4_combined.mp4`
     (640x720 2-skier GPS tracks top-right + 1920x360 pressed-log strip below, locked to container frame times).

Usage:
  python3 data/render_run_videos.py --list [--all-days | DAY_DIR]
  python3 data/render_run_videos.py DAY_DIR [--runs run_3 run_4] [--kinds combined,tracks,strip,video] [--workers 4]
  python3 data/render_run_videos.py --all-days [--workers 6]
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import csv
import datetime as dt
import math
from pathlib import Path
import struct
import subprocess
import sys
import time
from typing import Any

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import align_slopes as A  # noqa: E402
import video_sync as VS  # noqa: E402
from timing_review import parse_kv  # noqa: E402

FONT = cv2.FONT_HERSHEY_SIMPLEX
DEFAULT_FPS = 15.0
OUT_W = 1280
TRACKS_H = 720
STRIP_H = 270
COMB_TRACKS_H = 468
COMB_STRIP_H = 252  # 468 + 252 = 720 (exact 16:9)
RELEASE_FADE_S = 0.250

# Timed GMC Race Centre slalom gate windows on Dec 26 (Start Hut -> Finish Scoreboard)
DEC26_RACE_WINDOWS: dict[str, tuple[float, float, str]] = {
    "run_3": (A.ts_epoch("2026-12-26 10:57:40 -0700"), A.ts_epoch("2026-12-26 10:58:20 -0700"), "SLALOM RACE LAP 1"),
    "run_4": (A.ts_epoch("2026-12-26 11:19:56 -0700"), A.ts_epoch("2026-12-26 11:20:41 -0700"), "SLALOM RACE LAP 2"),
    "run_5": (A.ts_epoch("2026-12-26 11:43:08 -0700"), A.ts_epoch("2026-12-26 11:43:44 -0700"), "SLALOM RACE LAP 3"),
    "run_6": (A.ts_epoch("2026-12-26 12:02:10 -0700"), A.ts_epoch("2026-12-26 12:02:45 -0700"), "SLALOM RACE LAP 4"),
}

# BGR palette
BG_MAP = (28, 22, 16)
BG_STRIP = (30, 18, 12)
COL_SKIER = (36, 140, 255)        # bright orange (blind skier bib)
COL_SKIER_TRAIL = (45, 95, 165)
COL_GUIDE = (80, 235, 175)        # bright high-vis lime-green (guide vest)
COL_GUIDE_TRAIL = (75, 145, 105)
COL_FUTURE = (68, 58, 48)

BODY_PTS = {
    "chestL": (38, 70),
    "chestR": (62, 70),
    "armLup": (18, 78),
    "armLlo": (10, 112),
    "armRwr": (90, 112),
}


# --------------------------------------------------------------------------------------------------- utilities
def put(
    img: np.ndarray,
    text: str,
    org: tuple[int, int],
    scale: float = 0.55,
    color: tuple[int, int, int] = (255, 255, 255),
    thick: int = 1,
    outline: bool = False,
) -> None:
    if outline:
        cv2.putText(img, text, org, FONT, scale, (10, 8, 6), thick + 3, cv2.LINE_AA)
    cv2.putText(img, text, org, FONT, scale, color, thick, cv2.LINE_AA)


def fmt_mmss(sec: float) -> str:
    sec = max(0.0, float(sec))
    m = int(sec // 60)
    s = sec - 60 * m
    return f"{m:02d}:{s:04.1f}"


def fmt_wall(unix_s: float, tz: dt.timezone = A.DEFAULT_TZ) -> str:
    return dt.datetime.fromtimestamp(unix_s, tz=tz).strftime("%H:%M:%S.%f")[:-3]


def discover_day_dirs(repo_root: Path) -> list[Path]:
    base = repo_root / "data" / "December-26 data"
    out: list[Path] = []
    if base.is_dir():
        for child in sorted(base.iterdir()):
            if child.is_dir() and (child / "events_aligned.csv").is_file() and list(child.glob("*.slopes")):
                out.append(child)
    return out


def find_slopes_pair(day_dir: Path) -> tuple[Path, Path]:
    """Return (guide_slopes_path, skier_slopes_path)."""
    slopes = sorted(day_dir.glob("*.slopes"))
    skier = [p for p in slopes if "skier" in p.name.lower()]
    guide = [p for p in slopes if "skier" not in p.name.lower()]
    if not skier or not guide:
        raise FileNotFoundError(f"Expected both guide and skier .slopes in {day_dir}, found {[p.name for p in slopes]}")
    return guide[0], skier[0]


def day_timeline_config(day_dir: Path) -> tuple[list[tuple[str, str, str, str]], dict[str, str], dict[int, float]]:
    name = day_dir.name
    if "2026-12-23" in name:
        return A.DEC23_TIMELINE_SEGMENTS, A.DEC23_RUN_TIERS, A.DEC23_SESSION_TS0
    if "2026-12-24" in name:
        return A.DEC24_TIMELINE_SEGMENTS, A.DEC24_RUN_TIERS, A.DEC24_SESSION_TS0
    if "2026-12-26" in name:
        return A.DEC26_TIMELINE_SEGMENTS, A.DEC26_RUN_TIERS, A.DEC26_SESSION_TS0
    raise ValueError(f"Unrecognized ski day directory: {day_dir}")


def build_run_specs(day_dir: Path) -> list[dict[str, Any]]:
    """Return ordered list of downhill run windows for day_dir."""
    segs, tiers, ts0_map = day_timeline_config(day_dir)
    parsed = [(A.ts_epoch(a), A.ts_epoch(b), cat, seg) for a, b, cat, seg in segs]
    runs_order: list[str] = []
    bounds: dict[str, list[float]] = {}
    for t0, t1, cat, seg in parsed:
        if cat == "run":
            if seg not in bounds:
                runs_order.append(seg)
                bounds[seg] = [t0, t1]
            else:
                bounds[seg][0] = min(bounds[seg][0], t0)
                bounds[seg][1] = max(bounds[seg][1], t1)

    # On Dec 24 Run 4, start at IMG_9777.MOV's t=0 (27.5 s earlier in pre_run_4_video_sync_and_transition)
    # so run_4_*.mp4 lines up at 0:00.000 in iMovie with IMG_9777.MOV and includes the 8-button sync taps.
    if "2026-12-24" in day_dir.name and "run_4" in bounds:
        bounds["run_4"][0] = min(bounds["run_4"][0], float(A.DEC24_VIDEO_SYNC["video_t0_unix_s"]))

    specs: list[dict[str, Any]] = []
    for seg in runs_order:
        t0, t1 = bounds[seg]
        sub_segs = [(max(t0, a), min(t1, b), cat, s) for a, b, cat, s in parsed if b > t0 and a < t1]
        specs.append(
            {
                "run_id": seg,
                "t0_unix": t0,
                "t1_unix": t1,
                "duration_s": t1 - t0,
                "tier": tiers.get(seg, ""),
                "sub_segments": sub_segs,
                "ts0_map": ts0_map,
            }
        )
    return specs


# ---------------------------------------------------------------------------------------- camera clip metadata
def _boxes(f, start: int, end: int):
    pos = start
    while pos + 8 <= end:
        f.seek(pos)
        hdr = f.read(8)
        if len(hdr) < 8:
            return
        size, typ = struct.unpack(">I4s", hdr)
        hs = 8
        if size == 1:
            size = struct.unpack(">Q", f.read(8))[0]
            hs = 16
        elif size == 0:
            f.seek(0, 2)
            size = f.tell() - pos
        if size < 8:
            return
        yield typ.decode("latin1", "replace"), pos + hs, pos + size
        pos += size


def _mp4_mvhd_duration_and_ctime(path: Path) -> tuple[float, float | None]:
    mvhd_u: float | None = None
    dur = 0.0
    with path.open("rb") as f:
        f.seek(0, 2)
        fsize = f.tell()
        for t, ms, me in _boxes(f, 0, fsize):
            if t == "moov":
                for t2, s2, _ in _boxes(f, ms, me):
                    if t2 == "mvhd":
                        f.seek(s2)
                        ver = f.read(1)[0]
                        f.read(3)
                        if ver == 0:
                            ct, _mt, ts_scale, d_ticks = struct.unpack(">IIII", f.read(16))
                        else:
                            ct, _mt, ts_scale, d_ticks = struct.unpack(">QQIQ", f.read(28))
                        if ct > 2082844800:
                            mvhd_u = float(ct - 2082844800)
                        if ts_scale > 0:
                            dur = float(d_ticks) / float(ts_scale)
                        break
                break
    if dur <= 0.0:
        cap = cv2.VideoCapture(str(path))
        fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
        n = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0
        cap.release()
        dur = float(n / fps) if fps > 0 and n > 0 else 0.0
    return dur, mvhd_u


def _find_boxes(f, start: int, end: int, path: list[str]):
    for t, s, e in _boxes(f, start, end):
        if t == path[0]:
            if len(path) == 1:
                yield s, e
            else:
                yield from _find_boxes(f, s, e, path[1:])


def container_frame_times(path: Path) -> np.ndarray:
    """Start time (s) of every video frame from the MP4/MOV sample table (time 0 = first frame)."""
    with path.open("rb") as f:
        f.seek(0, 2)
        size = f.tell()
        for ms, me in _find_boxes(f, 0, size, ["moov"]):
            for t, ts_, te in _boxes(f, ms, me):
                if t != "trak":
                    continue
                hd = list(_find_boxes(f, ts_, te, ["mdia", "hdlr"]))
                if not hd:
                    continue
                f.seek(hd[0][0] + 8)
                if f.read(4) != b"vide":
                    continue
                md = list(_find_boxes(f, ts_, te, ["mdia", "mdhd"]))[0]
                f.seek(md[0])
                ver = f.read(1)[0]
                f.read(3)
                f.read(16 if ver == 1 else 8)
                (timescale,) = struct.unpack(">I", f.read(4))
                st = list(_find_boxes(f, ts_, te, ["mdia", "minf", "stbl", "stts"]))[0]
                f.seek(st[0] + 4)
                n_entries = struct.unpack(">I", f.read(4))[0]
                deltas: list[int] = []
                for _ in range(n_entries):
                    cnt, delta = struct.unpack(">II", f.read(8))
                    deltas.extend([delta] * cnt)
                return np.concatenate([[0], np.cumsum(deltas)[:-1]]) / float(timescale)
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    n_f = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    cap.release()
    return np.arange(max(1, n_f), dtype=float) / float(fps)


def ensure_mux_tool() -> Path | None:
    out = HERE / ".build" / "mux_audio"
    src = HERE / "mux_audio.swift"
    if not src.is_file():
        return None
    if not out.exists() or out.stat().st_mtime < src.stat().st_mtime:
        out.parent.mkdir(exist_ok=True)
        res = subprocess.run(["swiftc", "-O", "-o", str(out), str(src)], capture_output=True)
        if res.returncode != 0:
            return None
    return out


def discover_camera_clips(day_dir: Path) -> list[dict[str, Any]]:
    """Return list of {name, t0_unix, t1_unix, ...} for raw camera videos overlapping this day."""
    clips: list[dict[str, Any]] = []
    if "2026-12-24" in day_dir.name:
        v = day_dir / "IMG_9777.MOV"
        if v.is_file():
            t0 = float(A.DEC24_VIDEO_SYNC["video_t0_unix_s"])
            clips.append(
                {
                    "name": "IMG_9777.MOV",
                    "stem": "IMG_9777",
                    "path": v,
                    "t0_unix": t0,
                    "t1_unix": t0 + float(A.DEC24_VIDEO_SYNC["video_duration_s"]),
                    "sync_note": "8-button sync +/-15 ms",
                    "render_aligned_run_video": True,
                }
            )
    elif "2026-12-26" in day_dir.name:
        known: set[str] = set()
        # Aligned camera+GPS+strip jobs requested for Day 3 (Dec 26):
        #   race_2 (GX010006, Run 4), race_3 (IMG_9787, Run 5), race_4_gopro (GX010007 72..192s, Run 6)
        dec26_aligned_specs: dict[str, dict[str, Any]] = {
            "GX010006": {
                "stem": "race_2",
                "sync_note": "mvhd + 3.261s audio sync +/-500 ms",
                "render_aligned_run_video": True,
                "max_fps": 30.0,
            },
            "IMG_9787": {
                "stem": "race_3",
                "sync_note": "creationdate + 0.45s +/-500 ms",
                "render_aligned_run_video": True,
            },
            "GX010007": {
                "stem": "race_4_gopro",
                "sync_note": "mvhd + 3.261s audio sync +/-500 ms",
                "render_aligned_run_video": True,
                "trim_start_s": 72.0,
                "trim_dur_s": 120.0,
                "max_fps": 30.0,
            },
        }
        for cname in VS.CLIPS:
            info = VS.clip_info(cname)
            if info["file"].is_file():
                dur, _ = _mp4_mvhd_duration_and_ctime(info["file"])
                t0 = VS.TS0_UNIX_S + (info["t0_ts_ms"] + info["offset_ms"]) / 1000.0
                entry: dict[str, Any] = {
                    "name": info["file"].name,
                    "path": info["file"],
                    "t0_unix": t0,
                    "t1_unix": t0 + dur,
                }
                if cname in dec26_aligned_specs:
                    entry.update(dec26_aligned_specs[cname])
                clips.append(entry)
                known.add(info["file"].name)
        # Afternoon Whistler GoPro multi-chapter 0008 (GX010008..GX050008; chapters 1-3 rendered as aligned videos)
        gopro_dir = day_dir / "gopro video" / "DCIM" / "100GOPRO"
        ch08 = sorted(gopro_dir.glob("GX0*0008.MP4")) if gopro_dir.is_dir() else []
        cursor_u: float | None = None
        for ch_idx, p in enumerate(ch08, start=1):
            dur, mvhd_u = _mp4_mvhd_duration_and_ctime(p)
            if cursor_u is None and mvhd_u is not None:
                cursor_u = mvhd_u + 3.261  # audio-calibrated GoPro mvhd offset
            if cursor_u is not None:
                stem = p.stem
                entry = {
                    "name": p.name,
                    "stem": stem,
                    "path": p,
                    "t0_unix": cursor_u,
                    "t1_unix": cursor_u + dur,
                    "sync_note": f"mvhd + 3.261s ch.{ch_idx} +/-500 ms",
                    "render_aligned_run_video": stem in {"GX010008", "GX020008", "GX030008"},
                    "max_fps": 30.0,
                }
                clips.append(entry)
                cursor_u += dur
                known.add(p.name)
        phone_dir = day_dir / "third party video"
        if phone_dir.is_dir():
            for p in sorted(phone_dir.glob("IMG_*.MOV")):
                if p.name in known:
                    continue
                dur, mvhd_u = _mp4_mvhd_duration_and_ctime(p)
                if mvhd_u is not None:
                    t0 = mvhd_u + 0.45
                    clips.append({"name": p.name, "t0_unix": t0, "t1_unix": t0 + dur})
    return sorted(clips, key=lambda c: c["t0_unix"])


# -------------------------------------------------------------------------------------- events & GPS precompute
def load_aligned_presses(day_dir: Path) -> tuple[list[dict[str, Any]], list[tuple[float, str, dict[str, str]]]]:
    """Load non-simulated physical press intervals on aligned_unix_s clock from events_aligned.csv.

    Follows timing_review.load_events() semantics:
      - STEER: [ts_ms .. ts_ms + duration_ms]
      - SPEED / STOP: [ts_ms .. ts_ms + hold_ms] (physical button hold when present)
      - ESTOP: [START ts_ms .. START ts_ms + END duration_ms]
    Also attaches Dec 24 Run 2 unplugged-right-chest notes and link-disconnected status.
    """
    ev_path = day_dir / "events_aligned.csv"
    rows = [r for r in csv.DictReader(ev_path.open()) if r.get("aligned_unix_s")]
    rows.sort(key=lambda r: (r["session_id"], int(r["ts_ms"])))

    estop_dur_by_key: dict[tuple[str, int], int] = {}
    for r in rows:
        if r["type"] == "ESTOP" and r["subtype"].startswith("END"):
            estop_dur_by_key[(r["session_id"], int(r["ts_ms"]))] = int(r["duration_ms"] or 0)

    unplug_t0, unplug_t1 = (
        A.ts_epoch(A.DEC24_R2_UNPLUGGED_RIGHT_WINDOW[0]),
        A.ts_epoch(A.DEC24_R2_UNPLUGGED_RIGHT_WINDOW[1]),
    )
    is_dec24 = "2026-12-24" in day_dir.name

    presses: list[dict[str, Any]] = []
    mode_timeline: list[tuple[float, str, dict[str, str]]] = []
    for r in rows:
        u0 = float(r["aligned_unix_s"])
        sid = r["session_id"]
        ts = int(r["ts_ms"])
        dur_ms = int(r["duration_ms"] or 0)
        t, sub = r["type"], r["subtype"]
        mode_info = {
            "steer": r.get("steer_mode", ""),
            "speed": r.get("speed_mode", ""),
            "stop": r.get("stop_btn", ""),
            "estop": r.get("estop_mode", ""),
        }
        mode_timeline.append((u0, sid, mode_info))

        kv = parse_kv(r.get("detail", ""))
        ev: dict[str, Any] | None = None
        if t == "STEER":
            mag = float(kv.get("peak_x", "1.0"))
            ev = {
                "kind": "STEER",
                "sub": sub,
                "hold_ms": dur_ms,
                "x": mag if sub == "RIGHT" else -mag,
                "mode": r.get("steer_mode", ""),
            }
        elif t in ("SPEED", "STOP"):
            hold_ms = int(float(kv["hold_ms"])) if "hold_ms" in kv else dur_ms
            ev = {
                "kind": t,
                "sub": sub,
                "hold_ms": max(40, hold_ms),
                "x": 0.0,
                "mode": r.get("steer_mode", ""),
            }
        elif t == "ESTOP" and sub.startswith("START"):
            edur = estop_dur_by_key.get((sid, ts), dur_ms)
            ev = {
                "kind": "ESTOP",
                "sub": sub.replace("START_", ""),
                "hold_ms": max(80, edur),
                "x": 0.0,
                "mode": r.get("steer_mode", ""),
            }
        if ev is not None:
            note = ""
            unplugged = False
            if r.get("signal_validity") == "unlinked_no_skier":
                note = " [no radio link]"
                unplugged = True
            elif is_dec24 and unplug_t0 <= u0 <= unplug_t1:
                if t == "STEER" and sub == "RIGHT":
                    note = " [R chest unplugged]"
                    unplugged = True
                elif t == "STOP":
                    note = " [used as Turn Right]"
            ev.update(
                session_id=sid,
                ts_ms=ts,
                u0=u0,
                u1=u0 + ev["hold_ms"] / 1000.0,
                note=note,
                unplugged=unplugged,
                modes=mode_info,
            )
            presses.append(ev)

    presses.sort(key=lambda e: e["u0"])
    mode_timeline.sort(key=lambda x: x[0])
    return presses, mode_timeline


class SmoothTrack:
    """Projects lat/lon to local East/North meters and evaluates velocity-aware Hermite positions."""

    def __init__(self, raw_pts: np.ndarray, lat0: float, lon0: float) -> None:
        self.raw = raw_pts
        self.lat0 = lat0
        self.lon0 = lon0
        self.m_per_deg_lat = 111132.92
        self.m_per_deg_lon = 111412.84 * math.cos(math.radians(lat0))
        self.t = raw_pts[:, 0].astype(float)
        self.x = (raw_pts[:, 2] - lon0) * self.m_per_deg_lon
        self.y = (raw_pts[:, 1] - lat0) * self.m_per_deg_lat
        self.alt = raw_pts[:, 3].astype(float)
        self.course = raw_pts[:, 4].astype(float)
        self.spd = np.maximum(0.0, raw_pts[:, 5].astype(float))

        # Velocity vectors (East, North) at each GPS sample for smooth Hermite curves
        n = len(self.t)
        self.vx = np.zeros(n, dtype=float)
        self.vy = np.zeros(n, dtype=float)
        for i in range(n):
            c_deg = self.course[i]
            s = self.spd[i]
            if c_deg >= 0.0 and s >= 0.8:
                rad = math.radians(c_deg)
                self.vx[i] = s * math.sin(rad)
                self.vy[i] = s * math.cos(rad)
            elif 0 < i < n - 1 and (self.t[i + 1] - self.t[i - 1]) <= 12.0:
                dt_s = max(1e-3, self.t[i + 1] - self.t[i - 1])
                self.vx[i] = (self.x[i + 1] - self.x[i - 1]) / dt_s
                self.vy[i] = (self.y[i + 1] - self.y[i - 1]) / dt_s

    def eval_at(self, u: float) -> tuple[float, float, float, float, float]:
        """Return (x_m, y_m, alt_m, speed_mps, heading_rad_east_north) at unix time u."""
        n = len(self.t)
        if n == 0:
            return (0.0, 0.0, 0.0, 0.0, math.pi / 2)
        if u <= self.t[0]:
            hdg = math.atan2(self.vy[0], self.vx[0]) if hypot2(self.vx[0], self.vy[0]) > 0.2 else math.pi / 2
            return (float(self.x[0]), float(self.y[0]), float(self.alt[0]), float(self.spd[0]), hdg)
        if u >= self.t[-1]:
            hdg = math.atan2(self.vy[-1], self.vx[-1]) if hypot2(self.vx[-1], self.vy[-1]) > 0.2 else math.pi / 2
            return (float(self.x[-1]), float(self.y[-1]), float(self.alt[-1]), float(self.spd[-1]), hdg)

        idx = int(np.searchsorted(self.t, u, side="right"))
        i0 = max(0, idx - 1)
        i1 = min(n - 1, idx)
        t0, t1 = float(self.t[i0]), float(self.t[i1])
        dt_s = t1 - t0
        if dt_s <= 1e-6:
            return (float(self.x[i0]), float(self.y[i0]), float(self.alt[i0]), float(self.spd[i0]), math.pi / 2)

        s = (u - t0) / dt_s
        x0, y0 = float(self.x[i0]), float(self.y[i0])
        x1, y1 = float(self.x[i1]), float(self.y[i1])
        alt = (1.0 - s) * float(self.alt[i0]) + s * float(self.alt[i1])

        chord = math.hypot(x1 - x0, y1 - y0)
        # Use cubic Hermite when moving continuously across normal <= 6 s GPS intervals; else linear
        if dt_s <= 6.5 and chord >= 1.5 and (self.spd[i0] >= 0.8 or self.spd[i1] >= 0.8):
            # Clamp tangent magnitudes to 1.5x chord so stationary/noisy courses never loop
            max_m = 1.5 * chord
            m0x, m0y = self.vx[i0] * dt_s, self.vy[i0] * dt_s
            m1x, m1y = self.vx[i1] * dt_s, self.vy[i1] * dt_s
            l0 = math.hypot(m0x, m0y)
            if l0 > max_m and l0 > 0:
                m0x, m0y = m0x * max_m / l0, m0y * max_m / l0
            l1 = math.hypot(m1x, m1y)
            if l1 > max_m and l1 > 0:
                m1x, m1y = m1x * max_m / l1, m1y * max_m / l1

            s2, s3 = s * s, s * s * s
            h00 = 2 * s3 - 3 * s2 + 1
            h10 = s3 - 2 * s2 + s
            h01 = -2 * s3 + 3 * s2
            h11 = s3 - s2
            px = h00 * x0 + h10 * m0x + h01 * x1 + h11 * m1x
            py = h00 * y0 + h10 * m0y + h01 * y1 + h11 * m1y

            dh00 = 6 * s2 - 6 * s
            dh10 = 3 * s2 - 4 * s + 1
            dh01 = -6 * s2 + 6 * s
            dh11 = 3 * s2 - 2 * s
            dx = (dh00 * x0 + dh10 * m0x + dh01 * x1 + dh11 * m1x) / dt_s
            dy = (dh00 * y0 + dh10 * m0y + dh01 * y1 + dh11 * m1y) / dt_s
            spd = (1.0 - s) * float(self.spd[i0]) + s * float(self.spd[i1])
            hdg = math.atan2(dy, dx) if hypot2(dx, dy) > 0.1 else math.atan2(y1 - y0, x1 - x0)
            return (px, py, alt, spd, hdg)

        px = (1.0 - s) * x0 + s * x1
        py = (1.0 - s) * y0 + s * y1
        spd = 0.0 if dt_s > 15.0 else ((1.0 - s) * float(self.spd[i0]) + s * float(self.spd[i1]))
        hdg = math.atan2(y1 - y0, x1 - x0) if chord > 0.3 else math.pi / 2
        return (px, py, alt, spd, hdg)


def hypot2(a: float, b: float) -> float:
    return math.hypot(a, b)


def compute_macro_downhill_angles(sample_u: np.ndarray, sx: np.ndarray, sy: np.ndarray) -> np.ndarray:
    """Compute heavily smoothed macro-trail downhill direction (rad in East/North) at each frame.

    Uses a wide spatial/temporal Gaussian lookahead+lookbehind (sigma = 22 s) on moving displacements
    so individual 2-4 s ski turns do NOT rotate the camera, while 90-deg trail bends over a long run
    keep downhill flowing Bottom -> Top on screen (Left on screen = Skier's Left).
    """
    n = len(sample_u)
    if n < 2:
        return np.full(n, math.pi / 2, dtype=float)
    dt_f = max(1e-3, float(sample_u[1] - sample_u[0]))
    vx = np.gradient(sx) / dt_f
    vy = np.gradient(sy) / dt_f
    spd = np.hypot(vx, vy)

    # Weight moving samples strongly so stationary mid-run pauses lock a steady camera heading
    w = np.clip((spd - 0.6) / 2.5, 0.02, 1.0)
    wx = vx * w
    wy = vy * w

    sigma_frames = max(3, int(round(22.0 / dt_f)))
    half = min(n - 1, sigma_frames * 3)
    k_idx = np.arange(-half, half + 1, dtype=float)
    kernel = np.exp(-0.5 * (k_idx / max(1.0, float(sigma_frames))) ** 2)
    kernel /= kernel.sum()

    sm_x = np.convolve(np.pad(wx, (half, half), mode="edge"), kernel, mode="valid")
    sm_y = np.convolve(np.pad(wy, (half, half), mode="edge"), kernel, mode="valid")

    fallback_dx = float(sx[-1] - sx[0])
    fallback_dy = float(sy[-1] - sy[0])
    default_ang = math.atan2(fallback_dy, fallback_dx) if hypot2(fallback_dx, fallback_dy) > 1.0 else math.pi / 2

    ang = np.empty(n, dtype=float)
    last = default_ang
    for i in range(n):
        if hypot2(sm_x[i], sm_y[i]) > 0.08:
            last = math.atan2(sm_y[i], sm_x[i])
        ang[i] = last
    # Unwrap + second light pass to prevent any seam wiggle across long pauses
    unwrapped = np.unwrap(ang)
    s2 = max(2, int(round(6.0 / dt_f)))
    h2 = min(n - 1, s2 * 2)
    if h2 >= 2:
        k2 = np.exp(-0.5 * (np.arange(-h2, h2 + 1, dtype=float) / float(s2)) ** 2)
        k2 /= k2.sum()
        unwrapped = np.convolve(np.pad(unwrapped, (h2, h2), mode="edge"), k2, mode="valid")
    return unwrapped


# --------------------------------------------------------------------------------------------- strip rendering
def dots_for(e: dict[str, Any]) -> list[str]:
    if e.get("unplugged"):
        return []
    if e.get("note") == " [used as Turn Right]":
        return ["armLup"]
    k = e["kind"]
    if k == "STEER":
        left = e["x"] < 0
        if e.get("mode") == "2-ARM":
            return ["armLlo" if left else "armRwr"]
        return ["chestL" if left else "chestR"]
    if k == "SPEED":
        return ["armLlo" if e["sub"] == "FASTER" else "armLup"]
    if k == "STOP":
        return ["armLup", "armLlo"]
    if k == "ESTOP":
        return ["chestL", "chestR", "armLup", "armLlo", "armRwr"]
    return []


def chip_for(e: dict[str, Any]) -> tuple[str, tuple[int, int, int]]:
    k = e["kind"]
    note = e.get("note", "")
    if k == "STEER":
        txt = f"Stick {e['sub']}  x {e['x']:+.2f}{note}"
        col = (95, 95, 105) if e.get("unplugged") else ((215, 130, 30) if e["x"] < 0 else (45, 115, 235))
        return txt, col
    if k == "SPEED":
        txt = ("Blue paddle: FASTER" if e["sub"] == "FASTER" else "Red paddle: SLOWER") + note
        col = (210, 110, 30) if e["sub"] == "FASTER" else (60, 60, 200)
        return txt, col
    if k == "STOP":
        return "Front M5: STOP" + note, (30, 155, 210)
    return f"E-STOP ({e['sub']}){note}", (35, 35, 230)


def draw_strip_panel(
    width: int,
    height: int,
    u: float,
    g_ts_ms: float | None,
    session_id: str,
    info_lines: list[str],
    active: list[dict[str, Any]],
    recent: list[dict[str, Any]],
) -> np.ndarray:
    """Render the simple non-simulated pressed-log strip (same design as render_review_videos.py)."""
    img = np.full((height, width, 3), BG_STRIP, np.uint8)
    cv2.line(img, (0, 0), (width, 0), (95, 80, 65), 2)
    sc = height / 270.0

    # Left: clock & context lines
    y = int(32 * sc)
    if g_ts_ms is not None:
        put(img, f"guide ts_ms {int(round(g_ts_ms))}  (S{session_id})", (18, y), 0.74 * sc, (255, 255, 255), 2)
    else:
        put(img, "guide ts_ms -- (unlinked)", (18, y), 0.74 * sc, (190, 180, 170), 2)
    y += int(28 * sc)
    put(img, f"wall {fmt_wall(u)} (-07:00)", (18, y), 0.62 * sc, (210, 200, 190), 1)
    y += int(25 * sc)
    for ln in info_lines:
        put(img, ln, (18, y), 0.49 * sc, (180, 170, 158), 1)
        y += int(20 * sc)

    # Middle: PRESSED (per log) chips
    x0 = int(width * 0.43)
    put(img, "PRESSED (per log, no pulse simulation)", (x0, int(28 * sc)), 0.52 * sc, (170, 160, 150), 1)
    cy = int(44 * sc)
    shown = 0
    box_h = max(24, int(33 * sc))
    for e in active:
        s, col = chip_for(e)
        (tw, _), _ = cv2.getTextSize(s, FONT, 0.66 * sc, 2)
        cv2.rectangle(img, (x0, cy), (x0 + tw + 20, cy + box_h), col, -1)
        put(img, s, (x0 + 10, cy + int(23 * sc)), 0.66 * sc, (255, 255, 255), 2)
        cy += int(40 * sc)
        shown += 1
        if shown >= 4:
            break
    if shown < 4:
        rbox_h = max(22, int(28 * sc))
        for e in recent:
            s, _ = chip_for(e)
            s += "  (released)"
            (tw, _), _ = cv2.getTextSize(s, FONT, 0.56 * sc, 1)
            cv2.rectangle(img, (x0, cy), (x0 + tw + 18, cy + rbox_h), (70, 55, 50), -1)
            put(img, s, (x0 + 9, cy + int(19 * sc)), 0.56 * sc, (190, 180, 170), 1)
            cy += int(35 * sc)
            shown += 1
            if shown >= 4:
                break
    if not shown:
        put(img, "nothing pressed", (x0, int(74 * sc)), 0.66 * sc, (130, 120, 110), 1)

    # Right: 2D stick circle + simple body location stick figure
    rad = int(58 * sc)
    sx = width - int(310 * sc)
    sy = int(106 * sc)
    cv2.circle(img, (sx, sy), rad, (125, 110, 95), 2, cv2.LINE_AA)
    cv2.line(img, (sx - rad, sy), (sx + rad, sy), (80, 70, 60), 1)
    cv2.line(img, (sx, sy - rad), (sx, sy + rad), (80, 70, 60), 1)
    steer = next((e for e in active if e["kind"] == "STEER"), None)
    dx = int((rad - 8) * float(steer["x"])) if steer else 0
    dot_col = (215, 130, 30) if (steer and steer["x"] < 0) else ((45, 115, 235) if steer else (150, 140, 130))
    cv2.circle(img, (sx + dx, sy), max(6, int(10 * sc)), dot_col, -1, cv2.LINE_AA)
    put(img, "stick", (sx - int(18 * sc), sy + rad + int(22 * sc)), 0.48 * sc, (170, 160, 150), 1)

    fx = width - int(180 * sc)
    fy = int(24 * sc)
    fsc = 0.90 * sc

    def P(px: float, py: float) -> tuple[int, int]:
        return (int(fx + px * fsc), int(fy + py * fsc))

    bcol = (225, 215, 205)
    cv2.circle(img, P(50, 22), max(6, int(16 * fsc)), bcol, 2, cv2.LINE_AA)
    for a, b in [
        ((50, 38), (50, 120)),
        ((50, 56), (14, 78)),
        ((14, 78), (10, 112)),
        ((50, 56), (86, 78)),
        ((86, 78), (90, 112)),
        ((50, 120), (30, 198)),
        ((50, 120), (70, 198)),
    ]:
        cv2.line(img, P(*a), P(*b), bcol, 2, cv2.LINE_AA)

    on: set[str] = set()
    for e in active:
        on.update(dots_for(e))
    for name, (bx, by) in BODY_PTS.items():
        if name in on:
            cv2.circle(img, P(bx, by), max(5, int(9 * sc)), (255, 255, 255), -1, cv2.LINE_AA)
            cv2.circle(img, P(bx, by), max(4, int(7 * sc)), (38, 38, 235), -1, cv2.LINE_AA)

    put(img, "approx. body location,", (width - int(224 * sc), height - int(26 * sc)), 0.39 * sc, (150, 140, 130), 1)
    put(img, "steady while pressed", (width - int(224 * sc), height - int(11 * sc)), 0.39 * sc, (150, 140, 130), 1)
    return img


# -------------------------------------------------------------------------------------------- tracks rendering
def _poly(img: np.ndarray, pts: np.ndarray, color: tuple[int, int, int], thick: int) -> None:
    if len(pts) >= 2:
        arr = np.ascontiguousarray(pts, dtype=np.int32).reshape(-1, 1, 2)
        cv2.polylines(img, [arr], False, color, thick, cv2.LINE_AA)


def _world_to_screen(
    wx: np.ndarray | float,
    wy: np.ndarray | float,
    cam_x: float,
    cam_y: float,
    up_ang: float,
    scale: float,
    cx_px: float,
    cy_px: float,
) -> tuple[Any, Any]:
    """Rotate world (East=wx, North=wy) so `up_ang` points straight UP (-Y in image pixels).

    If up_ang = pi/2 (due North): forward=(0,1), right=(1,0) -> East is +screen_x, North is -screen_y.
    If skier travels in direction up_ang:
      - Skier's forward (downhill) is UP on screen (-screen_y).
      - Skier's RIGHT (up_ang - pi/2) is RIGHT on screen (+screen_x).
      - Skier's LEFT  (up_ang + pi/2) is LEFT on screen  (-screen_x).
    """
    dx = wx - cam_x
    dy = wy - cam_y
    ux, uy = math.cos(up_ang), math.sin(up_ang)
    rx, ry = math.sin(up_ang), -math.cos(up_ang)  # 90 deg clockwise from up_ang = Skier's Right
    sx = cx_px + (dx * rx + dy * ry) * scale
    sy = cy_px - (dx * ux + dy * uy) * scale
    return sx, sy


def draw_tracks_panel(
    width: int,
    height: int,
    idx: int,
    ctx: dict[str, Any],
    active_presses: list[dict[str, Any]],
) -> np.ndarray:
    img = np.full((height, width, 3), BG_MAP, np.uint8)
    u = float(ctx["u"][idx])
    cam_x = float(ctx["cam_x"][idx])
    cam_y = float(ctx["cam_y"][idx])
    up_ang = float(ctx["up_ang"][idx])
    view_span_m = float(ctx["view_span_m"][idx])
    scale = height / max(40.0, view_span_m)
    cx_px = width * 0.50
    cy_px = height * 0.56  # slightly below center so downhill lookahead has extra room

    # 1. Moving world-fixed 25 m / 100 m ground grid
    half_diag_m = 0.65 * math.hypot(width, height) / scale
    step_m = 25.0
    gx0 = int(math.floor((cam_x - half_diag_m) / step_m)) * int(step_m)
    gx1 = int(math.ceil((cam_x + half_diag_m) / step_m)) * int(step_m)
    gy0 = int(math.floor((cam_y - half_diag_m) / step_m)) * int(step_m)
    gy1 = int(math.ceil((cam_y + half_diag_m) / step_m)) * int(step_m)

    for gx in range(gx0, gx1 + 1, int(step_m)):
        p1x, p1y = _world_to_screen(float(gx), float(gy0), cam_x, cam_y, up_ang, scale, cx_px, cy_px)
        p2x, p2y = _world_to_screen(float(gx), float(gy1), cam_x, cam_y, up_ang, scale, cx_px, cy_px)
        col = (56, 46, 36) if gx % 100 == 0 else (38, 31, 23)
        cv2.line(img, (int(p1x), int(p1y)), (int(p2x), int(p2y)), col, 1, cv2.LINE_8)
    for gy in range(gy0, gy1 + 1, int(step_m)):
        p1x, p1y = _world_to_screen(float(gx0), float(gy), cam_x, cam_y, up_ang, scale, cx_px, cy_px)
        p2x, p2y = _world_to_screen(float(gx1), float(gy), cam_x, cam_y, up_ang, scale, cx_px, cy_px)
        col = (56, 46, 36) if gy % 100 == 0 else (38, 31, 23)
        cv2.line(img, (int(p1x), int(p1y)), (int(p2x), int(p2y)), col, 1, cv2.LINE_8)

    # 2. Project 2 Hz background trail + 24 Hz recent 12-second wake (O(1) per frame even on 50-min runs)
    bg_i = int(np.searchsorted(ctx["bg_u"], u)) if "bg_u" in ctx else (idx // ctx["bg_stride"])
    sx_bg, sy_bg = _world_to_screen(ctx["sx_bg"], ctx["sy_bg"], cam_x, cam_y, up_ang, scale, cx_px, cy_px)
    gx_bg, gy_bg = _world_to_screen(ctx["gx_bg"], ctx["gy_bg"], cam_x, cam_y, up_ang, scale, cx_px, cy_px)
    s_bg_px = np.column_stack([sx_bg, sy_bg]).astype(np.int32)
    g_bg_px = np.column_stack([gx_bg, gy_bg]).astype(np.int32)

    # Future path preview (faint)
    if bg_i + 1 < len(s_bg_px):
        _poly(img, s_bg_px[bg_i:], COL_FUTURE, 1)

    # Past full run trails
    if bg_i >= 1:
        _poly(img, g_bg_px[: bg_i + 1], COL_GUIDE_TRAIL, 2)
        _poly(img, s_bg_px[: bg_i + 1], COL_SKIER_TRAIL, 2)

    # Bright recent 12-second wake at full frame rate
    wake_n = int(round(12.0 * ctx["fps"]))
    w0 = max(0, idx - wake_n)
    sx_w, sy_w = _world_to_screen(ctx["sx"][w0 : idx + 1], ctx["sy"][w0 : idx + 1], cam_x, cam_y, up_ang, scale, cx_px, cy_px)
    gx_w, gy_w = _world_to_screen(ctx["gx"][w0 : idx + 1], ctx["gy"][w0 : idx + 1], cam_x, cam_y, up_ang, scale, cx_px, cy_px)
    if len(sx_w) >= 2:
        _poly(img, np.column_stack([gx_w, gy_w]), COL_GUIDE, 3)
        _poly(img, np.column_stack([sx_w, sy_w]), COL_SKIER, 4)

    # 3. Actual RawGPS.csv sample ticks visited in the last 18 s (shows real ~2-3 s GPS fix spacing)
    for raw_t, rx, ry, rcol in (
        (ctx["g_raw_t"], ctx["g_raw_x"], ctx["g_raw_y"], (150, 240, 195)),
        (ctx["s_raw_t"], ctx["s_raw_x"], ctx["s_raw_y"], (130, 195, 255)),
    ):
        m = (raw_t >= u - 18.0) & (raw_t <= u)
        if np.any(m):
            pxs, pys = _world_to_screen(rx[m], ry[m], cam_x, cam_y, up_ang, scale, cx_px, cy_px)
            for px_i, py_i in zip(pxs.astype(int), pys.astype(int)):
                if 0 <= px_i < width and 0 <= py_i < height:
                    cv2.circle(img, (px_i, py_i), 3, rcol, -1, cv2.LINE_AA)

    # 4. Command cue markers pinned on the Skier's track within [-30 s .. +0 s]
    for cm in ctx["cue_markers"]:
        dt_c = u - cm["u0"]
        if dt_c < 0.0 or dt_c > 30.0:
            continue
        mx, my = _world_to_screen(cm["sx"], cm["sy"], cam_x, cam_y, up_ang, scale, cx_px, cy_px)
        imx, imy = int(round(mx)), int(round(my))
        if not (-30 <= imx < width + 30 and -30 <= imy < height + 30):
            continue
        is_live = u <= cm["u1"]
        r_m = 9 if is_live else 6
        col = cm["color"]
        if cm["unplugged"]:
            cv2.circle(img, (imx, imy), r_m, (120, 120, 120), 1, cv2.LINE_AA)
        else:
            cv2.circle(img, (imx, imy), r_m + 2, (255, 255, 255) if is_live else (25, 20, 15), -1, cv2.LINE_AA)
            cv2.circle(img, (imx, imy), r_m, col, -1, cv2.LINE_AA)
        if dt_c <= 14.0 or is_live:
            put(img, cm["tag"], (imx + 10, imy + 4), 0.44, (255, 255, 255) if is_live else col, 1, True)

    # 5. Guide <-> Skier distance connector + live pucks & heading arrows
    cur_sx, cur_sy = int(round(float(sx_w[-1]))), int(round(float(sy_w[-1])))
    cur_gx, cur_gy = int(round(float(gx_w[-1]))), int(round(float(gy_w[-1])))
    sep_m = float(ctx["sep_m"][idx])

    cv2.line(img, (cur_gx, cur_gy), (cur_sx, cur_sy), (185, 185, 185), 1, cv2.LINE_AA)
    mid_x, mid_y = (cur_gx + cur_sx) // 2, (cur_gy + cur_sy) // 2
    put(img, f"{sep_m:.1f} m", (mid_x + 8, mid_y - 6), 0.46, (235, 230, 220), 1, True)

    for px_i, py_i, hdg_w, col, lbl, l_off in (
        (cur_gx, cur_gy, float(ctx["ghdg"][idx]), COL_GUIDE, "GUIDE", (14, 18)),
        (cur_sx, cur_sy, float(ctx["shdg"][idx]), COL_SKIER, "SKIER", (14, -10)),
    ):
        # Heading in screen coords: screen_up = up_ang -> screen angle from +X
        rel = hdg_w - up_ang
        # forward along up_ang is (0, -1); right (up_ang - pi/2) is (+1, 0)
        ax = int(round(px_i + 22.0 * (-math.sin(rel))))
        ay = int(round(py_i - 22.0 * math.cos(rel)))
        cv2.arrowedLine(img, (px_i, py_i), (ax, ay), (255, 255, 255), 3, cv2.LINE_AA, tipLength=0.35)
        cv2.arrowedLine(img, (px_i, py_i), (ax, ay), col, 2, cv2.LINE_AA, tipLength=0.35)
        cv2.circle(img, (px_i, py_i), 10, (255, 255, 255), -1, cv2.LINE_AA)
        cv2.circle(img, (px_i, py_i), 8, col, -1, cv2.LINE_AA)
        put(img, lbl, (px_i + l_off[0], py_i + l_off[1]), 0.52, col, 2, True)

    # Big live directional cue banner at top-center when a press is active
    if active_presses:
        top_txt, top_col = chip_for(active_presses[0])
        (tw, _), _ = cv2.getTextSize(top_txt, FONT, 0.65, 2)
        bx0 = max(370, (width - tw - 28) // 2)
        cv2.rectangle(img, (bx0, 12), (bx0 + tw + 28, 46), top_col, -1)
        cv2.rectangle(img, (bx0, 12), (bx0 + tw + 28, 46), (255, 255, 255), 1)
        put(img, top_txt, (bx0 + 14, 36), 0.65, (255, 255, 255), 2)

    # 6. Top-left HUD card (run info + live speeds/altitudes)
    hud_h = 122 if height >= 560 else 108
    hud_w = 358
    sub = img[10 : 10 + hud_h, 12 : 12 + hud_w]
    dark = np.full_like(sub, (18, 14, 10))
    cv2.addWeighted(dark, 0.78, sub, 0.22, 0, sub)
    cv2.rectangle(img, (12, 10), (12 + hud_w, 10 + hud_h), (85, 75, 65), 1)

    el_s = u - ctx["t0_unix"]
    put(img, f"{ctx['day_label']}  {ctx['run_id']}", (22, 32), 0.60, (255, 255, 255), 2)
    seg_badge, seg_col = ctx["seg_status"][idx]
    put(img, f"{fmt_mmss(el_s)} / {fmt_mmss(ctx['duration_s'])}   [{seg_badge}]", (22, 54), 0.47, seg_col, 1)

    s_spd = float(ctx["sspd"][idx])
    g_spd = float(ctx["gspd"][idx])
    s_alt = float(ctx["salt"][idx])
    g_alt = float(ctx["galt"][idx])
    put(img, f"SKIER  {s_spd * 3.6:4.1f} km/h ({s_spd:3.1f} m/s)  alt {s_alt:4.0f}m", (22, 80), 0.46, COL_SKIER, 1)
    put(img, f"GUIDE  {g_spd * 3.6:4.1f} km/h ({g_spd:3.1f} m/s)  alt {g_alt:4.0f}m", (22, 102), 0.46, COL_GUIDE, 1)
    if hud_h >= 120:
        put(img, f"Guide-Skier dist: {sep_m:4.1f} m   ({ctx['tier']})", (22, 122), 0.42, (195, 185, 175), 1)

    # 7. Bottom-left orientation note, North compass & 25 m scale bar
    comp_cx, comp_cy = 44, height - 48
    cv2.circle(img, (comp_cx, comp_cy), 26, (25, 20, 15), -1, cv2.LINE_AA)
    cv2.circle(img, (comp_cx, comp_cy), 26, (110, 95, 80), 1, cv2.LINE_AA)
    # True North is world angle pi/2 -> relative to up_ang:
    n_rel = (math.pi / 2.0) - up_ang
    ndx, ndy = -math.sin(n_rel), -math.cos(n_rel)
    nx = int(round(comp_cx + 14.0 * ndx))
    ny = int(round(comp_cy + 14.0 * ndy))
    tx = int(round(comp_cx + 20.0 * ndx)) - 4
    ty = int(round(comp_cy + 20.0 * ndy)) + 4
    cv2.arrowedLine(img, (comp_cx, comp_cy), (nx, ny), (70, 90, 245), 2, cv2.LINE_AA, tipLength=0.38)
    put(img, "N", (tx, ty), 0.36, (165, 180, 255), 1, True)

    bar_px = int(round(25.0 * scale))
    bx = 82
    by = height - 34
    cv2.line(img, (bx, by), (bx + bar_px, by), (230, 220, 210), 2)
    cv2.line(img, (bx, by - 5), (bx, by + 5), (230, 220, 210), 2)
    cv2.line(img, (bx + bar_px, by - 5), (bx + bar_px, by + 5), (230, 220, 210), 2)
    put(img, "25 m", (bx + max(0, bar_px // 2 - 16), by - 8), 0.43, (230, 220, 210), 1, True)
    put(img, "DOWNHILL ^  (Guide POV: Left = Skier's Left)", (82, height - 12), 0.42, (175, 165, 155), 1, True)

    # 8. Top-right Full-Run North-Up Overview Inset
    ins_base = ctx["inset_tall"] if height >= 560 else ctx["inset_short"]
    ih, iw = ins_base.shape[:2]
    ix0, iy0 = width - iw - 12, 10
    ins = ins_base.copy()
    # Live dots on overview inset
    ov_gx = int(round((float(ctx["gx"][idx]) - ctx["ov_x0"]) * ctx["ov_sc_" + ("tall" if height >= 560 else "short")] + ctx["ov_pad"]))
    ov_gy = int(round(ih - ((float(ctx["gy"][idx]) - ctx["ov_y0"]) * ctx["ov_sc_" + ("tall" if height >= 560 else "short")] + ctx["ov_pad"])))
    ov_sx = int(round((float(ctx["sx"][idx]) - ctx["ov_x0"]) * ctx["ov_sc_" + ("tall" if height >= 560 else "short")] + ctx["ov_pad"]))
    ov_sy = int(round(ih - ((float(ctx["sy"][idx]) - ctx["ov_y0"]) * ctx["ov_sc_" + ("tall" if height >= 560 else "short")] + ctx["ov_pad"])))
    cv2.circle(ins, (ov_gx, ov_gy), 4, COL_GUIDE, -1, cv2.LINE_AA)
    cv2.circle(ins, (ov_sx, ov_sy), 5, (255, 255, 255), -1, cv2.LINE_AA)
    cv2.circle(ins, (ov_sx, ov_sy), 4, COL_SKIER, -1, cv2.LINE_AA)
    roi = img[iy0 : iy0 + ih, ix0 : ix0 + iw]
    cv2.addWeighted(ins, 0.88, roi, 0.12, 0, roi)
    cv2.rectangle(img, (ix0, iy0), (ix0 + iw, iy0 + ih), (95, 85, 75), 1)
    return img


def _stamp_tracks_hud(
    img: np.ndarray,
    idx: int,
    ctx: dict[str, Any],
    active_presses: list[dict[str, Any]],
    scale: float,
    up_ang: float,
    show_hud_card: bool = True,
) -> np.ndarray:
    """Stamp HUD card, active press banner, compass/scale bar, and overview inset onto a map canvas."""
    height, width = img.shape[:2]
    u = float(ctx["u"][idx])
    sep_m = float(ctx["sep_m"][idx])

    if show_hud_card:
        hud_h = 122 if height >= 560 else 108
        hud_w = min(358, max(240, width - 210))
        sub = img[10 : 10 + hud_h, 12 : 12 + hud_w]
        dark = np.full_like(sub, (18, 14, 10))
        cv2.addWeighted(dark, 0.78, sub, 0.22, 0, sub)
        cv2.rectangle(img, (12, 10), (12 + hud_w, 10 + hud_h), (85, 75, 65), 1)

        el_s = u - ctx["t0_unix"]
        put(img, f"{ctx['day_label']}  {ctx['run_id']}", (22, 32), 0.60, (255, 255, 255), 2)
        seg_badge, seg_col = ctx["seg_status"][idx]
        if width < 900 and len(seg_badge) > 22:
            seg_badge = seg_badge.replace("pre_run_4_video_sync_and_transition", "pre_run_4_sync")[:24]
        put(img, f"{fmt_mmss(el_s)} / {fmt_mmss(ctx['duration_s'])}   [{seg_badge}]", (22, 54), 0.47, seg_col, 1)

        if active_presses:
            top_txt, top_col = chip_for(active_presses[0])
            (tw, _), _ = cv2.getTextSize(top_txt, FONT, 0.62, 2)
            if width < 900:
                bx0, by0 = 12, 16 + hud_h
            else:
                bx0, by0 = max(370, (width - tw - 28) // 2), 12
            cv2.rectangle(img, (bx0, by0), (bx0 + tw + 26, by0 + 34), top_col, -1)
            cv2.rectangle(img, (bx0, by0), (bx0 + tw + 26, by0 + 34), (255, 255, 255), 1)
            put(img, top_txt, (bx0 + 13, by0 + 24), 0.62, (255, 255, 255), 2)

        s_spd, g_spd = float(ctx["sspd"][idx]), float(ctx["gspd"][idx])
        s_alt, g_alt = float(ctx["salt"][idx]), float(ctx["galt"][idx])
        put(img, f"SKIER  {s_spd * 3.6:4.1f} km/h ({s_spd:3.1f} m/s)  alt {s_alt:4.0f}m", (22, 80), 0.46, COL_SKIER, 1)
        put(img, f"GUIDE  {g_spd * 3.6:4.1f} km/h ({g_spd:3.1f} m/s)  alt {g_alt:4.0f}m", (22, 102), 0.46, COL_GUIDE, 1)
        if hud_h >= 120:
            put(img, f"Guide-Skier dist: {sep_m:4.1f} m   ({ctx['tier']})", (22, 122), 0.42, (195, 185, 175), 1)

    comp_cx, comp_cy = 44, height - 48
    cv2.circle(img, (comp_cx, comp_cy), 26, (25, 20, 15), -1, cv2.LINE_AA)
    cv2.circle(img, (comp_cx, comp_cy), 26, (110, 95, 80), 1, cv2.LINE_AA)
    n_rel = (math.pi / 2.0) - up_ang
    ndx, ndy = -math.sin(n_rel), -math.cos(n_rel)
    nx, ny = int(round(comp_cx + 14.0 * ndx)), int(round(comp_cy + 14.0 * ndy))
    tx, ty = int(round(comp_cx + 20.0 * ndx)) - 4, int(round(comp_cy + 20.0 * ndy)) + 4
    cv2.arrowedLine(img, (comp_cx, comp_cy), (nx, ny), (70, 90, 245), 2, cv2.LINE_AA, tipLength=0.38)
    put(img, "N", (tx, ty), 0.36, (165, 180, 255), 1, True)

    bar_px = int(round(25.0 * scale))
    bx, by = 82, height - 34
    cv2.line(img, (bx, by), (bx + bar_px, by), (230, 220, 210), 2)
    cv2.line(img, (bx, by - 5), (bx, by + 5), (230, 220, 210), 2)
    cv2.line(img, (bx + bar_px, by - 5), (bx + bar_px, by + 5), (230, 220, 210), 2)
    put(img, "25 m", (bx + max(0, bar_px // 2 - 16), by - 8), 0.43, (230, 220, 210), 1, True)
    put(img, "DOWNHILL ^  (Guide POV: Left = Skier's Left)", (82, height - 12), 0.42, (175, 165, 155), 1, True)

    ins_base = ctx["inset_tall"] if height >= 560 else ctx["inset_short"]
    ih, iw = ins_base.shape[:2]
    ix0, iy0 = width - iw - 12, 10
    ins = ins_base.copy()
    sc_key = "ov_sc_" + ("tall" if height >= 560 else "short")
    ov_gx = int(round((float(ctx["gx"][idx]) - ctx["ov_x0"]) * ctx[sc_key] + ctx["ov_pad"]))
    ov_gy = int(round(ih - ((float(ctx["gy"][idx]) - ctx["ov_y0"]) * ctx[sc_key] + ctx["ov_pad"])))
    ov_sx = int(round((float(ctx["sx"][idx]) - ctx["ov_x0"]) * ctx[sc_key] + ctx["ov_pad"]))
    ov_sy = int(round(ih - ((float(ctx["sy"][idx]) - ctx["ov_y0"]) * ctx[sc_key] + ctx["ov_pad"])))
    cv2.circle(ins, (ov_gx, ov_gy), 4, COL_GUIDE, -1, cv2.LINE_AA)
    cv2.circle(ins, (ov_sx, ov_sy), 5, (255, 255, 255), -1, cv2.LINE_AA)
    cv2.circle(ins, (ov_sx, ov_sy), 4, COL_SKIER, -1, cv2.LINE_AA)
    roi = img[iy0 : iy0 + ih, ix0 : ix0 + iw]
    cv2.addWeighted(ins, 0.88, roi, 0.12, 0, roi)
    cv2.rectangle(img, (ix0, iy0), (ix0 + iw, iy0 + ih), (95, 85, 75), 1)
    return img


def draw_tracks_base_map(width: int, height: int, idx: int, ctx: dict[str, Any]) -> tuple[np.ndarray, float, float]:
    """Render world map layer once (without HUD) so both 720p tracks and 468p combined share one render."""
    img = np.full((height, width, 3), BG_MAP, np.uint8)
    u = float(ctx["u"][idx])
    cam_x, cam_y = float(ctx["cam_x"][idx]), float(ctx["cam_y"][idx])
    up_ang = float(ctx["up_ang"][idx])
    view_span_m = float(ctx["view_span_m"][idx])
    scale = (COMB_TRACKS_H if height > COMB_TRACKS_H else height) / max(40.0, view_span_m) * (1.28 if height >= 560 else 1.0)
    cx_px, cy_px = width * 0.50, height * 0.56

    half_diag_m = 0.65 * math.hypot(width, height) / scale
    step_m = 25.0
    gx0 = int(math.floor((cam_x - half_diag_m) / step_m)) * int(step_m)
    gx1 = int(math.ceil((cam_x + half_diag_m) / step_m)) * int(step_m)
    gy0 = int(math.floor((cam_y - half_diag_m) / step_m)) * int(step_m)
    gy1 = int(math.ceil((cam_y + half_diag_m) / step_m)) * int(step_m)

    for gx in range(gx0, gx1 + 1, int(step_m)):
        p1x, p1y = _world_to_screen(float(gx), float(gy0), cam_x, cam_y, up_ang, scale, cx_px, cy_px)
        p2x, p2y = _world_to_screen(float(gx), float(gy1), cam_x, cam_y, up_ang, scale, cx_px, cy_px)
        col = (56, 46, 36) if gx % 100 == 0 else (38, 31, 23)
        cv2.line(img, (int(p1x), int(p1y)), (int(p2x), int(p2y)), col, 1, cv2.LINE_8)
    for gy in range(gy0, gy1 + 1, int(step_m)):
        p1x, p1y = _world_to_screen(float(gx0), float(gy), cam_x, cam_y, up_ang, scale, cx_px, cy_px)
        p2x, p2y = _world_to_screen(float(gx1), float(gy), cam_x, cam_y, up_ang, scale, cx_px, cy_px)
        col = (56, 46, 36) if gy % 100 == 0 else (38, 31, 23)
        cv2.line(img, (int(p1x), int(p1y)), (int(p2x), int(p2y)), col, 1, cv2.LINE_8)

    bg_i = int(np.searchsorted(ctx["bg_u"], u)) if "bg_u" in ctx else (idx // ctx["bg_stride"])
    sx_bg, sy_bg = _world_to_screen(ctx["sx_bg"], ctx["sy_bg"], cam_x, cam_y, up_ang, scale, cx_px, cy_px)
    gx_bg, gy_bg = _world_to_screen(ctx["gx_bg"], ctx["gy_bg"], cam_x, cam_y, up_ang, scale, cx_px, cy_px)
    s_bg_px = np.column_stack([sx_bg, sy_bg]).astype(np.int32)
    g_bg_px = np.column_stack([gx_bg, gy_bg]).astype(np.int32)

    if bg_i + 1 < len(s_bg_px):
        _poly(img, s_bg_px[bg_i:], COL_FUTURE, 1)
    if bg_i >= 1:
        _poly(img, g_bg_px[: bg_i + 1], COL_GUIDE_TRAIL, 2)
        _poly(img, s_bg_px[: bg_i + 1], COL_SKIER_TRAIL, 2)

    wake_n = int(round(12.0 * ctx["fps"]))
    w0 = max(0, idx - wake_n)
    sx_w, sy_w = _world_to_screen(ctx["sx"][w0 : idx + 1], ctx["sy"][w0 : idx + 1], cam_x, cam_y, up_ang, scale, cx_px, cy_px)
    gx_w, gy_w = _world_to_screen(ctx["gx"][w0 : idx + 1], ctx["gy"][w0 : idx + 1], cam_x, cam_y, up_ang, scale, cx_px, cy_px)
    if len(sx_w) >= 2:
        _poly(img, np.column_stack([gx_w, gy_w]), COL_GUIDE, 3)
        _poly(img, np.column_stack([sx_w, sy_w]), COL_SKIER, 4)

    for raw_t, rx, ry, rcol in (
        (ctx["g_raw_t"], ctx["g_raw_x"], ctx["g_raw_y"], (150, 240, 195)),
        (ctx["s_raw_t"], ctx["s_raw_x"], ctx["s_raw_y"], (130, 195, 255)),
    ):
        m = (raw_t >= u - 18.0) & (raw_t <= u)
        if np.any(m):
            pxs, pys = _world_to_screen(rx[m], ry[m], cam_x, cam_y, up_ang, scale, cx_px, cy_px)
            for px_i, py_i in zip(pxs.astype(int), pys.astype(int)):
                if 0 <= px_i < width and 0 <= py_i < height:
                    cv2.circle(img, (px_i, py_i), 3, rcol, -1, cv2.LINE_AA)

    for cm in ctx["cue_markers"]:
        dt_c = u - cm["u0"]
        if dt_c < 0.0 or dt_c > 30.0:
            continue
        mx, my = _world_to_screen(cm["sx"], cm["sy"], cam_x, cam_y, up_ang, scale, cx_px, cy_px)
        imx, imy = int(round(mx)), int(round(my))
        if not (-30 <= imx < width + 30 and -30 <= imy < height + 30):
            continue
        is_live = u <= cm["u1"]
        r_m = 9 if is_live else 6
        col = cm["color"]
        if cm["unplugged"]:
            cv2.circle(img, (imx, imy), r_m, (120, 120, 120), 1, cv2.LINE_AA)
        else:
            cv2.circle(img, (imx, imy), r_m + 2, (255, 255, 255) if is_live else (25, 20, 15), -1, cv2.LINE_AA)
            cv2.circle(img, (imx, imy), r_m, col, -1, cv2.LINE_AA)
        if dt_c <= 14.0 or is_live:
            put(img, cm["tag"], (imx + 10, imy + 4), 0.44, (255, 255, 255) if is_live else col, 1, True)

    cur_sx, cur_sy = int(round(float(sx_w[-1]))), int(round(float(sy_w[-1])))
    cur_gx, cur_gy = int(round(float(gx_w[-1]))), int(round(float(gy_w[-1])))
    sep_m = float(ctx["sep_m"][idx])
    cv2.line(img, (cur_gx, cur_gy), (cur_sx, cur_sy), (185, 185, 185), 1, cv2.LINE_AA)
    put(img, f"{sep_m:.1f} m", ((cur_gx + cur_sx) // 2 + 8, (cur_gy + cur_sy) // 2 - 6), 0.46, (235, 230, 220), 1, True)

    for px_i, py_i, hdg_w, col, lbl, l_off in (
        (cur_gx, cur_gy, float(ctx["ghdg"][idx]), COL_GUIDE, "GUIDE", (14, 18)),
        (cur_sx, cur_sy, float(ctx["shdg"][idx]), COL_SKIER, "SKIER", (14, -10)),
    ):
        rel = hdg_w - up_ang
        ax = int(round(px_i + 22.0 * (-math.sin(rel))))
        ay = int(round(py_i - 22.0 * math.cos(rel)))
        cv2.arrowedLine(img, (px_i, py_i), (ax, ay), (255, 255, 255), 3, cv2.LINE_AA, tipLength=0.35)
        cv2.arrowedLine(img, (px_i, py_i), (ax, ay), col, 2, cv2.LINE_AA, tipLength=0.35)
        cv2.circle(img, (px_i, py_i), 10, (255, 255, 255), -1, cv2.LINE_AA)
        cv2.circle(img, (px_i, py_i), 8, col, -1, cv2.LINE_AA)
        put(img, lbl, (px_i + l_off[0], py_i + l_off[1]), 0.52, col, 2, True)
    return img, scale, up_ang


def _build_overview_inset(
    sx: np.ndarray, sy: np.ndarray, gx: np.ndarray, gy: np.ndarray, w: int, h: int
) -> tuple[np.ndarray, float, float, float, int]:
    pad = 16
    all_x = np.concatenate([sx, gx])
    all_y = np.concatenate([sy, gy])
    min_x, max_x = float(all_x.min()), float(all_x.max())
    min_y, max_y = float(all_y.min()), float(all_y.max())
    span_x = max(20.0, max_x - min_x)
    span_y = max(20.0, max_y - min_y)
    sc = min((w - 2 * pad) / span_x, (h - 2 * pad) / span_y)
    # Center inside box
    x0 = min_x - ((w - 2 * pad) / sc - span_x) * 0.5
    y0 = min_y - ((h - 2 * pad) / sc - span_y) * 0.5

    ins = np.full((h, w, 3), (20, 16, 12), np.uint8)
    gpx = np.column_stack([(gx - x0) * sc + pad, h - ((gy - y0) * sc + pad)]).astype(np.int32)
    spx = np.column_stack([(sx - x0) * sc + pad, h - ((sy - y0) * sc + pad)]).astype(np.int32)
    _poly(ins, gpx[::4], COL_GUIDE_TRAIL, 1)
    _poly(ins, spx[::4], COL_SKIER_TRAIL, 2)
    # Start & end markers
    cv2.circle(ins, tuple(spx[0]), 3, (180, 255, 180), -1, cv2.LINE_AA)
    cv2.circle(ins, tuple(spx[-1]), 3, (120, 120, 240), -1, cv2.LINE_AA)
    put(ins, "Full Run (N^)", (8, 15), 0.38, (180, 170, 160), 1)
    return ins, x0, y0, sc, pad


def compute_spatial_slopes_deg(raw_pts: np.ndarray, sample_u: np.ndarray, chord_radius_m: float = 25.0) -> np.ndarray:
    """Interpolate local downhill slope angle (deg) along raw_pts at sample_u timestamps."""
    if len(raw_pts) < 2 or len(sample_u) == 0:
        return np.zeros(len(sample_u), dtype=float)
    t = raw_pts[:, 0].astype(float)
    alt = raw_pts[:, 3].astype(float)
    lat0 = float(np.median(raw_pts[:, 1]))
    lon0 = float(np.median(raw_pts[:, 2]))
    mx = (raw_pts[:, 2].astype(float) - lon0) * 111320.0 * math.cos(math.radians(lat0))
    my = (raw_pts[:, 1].astype(float) - lat0) * 111132.0
    n = len(t)
    sl = np.zeros(n, dtype=float)
    for i in range(n):
        j0, j1 = i, i
        while j0 > 0:
            if math.hypot(mx[j0] - mx[j0 - 1], my[j0] - my[j0 - 1]) > 120.0 or (t[j0] - t[j0 - 1]) > 120.0:
                break
            j0 -= 1
            if math.hypot(mx[i] - mx[j0], my[i] - my[j0]) >= chord_radius_m:
                break
        while j1 < n - 1:
            if math.hypot(mx[j1 + 1] - mx[j1], my[j1 + 1] - my[j1]) > 120.0 or (t[j1 + 1] - t[j1]) > 120.0:
                break
            j1 += 1
            if math.hypot(mx[j1] - mx[i], my[j1] - my[i]) >= chord_radius_m:
                break
        dh = math.hypot(mx[j1] - mx[j0], my[j1] - my[j0])
        if dh >= 10.0:
            sl[i] = math.degrees(math.atan2(float(alt[j0] - alt[j1]), dh))
    return np.interp(sample_u, t, sl)


# ------------------------------------------------------------------------------------------- per-run worker job
def prepare_run_context(
    day_dir: Path,
    spec: dict[str, Any],
    g_raw: np.ndarray,
    s_raw: np.ndarray,
    presses: list[dict[str, Any]],
    mode_timeline: list[tuple[float, str, dict[str, str]]],
    cam_clips: list[dict[str, Any]],
    fps: float,
    sample_u_override: np.ndarray | None = None,
) -> dict[str, Any]:
    if sample_u_override is not None and len(sample_u_override) >= 1:
        sample_u = np.asarray(sample_u_override, dtype=float)
        t0, t1 = float(sample_u[0]), float(sample_u[-1])
        n_frames = len(sample_u)
        dur = max(1.0 / fps, t1 - t0)
    else:
        t0, t1 = float(spec["t0_unix"]), float(spec["t1_unix"])
        dur = max(1.0 / fps, t1 - t0)
        n_frames = int(round(dur * fps))
        sample_u = t0 + np.arange(n_frames, dtype=float) / fps

    # Reference lat/lon near run midpoint
    s_mask = (s_raw[:, 0] >= t0 - 30.0) & (s_raw[:, 0] <= t1 + 30.0)
    ref_pts = s_raw[s_mask] if np.any(s_mask) else s_raw
    lat0 = float(np.median(ref_pts[:, 1]))
    lon0 = float(np.median(ref_pts[:, 2]))

    g_trk = SmoothTrack(g_raw, lat0, lon0)
    s_trk = SmoothTrack(s_raw, lat0, lon0)

    sx = np.empty(n_frames, dtype=float)
    sy = np.empty(n_frames, dtype=float)
    salt = np.empty(n_frames, dtype=float)
    sspd = np.empty(n_frames, dtype=float)
    shdg = np.empty(n_frames, dtype=float)

    gx = np.empty(n_frames, dtype=float)
    gy = np.empty(n_frames, dtype=float)
    galt = np.empty(n_frames, dtype=float)
    gspd = np.empty(n_frames, dtype=float)
    ghdg = np.empty(n_frames, dtype=float)

    for i, u in enumerate(sample_u):
        sx[i], sy[i], salt[i], sspd[i], shdg[i] = s_trk.eval_at(float(u))
        gx[i], gy[i], galt[i], gspd[i], ghdg[i] = g_trk.eval_at(float(u))

    sep_m = np.hypot(sx - gx, sy - gy)

    # Smooth camera midpoint & adaptive zoom span (default 115 m tall, expanding smoothly if separation is wide)
    raw_cx = 0.60 * sx + 0.40 * gx
    raw_cy = 0.60 * sy + 0.40 * gy
    sig_cam = max(2, int(round(1.5 * fps)))
    h_cam = min(n_frames - 1, sig_cam * 2)
    if h_cam >= 2:
        kc = np.exp(-0.5 * (np.arange(-h_cam, h_cam + 1, dtype=float) / float(sig_cam)) ** 2)
        kc /= kc.sum()
        cam_x = np.convolve(np.pad(raw_cx, (h_cam, h_cam), mode="edge"), kc, mode="valid")
        cam_y = np.convolve(np.pad(raw_cy, (h_cam, h_cam), mode="edge"), kc, mode="valid")
    else:
        cam_x, cam_y = raw_cx, raw_cy

    target_span = np.maximum(115.0, sep_m * 2.3 + 45.0)
    sig_z = max(2, int(round(3.0 * fps)))
    hz = min(n_frames - 1, sig_z * 2)
    if hz >= 2:
        kz = np.exp(-0.5 * (np.arange(-hz, hz + 1, dtype=float) / float(sig_z)) ** 2)
        kz /= kz.sum()
        view_span_m = np.convolve(np.pad(target_span, (hz, hz), mode="edge"), kz, mode="valid")
    else:
        view_span_m = target_span

    up_ang = compute_macro_downhill_angles(sample_u, sx, sy)

    # Run presses & spatial cue markers on Skier track
    run_presses = [p for p in presses if p["u1"] >= t0 - 2.0 and p["u0"] <= t1 + 2.0]
    cue_markers: list[dict[str, Any]] = []
    for p in run_presses:
        mx, my, _, _, _ = s_trk.eval_at(p["u0"])
        k, sub = p["kind"], p["sub"]
        if k == "STEER":
            tag = "<L" if p["x"] < 0 else "R>"
            col = (230, 155, 40) if p["x"] < 0 else (55, 130, 250)
        elif k == "SPEED":
            tag = "F+" if sub == "FASTER" else "S-"
            col = (220, 120, 35) if sub == "FASTER" else (90, 90, 215)
        elif k == "STOP":
            tag = "R*" if p.get("note") == " [used as Turn Right]" else "STOP"
            col = (40, 175, 230)
        else:
            tag = "ESTOP"
            col = (45, 45, 245)
        cue_markers.append(
            {
                "u0": p["u0"],
                "u1": p["u1"],
                "sx": mx,
                "sy": my,
                "tag": tag,
                "color": col,
                "unplugged": p["unplugged"],
            }
        )

    # Overview insets & 2 Hz background polyline span the FULL run [spec.t0_unix .. spec.t1_unix] even on sub-clips
    full_t0 = float(spec.get("t0_unix", t0))
    full_t1 = max(full_t0 + 1.0, float(spec.get("t1_unix", t1)))
    bg_u = np.arange(full_t0, full_t1 + 0.25, 0.5, dtype=float)
    sx_bg_full = np.empty(len(bg_u), dtype=float)
    sy_bg_full = np.empty(len(bg_u), dtype=float)
    gx_bg_full = np.empty(len(bg_u), dtype=float)
    gy_bg_full = np.empty(len(bg_u), dtype=float)
    for bi, bu in enumerate(bg_u):
        sx_bg_full[bi], sy_bg_full[bi], _, _, _ = s_trk.eval_at(float(bu))
        gx_bg_full[bi], gy_bg_full[bi], _, _, _ = g_trk.eval_at(float(bu))

    ins_tall, x0, y0, sc_tall, pad = _build_overview_inset(sx_bg_full, sy_bg_full, gx_bg_full, gy_bg_full, 196, 176)
    ins_short, _, _, sc_short, _ = _build_overview_inset(sx_bg_full, sy_bg_full, gx_bg_full, gy_bg_full, 180, 146)

    # Per-frame segment status badge
    is_dec26 = "2026-12-26" in day_dir.name
    race_win = DEC26_RACE_WINDOWS.get(spec["run_id"]) if is_dec26 else None
    seg_status: list[tuple[str, tuple[int, int, int]]] = []
    for u in sample_u:
        if race_win and race_win[0] <= u <= race_win[1]:
            seg_status.append((race_win[2], (80, 220, 255)))
            continue
        badge = "SKIING"
        bcol = (140, 235, 160)
        for a, b, cat, sname in spec["sub_segments"]:
            if a <= u <= b and cat != "run":
                badge = f"PAUSE: {sname}"
                bcol = (120, 190, 245)
                break
        seg_status.append((badge, bcol))

    # Active session & ts0 for guide ts_ms display
    ts0_map: dict[int, float] = spec["ts0_map"]
    primary_sid = max(ts0_map.keys())
    for best_sid, s_ts0 in ts0_map.items():
        if s_ts0 <= t0 + 60:
            primary_sid = best_sid
    ts0_epoch = ts0_map[primary_sid]

    # Mode lookup cursor
    m_times = [m[0] for m in mode_timeline]

    # Raw GPS points near this run for tick rendering
    gm = (g_trk.t >= t0 - 25.0) & (g_trk.t <= t1 + 10.0)
    sm = (s_trk.t >= t0 - 25.0) & (s_trk.t <= t1 + 10.0)

    bg_stride = max(1, int(round(fps * 0.5)))  # 2 Hz background polyline
    return {
        "day_label": day_dir.name[:10],
        "run_id": spec["run_id"],
        "tier": spec["tier"],
        "t0_unix": t0,
        "t1_unix": t1,
        "duration_s": dur,
        "fps": fps,
        "n_frames": n_frames,
        "u": sample_u,
        "sx": sx,
        "sy": sy,
        "bg_stride": bg_stride,
        "bg_u": bg_u,
        "sx_bg": sx_bg_full,
        "sy_bg": sy_bg_full,
        "salt": salt,
        "sspd": sspd,
        "shdg": shdg,
        "sslope_deg": compute_spatial_slopes_deg(s_raw, sample_u),
        "gx": gx,
        "gy": gy,
        "gx_bg": gx_bg_full,
        "gy_bg": gy_bg_full,
        "galt": galt,
        "gspd": gspd,
        "ghdg": ghdg,
        "sep_m": sep_m,
        "cam_x": cam_x,
        "cam_y": cam_y,
        "view_span_m": view_span_m,
        "up_ang": up_ang,
        "run_presses": run_presses,
        "cue_markers": cue_markers,
        "inset_tall": ins_tall,
        "inset_short": ins_short,
        "ov_x0": x0,
        "ov_y0": y0,
        "ov_sc_tall": sc_tall,
        "ov_sc_short": sc_short,
        "ov_pad": pad,
        "seg_status": seg_status,
        "session_id": str(primary_sid),
        "ts0_epoch": ts0_epoch,
        "mode_timeline": mode_timeline,
        "mode_times": m_times,
        "cam_clips": [c for c in cam_clips if c["t1_unix"] >= t0 and c["t0_unix"] <= t1],
        "g_raw_t": g_trk.t[gm],
        "g_raw_x": g_trk.x[gm],
        "g_raw_y": g_trk.y[gm],
        "s_raw_t": s_trk.t[sm],
        "s_raw_x": s_trk.x[sm],
        "s_raw_y": s_trk.y[sm],
    }


def _fmt_vid_t(sec: float) -> str:
    sec = max(0.0, float(sec))
    m = int(sec // 60)
    return f"{m}:{sec - 60 * m:06.3f}" if m else f"{sec:.3f}"


def compose_camera_aligned_frame(
    cam_frame: np.ndarray | None,
    clip_name: str,
    t_vid: float,
    frame_idx: int,
    sync_note: str,
    idx: int,
    ctx: dict[str, Any],
) -> np.ndarray:
    """Compose a 1920x1080 (16:9) frame aligning a 16:9 or 1:1 camera clip with GPS tracks and pressed-log strip."""
    out_w = 1920
    is_square = False
    if cam_frame is not None:
        fh, fw = cam_frame.shape[:2]
        is_square = abs(fw - fh) <= max(fw, fh) * 0.08
    if is_square:
        # Preserve native 1:1 GoPro aspect without stretching: 810x810 camera + 1110x810 GPS map + 1920x270 strip
        cam_w, cam_h = 810, 810
        map_w, map_h = 1110, 810
        strip_h = 270
    else:
        cam_w, cam_h = 1280, 720
        map_w, map_h = 640, 720
        strip_h = 360

    if cam_frame is not None:
        fh, fw = cam_frame.shape[:2]
        src = cam_frame[::2, ::2] if (fw >= 2 * cam_w and fh >= 2 * cam_h) else cam_frame
        cam_pane = cv2.resize(src, (cam_w, cam_h), interpolation=cv2.INTER_AREA)
    else:
        cam_pane = np.zeros((cam_h, cam_w, 3), np.uint8)

    # High-contrast translucent HUD banner on top-left of camera pane (legible against bright snow)
    s_spd = float(ctx["sspd"][idx])
    s_kmh = s_spd * 3.6
    sl_deg = float(ctx.get("sslope_deg", np.zeros(idx + 1))[idx])
    grade_pct = 100.0 * math.tan(math.radians(sl_deg))
    sep_m = float(ctx["sep_m"][idx])
    s_alt = float(ctx["salt"][idx])
    line1 = f"{clip_name}   t = {_fmt_vid_t(t_vid)} s   frame {frame_idx}"
    line2 = (
        f"skier {s_kmh:4.1f} km/h ({s_spd:3.1f} m/s)  |  slope {sl_deg:4.1f} deg ({grade_pct:2.0f}%)  |  "
        f"guide-skier {sep_m:4.1f} m  |  alt {s_alt:4.0f} m"
    )
    sc1 = 0.66 if cam_w < 960 else 0.72
    sc2 = 0.48 if cam_w < 960 else 0.54
    (tw1, _), _ = cv2.getTextSize(line1, FONT, sc1, 2)
    (tw2, _), _ = cv2.getTextSize(line2, FONT, sc2, 1)
    bw = min(cam_w - 20, max(tw1, tw2) + 28)
    bh = 68
    roi = cam_pane[10 : 10 + bh, 10 : 10 + bw]
    dark = np.full_like(roi, (18, 14, 10))
    cv2.addWeighted(dark, 0.68, roi, 0.32, 0, roi)
    cv2.rectangle(cam_pane, (10, 10), (10 + bw, 10 + bh), (90, 80, 70), 1)
    put(cam_pane, line1, (22, 37), sc1, (40, 245, 255), 2)
    put(cam_pane, line2, (22, 65), sc2, (235, 248, 255), 1)

    u = float(ctx["u"][idx])
    active = [e for e in ctx["run_presses"] if e["u0"] <= u < e["u1"]]
    recent = [e for e in ctx["run_presses"] if e["u1"] <= u < e["u1"] + RELEASE_FADE_S]

    base_map, map_scale, map_up = draw_tracks_base_map(map_w, map_h, idx, ctx)
    _stamp_tracks_hud(base_map, idx, ctx, active, map_scale, map_up, show_hud_card=False)
    cv2.line(base_map, (0, 0), (0, map_h - 1), (95, 85, 75), 2)

    g_ts_ms = (u - ctx["ts0_epoch"]) * 1000.0
    m_times = ctx["mode_times"]
    m_list = ctx["mode_timeline"]
    mi = int(np.searchsorted(m_times, u, side="right")) - 1
    modes = m_list[max(0, mi)][2] if m_list else {"steer": "?", "speed": "?", "stop": "?"}
    seg_badge, _ = ctx["seg_status"][idx]
    lines = [
        f"{ctx['day_label']}  {ctx['run_id']} + {clip_name}  [{seg_badge}]",
        f"modes: steer={modes['steer']}  speed={modes['speed']}  stop={modes['stop']}",
        f"camera: {clip_name}  t = {t_vid:.2f}s (frame {frame_idx}), {sync_note}",
    ]
    if strip_h == 270:
        st_out = draw_strip_panel(out_w, 270, u, g_ts_ms, ctx["session_id"], lines, active, recent)
    else:
        # Draw natively at 1440x270 (exact 16:3 = 1920:360 aspect) so circles & stick figure scale 4/3x with 1:1 aspect
        st_native = draw_strip_panel(1440, 270, u, g_ts_ms, ctx["session_id"], lines, active, recent)
        st_out = cv2.resize(st_native, (out_w, strip_h), interpolation=cv2.INTER_LINEAR)
    return np.vstack([np.hstack([cam_pane, base_map]), st_out])


def render_aligned_camera_clip(
    day_dir: Path,
    spec: dict[str, Any],
    clip_meta: dict[str, Any],
    g_raw: np.ndarray,
    s_raw: np.ndarray,
    presses: list[dict[str, Any]],
    mode_timeline: list[tuple[float, str, dict[str, str]]],
    cam_clips: list[dict[str, Any]],
    out_dir: Path,
) -> tuple[str, int, float]:
    """Render <run_id>_<clip_stem>.mp4 (1920x1080 16:9) aligned to clip_meta over their overlap window."""
    clip_path = Path(clip_meta["path"])
    ft = container_frame_times(clip_path)
    t0_cam = float(clip_meta["t0_unix"])
    u_all = t0_cam + ft

    # Overlap between run spec window (plus optional clip trim window) and camera clip
    win_u0 = float(spec["t0_unix"])
    win_u1 = float(spec["t1_unix"])
    if clip_meta.get("trim_start_s") is not None:
        win_u0 = max(win_u0, t0_cam + float(clip_meta["trim_start_s"]))
    if clip_meta.get("trim_dur_s") is not None:
        trim_s0 = float(clip_meta.get("trim_start_s") or 0.0)
        win_u1 = min(win_u1, t0_cam + trim_s0 + float(clip_meta["trim_dur_s"]))

    ov_mask = (u_all >= win_u0 - 1e-3) & (u_all <= win_u1 + 1e-3)
    frame_indices = np.nonzero(ov_mask)[0]
    if len(frame_indices) < 2:
        raise RuntimeError(f"No overlap between {spec['run_id']} and {clip_path.name}")

    native_span = float(u_all[frame_indices[-1]] - u_all[frame_indices[0]])
    native_fps = float(len(frame_indices) - 1) / native_span if native_span > 0 else 24.0
    max_fps = float(clip_meta.get("max_fps") or 60.0)
    frame_stride = max(1, int(round(native_fps / max_fps))) if native_fps > max_fps * 1.15 else 1
    sampled_indices = frame_indices[::frame_stride]
    if len(sampled_indices) < 2:
        sampled_indices = frame_indices

    i0 = int(sampled_indices[0])
    sample_u = u_all[sampled_indices]
    n_out = len(sample_u)
    span_s = float(sample_u[-1] - sample_u[0])
    out_fps = float(n_out - 1) / span_s if span_s > 0 else 24.0

    ctx = prepare_run_context(
        day_dir,
        spec,
        g_raw,
        s_raw,
        presses,
        mode_timeline,
        cam_clips,
        fps=out_fps,
        sample_u_override=sample_u,
    )

    stem = clip_meta.get("stem") or clip_path.stem
    fin = out_dir / f"{spec['run_id']}_{stem}.mp4"
    tmp_silent = out_dir / f".{spec['run_id']}_{stem}.silent.tmp.mp4"
    tmp_muxed = out_dir / f".{spec['run_id']}_{stem}.mux.tmp.mp4"

    wr = cv2.VideoWriter(str(tmp_silent), cv2.VideoWriter_fourcc(*"avc1"), out_fps, (1920, 1080))
    if not wr.isOpened():
        raise RuntimeError(f"Cannot open VideoWriter for {tmp_silent}")

    cap = cv2.VideoCapture(str(clip_path))
    if i0 > 0:
        cap.set(cv2.CAP_PROP_POS_FRAMES, i0)
    cur_pos = i0
    last_frame: np.ndarray | None = None
    sync_note = str(clip_meta.get("sync_note", "aligned"))

    for k in range(n_out):
        f_idx = int(sampled_indices[k])
        while cur_pos < f_idx:
            cap.grab()
            cur_pos += 1
        ok, fr = cap.read()
        cur_pos += 1
        if ok and fr is not None:
            last_frame = fr
        composed = compose_camera_aligned_frame(
            last_frame,
            clip_path.name,
            float(ft[f_idx]),
            f_idx,
            sync_note,
            k,
            ctx,
        )
        wr.write(composed)

    cap.release()
    wr.release()

    mux = ensure_mux_tool()
    audio_start_s = float(ft[i0])
    audio_dur_s = span_s + (1.0 / out_fps)
    if mux is not None:
        res = subprocess.run(
            [str(mux), str(tmp_silent), str(clip_path), f"{audio_start_s:.3f}", f"{audio_dur_s:.3f}", str(tmp_muxed)],
            capture_output=True,
        )
        if res.returncode == 0 and tmp_muxed.is_file():
            tmp_silent.unlink(missing_ok=True)
            tmp_muxed.replace(fin)
        else:
            tmp_muxed.unlink(missing_ok=True)
            tmp_silent.replace(fin)
    else:
        tmp_silent.replace(fin)

    return fin.name, n_out, fin.stat().st_size / 1e6


def render_single_run(job: dict[str, Any]) -> dict[str, Any]:
    day_dir = Path(job["day_dir"])
    run_id = job["run_id"]
    kinds: set[str] = set(job["kinds"])
    fps = float(job["fps"])
    out_dir = Path(job["out_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)

    t_wall0 = time.time()
    g_path, s_path = find_slopes_pair(day_dir)
    g_raw = A.load_slopes_gps(g_path)
    s_raw = A.load_slopes_gps(s_path)
    presses, mode_timeline = load_aligned_presses(day_dir)
    cam_clips = discover_camera_clips(day_dir)
    spec = next(s for s in build_run_specs(day_dir) if s["run_id"] == run_id)

    written: list[str] = []
    total_mb = 0.0
    n_frames = 0
    dur_reported = float(spec["duration_s"])

    synth_kinds = kinds & {"combined", "tracks", "strip"}
    if synth_kinds:
        ctx = prepare_run_context(day_dir, spec, g_raw, s_raw, presses, mode_timeline, cam_clips, fps)
        dur_reported = ctx["duration_s"]

        fourcc = cv2.VideoWriter_fourcc(*"avc1")
        writers: dict[str, tuple[cv2.VideoWriter, Path, Path]] = {}
        if "combined" in synth_kinds:
            fin = out_dir / f"{run_id}_combined.mp4"
            tmp = out_dir / f".{run_id}_combined.tmp.mp4"
            writers["combined"] = (cv2.VideoWriter(str(tmp), fourcc, fps, (OUT_W, COMB_TRACKS_H + COMB_STRIP_H)), tmp, fin)
        if "tracks" in synth_kinds:
            fin = out_dir / f"{run_id}_tracks.mp4"
            tmp = out_dir / f".{run_id}_tracks.tmp.mp4"
            writers["tracks"] = (cv2.VideoWriter(str(tmp), fourcc, fps, (OUT_W, TRACKS_H)), tmp, fin)
        if "strip" in synth_kinds:
            fin = out_dir / f"{run_id}_strip.mp4"
            tmp = out_dir / f".{run_id}_strip.tmp.mp4"
            writers["strip"] = (cv2.VideoWriter(str(tmp), fourcc, fps, (OUT_W, STRIP_H)), tmp, fin)

        for k, (wr, tmp, _fin) in writers.items():
            if not wr.isOpened():
                raise RuntimeError(f"Cannot open VideoWriter for {tmp}")

        run_presses = ctx["run_presses"]
        m_times = ctx["mode_times"]
        m_list = ctx["mode_timeline"]
        n_frames = ctx["n_frames"]
        need_tracks = "tracks" in writers or "combined" in writers
        need_strip = "strip" in writers or "combined" in writers
        # Crop rows for 468 px combined map centered around cy_px (720 * 0.56 = 403 -> [141:609])
        crop_y0 = int(round(TRACKS_H * 0.56 - COMB_TRACKS_H * 0.56))
        crop_y1 = crop_y0 + COMB_TRACKS_H

        for idx in range(n_frames):
            u = float(ctx["u"][idx])
            g_ts_ms = (u - ctx["ts0_epoch"]) * 1000.0
            active = [e for e in run_presses if e["u0"] <= u < e["u1"]]
            recent = [e for e in run_presses if e["u1"] <= u < e["u1"] + RELEASE_FADE_S]

            mi = int(np.searchsorted(m_times, u, side="right")) - 1
            modes = m_list[max(0, mi)][2] if m_list else {"steer": "?", "speed": "?", "stop": "?"}
            seg_badge, _ = ctx["seg_status"][idx]
            lines = [
                f"{ctx['day_label']}  {run_id}  [{seg_badge}]",
                f"modes: steer={modes['steer']}  speed={modes['speed']}  stop={modes['stop']}",
            ]
            ov_cams = [f"{c['name']} t={u - c['t0_unix']:.2f}s" for c in ctx["cam_clips"] if c["t0_unix"] <= u <= c["t1_unix"]]
            if ov_cams:
                lines.append("camera: " + "  |  ".join(ov_cams[:2]))
            else:
                lines.append(f"skier {ctx['sspd'][idx]*3.6:.1f} km/h  |  guide-skier {ctx['sep_m'][idx]:.1f} m")

            base_map: np.ndarray | None = None
            map_scale, map_up = 1.0, 0.0
            if need_tracks:
                base_map, map_scale, map_up = draw_tracks_base_map(OUT_W, TRACKS_H, idx, ctx)
            st_full: np.ndarray | None = None
            if need_strip:
                st_full = draw_strip_panel(OUT_W, STRIP_H, u, g_ts_ms, ctx["session_id"], lines, active, recent)

            if "strip" in writers and st_full is not None:
                writers["strip"][0].write(st_full)
            if "combined" in writers and base_map is not None and st_full is not None:
                tr_crop = base_map[crop_y0:crop_y1, :].copy()
                _stamp_tracks_hud(tr_crop, idx, ctx, active, map_scale, map_up)
                st_bot = cv2.resize(st_full, (OUT_W, COMB_STRIP_H), interpolation=cv2.INTER_AREA)
                writers["combined"][0].write(np.vstack([tr_crop, st_bot]))
            if "tracks" in writers and base_map is not None:
                _stamp_tracks_hud(base_map, idx, ctx, active, map_scale, map_up)
                writers["tracks"][0].write(base_map)

        for k, (wr, tmp, fin) in writers.items():
            wr.release()
            tmp.replace(fin)
            total_mb += fin.stat().st_size / 1e6
            written.append(fin.name)

    if "video" in kinds:
        wanted_clips: set[str] | None = set(job["clips"]) if job.get("clips") else None
        aligned_clips = [
            c
            for c in cam_clips
            if c.get("render_aligned_run_video")
            and c.get("path") is not None
            and float(c["t1_unix"]) > float(spec["t0_unix"])
            and float(c["t0_unix"]) < float(spec["t1_unix"])
            and (
                wanted_clips is None
                or c.get("stem") in wanted_clips
                or c.get("name") in wanted_clips
                or Path(str(c["path"])).stem in wanted_clips
            )
        ]
        for c in aligned_clips:
            fname, nf, mb = render_aligned_camera_clip(
                day_dir, spec, c, g_raw, s_raw, presses, mode_timeline, cam_clips, out_dir
            )
            written.append(fname)
            n_frames += nf
            total_mb += mb

    return {
        "day": day_dir.name,
        "run_id": run_id,
        "frames": n_frames,
        "duration_s": dur_reported,
        "elapsed_s": time.time() - t_wall0,
        "total_mb": total_mb,
        "files": written,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("day_dir", nargs="?", type=Path, help="Day folder (e.g. 'data/December-26 data/2026-12-23_162837')")
    ap.add_argument("--all-days", action="store_true", help="Render across all ski-day folders under December-26 data")
    ap.add_argument("--runs", nargs="*", help="Subset of run_ids to render (default: all downhill runs)")
    ap.add_argument("--clips", nargs="*", help="Subset of aligned clip stems/names to render for --kinds video")
    ap.add_argument("--kinds", default="combined,tracks,strip,video", help="Comma-separated subset of: combined,tracks,strip,video")
    ap.add_argument("--fps", type=float, default=DEFAULT_FPS, help="Output frame rate (default: 15)")
    ap.add_argument("--workers", type=int, default=3, help="Parallel worker processes across runs (default: 3)")
    ap.add_argument("--out-subdir", default="run_videos", help="Subdirectory inside each day folder (default: run_videos)")
    ap.add_argument("--list", action="store_true", help="List discovered runs and overlapping camera clips, then exit")
    args = ap.parse_args()

    repo_root = HERE.parent
    if args.all_days:
        day_dirs = discover_day_dirs(repo_root)
    elif args.day_dir:
        day_dirs = [args.day_dir.resolve()]
    else:
        day_dirs = discover_day_dirs(repo_root)
        if not args.list:
            ap.error("Pass DAY_DIR or --all-days (or --list)")

    kinds = [k.strip() for k in args.kinds.split(",") if k.strip()]
    for k in kinds:
        if k not in {"combined", "tracks", "strip", "video"}:
            ap.error(f"Unknown kind {k!r}; choose from combined,tracks,strip,video")

    jobs: list[dict[str, Any]] = []
    for d in day_dirs:
        specs = build_run_specs(d)
        cams = discover_camera_clips(d)
        if args.list:
            print(f"=== {d.name} ({len(specs)} downhill runs) ===")
            for s in specs:
                ov = [
                    f"{c['name']} (starts run_t={c['t0_unix'] - s['t0_unix']:+.2f}s)"
                    for c in cams
                    if c["t1_unix"] >= s["t0_unix"] and c["t0_unix"] <= s["t1_unix"]
                ]
                cam_s = f"  cameras={ov}" if ov else ""
                print(
                    f"  {s['run_id']:30s}  {s['duration_s']:6.1f}s ({s['duration_s']/60:4.1f}m)  "
                    f"[{fmt_wall(s['t0_unix'])} -> {fmt_wall(s['t1_unix'])}]  {s['tier']}{cam_s}"
                )
            continue
        wanted = set(args.runs) if args.runs else None
        wanted_clips = set(args.clips) if args.clips else None
        synth_only = [k for k in kinds if k != "video"]
        for s in specs:
            if wanted and s["run_id"] not in wanted:
                continue
            if synth_only:
                jobs.append(
                    {
                        "day_dir": str(d),
                        "run_id": s["run_id"],
                        "duration_s": s["duration_s"],
                        "kinds": synth_only,
                        "fps": args.fps,
                        "out_dir": str(d / args.out_subdir),
                    }
                )
            if "video" in kinds:
                ov_aligned = [
                    c
                    for c in cams
                    if c.get("render_aligned_run_video")
                    and c.get("path") is not None
                    and float(c["t1_unix"]) > float(s["t0_unix"])
                    and float(c["t0_unix"]) < float(s["t1_unix"])
                    and (
                        wanted_clips is None
                        or c.get("stem") in wanted_clips
                        or c.get("name") in wanted_clips
                        or Path(str(c["path"])).stem in wanted_clips
                    )
                ]
                # Dispatch one parallel job per aligned camera clip so multi-chapter runs (e.g. Run 8 GX01..03) render concurrently
                for c in ov_aligned:
                    c_dur = float(c.get("trim_dur_s") or (float(c["t1_unix"]) - float(c["t0_unix"])))
                    jobs.append(
                        {
                            "day_dir": str(d),
                            "run_id": s["run_id"],
                            "duration_s": c_dur,
                            "kinds": ["video"],
                            "clips": [str(c.get("stem") or c["name"])],
                            "fps": args.fps,
                            "out_dir": str(d / args.out_subdir),
                        }
                    )

    if args.list:
        return 0
    if not jobs:
        print("No matching runs found.")
        return 1

    # Render shortest runs first so most videos appear immediately while long marathon runs finish
    jobs.sort(key=lambda j: j["duration_s"])

    print(f"Rendering {len(jobs)} run(s) x {kinds} at {args.fps:.0f} fps using {args.workers} worker(s)...")
    t0 = time.time()
    if args.workers <= 1 or len(jobs) == 1:
        for j in jobs:
            res = render_single_run(j)
            print(
                f"  [{res['day'][:10]}] {res['run_id']:30s}  {res['duration_s']:6.1f}s  "
                f"({res['frames']} frames in {res['elapsed_s']:.1f}s, {res['total_mb']:.1f} MB) -> {', '.join(res['files'])}",
                flush=True,
            )
    else:
        with ProcessPoolExecutor(max_workers=args.workers) as ex:
            futs = {ex.submit(render_single_run, j): j for j in jobs}
            for fut in as_completed(futs):
                res = fut.result()
                print(
                    f"  [{res['day'][:10]}] {res['run_id']:30s}  {res['duration_s']:6.1f}s  "
                    f"({res['frames']} frames in {res['elapsed_s']:.1f}s, {res['total_mb']:.1f} MB) -> {', '.join(res['files'])}",
                    flush=True,
                )
    print(f"Done in {time.time() - t0:.1f}s.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
