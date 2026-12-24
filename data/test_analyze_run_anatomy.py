#!/usr/bin/env python3
"""Unit tests for data/analyze_run_anatomy.py."""

from __future__ import annotations

import math
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyze_run_anatomy as ara  # noqa: E402


class AnalyzeRunAnatomyTests(unittest.TestCase):
    def test_project_corridor_handedness_and_distance(self) -> None:
        # Skiing due South (0, 0) -> (0, -200): looking downhill (South), skier's RIGHT is West (x < 0).
        x_ref = np.array([0.0, 0.0])
        y_ref = np.array([0.0, -200.0])
        x_pts = np.array([0.0, -15.0, 10.0, 0.0])
        y_pts = np.array([0.0, -50.0, -120.0, -200.0])

        along, cross = ara.project_corridor(x_pts, y_pts, x_ref, y_ref)
        np.testing.assert_allclose(along, [0.0, 50.0, 120.0, 200.0], atol=1e-6)
        np.testing.assert_allclose(cross, [0.0, 15.0, -10.0, 0.0], atol=1e-6)

    def test_compute_yaw_rate_unwraps_360_and_gates_low_speed(self) -> None:
        # t = 0..4 s:
        #   0 -> 1 s: 350 -> 5 deg (+15 deg/s RIGHT across North wrap, speed 6 m/s)
        #   1 -> 2 s:   5 -> 345 deg (-20 deg/s LEFT across North wrap, speed 6 m/s)
        #   2 -> 3 s: 345 -> 200 deg (large spin while stopped at 0.4 m/s -> must gate to 0.0)
        #   3 -> 4 s: 200 -> 290 deg (+90 deg/s while moving -> must clip to +45.0 deg/s)
        pts = np.array(
            [
                [100.0, 50.0, -122.9, 1900.0, 350.0, 6.0],
                [101.0, 50.0, -122.9, 1898.0, 5.0, 6.0],
                [102.0, 50.0, -122.9, 1896.0, 345.0, 6.0],
                [103.0, 50.0, -122.9, 1896.0, 200.0, 0.4],
                [104.0, 50.0, -122.9, 1894.0, 290.0, 6.0],
            ],
            dtype=float,
        )
        yaw = ara.compute_yaw_rate(pts, min_spd=1.2, max_rate_dps=45.0)
        self.assertAlmostEqual(yaw[1], 15.0, places=4)
        self.assertAlmostEqual(yaw[2], -20.0, places=4)
        self.assertEqual(yaw[3], 0.0)
        self.assertAlmostEqual(yaw[4], 45.0, places=4)

        # Invalid course (-1.0) mid-turn at 220 deg must NOT create a false jump on the next valid sample (224 deg)
        pts_invalid_crs = np.array(
            [
                [200.0, 50.0, -122.9, 1900.0, 216.0, 6.0],
                [201.0, 50.0, -122.9, 1898.0, 220.0, 6.0],
                [202.0, 50.0, -122.9, 1896.0, -1.0, 6.0],
                [203.0, 50.0, -122.9, 1894.0, 224.0, 6.0],
                [204.0, 50.0, -122.9, 1892.0, 228.0, 6.0],
            ],
            dtype=float,
        )
        yaw_inv = ara.compute_yaw_rate(pts_invalid_crs, min_spd=1.2, max_rate_dps=45.0)
        self.assertAlmostEqual(yaw_inv[1], 4.0, places=4)
        self.assertEqual(yaw_inv[2], 0.0)
        self.assertEqual(yaw_inv[3], 0.0)  # transition out of invalid course is gated, not a +224 deg spike!
        self.assertAlmostEqual(yaw_inv[4], 4.0, places=4)

    def test_longest_silent_turn_streak_and_zoom_window(self) -> None:
        turns = [
            {"t0": 8.0, "t1": 14.0, "guided": True},
            {"t0": 22.0, "t1": 28.0, "guided": False},
            {"t0": 28.0, "t1": 34.0, "guided": False},
            {"t0": 34.0, "t1": 40.0, "guided": False},
            {"t0": 40.0, "t1": 47.0, "guided": False},
            {"t0": 75.0, "t1": 82.0, "guided": False},
        ]
        steers = [{"t": 7.5, "dur_s": 0.5, "dir": "RIGHT"}]
        estops = [{"t": 60.0, "dur_s": 1.5, "v_mps": 7.2}]

        streak = ara.find_longest_silent_turn_streak(turns, steers, estops, run_dur_s=120.0)
        # Gap [8.0, 60.0] holds 4 autonomous turns vs [61.5, 120.0] with 1 autonomous turn
        self.assertAlmostEqual(streak["t0"], 8.0, places=1)
        self.assertAlmostEqual(streak["t1"], 60.0, places=1)
        self.assertEqual(streak["n_auto_turns"], 4)

        z0, z1 = ara.select_zoom_window(
            {"dur_s": 150.0, "estops": estops, "longest_silence": streak},
            target_span_s=60.0,
        )
        self.assertAlmostEqual(z1 - z0, 60.0, places=1)
        self.assertLessEqual(z0, 60.0)
        self.assertGreaterEqual(z1, 70.0)

    def test_build_run_anatomy_filters_invalid_events_and_renders_png(self) -> None:
        # Synthetic 110 s downhill run carving 6 turns (first 2 guided, next 4 autonomous) + 1 moving E-Stop at t=92 s
        t0 = 2000.0
        ts = np.arange(0.0, 111.0, 1.0)
        waypoints = [
            (0.0, 180.0),
            (15.0, 212.0),  # Turn 1 RIGHT (guided)
            (30.0, 168.0),  # Turn 2 LEFT  (guided)
            (45.0, 210.0),  # Turn 3 RIGHT (autonomous)
            (60.0, 170.0),  # Turn 4 LEFT  (autonomous)
            (75.0, 208.0),  # Turn 5 RIGHT (autonomous)
            (90.0, 172.0),  # Turn 6 LEFT  (autonomous)
            (110.0, 172.0),
        ]
        courses = np.interp(ts, [w[0] for w in waypoints], [w[1] for w in waypoints])
        spds = np.where((ts >= 92.0) & (ts <= 98.0), 0.0, 7.5)

        lat0, lon0 = 50.08, -122.95
        # Integrate approximate East/North position from speed and heading
        rad = np.radians(courses)
        vx = spds * np.sin(rad)
        vy = spds * np.cos(rad)
        east = np.cumsum(vx)
        north = np.cumsum(vy)
        lats = lat0 + east * 0.0 + (north / 111132.0)
        lons = lon0 + (east / (111320.0 * math.cos(math.radians(lat0))))
        alts = 1920.0 - 2.8 * ts

        skier_raw = np.column_stack([t0 + ts, lats, lons, alts, courses % 360.0, spds])
        guide_raw = np.column_stack([t0 + ts, lats + 0.00008, lons, alts + 2.0, courses % 360.0, spds])

        events = [
            # Valid RIGHT steer before Turn 1
            {
                "segment": "run_5",
                "type": "STEER",
                "subtype": "RIGHT",
                "steer_mode": "2-ARM",
                "signal_validity": "valid_steer",
                "aligned_unix_s": str(t0 + 1.0),
                "duration_ms": "450",
                "skier_speed_mps": "7.5",
                "guide_skier_dist_m": "10.0",
            },
            # Valid LEFT steer before Turn 2
            {
                "segment": "run_5",
                "type": "STEER",
                "subtype": "LEFT",
                "steer_mode": "2-ARM",
                "signal_validity": "valid_steer",
                "aligned_unix_s": str(t0 + 15.5),
                "duration_ms": "400",
                "skier_speed_mps": "7.5",
                "guide_skier_dist_m": "11.0",
            },
            # Accidental grip trigger SPEED/STEER that MUST be ignored
            {
                "segment": "run_5",
                "type": "SPEED",
                "subtype": "FASTER",
                "steer_mode": "2-ARM",
                "signal_validity": "accidental_grip_trigger",
                "aligned_unix_s": str(t0 + 50.0),
                "duration_ms": "600",
                "skier_speed_mps": "7.5",
                "guide_skier_dist_m": "9.5",
            },
            # Valid moving E-Stop at t = 91.5 s
            {
                "segment": "run_5",
                "type": "ESTOP",
                "subtype": "END_BOTH_BACK",
                "steer_mode": "2-ARM",
                "signal_validity": "valid_estop_moving",
                "aligned_unix_s": str(t0 + 91.5),
                "duration_ms": "1400",
                "skier_speed_mps": "7.5",
                "guide_skier_dist_m": "12.0",
            },
        ]
        hbs = [
            {
                "segment": "run_5",
                "aligned_unix_s": str(t0 + 30.0),
                "rssi_avg": "-58",
                "rtt_avg_ms": "6",
                "guide_skier_dist_m": "10.5",
            }
        ]

        anatomy = ara.build_run_anatomy(
            seg_id="run_5",
            label="Run 5 (2-Arm)",
            tier="clean_2arm_backup",
            intervals=[(t0, t0 + 110.0)],
            events=events,
            heartbeats=hbs,
            skier_raw=skier_raw,
            guide_raw=guide_raw,
            turn_deg=10.0,
        )
        self.assertEqual(len(anatomy["steers"]), 2)
        self.assertEqual(len(anatomy["estops"]), 1)
        self.assertEqual(anatomy["n_turns"], 6)
        self.assertEqual(anatomy["n_guided_turns"], 2)
        self.assertEqual(anatomy["n_auto_turns"], 4)
        self.assertGreaterEqual(anatomy["longest_silence"]["n_auto_turns"], 3)

        with tempfile.TemporaryDirectory() as tmpdir:
            out_png = Path(tmpdir) / "anatomy_test.png"
            ara.render_run_anatomy_figure(anatomy, out_png, date_label="2026-12-23")
            self.assertTrue(out_png.is_file())
            self.assertGreater(out_png.stat().st_size, 40_000)


if __name__ == "__main__":
    unittest.main()
