#!/usr/bin/env python3
"""Unit tests for data/render_run_videos.py."""

from __future__ import annotations

import math
from pathlib import Path
import sys
import unittest

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import render_run_videos as R  # noqa: E402


class TestRenderRunVideos(unittest.TestCase):
    def test_world_to_screen_left_is_skiers_left(self) -> None:
        # Suppose skier is heading due East (up_ang = 0 rad in East/North coords).
        # Forward (+East) should map UP on screen (smaller sy).
        # Skier's Left (+North) should map LEFT on screen (smaller sx).
        # Skier's Right (-North) should map RIGHT on screen (larger sx).
        cx, cy = 640.0, 360.0
        fx, fy = R._world_to_screen(10.0, 0.0, 0.0, 0.0, 0.0, 5.0, cx, cy)
        self.assertAlmostEqual(fx, cx, places=4)
        self.assertLess(fy, cy)

        lx, ly = R._world_to_screen(0.0, 10.0, 0.0, 0.0, 0.0, 5.0, cx, cy)
        self.assertLess(lx, cx)
        self.assertAlmostEqual(ly, cy, places=4)

        rx, ry = R._world_to_screen(0.0, -10.0, 0.0, 0.0, 0.0, 5.0, cx, cy)
        self.assertGreater(rx, cx)
        self.assertAlmostEqual(ry, cy, places=4)

    def test_smooth_track_hermite_interpolates_endpoints(self) -> None:
        # [t, lat, lon, alt, course, spd, hacc, vacc]
        pts = np.array(
            [
                [1000.0, 50.1000, -122.9000, 1800.0, 180.0, 8.0, 3.0, 3.0],
                [1003.0, 50.0998, -122.9000, 1794.0, 180.0, 8.0, 3.0, 3.0],
                [1006.0, 50.0996, -122.9002, 1788.0, 210.0, 8.0, 3.0, 3.0],
            ],
            dtype=float,
        )
        trk = R.SmoothTrack(pts, 50.1000, -122.9000)
        x0, y0, a0, s0, _ = trk.eval_at(1000.0)
        self.assertAlmostEqual(x0, 0.0, places=3)
        self.assertAlmostEqual(y0, 0.0, places=3)
        self.assertAlmostEqual(a0, 1800.0, places=3)
        self.assertAlmostEqual(s0, 8.0, places=3)

        xm, ym, am, sm, _ = trk.eval_at(1001.5)
        self.assertLess(ym, 0.0)
        self.assertAlmostEqual(am, 1797.0, places=3)
        self.assertAlmostEqual(sm, 8.0, places=3)

    def test_draw_strip_panel_dimensions_and_non_simulation(self) -> None:
        active = [
            {
                "kind": "STEER",
                "sub": "LEFT",
                "x": -1.0,
                "mode": "DYN-PAN",
                "note": "",
                "unplugged": False,
            }
        ]
        img = R.draw_strip_panel(1280, 270, 1798055000.0, 3937000.0, "25", ["line 1", "line 2"], active, [])
        self.assertEqual(img.shape, (270, 1280, 3))
        img_c = R.draw_strip_panel(1280, 252, 1798055000.0, 3937000.0, "25", ["line 1"], [], active)
        self.assertEqual(img_c.shape, (252, 1280, 3))

    def test_overview_inset_and_tracks_panel(self) -> None:
        sx = np.linspace(0.0, 50.0, 120)
        sy = np.linspace(0.0, -300.0, 120)
        gx = sx - 2.0
        gy = sy + 8.0
        ins, x0, y0, sc, pad = R._build_overview_inset(sx, sy, gx, gy, 196, 176)
        self.assertEqual(ins.shape, (176, 196, 3))
        ins_s, _, _, sc_s, _ = R._build_overview_inset(sx, sy, gx, gy, 180, 146)
        u = 1000.0 + np.arange(120, dtype=float) / 24.0
        ctx = {
            "day_label": "2026-12-23",
            "run_id": "run_test",
            "tier": "clean_chest_dynpan",
            "t0_unix": 1000.0,
            "t1_unix": 1005.0,
            "duration_s": 5.0,
            "fps": 24.0,
            "n_frames": 120,
            "u": u,
            "sx": sx,
            "sy": sy,
            "bg_stride": 6,
            "sx_bg": sx[::6],
            "sy_bg": sy[::6],
            "salt": np.linspace(1900.0, 1850.0, 120),
            "sspd": np.full(120, 7.5),
            "shdg": np.full(120, -1.4),
            "gx": gx,
            "gy": gy,
            "gx_bg": gx[::6],
            "gy_bg": gy[::6],
            "galt": np.linspace(1902.0, 1852.0, 120),
            "gspd": np.full(120, 7.4),
            "ghdg": np.full(120, -1.4),
            "sep_m": np.hypot(sx - gx, sy - gy),
            "cam_x": 0.6 * sx + 0.4 * gx,
            "cam_y": 0.6 * sy + 0.4 * gy,
            "view_span_m": np.full(120, 115.0),
            "up_ang": R.compute_macro_downhill_angles(u, sx, sy),
            "cue_markers": [{"u0": 1001.0, "u1": 1001.8, "sx": sx[24], "sy": sy[24], "tag": "<L", "color": (230, 155, 40), "unplugged": False}],
            "inset_tall": ins,
            "inset_short": ins_s,
            "ov_x0": x0,
            "ov_y0": y0,
            "ov_sc_tall": sc,
            "ov_sc_short": sc_s,
            "ov_pad": pad,
            "seg_status": [("SKIING", (140, 235, 160))] * 120,
            "g_raw_t": np.array([1000.0, 1002.5]),
            "g_raw_x": np.array([gx[0], gx[60]]),
            "g_raw_y": np.array([gy[0], gy[60]]),
            "s_raw_t": np.array([1000.0, 1002.5]),
            "s_raw_x": np.array([sx[0], sx[60]]),
            "s_raw_y": np.array([sy[0], sy[60]]),
        }
        active = [{"kind": "STEER", "sub": "LEFT", "x": -1.0, "mode": "DYN-PAN", "note": "", "unplugged": False}]
        panel_720 = R.draw_tracks_panel(1280, 720, 30, ctx, active)
        self.assertEqual(panel_720.shape, (720, 1280, 3))
        panel_468 = R.draw_tracks_panel(1280, 468, 30, ctx, active)
        self.assertEqual(panel_468.shape, (468, 1280, 3))

        # Test 1920x1080 16:9 aligned camera composite frame (e.g. Day 2 Run 4 + IMG_9777.MOV)
        ctx["run_presses"] = [
            {"u0": 1000.5, "u1": 1002.0, "kind": "STEER", "sub": "LEFT", "x": -1.0, "mode": "RABBIT", "note": "", "unplugged": False}
        ]
        ctx["session_id"] = "58"
        ctx["ts0_epoch"] = 990.0
        ctx["mode_timeline"] = [(990.0, "58", {"steer": "RABBIT", "speed": "2-MTR_SWIPE", "stop": "FRONT_M5"})]
        ctx["mode_times"] = [990.0]
        ctx["sslope_deg"] = np.full(120, 14.5)
        fake_cam = np.full((2160, 3840, 3), 210, dtype=np.uint8)
        comp_1080 = R.compose_camera_aligned_frame(fake_cam, "IMG_9777.MOV", 1.25, 30, "8-button sync +/-15 ms", 30, ctx)
        self.assertEqual(comp_1080.shape, (1080, 1920, 3))
        # Verify the duplicate top-left HUD border (85, 75, 65) is NOT stamped on the GPS map pane (x=1280+12, y=10)
        self.assertFalse(np.array_equal(comp_1080[10, 1280 + 14], np.array([85, 75, 65], dtype=np.uint8)))

        # Test 1:1 square GoPro aligned frame (810x810 unstretched GoPro + 1110x810 GPS map + 1920x270 strip = 1920x1080)
        fake_gopro = np.full((3840, 3840, 3), 200, dtype=np.uint8)
        comp_sq = R.compose_camera_aligned_frame(fake_gopro, "GX010006.MP4", 12.5, 750, "mvhd + 3.261s", 30, ctx)
        self.assertEqual(comp_sq.shape, (1080, 1920, 3))
        # Divider line sits at x=810 (map pane left edge), and GPS map top-left (x=810+14, y=10) has no duplicate HUD box
        self.assertTrue(np.array_equal(comp_sq[400, 810], np.array([95, 85, 75], dtype=np.uint8)))
        self.assertFalse(np.array_equal(comp_sq[10, 810 + 14], np.array([85, 75, 65], dtype=np.uint8)))

    def test_discover_runs_across_days(self) -> None:
        days = R.discover_day_dirs(HERE.parent)
        if not days:
            self.skipTest("December-26 data not present")
        counts = {d.name[:10]: len(R.build_run_specs(d)) for d in days}
        self.assertEqual(counts.get("2026-12-23"), 7)
        self.assertEqual(counts.get("2026-12-24"), 5)
        self.assertEqual(counts.get("2026-12-26"), 9)
        dec26 = next(d for d in days if "2026-12-26" in d.name)
        aligned_stems = {c.get("stem") for c in R.discover_camera_clips(dec26) if c.get("render_aligned_run_video")}
        self.assertEqual(aligned_stems, {"race_2", "race_3", "race_4_gopro", "GX010008", "GX020008", "GX030008"})


if __name__ == "__main__":
    unittest.main()
