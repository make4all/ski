#!/usr/bin/env python3
"""Render review videos from the ORIGINAL clips with a deliberately simple overlay.

What is drawn (no motor simulation):
  * on every video pane: the clip name and that clip's own time (and frame number);
  * in a strip under the videos: guide ts_ms, wall-clock time, the sync basis/uncertainty of every clip shown,
    chips for what the LOG says is pressed (stick, Blue = FASTER, Red = SLOWER, front M5 = STOP, both back = E-STOP),
    a stick circle with a dot, and a stick figure with a red dot at an approximate body location.
A press is shown exactly while the log says it was held; for 250 ms after release it stays as a dim chip.

Clip start times come from data/video_sync.py (one table, plus video_sync_overrides.json for corrections found
with data/timing_review.py). Frames are decoded straight from the originals in the day folder.

  python3 data/render_review_videos.py --list
  python3 data/render_review_videos.py race2 sync_IMG_9786        # named jobs
  python3 data/render_review_videos.py --all [--out DIR]
"""

from __future__ import annotations

import argparse
import math
import struct
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import align_slopes as ASL  # noqa: E402
import video_sync as VS  # noqa: E402
from timing_review import load_events  # noqa: E402

FONT = cv2.FONT_HERSHEY_SIMPLEX
STRIP_H = 270
RELEASE_FADE_MS = 250

# Clip name -> fallback (cx, cy, crop_w, crop_h) in 3840x3840 pixels for the tracked controller zoom inset.
# Only clips where the guide's hands are actually in view get one (GX010007, Race 4, is mounted higher so the hands
# are not visible). A 460x368 crop drawn at 38-44% of pane width gives ~3.3-3.6x magnification (vs. 1.24x at 1050x840).
HANDS_ROI = {"GX010005": (1980, 3050, 460, 368), "GX010006": (1920, 3260, 460, 368)}


class ControllerTracker:
    """Smoothly tracks the bright orange PLA controller case in the lower hand zone of 4K GoPro frames."""

    def __init__(self, clip_name: str, frame_w: int, frame_h: int) -> None:
        fb_cx, fb_cy, base_cw, base_ch = HANDS_ROI[clip_name]
        sx, sy = frame_w / 3840.0, frame_h / 3840.0
        self.w = frame_w
        self.h = frame_h
        self.crop_w = max(32, int(round(base_cw * sx)))
        self.crop_h = max(26, int(round(base_ch * sy)))
        self.cx = fb_cx * sx
        self.cy = fb_cy * sy
        self.initialized = False
        self.alpha = 0.25

    def detect_center(self, frame: np.ndarray) -> Optional[Tuple[float, float]]:
        h, w = frame.shape[:2]
        stride = max(1, w // 960)
        x0, x1 = int(0.12 * w), int(0.88 * w)
        y0, y1 = int(0.58 * h), h
        sub = frame[y0:y1:stride, x0:x1:stride]
        if sub.size == 0:
            return None
        b = sub[:, :, 0].astype(np.int16)
        g = sub[:, :, 1].astype(np.int16)
        r = sub[:, :, 2].astype(np.int16)
        # Warm orange PLA case (higher green than blue, rejecting crimson gate poles and upper-frame bibs)
        mask = (r >= 95) & ((r - g) >= 32) & ((g - b) >= 12) & ((r - b) >= 60)
        ys, xs = np.nonzero(mask)
        min_pts = max(8, 20 // max(1, (4 // stride) ** 2)) if stride < 4 else 20
        if len(xs) < min_pts:
            return None
        fx = xs.astype(np.float32) * stride + x0
        fy = ys.astype(np.float32) * stride + y0
        mx, my = float(np.median(fx)), float(np.median(fy))
        rad_x, rad_y = 320.0 * (w / 3840.0), 280.0 * (h / 3840.0)
        near = (np.abs(fx - mx) <= rad_x) & (np.abs(fy - my) <= rad_y)
        if int(np.count_nonzero(near)) < max(6, min_pts - 4):
            return None
        px0, px1 = np.percentile(fx[near], [5, 95])
        py0, py1 = np.percentile(fy[near], [5, 95])
        # Offset slightly up-left from the orange body/arch center onto the metal thumbstick & gloved thumbs
        tx = 0.5 * float(px0 + px1) - 30.0 * (w / 3840.0)
        ty = 0.5 * float(py0 + py1) - 26.0 * (h / 3840.0)
        return (tx, ty)

    def next_roi(self, frame: np.ndarray) -> Tuple[int, int, int, int]:
        det = self.detect_center(frame)
        if det is not None:
            tx, ty = det
            if not self.initialized:
                self.cx, self.cy = tx, ty
                self.initialized = True
            else:
                max_step = 180.0 * (self.w / 3840.0)
                dx = float(np.clip(tx - self.cx, -max_step, max_step))
                dy = float(np.clip(ty - self.cy, -max_step, max_step))
                self.cx += self.alpha * dx
                self.cy += self.alpha * dy
        x = int(np.clip(round(self.cx - self.crop_w / 2.0), 0, max(0, self.w - self.crop_w)))
        y = int(np.clip(round(self.cy - self.crop_h / 2.0), 0, max(0, self.h - self.crop_h)))
        return (x, y, self.crop_w, self.crop_h)


class SkierGpsTrack:
    """Interpolates live skier GPS speed (m/s, km/h), altitude (m), and spatial fall-line terrain slope (deg, %)."""

    def __init__(self, raw_pts: np.ndarray, chord_radius_m: float = 25.0) -> None:
        self.t = raw_pts[:, 0].astype(float) if len(raw_pts) else np.zeros(0, dtype=float)
        self.alt = raw_pts[:, 3].astype(float) if len(raw_pts) else np.zeros(0, dtype=float)
        self.spd = raw_pts[:, 5].astype(float) if len(raw_pts) else np.zeros(0, dtype=float)
        self.slope_deg = np.zeros(len(self.t), dtype=float)
        if len(self.t) < 2:
            return

        lat0 = float(np.median(raw_pts[:, 1]))
        lon0 = float(np.median(raw_pts[:, 2]))
        mx = (raw_pts[:, 2].astype(float) - lon0) * 111320.0 * math.cos(math.radians(lat0))
        my = (raw_pts[:, 1].astype(float) - lat0) * 111132.0

        n = len(self.t)
        for i in range(n):
            j0, j1 = i, i
            while j0 > 0:
                step_h = math.hypot(mx[j0] - mx[j0 - 1], my[j0] - my[j0 - 1])
                if step_h > 120.0 or (self.t[j0] - self.t[j0 - 1]) > 120.0:
                    break
                j0 -= 1
                if math.hypot(mx[i] - mx[j0], my[i] - my[j0]) >= chord_radius_m:
                    break
            while j1 < n - 1:
                step_h = math.hypot(mx[j1 + 1] - mx[j1], my[j1 + 1] - my[j1])
                if step_h > 120.0 or (self.t[j1 + 1] - self.t[j1]) > 120.0:
                    break
                j1 += 1
                if math.hypot(mx[j1] - mx[i], my[j1] - my[i]) >= chord_radius_m:
                    break
            dh = math.hypot(mx[j1] - mx[j0], my[j1] - my[j0])
            dz = float(self.alt[j0] - self.alt[j1])  # positive = downhill descent
            if dh >= 10.0:
                self.slope_deg[i] = math.degrees(math.atan2(dz, dh))

    @classmethod
    def from_day_dir(cls, day_dir: Path) -> Optional["SkierGpsTrack"]:
        slopes = sorted(day_dir.glob("*.slopes"))
        skier = [p for p in slopes if "skier" in p.name.lower()]
        chosen = skier[0] if skier else (slopes[0] if slopes else None)
        if chosen is None:
            return None
        pts = ASL.load_slopes_gps(chosen, "RawGPS.csv")
        return cls(pts) if len(pts) >= 2 else None

    def query_at_guide_ms(self, g_ms: float) -> Optional[Dict[str, float]]:
        if len(self.t) < 2:
            return None
        u = VS.TS0_UNIX_S + g_ms / 1000.0
        if u < self.t[0] - 10.0 or u > self.t[-1] + 10.0:
            return None
        idx = int(np.searchsorted(self.t, u))
        nearest_dt = min(
            abs(u - self.t[min(len(self.t) - 1, idx)]),
            abs(u - self.t[max(0, idx - 1)]),
        )
        if nearest_dt > 45.0:
            return None
        spd_mps = float(np.interp(u, self.t, self.spd))
        sl_deg = float(np.interp(u, self.t, self.slope_deg))
        alt_m = float(np.interp(u, self.t, self.alt))
        grade_pct = 100.0 * math.tan(math.radians(sl_deg))
        return {
            "speed_mps": spd_mps,
            "speed_kmh": spd_mps * 3.6,
            "slope_deg": sl_deg,
            "grade_pct": grade_pct,
            "alt_m": alt_m,
        }

# name -> job. start_guide_ms is on the guide clock; the window length is dur_s.
JOBS: Dict[str, Dict[str, Any]] = {
    "race2": dict(clips=["GX010006"], start_guide_ms=VS.clip_info("GX010006")["t0_ts_ms"], dur_s=75.9,
                  title="Race 2 (Run 4), GoPro", audio="GX010006"),
    "race3": dict(clips=["IMG_9787"], start_guide_ms=VS.clip_info("IMG_9787")["t0_ts_ms"], dur_s=30.6,
                  title="Race 3 (Run 5), iPhone", audio="IMG_9787"),
    "race4_gopro": dict(clips=["GX010007"], start_guide_ms=VS.clip_info("GX010007")["t0_ts_ms"] + 72000, dur_s=120.0,
                        title="Race 4 (Run 6), GoPro", audio="GX010007"),
    "race4_pair": dict(clips=["GX010007", "IMG_9788"], start_guide_ms=VS.clip_info("IMG_9788")["t0_ts_ms"], dur_s=29.1,
                       title="Race 4 (Run 6), GoPro + iPhone", audio="IMG_9788"),
    "run2_pair": dict(clips=["GX010005", "IMG_9786"], start_guide_ms=5057000, dur_s=60.0,
                      title="Run 2, GoPro + iPhone", audio="IMG_9786"),
    "sync_IMG_9786": dict(clips=["IMG_9786"], start_guide_ms=VS.clip_info("IMG_9786")["t0_ts_ms"], dur_s=7.0,
                          title="Sync clip: triple-tap, iPhone", audio="IMG_9786"),
}


# ---------------------------------------------------------------------------------------------------- video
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
        yield typ.decode("latin1"), pos + hs, pos + size
        pos += size


def _find(f, start: int, end: int, path: List[str]):
    for t, s, e in _boxes(f, start, end):
        if t == path[0]:
            if len(path) == 1:
                yield s, e
            else:
                yield from _find(f, s, e, path[1:])


def frame_times(path: Path) -> np.ndarray:
    """Start time (s) of every video frame, from the container's own sample table (handles the odd
    43.33 ms frame in the iPhone clips). Time 0 = first frame."""
    with path.open("rb") as f:
        f.seek(0, 2)
        size = f.tell()
        for ms, me in _find(f, 0, size, ["moov"]):
            for t, ts_, te in _boxes(f, ms, me):
                if t != "trak":
                    continue
                hd = list(_find(f, ts_, te, ["mdia", "hdlr"]))
                f.seek(hd[0][0] + 8)
                if f.read(4) != b"vide":
                    continue
                md = list(_find(f, ts_, te, ["mdia", "mdhd"]))[0]
                f.seek(md[0])
                ver = f.read(1)[0]
                f.read(3)
                if ver == 1:
                    f.read(16)
                    (timescale,) = struct.unpack(">I", f.read(4))
                else:
                    f.read(8)
                    (timescale,) = struct.unpack(">I", f.read(4))
                st = list(_find(f, ts_, te, ["mdia", "minf", "stbl", "stts"]))[0]
                f.seek(st[0] + 4)
                n = struct.unpack(">I", f.read(4))[0]
                deltas: List[int] = []
                for _ in range(n):
                    c, d = struct.unpack(">II", f.read(8))
                    deltas.extend([d] * c)
                return np.concatenate([[0], np.cumsum(deltas)[:-1]]) / float(timescale)
    raise RuntimeError(f"no video track in {path}")


class Clip:
    def __init__(self, name: str) -> None:
        self.info = VS.clip_info(name)
        self.name = name
        self.file: Path = self.info["file"]
        if not self.file.is_file():
            raise FileNotFoundError(self.file)
        self.times = frame_times(self.file)
        self.cap = cv2.VideoCapture(str(self.file))
        self.w = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.h = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        self.fps = len(self.times) / (self.times[-1] + (self.times[-1] / max(1, len(self.times) - 1)))
        self.pos = 0  # index of the next frame cap will return
        self.last: Optional[np.ndarray] = None
        self.last_i = -1

    @property
    def n(self) -> int:
        return len(self.times)

    def index_at(self, t_s: float) -> int:
        """Frame being shown at video time t_s (last frame that started at or before it); -1 before the start."""
        if t_s < self.times[0] - 1e-6:
            return -1
        return int(min(self.n - 1, np.searchsorted(self.times, t_s + 1e-6, side="right") - 1))

    def get(self, i: int) -> Optional[np.ndarray]:
        if i < 0 or i >= self.n:
            return None
        if i == self.last_i:
            return self.last
        if i < self.pos or i > self.pos + 400:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, i)
            self.pos = i
        while self.pos < i:
            self.cap.grab()
            self.pos += 1
        ok, f = self.cap.read()
        self.pos += 1
        if not ok:
            return self.last
        self.last, self.last_i = f, i
        return f

    def close(self) -> None:
        self.cap.release()


# ----------------------------------------------------------------------------------------------------- drawing
def put(img, s: str, org: Tuple[int, int], scale: float = 0.6, color=(255, 255, 255), thick: int = 1, outline: bool = False):
    if outline:
        cv2.putText(img, s, org, FONT, scale, (0, 0, 0), thick + 2, cv2.LINE_AA)
    cv2.putText(img, s, org, FONT, scale, color, thick, cv2.LINE_AA)


def fmt_t(s: float) -> str:
    m = int(s // 60)
    return f"{m}:{s - 60 * m:06.3f}" if m else f"{s:.3f}"


def dots_for(e: Dict[str, Any]) -> List[str]:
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


def chip_for(e: Dict[str, Any]) -> str:
    k = e["kind"]
    if k == "STEER":
        return f"Stick {e['sub']}  x {e['x']:+.2f}"
    if k == "SPEED":
        return "Blue paddle: FASTER" if e["sub"] == "FASTER" else "Red paddle: SLOWER"
    if k == "STOP":
        return "Front M5: STOP"
    return "BOTH back paddles: E-STOP"


BODY = {"chestL": (38, 70), "chestR": (62, 70), "armLup": (18, 78), "armLlo": (10, 112), "armRwr": (90, 112)}


def draw_strip(
    width: int,
    g_ms: float,
    events: List[Dict[str, Any]],
    clip_lines: List[str],
    skier_kin: Optional[Dict[str, float]] = None,
) -> np.ndarray:
    img = np.full((STRIP_H, width, 3), (30, 18, 12), np.uint8)  # BGR dark navy
    active = [e for e in events if e["ts"] <= g_ms < e["end_ms"]]
    recent = [e for e in events if e["end_ms"] <= g_ms < e["end_ms"] + RELEASE_FADE_MS]
    # left: times + skier speed & terrain slope
    y = 34
    put(img, f"guide ts_ms {int(round(g_ms))}", (18, y), 0.8, (255, 255, 255), 2)
    y += 30
    put(img, f"wall {VS.wall_clock(g_ms)} (-07:00)", (18, y), 0.65, (200, 190, 180))
    if skier_kin is not None:
        y += 30
        kin_s = (
            f"skier {skier_kin['speed_kmh']:4.1f} km/h ({skier_kin['speed_mps']:3.1f} m/s)   "
            f"slope {skier_kin['slope_deg']:4.1f} deg ({skier_kin['grade_pct']:2.0f}%)   "
            f"alt {skier_kin['alt_m']:4.0f} m"
        )
        put(img, kin_s, (18, y), 0.60, (140, 235, 255), 2)
    y += 28
    for ln in clip_lines:
        put(img, ln, (18, y), 0.5, (180, 170, 160))
        y += 20
    # middle: pressed chips
    x0 = int(width * 0.46)
    put(img, "PRESSED (per log)", (x0, 30), 0.55, (170, 160, 150))
    cy = 48
    shown = 0
    for e in active:
        s = chip_for(e)
        (tw, th), _ = cv2.getTextSize(s, FONT, 0.7, 2)
        cv2.rectangle(img, (x0, cy), (x0 + tw + 20, cy + 34), (38, 38, 220), -1)
        put(img, s, (x0 + 10, cy + 24), 0.7, (255, 255, 255), 2)
        cy += 42
        shown += 1
    for e in recent:
        s = chip_for(e) + "  (released)"
        (tw, th), _ = cv2.getTextSize(s, FONT, 0.6, 1)
        cv2.rectangle(img, (x0, cy), (x0 + tw + 20, cy + 30), (70, 55, 50), -1)
        put(img, s, (x0 + 10, cy + 21), 0.6, (190, 180, 170))
        cy += 38
        shown += 1
        if shown >= 5:
            break
    if not shown:
        put(img, "nothing pressed", (x0, 76), 0.7, (130, 120, 110))
    # right: stick circle + figure
    sx = width - 330
    cv2.circle(img, (sx, 110), 62, (120, 105, 90), 3, cv2.LINE_AA)
    cv2.line(img, (sx - 62, 110), (sx + 62, 110), (80, 70, 60), 1)
    cv2.line(img, (sx, 48), (sx, 172), (80, 70, 60), 1)
    steer = next((e for e in active if e["kind"] == "STEER"), None)
    dx = int(54 * steer["x"]) if steer else 0
    cv2.circle(img, (sx + dx, 110), 11, (38, 38, 220) if steer else (150, 140, 130), -1, cv2.LINE_AA)
    put(img, "stick", (sx - 20, 196), 0.5, (170, 160, 150))
    fx, fy, sc = width - 190, 30, 1.0  # figure origin; figure is 100 x 220 units scaled by 0.95
    S = 0.95

    def P(x, y):
        return (int(fx + x * S), int(fy + y * S))

    col = (225, 215, 205)
    cv2.circle(img, P(50, 22), int(16 * S), col, 3, cv2.LINE_AA)
    for a, b in [((50, 38), (50, 120)), ((50, 56), (14, 78)), ((14, 78), (10, 112)), ((50, 56), (86, 78)),
                 ((86, 78), (90, 112)), ((50, 120), (30, 200)), ((50, 120), (70, 200))]:
        cv2.line(img, P(*a), P(*b), col, 3, cv2.LINE_AA)
    on = set()
    for e in active:
        on.update(dots_for(e))
    for n, (x, y2) in BODY.items():
        if n in on:
            cv2.circle(img, P(x, y2), 9, (255, 255, 255), -1, cv2.LINE_AA)
            cv2.circle(img, P(x, y2), 7, (38, 38, 230), -1, cv2.LINE_AA)
    put(img, "approx. body location,", (width - 232, STRIP_H - 30), 0.4, (150, 140, 130))
    put(img, "steady while pressed", (width - 232, STRIP_H - 14), 0.4, (150, 140, 130))
    return img


def fit(img: np.ndarray, w: int, h: int) -> np.ndarray:
    return cv2.resize(img, (w, h), interpolation=cv2.INTER_AREA)


def pane(
    clip: Clip,
    frame: Optional[np.ndarray],
    idx: int,
    w: int,
    h: int,
    roi_inset: bool,
    tracker: Optional[ControllerTracker] = None,
    skier_kin: Optional[Dict[str, float]] = None,
) -> np.ndarray:
    out = np.zeros((h, w, 3), np.uint8)
    if frame is not None:
        out = fit(frame, w, h)
        if roi_inset and clip.name in HANDS_ROI:
            if tracker is not None:
                x, y, rw, rh = tracker.next_roi(frame)
            else:
                cx0, cy0, rw, rh = HANDS_ROI[clip.name]
                x = int(np.clip(cx0 - rw // 2, 0, max(0, clip.w - rw)))
                y = int(np.clip(cy0 - rh // 2, 0, max(0, clip.h - rh)))
            crop = frame[y:y + rh, x:x + rw]
            iw = int(w * (0.44 if w <= 800 else 0.38))
            ih = int(iw * rh / rw)
            interp = cv2.INTER_CUBIC if iw > rw else cv2.INTER_AREA
            ins = cv2.resize(crop, (iw, ih), interpolation=interp)
            out[h - ih - 6:h - 6, w - iw - 6:w - 6] = ins
            cv2.rectangle(out, (w - iw - 6, h - ih - 6), (w - 6, h - 6), (255, 255, 255), 2)
            put(out, "controller (zoom)", (w - iw, h - ih - 12), 0.45, (255, 255, 255), 1, True)
            # where the zoom comes from
            sx, sy = w / clip.w, h / clip.h
            cv2.rectangle(out, (int(x * sx), int(y * sy)), (int((x + rw) * sx), int((y + rh) * sy)), (0, 255, 255), 1)
    t = clip.times[idx] if 0 <= idx < clip.n else None
    if t is None:
        put(out, f"{clip.name}: not recording yet", (10, 28), 0.7, (0, 200, 255), 2, True)
    else:
        put(out, f"{clip.name}  t = {fmt_t(float(t))} s   frame {idx}", (10, 28), 0.7, (0, 255, 255), 2, True)
    if skier_kin is not None:
        k_scale = 0.50 if w <= 800 else 0.62
        k_txt = (
            f"skier {skier_kin['speed_kmh']:4.1f} km/h ({skier_kin['speed_mps']:3.1f} m/s)  |  "
            f"slope {skier_kin['slope_deg']:4.1f} deg ({skier_kin['grade_pct']:2.0f}%)"
        )
        put(out, k_txt, (10, 56 if w > 800 else 52), k_scale, (235, 250, 255), 2 if w > 800 else 1, True)
    return out


# -------------------------------------------------------------------------------------------------- rendering
def ensure_mux_tool() -> Path:
    out = HERE / ".build" / "mux_audio"
    src = HERE / "mux_audio.swift"
    if not out.exists() or out.stat().st_mtime < src.stat().st_mtime:
        out.parent.mkdir(exist_ok=True)
        print("compiling mux_audio ...")
        subprocess.run(["swiftc", "-O", "-o", str(out), str(src)], check=True)
    return out


def render_job(
    key: str,
    job: Dict[str, Any],
    out_dir: Path,
    events: List[Dict[str, Any]],
    skier_gps: Optional[SkierGpsTrack] = None,
) -> Path:
    clips = [Clip(n) for n in job["clips"]]
    primary = clips[0]
    pair = len(clips) == 2
    start_g, dur = float(job["start_guide_ms"]), float(job["dur_s"])
    # Output frame clock = primary clip frames inside the window.
    t_a = VS.video_t(primary.info, start_g)
    i0 = max(0, primary.index_at(t_a)) if t_a > 0 else 0
    i1 = primary.index_at(t_a + dur) + 1
    if t_a < 0:
        print(f"  note: window starts {-t_a:.1f} s before {primary.name} began; starting at its first frame")
    n_out = i1 - i0
    out_fps = primary.fps
    if pair:
        pw_h = 600
        w1 = pw_h if primary.w == primary.h else int(pw_h * primary.w / primary.h)
        sec = clips[1]
        w2 = int(pw_h * sec.w / sec.h)
        width = w1 + w2 + 8
        vh = pw_h
    else:
        sec = None
        if primary.w == primary.h:
            width, vh = 1400, 1400
        else:
            width = 1600
            vh = int(width * primary.h / primary.w)
        w1 = width
    height = vh + STRIP_H
    tmp = out_dir / f"{key}_silent.mp4"
    final = out_dir / f"{key}.mp4"
    wr = cv2.VideoWriter(str(tmp), cv2.VideoWriter_fourcc(*"avc1"), out_fps, (width, height))
    if not wr.isOpened():
        raise RuntimeError("cannot open H.264 writer")
    lines = [f"{c.name} ({c.info['device']}): t0 = {c.info['t0_ts_ms'] + c.info['offset_ms']:.0f} ms, "
             f"{c.info['basis']}, +/-{c.info['uncertainty_ms']} ms" for c in clips]
    t_start = time.time()
    primary_tracker = (
        ControllerTracker(primary.name, primary.w, primary.h) if primary.name in HANDS_ROI else None
    )
    for k in range(n_out):
        i = i0 + k
        fr = primary.get(i)
        if fr is None:
            break
        g = VS.guide_ms(primary.info, float(primary.times[i]))
        kin = skier_gps.query_at_guide_ms(g) if skier_gps is not None else None
        left = pane(primary, fr, i, w1, vh, True, primary_tracker, kin)
        if pair:
            j = sec.index_at(VS.video_t(sec.info, g))
            right = pane(sec, sec.get(j), j, w2, vh, False, None, kin)
            canvas = np.hstack([left, np.zeros((vh, 8, 3), np.uint8), right])
        else:
            canvas = left
        strip = draw_strip(width, g, events, lines, kin)
        wr.write(np.vstack([canvas, strip]))
        if k % 300 == 0:
            el = time.time() - t_start
            print(f"  {key}: frame {k}/{n_out}  ({el:.0f}s elapsed)", flush=True)
    wr.release()
    for c in clips:
        c.close()
    audio_clip = Clip(job["audio"]) if job.get("audio") else None
    if audio_clip is not None:
        a_start = max(0.0, VS.video_t(audio_clip.info, start_g if t_a >= 0 else VS.guide_ms(primary.info, float(primary.times[i0]))))
        mux = ensure_mux_tool()
        r = subprocess.run([str(mux), str(tmp), str(audio_clip.file), f"{a_start:.3f}", f"{dur:.3f}", str(final)])
        audio_clip.close()
        if r.returncode == 0:
            tmp.unlink()
        else:
            print("  audio mux failed; keeping silent video")
            tmp.rename(final)
    else:
        tmp.rename(final)
    print(f"  wrote {final} ({final.stat().st_size / 1e6:.1f} MB)")
    return final


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("jobs", nargs="*")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--out", type=Path, default=VS.DAY_DIR / "review_videos")
    args = ap.parse_args()
    if args.list:
        for k, j in JOBS.items():
            print(f"{k:14s} {j['title']}  clips={j['clips']}  {j['dur_s']} s")
        return 0
    keys = list(JOBS) if args.all else args.jobs
    if not keys:
        ap.error("name a job, or use --all / --list")
    events = load_events(VS.DAY_DIR / "events.csv", VS.SESSION)
    skier_gps = SkierGpsTrack.from_day_dir(VS.DAY_DIR)
    args.out.mkdir(parents=True, exist_ok=True)
    for k in keys:
        print(f"== {k}: {JOBS[k]['title']}")
        render_job(k, JOBS[k], args.out, events, skier_gps)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
