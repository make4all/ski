#!/usr/bin/env python3
"""Unit tests for data/analyze_steering.py."""

from __future__ import annotations

import math
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyze_steering as ast  # noqa: E402


class AnalyzeSteeringTests(unittest.TestCase):
    def test_pos_y_steer_vector_eliminates_neg_y_bleed_and_preserves_pos_y_soft(self) -> None:
        # 1. Pure vertical pushes (|x| < 0.20) are gated silent
        self.assertEqual(ast.compute_steer_vector_pos_y(0.0, 1.0), (0.0, 0.5, 0.0))
        self.assertEqual(ast.compute_steer_vector_pos_y(0.15, -0.95), (0.0, 0.5, 0.0))

        # 2. Hard down-left push with severe -Y thumb droop (x=-1.0, y=-0.88):
        #    Legacy folded -Y onto +Y and pulled u -> 0.23 (firing chest_right in RABBIT & DYN-PAN!).
        #    New +Y-only vector produces 100% pure single-side Left (s=-1.0, u=0.0, amount=1.0).
        _, u_old, _ = ast.compute_steer_vector_legacy(-1.0, -0.88)
        self.assertGreater(u_old, 0.20)
        s_new, u_new, amt_new = ast.compute_steer_vector_pos_y(-1.0, -0.88)
        self.assertAlmostEqual(s_new, -1.0)
        self.assertAlmostEqual(u_new, 0.0)
        self.assertAlmostEqual(amt_new, 1.0)

        # 3. Upper +Y rim ("a little left", x=-0.65, y=+0.65) smoothly reduces amount into (0.25..0.60)
        s_soft, u_soft, amt_soft = ast.compute_steer_vector_pos_y(-0.65, 0.65)
        self.assertLess(s_soft, -0.25)
        self.assertGreater(s_soft, -0.65)
        self.assertGreater(u_soft, 0.17)  # softer than SHARP L
        self.assertLess(u_soft, 0.38)
        self.assertAlmostEqual(amt_soft, abs(s_soft))

    def test_detect_turns_hysteresis_and_guided_matching(self) -> None:
        # Synthetic 40 s run at 5 m/s carving 4 S-turns:
        #   0..10s: 180 -> 210 (+30 deg RIGHT)
        #  10..20s: 210 -> 165 (-45 deg LEFT)
        #  20..30s: 165 -> 205 (+40 deg RIGHT)
        #  30..40s: 205 -> 170 (-35 deg LEFT)
        waypoints = [(0, 180.0), (10, 210.0), (20, 165.0), (30, 205.0), (40, 170.0)]
        ts = np.arange(0.0, 41.0, 1.0)
        courses = np.interp(ts, [w[0] for w in waypoints], [w[1] for w in waypoints])
        # Inject tiny +-3 deg jitter (< 10 deg hysteresis) that must NOT split a turn
        courses_jitter = courses + np.where(ts % 2 == 0, 1.5, -1.5)
        pts = np.column_stack([
            1000.0 + ts,
            np.full_like(ts, 50.0),
            np.full_like(ts, -122.9),
            2000.0 - ts,
            courses_jitter % 360.0,
            np.full_like(ts, 5.0),
        ])

        turns = ast.detect_turns_hysteresis(pts, [(1000.0, 1040.0)], min_angle_deg=10.0)
        self.assertEqual([t["dir"] for t in turns], ["RIGHT", "LEFT", "RIGHT", "LEFT"])

        # Place one LEFT cue at t=1009.5s (0.5 s before Turn 2 LEFT starts -> matched!)
        steers = [
            {
                "aligned_unix_s": "1009.5",
                "duration_ms": "350",
                "subtype": "LEFT",
                "segment": "run_3",
                "run_tier": "clean_chest_dynpan",
                "steer_mode": "DYN-PAN",
                "aligned_wall_time": "2026-12-23T12:41:00.000-07:00",
            }
        ]
        eps = ast.build_steering_episodes(steers)
        self.assertEqual(len(eps), 1)
        cwin, cmatch = ast.match_guided_turns(turns, eps, cue_window_s=3.5)
        self.assertGreaterEqual(cwin, 1)
        self.assertEqual(cmatch, 1)

    def test_episode_grouping_and_bump_vs_multi_bump_trajectories(self) -> None:
        # Build a synthetic skier trajectory moving due North (lat increasing at 6 m/s):
        #   - Episode 1 at t=1010s: 1 Quick Bump RIGHT (300 ms) -> shifts East +3 m then straightens North
        #   - Episode 2 at t=1040s: 3 Repeated Bumps RIGHT (3 x 350 ms) -> shifts East +12 m at 40 deg
        ts = np.arange(1000.0, 1060.0, 0.5)
        east = np.zeros_like(ts)
        north = (ts - 1000.0) * 6.0
        for i, t in enumerate(ts):
            if 1010.0 < t <= 1013.0:
                east[i] = 3.0 * ((t - 1010.0) / 3.0)
            elif 1013.0 < t < 1040.0:
                east[i] = 3.0
            elif t >= 1040.0:
                dt_e = min(6.0, t - 1040.0)
                east[i] = 3.0 + 2.2 * dt_e

        lat0 = 50.0
        lats = lat0 + np.degrees(north / ast.R_EARTH_M)
        lons = -122.9 + np.degrees(east / (ast.R_EARTH_M * math.cos(math.radians(lat0))))
        skier_gps = np.column_stack([
            ts, lats, lons, np.full_like(ts, 1800.0), np.zeros_like(ts), np.full_like(ts, 6.0)
        ])

        def mk_steer(t_s: float, dur_ms: int) -> dict[str, str]:
            return {
                "aligned_unix_s": f"{t_s:.3f}",
                "duration_ms": str(dur_ms),
                "subtype": "RIGHT",
                "segment": "run_4",
                "run_tier": "clean_2arm_backup",
                "steer_mode": "2-ARM",
                "aligned_wall_time": "2026-12-23T13:50:00.000-07:00",
            }

        # Duplicate both episodes twice so each group has n >= 2 for median curve summaries
        steers = [
            mk_steer(1010.0, 300),
            mk_steer(1040.0, 350),
            mk_steer(1040.8, 350),
            mk_steer(1041.6, 350),
        ]
        eps = ast.build_steering_episodes(steers, max_gap_s=2.5)
        self.assertEqual(len(eps), 2)
        self.assertEqual(eps[0]["n_bumps"], 1)
        self.assertEqual(eps[1]["n_bumps"], 3)

        traj = ast.analyze_episode_trajectories(eps, skier_gps)
        self.assertEqual(len(traj["episodes"]), 2)
        qb = traj["episodes"][0]
        mb = traj["episodes"][1]
        self.assertEqual(qb["etype"], "quick_bump")
        self.assertEqual(mb["etype"], "multi_3plus")
        # Quick bump shifts ~3 m and straightens back near 0 deg by +6 s; 3-bump shifts ~9.8 m (>3x quick bump)!
        self.assertAlmostEqual(qb["lat_end_m"], 3.0, delta=0.5)
        self.assertGreater(mb["lat_end_m"], 9.0)
        self.assertGreater(mb["lat_end_m"], 3.0 * qb["lat_end_m"])
        self.assertLess(abs(qb["ang_curve"][-1]), 5.0)

    def test_joystick_directionality_audit_stats(self) -> None:
        rows = [
            {"subtype": "LEFT", "detail": "peak_x=1.00 mean_x=0.92 peak_y=-0.75 mean_y=-0.55"},
            {"subtype": "LEFT", "detail": "peak_x=0.98 mean_x=0.88 peak_y=-0.60 mean_y=-0.45"},
            {"subtype": "RIGHT", "detail": "peak_x=1.00 mean_x=0.95 peak_y=-0.10 mean_y=-0.05"},
        ]
        st = ast.analyze_joystick_directionality(rows)
        self.assertEqual(st["LEFT"]["n"], 2.0)
        self.assertEqual(st["LEFT"]["pct_full_x_95"], 100.0)
        self.assertEqual(st["LEFT"]["old_bleed_dynpan_pct"], 100.0)
        self.assertEqual(st["LEFT"]["old_bleed_rabbit_pct"], 50.0)
        self.assertEqual(st["LEFT"]["new_bleed_on_full_push_pct"], 0.0)

    def test_build_steering_episodes_sorts_out_of_order_flushed_gestures(self) -> None:
        # Simulate two bumps passed out of onset order (e.g. flushed around an interleaving event)
        rows = [
            {"aligned_unix_s": "1001.200", "ts_ms": "1200", "duration_ms": "300", "subtype": "LEFT", "segment": "run_3"},
            {"aligned_unix_s": "1000.400", "ts_ms": "400", "duration_ms": "300", "subtype": "LEFT", "segment": "run_3"},
        ]
        eps = ast.build_steering_episodes(rows, max_gap_s=2.5)
        self.assertEqual(len(eps), 1)
        self.assertEqual(eps[0]["n_bumps"], 2)
        self.assertAlmostEqual(eps[0]["t_start"], 1000.4)


if __name__ == "__main__":
    unittest.main()
