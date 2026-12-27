#!/usr/bin/env python3
"""Unit tests for data/export_clean_tables.py."""

from __future__ import annotations

import contextlib
import csv
import io
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import align_slopes as asl  # noqa: E402
import export_clean_tables as ect  # noqa: E402
from test_align_slopes import write_synthetic_slopes  # noqa: E402
from test_analyze_battery import EV_FIELDS, HB_FIELDS, make_ev, make_hb  # noqa: E402


class ExportCleanTablesTests(unittest.TestCase):
    def test_merges_estop_preserves_all_commands_flags_errors_and_links_turns(self) -> None:
        t_run0 = asl.ts_epoch("2026-12-24 11:00:00 -0700")

        # Synthetic 60 s run carving 3 turns (>= 10 deg) at 6 m/s, then stopping at t=+46s,
        # followed by an off-run lift segment 11:01:00..11:03:00.
        # Turn 1 (0..14s): 180 -> 210 (+30 deg RIGHT, cued by 2-bump RIGHT episode at +2s & +3s!)
        # Turn 2 (14..28s): 210 -> 170 (-40 deg LEFT, unguided autonomous!)
        # Turn 3 (28..42s): 170 -> 205 (+35 deg RIGHT, unguided autonomous!)
        waypoints = [(0, 180.0), (14, 210.0), (28, 170.0), (42, 205.0), (60, 205.0)]
        gps_rows: list[list[float]] = []
        lat, lon = 50.1, -122.9
        for s in range(0, 140):
            ep = t_run0 + s
            crs = float(np.interp(s, [w[0] for w in waypoints], [w[1] for w in waypoints]))
            spd = 0.0 if (47 <= s <= 58) else (6.0 if s < 60 else 3.0)
            # Advance lat/lon consistently with course & speed
            rad = np.radians(crs)
            lat += (spd * np.cos(rad)) / 111320.0
            lon += (spd * np.sin(rad)) / (111320.0 * np.cos(np.radians(50.1)))
            gps_rows.append([ep, lat, lon, 2000.0 - 0.5 * s, crs % 360.0, spd, 4.0, 4.0])

        actions_xml = (
            '<action type="Run" numberOfType="1" start="2026-12-24 11:00:00 -0700" end="2026-12-24 11:01:00 -0700" />'
            '<action type="Lift" numberOfType="1" start="2026-12-24 11:01:00 -0700" end="2026-12-24 11:03:00 -0700" />'
        )

        evs = [
            # 2-bump RIGHT episode at +2.0s and +2.9s (with -Y thumb droop on RABBIT -> bleed flagged!)
            {
                **make_ev(
                    "1", 2_000, "STEER", "RIGHT", duration_ms="350",
                    detail="peak_x=1.00 mean_x=0.90 peak_y=-0.80 mean_y=-0.65 conn=1 with_speed=0",
                ),
                "steer_mode": "RABBIT",
                "unix_s": f"{t_run0 + 2.0:.3f}",
            },
            {
                **make_ev(
                    "1", 2_900, "STEER", "RIGHT", duration_ms="380",
                    detail="peak_x=1.00 mean_x=0.92 peak_y=-0.10 mean_y=-0.05 conn=1 with_speed=0",
                ),
                "steer_mode": "RABBIT",
                "unix_s": f"{t_run0 + 2.9:.3f}",
            },
            # Paired moving ESTOP at +46s (START + END must merge into 1 command row!)
            {
                **make_ev("1", 46_000, "ESTOP", "START_BOTH_BACK", detail="conn=1 both_arms=0 rssi=-48 rtt_ms=7"),
                "unix_s": f"{t_run0 + 46.0:.3f}",
            },
            {
                **make_ev("1", 46_000, "ESTOP", "END_BOTH_BACK", duration_ms="1250", detail="conn=1 both_arms=0 rssi=-50 rtt_ms=8"),
                "unix_s": f"{t_run0 + 46.0:.3f}",
            },
            # Off-run lift command at +80s (must NOT be deleted, but exclude_recommended=True!)
            {
                **make_ev(
                    "1", 80_000, "STEER", "LEFT", duration_ms="300",
                    detail="peak_x=0.95 mean_x=0.80 peak_y=+0.00 mean_y=+0.00 conn=1 with_speed=0",
                ),
                "unix_s": f"{t_run0 + 80.0:.3f}",
            },
        ]
        hbs = [
            {**make_hb("1", 5_000, 85), "steer_mode": "RABBIT", "unix_s": f"{t_run0 + 5.0:.3f}"},
            {**make_hb("1", 80_000, 84), "steer_mode": "RABBIT", "unix_s": f"{t_run0 + 80.0:.3f}"},
        ]

        with tempfile.TemporaryDirectory() as tmp:
            log_dir = Path(tmp) / "2026-12-24_clean_test"
            log_dir.mkdir(parents=True)
            with (log_dir / "events.csv").open("w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=EV_FIELDS)
                w.writeheader()
                w.writerows(evs)
            with (log_dir / "heartbeats.csv").open("w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=HB_FIELDS)
                w.writeheader()
                w.writerows(hbs)
            write_synthetic_slopes(log_dir / "skier-test.slopes", gps_rows, actions_xml)

            old_argv = sys.argv
            try:
                sys.argv = ["align_slopes.py", str(log_dir)]
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(asl.main(), 0)
                sys.argv = ["export_clean_tables.py", str(log_dir)]
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(ect.main(), 0)
            finally:
                sys.argv = old_argv

            with (log_dir / "commands.csv").open(encoding="utf-8") as f:
                cmds = list(csv.DictReader(f))
            with (log_dir / "turns.csv").open(encoding="utf-8") as f:
                turns = list(csv.DictReader(f))

            # 4 commands total (2 steers + 1 merged ESTOP + 1 off-run lift steer; 0 deleted!)
            self.assertEqual(len(cmds), 4)
            self.assertEqual([c["cmd_type"] for c in cmds], ["STEER", "STEER", "ESTOP", "STEER"])

            # Bump 1 & Bump 2 share EP0001, only Bump 1 is primary, Bump 1 flags neg_y_droop_bleed
            self.assertEqual(cmds[0]["episode_id"], "EP0001")
            self.assertEqual(cmds[1]["episode_id"], "EP0001")
            self.assertEqual(cmds[0]["episode_bump_count"], "2")
            self.assertEqual(cmds[0]["is_episode_primary"], "True")
            self.assertEqual(cmds[1]["is_episode_primary"], "False")
            self.assertEqual(cmds[0]["legacy_opposite_motor_bleed"], "True")
            self.assertIn("neg_y_droop_bleed", cmds[0]["quality_flags"])
            self.assertEqual(cmds[0]["matched_turn_id"], "T0001")
            self.assertEqual(cmds[0]["matched_turn_dir_agrees"], "True")

            # Merged ESTOP kept duration 1250 ms from END_BOTH_BACK and rssi -48 from START_BOTH_BACK
            self.assertEqual(cmds[2]["cmd_subtype"], "BOTH_BACK")
            self.assertEqual(cmds[2]["cue_duration_ms"], "1250")
            self.assertEqual(cmds[2]["rssi_dbm"], "-48")
            self.assertEqual(cmds[2]["exclude_recommended"], "False")

            # Off-run lift command preserved with is_downhill_run=False and exclude_recommended=True
            self.assertEqual(cmds[3]["is_downhill_run"], "False")
            self.assertEqual(cmds[3]["exclude_recommended"], "True")
            self.assertIn("off_run_lift", cmds[3]["quality_flags"])

            # 3 physical turns: T0001 cue_matched to EP0001 (CMD0001|CMD0002), T0002 & T0003 unguided
            self.assertEqual(len(turns), 3)
            self.assertEqual(turns[0]["turn_guidance_class"], "cue_matched")
            self.assertEqual(turns[0]["triggering_episode_id"], "EP0001")
            self.assertEqual(turns[0]["triggering_command_ids"], "CMD0001|CMD0002")
            self.assertEqual(turns[1]["turn_guidance_class"], "unguided_autonomous")
            self.assertEqual(turns[2]["turn_guidance_class"], "unguided_autonomous")

    def test_first_turn_after_stop_uses_own_course_unclosed_estop_blank_and_new_fw_tag(self) -> None:
        t_run0 = asl.ts_epoch("2026-12-25 10:00:00 -0700")
        # 20 s stationary gap before T0001 starts at t_run0 + 20 s (heading due East = 90 deg -> South = 180 deg),
        # so p_pre at t_s - 2.0 s has a 20 s gap (>12 s) -> hits the "started from stop" branch on the VERY FIRST turn!
        gps_rows: list[list[float]] = [
            [t_run0, 50.1, -122.9, 2000.0, -1.0, 0.0, 4.0, 4.0],
        ]
        lat, lon = 50.1, -122.9
        for s in range(20, 36):
            ep = t_run0 + s
            crs = 90.0 + (s - 20) * 6.0  # 90 -> 180 deg (+90 deg RIGHT turn starting due East!)
            spd = 5.0
            rad = np.radians(crs)
            lat += (spd * np.cos(rad)) / 111320.0
            lon += (spd * np.sin(rad)) / (111320.0 * np.cos(np.radians(50.1)))
            gps_rows.append([ep, lat, lon, 1995.0 - 0.5 * (s - 20), crs, spd, 4.0, 4.0])

        skier_raw = np.array(gps_rows, dtype=float)
        actions = [(t_run0, t_run0 + 40.0, "Run_1")]

        evs = [
            # Post-fix firmware tag 20261224 -> -Y droop must NOT flag neg_y_droop_bleed!
            {
                **make_ev("5", 1_000, "BOOT", "POWERON", detail="joy=1 peer=1 demo=0 wdt=1 fw=20261224"),
                "aligned_unix_s": f"{t_run0:.3f}",
                "aligned_wall_time": asl.fmt_iso(t_run0),
                "time_source": "device_sync",
                "category": "run",
                "segment": "run_1",
                "run_tier": "clean_run",
                "signal_validity": "system_or_imu",
            },
            {
                **make_ev(
                    "5", 21_000, "STEER", "LEFT", duration_ms="400",
                    detail="peak_x=1.00 mean_x=0.90 peak_y=-0.85 mean_y=-0.70 conn=1 with_speed=0",
                ),
                "steer_mode": "DYN-PAN",
                "aligned_unix_s": f"{t_run0 + 21.0:.3f}",
                "aligned_wall_time": asl.fmt_iso(t_run0 + 21.0),
                "time_source": "device_sync",
                "category": "run",
                "segment": "run_1",
                "run_tier": "clean_run",
                "signal_validity": "valid_steer",
            },
            # Unclosed ESTOP (START_DEDICATED_BTN with no END_*) -> blank duration, not fake 1000 ms!
            {
                **make_ev("5", 35_000, "ESTOP", "START_DEDICATED_BTN", detail="conn=1 both_arms=0 rssi=-45 rtt_ms=6"),
                "aligned_unix_s": f"{t_run0 + 35.0:.3f}",
                "aligned_wall_time": asl.fmt_iso(t_run0 + 35.0),
                "time_source": "device_sync",
                "category": "run",
                "segment": "run_1",
                "run_tier": "clean_run",
                "signal_validity": "unverified_estop_gps_gap",
            },
        ]

        cmds, turns = ect.build_clean_tables(evs, [], skier_raw, skier_raw, skier_raw, actions)
        self.assertEqual(len(turns), 1)
        self.assertNotEqual(turns[0]["along_track_dist_m"], "")
        self.assertNotEqual(turns[0]["lateral_disp_m"], "")
        self.assertGreater(float(turns[0]["lateral_disp_m"]), 10.0)

        self.assertEqual(len(cmds), 2)
        # fw=20261224 steer has legacy_opposite_motor_bleed == False and no neg_y_droop_bleed flag
        self.assertEqual(cmds[0]["legacy_opposite_motor_bleed"], "False")
        self.assertNotIn("neg_y_droop_bleed", cmds[0]["quality_flags"])
        # Unclosed ESTOP has blank duration & unclosed_estop_no_end + unverified_gps_gap flags
        self.assertEqual(cmds[1]["cue_duration_ms"], "")
        self.assertEqual(cmds[1]["button_hold_ms"], "")
        self.assertIn("unclosed_estop_no_end", cmds[1]["quality_flags"])
        self.assertIn("unverified_gps_gap", cmds[1]["quality_flags"])
        self.assertEqual(cmds[1]["exclude_recommended"], "True")
        # Single-phone call (`skier_raw` passed for both guide and skier) leaves guide_skier_dist_m blank
        self.assertEqual(turns[0]["guide_skier_dist_m"], "")

    def test_repurposed_stop_as_right_matches_right_turn_while_unplugged_right_steer_excluded(self) -> None:
        t_run0 = asl.ts_epoch("2026-12-24 11:35:00 -0700")
        gps_rows: list[list[float]] = []
        lat, lon = 50.1, -122.9
        for s in range(0, 22):
            ep = t_run0 + s
            # Straight South (180 deg) for 0..4s, then carves +45 deg RIGHT (180 -> 225 deg) over 4..12s
            crs = 180.0 if s <= 4 else min(225.0, 180.0 + (s - 4) * 5.625)
            spd = 4.5
            rad = np.radians(crs)
            lat += (spd * np.cos(rad)) / 111320.0
            lon += (spd * np.sin(rad)) / (111320.0 * np.cos(np.radians(50.1)))
            gps_rows.append([ep, lat, lon, 1400.0 - 0.5 * s, crs, spd, 4.0, 4.0])
        skier_raw = np.array(gps_rows, dtype=float)
        actions = [(t_run0, t_run0 + 22.0, "Run_2")]

        evs = [
            {
                **make_ev("58", 1_000, "BOOT", "POWERON", detail="joy=1 peer=1 demo=0 wdt=1 fw=20261224"),
                "aligned_unix_s": f"{t_run0:.3f}",
                "aligned_wall_time": asl.fmt_iso(t_run0),
                "time_source": "slopes_aligned",
                "category": "run",
                "segment": "run_2",
                "run_tier": "clean_chest_dynpan",
                "signal_validity": "system_or_imu",
            },
            # Reflex right joystick push at +2.0s while right chest was unplugged -> no haptic!
            {
                **make_ev(
                    "58", 2_000, "STEER", "RIGHT", duration_ms="300",
                    detail="peak_x=1.00 mean_x=0.90 peak_y=-0.10 mean_y=-0.05 conn=1 with_speed=0",
                ),
                "steer_mode": "DYN-PAN",
                "aligned_unix_s": f"{t_run0 + 2.0:.3f}",
                "aligned_wall_time": asl.fmt_iso(t_run0 + 2.0),
                "time_source": "slopes_aligned",
                "category": "run",
                "segment": "run_2",
                "run_tier": "clean_chest_dynpan",
                "signal_validity": "unplugged_motor_no_haptic",
            },
            # Immediately corrected at +3.2s with STOP button repurposed as "Turn Right"!
            {
                **make_ev("58", 3_200, "STOP", "STOP", duration_ms="1050", detail="hold_ms=220 conn=1 btn=FRONT_M5"),
                "steer_mode": "DYN-PAN",
                "aligned_unix_s": f"{t_run0 + 3.2:.3f}",
                "aligned_wall_time": asl.fmt_iso(t_run0 + 3.2),
                "time_source": "slopes_aligned",
                "category": "run",
                "segment": "run_2",
                "run_tier": "clean_chest_dynpan",
                "signal_validity": "repurposed_stop_as_right",
            },
        ]

        cmds, turns = ect.build_clean_tables(evs, [], skier_raw, skier_raw, skier_raw, actions)
        self.assertEqual(len(cmds), 2)
        # Unplugged STEER:RIGHT preserves raw STEER:RIGHT, sets effective NONE:UNPLUGGED_MOTOR, and is excluded
        self.assertEqual(cmds[0]["cmd_type"], "STEER")
        self.assertEqual(cmds[0]["cmd_subtype"], "RIGHT")
        self.assertEqual(cmds[0]["effective_cmd_type"], "NONE")
        self.assertEqual(cmds[0]["effective_cmd_subtype"], "UNPLUGGED_MOTOR")
        self.assertEqual(cmds[0]["episode_id"], "")
        self.assertEqual(cmds[0]["exclude_recommended"], "True")
        self.assertIn("right_chest_unplugged_no_haptic", cmds[0]["quality_flags"])
        # Repurposed STOP preserves raw STOP:STOP, sets effective STEER:RIGHT, forms EP0001, and matches T0001!
        self.assertEqual(cmds[1]["cmd_type"], "STOP")
        self.assertEqual(cmds[1]["cmd_subtype"], "STOP")
        self.assertEqual(cmds[1]["effective_cmd_type"], "STEER")
        self.assertEqual(cmds[1]["effective_cmd_subtype"], "RIGHT")
        self.assertEqual(cmds[1]["episode_id"], "EP0001")
        self.assertEqual(cmds[1]["exclude_recommended"], "False")
        self.assertIn("repurposed_stop_as_right", cmds[1]["quality_flags"])
        self.assertEqual(cmds[1]["matched_turn_id"], "T0001")
        self.assertEqual(cmds[1]["matched_turn_dir_agrees"], "True")
        self.assertEqual(turns[0]["turn_guidance_class"], "cue_matched")
        self.assertIn("cued_via_repurposed_stop_btn", turns[0]["quality_flags"])


if __name__ == "__main__":
    unittest.main()
