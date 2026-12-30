#!/usr/bin/env python3
"""Unit tests for orange-controller tracking and tight zoom inset in data/render_review_videos.py."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render_review_videos as rrv  # noqa: E402


class RenderReviewVideosTests(unittest.TestCase):
    def test_controller_tracker_locks_onto_lower_orange_case_and_ignores_upper_bib(self) -> None:
        w, h = 960, 960
        tr = rrv.ControllerTracker("GX010006", w, h)
        # Tight 460/3840 = 12% width crop (~3.2-3.7x zoom at 38-44% inset width)
        self.assertEqual(tr.crop_w, 115)
        self.assertEqual(tr.crop_h, 92)

        # Frame 1: orange skier bib in upper half (y=200..260) + orange controller in lower hand zone (x=580..650, y=760..800)
        f1 = np.full((h, w, 3), 185, dtype=np.uint8)
        f1[200:260, 200:280] = (30, 110, 230)  # BGR orange bib in upper frame -> must be ignored
        f1[760:800, 580:650] = (30, 115, 225)  # BGR orange controller in lower hand zone

        x1, y1, cw, ch = tr.next_roi(f1)
        self.assertTrue(tr.initialized)
        # Crop box must enclose the lower-frame controller, not the upper-frame bib
        self.assertLessEqual(x1, 585)
        self.assertGreaterEqual(x1 + cw, 640)
        self.assertLessEqual(y1, 765)
        self.assertGreaterEqual(y1 + ch, 795)

        # Frame 2: hands dip below helmet visor (no orange pixels) -> holds previous smoothed ROI without jumping
        f2 = np.full((h, w, 3), 185, dtype=np.uint8)
        f2[200:260, 200:280] = (30, 110, 230)  # upper bib still visible
        x2, y2, _, _ = tr.next_roi(f2)
        self.assertEqual((x1, y1), (x2, y2))

        # Frame 3: hands sway left (x=360..430, y=780..820) -> EMA glides smoothly toward new position
        f3 = np.full((h, w, 3), 185, dtype=np.uint8)
        f3[780:820, 360:430] = (30, 115, 225)
        x3, _, _, _ = tr.next_roi(f3)
        self.assertLess(x3, x2)
        self.assertGreater(x3, 300)

    def test_skier_gps_track_interpolates_speed_and_fall_line_terrain_slope(self) -> None:
        # Synthetic 20-deg planar slope descending North (+y): dz/dy = -tan(20 deg) = -0.36397, with lateral S-turn zigzags
        import math
        import video_sync as VS

        lat0, lon0 = 50.095, -122.905
        m_per_lat = 111132.0
        m_per_lon = 111320.0 * math.cos(math.radians(lat0))
        tan20 = math.tan(math.radians(20.0))

        rows = []
        t0 = VS.TS0_UNIX_S + 5000.0
        # 5 stationary samples at top, then 25 moving samples @ 8.0 m/s down-slope with +/-6 m lateral S-turns
        for k in range(30):
            t_u = t0 + k * 2.0
            if k < 5:
                north_m = 0.0
                east_m = 0.0
                spd = 0.0
            else:
                dt_move = (k - 4) * 2.0
                north_m = 7.5 * dt_move
                east_m = 6.0 * math.sin(dt_move * 0.8)
                spd = 8.0
            alt = 1700.0 - north_m * tan20
            lat = lat0 + north_m / m_per_lat
            lon = lon0 + east_m / m_per_lon
            rows.append([t_u, lat, lon, alt, 0.0, spd])

        track = rrv.SkierGpsTrack(np.array(rows, dtype=float))
        # While moving mid-slope (k=15 -> t0 + 30 s -> guide_ms = 5,030,000)
        kin_mid = track.query_at_guide_ms(5_030_000.0)
        self.assertIsNotNone(kin_mid)
        assert kin_mid is not None
        self.assertAlmostEqual(kin_mid["speed_mps"], 8.0, places=2)
        self.assertAlmostEqual(kin_mid["speed_kmh"], 28.8, places=1)
        self.assertAlmostEqual(kin_mid["slope_deg"], 20.0, delta=0.8)
        self.assertAlmostEqual(kin_mid["grade_pct"], 36.4, delta=1.8)

        # Even during stationary pause at top (k=1 -> t0 + 2 s -> guide_ms = 5,002,000), spatial chord sees 20-deg hill ahead!
        kin_top = track.query_at_guide_ms(5_002_000.0)
        self.assertIsNotNone(kin_top)
        assert kin_top is not None
        self.assertAlmostEqual(kin_top["speed_mps"], 0.0, places=2)
        self.assertAlmostEqual(kin_top["slope_deg"], 20.0, delta=1.0)

        # draw_strip renders cleanly with skier_kin
        strip = rrv.draw_strip(1400, 5_030_000.0, [], ["GX010006: test"], kin_mid)
        self.assertEqual(strip.shape, (rrv.STRIP_H, 1400, 3))


if __name__ == "__main__":
    unittest.main()
