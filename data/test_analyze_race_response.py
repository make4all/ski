#!/usr/bin/env python3
"""Unit tests for data/analyze_race_response.py."""

from __future__ import annotations

import contextlib
import csv
import io
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyze_race_response as arr  # noqa: E402


class AnalyzeRaceResponseTests(unittest.TestCase):
    def test_event_triggered_slalom_oscillation_vs_free_ski_corridor_shift(self) -> None:
        # Build a 60 s synthetic 1 Hz GPS track at 8 m/s:
        #   - t = 10..20 s (Race gate): prior left carve (-20 deg/s) flipping at t=13 s (+1.0 s after RIGHT cue at 12 s)
        #     into sharp +25 deg/s right carve (13..15 s), then reversing back left (-20 deg/s at 15..18 s).
        #   - t = 35..50 s (Free ski): steady straight heading (180 deg) nudged at t=38 s by RIGHT cue -> +6 deg/s for 3 s,
        #     then holding the new shifted corridor (+18 deg) so net lateral shift grows monotonically!
        ts = np.arange(1000.0, 1060.0, 0.5)
        hdg = np.full_like(ts, 180.0)
        cur = 180.0
        for i in range(1, len(ts)):
            t_rel = ts[i] - 1000.0
            dt = 0.5
            if 10.0 <= t_rel < 13.0:
                rate = -20.0
            elif 13.0 <= t_rel < 15.2:
                rate = +25.0
            elif 15.2 <= t_rel < 18.0:
                rate = -20.0
            elif 39.0 <= t_rel < 42.0:
                rate = +6.0
            else:
                rate = 0.0
            cur += rate * dt
            hdg[i] = cur % 360.0

        skier_gps = np.column_stack([
            ts,
            np.full_like(ts, 50.0),
            np.full_like(ts, -122.9),
            np.full_like(ts, 1900.0),
            hdg,
            np.full_like(ts, 8.0),
        ])
        grid, hdg_g, om_g, spd_g = arr.build_continuous_yaw_and_speed(skier_gps, dt_grid=0.05)
        taus = np.round(np.arange(-1.5, 5.51, 0.1), 2)

        race_cur = arr.compute_event_triggered_curves(
            [{"aligned_unix_s": "1012.0", "effective_cmd_subtype": "RIGHT"}],
            grid, hdg_g, om_g, spd_g, taus,
        )
        free_cur = arr.compute_event_triggered_curves(
            [{"aligned_unix_s": "1038.0", "effective_cmd_subtype": "RIGHT"}],
            grid, hdg_g, om_g, spd_g, taus,
        )

        self.assertEqual(race_cur["n"], 1)
        self.assertEqual(free_cur["n"], 1)
        # Race curve starts strongly negative at tau=0 (-20 deg/s), peaks > +20 deg/s around tau=+2s, and reverses negative by tau=+4.5s
        idx_0 = int(np.argmin(np.abs(taus - 0.0)))
        idx_2 = int(np.argmin(np.abs(taus - 2.0)))
        idx_45 = int(np.argmin(np.abs(taus - 4.5)))
        self.assertLess(race_cur["om_mean"][idx_0], -10.0)
        self.assertGreater(race_cur["om_mean"][idx_2], 20.0)
        self.assertLess(race_cur["om_mean"][idx_45], -10.0)

        # Free-ski curve has gentler peak (~6 deg/s) and positive persistent lateral shift at tau=+5.0s
        self.assertGreater(free_cur["om_mean"][idx_2], 4.5)
        self.assertLess(free_cur["om_mean"][idx_2], 8.0)
        self.assertGreater(free_cur["lat_mean"][-1], 5.0)

    def test_gate_wait_window_detection_and_cli_plots_and_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_dir = Path(tmp) / "synthetic_race_day"
            log_dir.mkdir()

            # Write minimal .slopes archive (zip containing headerless RawGPS.csv)
            slopes_p = log_dir / "Synthetic - skier.slopes"
            gps_lines = []
            cur_h = 180.0
            for k in range(200):
                t_u = 2000 + k
                cur_h = (cur_h + (18.0 if (k // 3) % 2 == 0 else -18.0)) % 360.0
                gps_lines.append(f"{t_u},50.0,-122.9,1800.0,{cur_h:.1f},7.5,3.0")
            with zipfile.ZipFile(slopes_p, "w") as zf:
                zf.writestr("RawGPS.csv", "\n".join(gps_lines) + "\n")

            # Write commands.csv with:
            #  - Approach steer on run 3 (t=2010)
            #  - Gate wait marker on run_3_race_start_gate_wait (t=2040)
            #  - On-course race steers (t=2045, 2048) followed by >30s finish pause before post-finish runout steer (t=2090)
            #  - Free-ski steer on run 2 (t=2140)
            cmd_fields = [
                "command_id", "aligned_unix_s", "is_downhill_run", "segment", "run_id", "run_tier",
                "cmd_type", "cmd_subtype", "effective_cmd_type", "effective_cmd_subtype",
                "cue_duration_ms", "episode_type", "is_episode_primary",
                "matched_turn_id", "matched_turn_dir_agrees", "exclude_recommended",
            ]
            cmds = [
                {
                    "command_id": "1", "aligned_unix_s": "2010.0", "is_downhill_run": "True",
                    "segment": "run_3", "run_id": "3", "run_tier": "clean_chest_rabbit2_race",
                    "cmd_type": "STEER", "cmd_subtype": "RIGHT", "effective_cmd_type": "STEER", "effective_cmd_subtype": "RIGHT",
                    "cue_duration_ms": "700", "episode_type": "quick_bump", "is_episode_primary": "True",
                    "matched_turn_id": "1", "matched_turn_dir_agrees": "True", "exclude_recommended": "False",
                },
                {
                    "command_id": "2", "aligned_unix_s": "2040.0", "is_downhill_run": "False",
                    "segment": "run_3_race_start_gate_wait", "run_id": "", "run_tier": "",
                    "cmd_type": "SPEED", "cmd_subtype": "FASTER", "effective_cmd_type": "SPEED", "effective_cmd_subtype": "FASTER",
                    "cue_duration_ms": "460", "episode_type": "", "is_episode_primary": "",
                    "matched_turn_id": "", "matched_turn_dir_agrees": "", "exclude_recommended": "True",
                },
                {
                    "command_id": "3", "aligned_unix_s": "2045.0", "is_downhill_run": "True",
                    "segment": "run_3", "run_id": "3", "run_tier": "clean_chest_rabbit2_race",
                    "cmd_type": "STEER", "cmd_subtype": "RIGHT", "effective_cmd_type": "STEER", "effective_cmd_subtype": "RIGHT",
                    "cue_duration_ms": "1800", "episode_type": "long_hold", "is_episode_primary": "True",
                    "matched_turn_id": "2", "matched_turn_dir_agrees": "True", "exclude_recommended": "False",
                },
                {
                    "command_id": "4", "aligned_unix_s": "2048.0", "is_downhill_run": "True",
                    "segment": "run_3", "run_id": "3", "run_tier": "clean_chest_rabbit2_race",
                    "cmd_type": "STEER", "cmd_subtype": "LEFT", "effective_cmd_type": "STEER", "effective_cmd_subtype": "LEFT",
                    "cue_duration_ms": "1750", "episode_type": "long_hold", "is_episode_primary": "True",
                    "matched_turn_id": "3", "matched_turn_dir_agrees": "True", "exclude_recommended": "False",
                },
                {
                    "command_id": "5", "aligned_unix_s": "2090.0", "is_downhill_run": "True",
                    "segment": "run_3", "run_id": "3", "run_tier": "clean_chest_rabbit2_race",
                    "cmd_type": "STEER", "cmd_subtype": "RIGHT", "effective_cmd_type": "STEER", "effective_cmd_subtype": "RIGHT",
                    "cue_duration_ms": "600", "episode_type": "quick_bump", "is_episode_primary": "True",
                    "matched_turn_id": "4", "matched_turn_dir_agrees": "True", "exclude_recommended": "False",
                },
                {
                    "command_id": "6", "aligned_unix_s": "2140.0", "is_downhill_run": "True",
                    "segment": "run_2", "run_id": "2", "run_tier": "clean_chest_rabbit2",
                    "cmd_type": "STEER", "cmd_subtype": "LEFT", "effective_cmd_type": "STEER", "effective_cmd_subtype": "LEFT",
                    "cue_duration_ms": "650", "episode_type": "quick_bump", "is_episode_primary": "True",
                    "matched_turn_id": "5", "matched_turn_dir_agrees": "True", "exclude_recommended": "False",
                },
            ]
            with (log_dir / "commands.csv").open("w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=cmd_fields)
                w.writeheader()
                w.writerows(cmds)

            turn_fields = [
                "turn_id", "run_id", "segment", "run_tier", "start_unix_s", "end_unix_s",
                "duration_s", "turn_dir", "abs_heading_swing_deg", "lateral_disp_m",
                "skier_speed_mean_mps", "guide_skier_dist_m", "is_guided",
                "turn_guidance_class", "cue_lead_time_s", "exclude_recommended",
            ]
            turns = [
                {"turn_id": "1", "run_id": "3", "segment": "run_3", "run_tier": "clean_chest_rabbit2_race",
                 "start_unix_s": "2011.2", "end_unix_s": "2014.2", "duration_s": "3.0", "turn_dir": "RIGHT",
                 "abs_heading_swing_deg": "32.0", "lateral_disp_m": "9.5", "skier_speed_mean_mps": "6.2",
                 "guide_skier_dist_m": "9.0", "is_guided": "True", "turn_guidance_class": "cue_matched",
                 "cue_lead_time_s": "1.2", "exclude_recommended": "False"},
                {"turn_id": "2", "run_id": "3", "segment": "run_3", "run_tier": "clean_chest_rabbit2_race",
                 "start_unix_s": "2046.1", "end_unix_s": "2048.1", "duration_s": "2.0", "turn_dir": "RIGHT",
                 "abs_heading_swing_deg": "44.0", "lateral_disp_m": "14.5", "skier_speed_mean_mps": "8.4",
                 "guide_skier_dist_m": "22.0", "is_guided": "True", "turn_guidance_class": "cue_matched",
                 "cue_lead_time_s": "1.1", "exclude_recommended": "False"},
                {"turn_id": "3", "run_id": "3", "segment": "run_3", "run_tier": "clean_chest_rabbit2_race",
                 "start_unix_s": "2049.2", "end_unix_s": "2051.2", "duration_s": "2.0", "turn_dir": "LEFT",
                 "abs_heading_swing_deg": "43.0", "lateral_disp_m": "-15.0", "skier_speed_mean_mps": "8.5",
                 "guide_skier_dist_m": "23.0", "is_guided": "True", "turn_guidance_class": "cue_matched",
                 "cue_lead_time_s": "1.2", "exclude_recommended": "False"},
                {"turn_id": "4", "run_id": "3", "segment": "run_3", "run_tier": "clean_chest_rabbit2_race",
                 "start_unix_s": "2091.5", "end_unix_s": "2094.5", "duration_s": "3.0", "turn_dir": "RIGHT",
                 "abs_heading_swing_deg": "30.0", "lateral_disp_m": "9.0", "skier_speed_mean_mps": "6.0",
                 "guide_skier_dist_m": "8.5", "is_guided": "True", "turn_guidance_class": "cue_matched",
                 "cue_lead_time_s": "1.5", "exclude_recommended": "False"},
                {"turn_id": "5", "run_id": "2", "segment": "run_2", "run_tier": "clean_chest_rabbit2",
                 "start_unix_s": "2141.0", "end_unix_s": "2145.0", "duration_s": "4.0", "turn_dir": "LEFT",
                 "abs_heading_swing_deg": "28.0", "lateral_disp_m": "-10.0", "skier_speed_mean_mps": "6.1",
                 "guide_skier_dist_m": "11.0", "is_guided": "True", "turn_guidance_class": "cue_matched",
                 "cue_lead_time_s": "1.0", "exclude_recommended": "False"},
                {"turn_id": "6", "run_id": "2", "segment": "run_2", "run_tier": "clean_chest_rabbit2",
                 "start_unix_s": "2150.0", "end_unix_s": "2154.0", "duration_s": "4.0", "turn_dir": "RIGHT",
                 "abs_heading_swing_deg": "27.0", "lateral_disp_m": "9.8", "skier_speed_mean_mps": "6.1",
                 "guide_skier_dist_m": "11.2", "is_guided": "False", "turn_guidance_class": "unguided_autonomous",
                 "cue_lead_time_s": "", "exclude_recommended": "False"},
            ]
            with (log_dir / "turns.csv").open("w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=turn_fields)
                w.writeheader()
                w.writerows(turns)

            json_p = log_dir / "race_vs_other.json"
            with contextlib.redirect_stdout(io.StringIO()):
                rc = arr.main([str(log_dir), "--plots", "--json", str(json_p)])
            self.assertEqual(rc, 0)

            png_p = log_dir / "skier_turn_response_races_vs_other.png"
            self.assertTrue(png_p.is_file())
            self.assertGreater(png_p.stat().st_size, 40_000)

            payload = json.loads(json_p.read_text(encoding="utf-8"))
            # Turns 2 & 3 are on-course race turns; Turns 1 & 4 are race approach/runout; Turns 5 & 6 are free-skiing!
            self.assertEqual(payload["regimes"]["race_gates"]["n_turns"], 2)
            self.assertEqual(payload["regimes"]["race_approach"]["n_turns"], 2)
            self.assertEqual(payload["regimes"]["free_skiing"]["n_turns"], 2)
            self.assertEqual(payload["regimes"]["all_other"]["n_turns"], 4)
            self.assertEqual(payload["regimes"]["race_gates"]["pct_guided"], 100.0)
            self.assertEqual(payload["regimes"]["free_skiing"]["pct_autonomous"], 50.0)


if __name__ == "__main__":
    unittest.main()
