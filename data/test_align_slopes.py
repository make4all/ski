#!/usr/bin/env python3
"""Unit tests for data/align_slopes.py."""

from __future__ import annotations

import contextlib
import csv
import io
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import align_slopes as asl  # noqa: E402
from test_analyze_battery import EV_FIELDS, HB_FIELDS, make_ev, make_hb  # noqa: E402


def write_synthetic_slopes(zpath: Path, gps_rows: list[list[float]], xml_actions: str) -> None:
    meta = f"""<?xml version="1.0" encoding="UTF-8"?>
<activity>
  <actions>
    {xml_actions}
  </actions>
</activity>
"""
    csv_text = "\n".join(",".join(f"{v:.6f}" for v in row) for row in gps_rows) + "\n"
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr("Metadata.xml", meta)
        zf.writestr("RawGPS.csv", csv_text)
        zf.writestr("GPS.csv", csv_text)


class AlignSlopesTests(unittest.TestCase):
    def test_haversine_and_interp_gps(self) -> None:
        # 1 deg latitude is ~111.195 km
        d = asl.haversine_m(50.0, -122.9, 50.001, -122.9)
        self.assertAlmostEqual(d, 111.195, delta=0.5)

        pts = np.array([
            [1000.0, 50.0, -122.9, 1800.0, 90.0, 4.0, 5.0, 5.0],
            [1010.0, 50.0, -122.9, 1750.0, 90.0, 8.0, 5.0, 5.0],
        ])
        mid = asl.interp_gps_at(pts, 1005.0)
        self.assertIsNotNone(mid)
        assert mid is not None
        self.assertAlmostEqual(mid[2], 1775.0)
        self.assertAlmostEqual(mid[3], 6.0)
        self.assertIsNone(asl.interp_gps_at(pts, 900.0))

    def test_estimate_session_ts0_recovers_unknown_clock_offset(self) -> None:
        # Build a 200 s synthetic GPS track starting at epoch 1_800_000_000 with sharp RIGHT/LEFT turns
        true_ts0 = 1_800_000_100.0
        gps_rows: list[list[float]] = []
        heading = 180.0
        # Steering cues at ts_ms = 20_000 (RIGHT), 55_000 (LEFT), 90_000 (RIGHT), 125_000 (LEFT)
        cues = [(20.0, 1.0), (55.0, -1.0), (90.0, 1.0), (125.0, -1.0)]
        for dt_s in range(0, 260):
            ep = 1_800_000_080.0 + dt_s
            rel_s = ep - true_ts0
            rate = 0.0
            for c_t, sgn in cues:
                if c_t + 0.5 <= rel_s <= c_t + 3.5:
                    rate = sgn * 18.0
            heading = (heading + rate) % 360.0
            gps_rows.append([ep, 50.1, -122.9, 2000.0 - dt_s, heading, 6.0, 4.0, 4.0])
        skier_gps = np.array(gps_rows, dtype=float)

        evs = [
            dict(make_ev("9", int(c_t * 1000), "STEER", "RIGHT" if sgn > 0 else "LEFT", duration_ms="700"))
            for c_t, sgn in cues
        ]
        # Convert int fields to str as csv.DictReader produces
        evs_str = [{k: str(v) for k, v in r.items()} for r in evs]

        est = asl.estimate_session_ts0(evs_str, skier_gps, search_step_s=1.0)
        self.assertIsNotNone(est)
        assert est is not None
        est_ts0, z = est
        self.assertAlmostEqual(est_ts0, true_ts0, delta=2.0)
        self.assertGreater(z, 3.5)

    def test_end_to_end_cli_run_vs_other_and_estop_speed_audit(self) -> None:
        # Synthetic run 11:00:00 -> 11:05:00 -0700, followed by lift 11:05:00 -> 11:10:00 -0700
        t_run0 = asl.ts_epoch("2026-12-24 11:00:00 -0700")
        t_run1 = asl.ts_epoch("2026-12-24 11:05:00 -0700")
        t_lift1 = asl.ts_epoch("2026-12-24 11:10:00 -0700")

        # Skier skis at 6 m/s, stops to 0 m/s right after t_run0 + 60 s (moving ESTOP!),
        # and remains at 0 m/s around t_run0 + 180 s (stationary ESTOP!).
        gps_rows: list[list[float]] = []
        for s in range(0, 600, 2):
            ep = t_run0 + s
            if 62 <= s <= 75 or 170 <= s <= 195:
                spd = 0.0
            elif s < 300:
                spd = 6.0
            else:
                spd = 3.0
            gps_rows.append([ep, 50.1, -122.9, 2000.0 - 0.5 * s, 180.0, spd, 4.0, 4.0])

        actions_xml = (
            '<action type="Run" numberOfType="1" start="2026-12-24 11:00:00 -0700" end="2026-12-24 11:05:00 -0700" />'
            '<action type="Lift" numberOfType="1" start="2026-12-24 11:05:00 -0700" end="2026-12-24 11:10:00 -0700" />'
        )

        evs = [
            # In-run moving steer
            {**make_ev("1", 10_000, "STEER", "LEFT", duration_ms="400"), "unix_s": f"{t_run0 + 10:.3f}"},
            # Moving ESTOP at +60 s (6.0 -> 0.0 m/s)
            {**make_ev("1", 60_000, "ESTOP", "START_BOTH_BACK"), "unix_s": f"{t_run0 + 60:.3f}"},
            {**make_ev("1", 60_000, "ESTOP", "END_BOTH_BACK", duration_ms="1100"), "unix_s": f"{t_run0 + 60:.3f}"},
            # Stationary ESTOP at +180 s (0.0 -> 0.0 m/s)
            {**make_ev("1", 180_000, "ESTOP", "START_DEDICATED_BTN"), "unix_s": f"{t_run0 + 180:.3f}"},
            {**make_ev("1", 180_000, "ESTOP", "END_DEDICATED_BTN", duration_ms="1000"), "unix_s": f"{t_run0 + 180:.3f}"},
            # On-lift test steer (Other!)
            {**make_ev("1", 360_000, "STEER", "RIGHT", duration_ms="500"), "unix_s": f"{t_run1 + 60:.3f}"},
        ]
        hbs = [
            {**make_hb("1", 10_000, 80), "unix_s": f"{t_run0 + 10:.3f}"},
            {**make_hb("1", 360_000, 79), "unix_s": f"{t_lift1 - 60:.3f}"},
        ]

        with tempfile.TemporaryDirectory() as tmp:
            log_dir = Path(tmp) / "2026-12-24_test"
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

            buf = io.StringIO()
            old_argv = sys.argv
            try:
                sys.argv = ["align_slopes.py", str(log_dir)]
                with contextlib.redirect_stdout(buf):
                    rc = asl.main()
            finally:
                sys.argv = old_argv

            self.assertEqual(rc, 0)
            with (log_dir / "events_aligned.csv").open(encoding="utf-8") as f:
                aligned = list(csv.DictReader(f))
            self.assertEqual(len(aligned), 6)
            self.assertEqual(aligned[0]["category"], "run")
            self.assertEqual(aligned[1]["signal_validity"], "valid_estop_moving")
            self.assertEqual(aligned[3]["signal_validity"], "stationary_or_repeat_estop")
            self.assertEqual(aligned[5]["category"], "other")
            self.assertEqual(aligned[5]["signal_validity"], "non_run")

    def test_gps_dropout_at_speed_is_unverified_while_stationary_pause_is_verified(self) -> None:
        t0 = asl.ts_epoch("2026-12-24 12:00:00 -0700")
        # Case A: 20 s GPS dropout (t0+10 .. t0+30) while moving steadily South at 5.0 m/s (100 m covered!)
        lat0, lon0 = 50.1, -122.9
        m_per_deg = 111195.0
        dropout_pts = np.array([
            [t0 + 6.0, lat0, lon0, 1900.0, 180.0, 5.0, 4.0, 4.0],
            [t0 + 10.0, lat0 - 20.0 / m_per_deg, lon0, 1896.0, 180.0, 5.0, 4.0, 4.0],
            # 20 s dropout across [t0+10 .. t0+30], emerging 100 m further South!
            [t0 + 30.0, lat0 - 120.0 / m_per_deg, lon0, 1876.0, 180.0, 5.0, 4.0, 4.0],
        ])
        # E-Stop at t0 + 10.5 s has NO samples in [11.5 .. 20.5], and chord speed is 5.0 m/s -> MUST be None!
        self.assertIsNone(asl.speed_min_after(dropout_pts, t0 + 10.5, 1.0, 10.0))
        ev_estop = {"type": "ESTOP", "subtype": "START_BOTH_BACK"}
        self.assertEqual(
            asl.classify_signal_validity(ev_estop, "run", "run_1", "clean_run", t0 + 10.5, dropout_pts),
            "unverified_estop_gps_gap",
        )

        # Case B: 18 s iOS CoreLocation stationary pause (<10 m distanceFilter: moves only 3.6 m in 18 s = 0.20 m/s)
        pause_pts = np.array([
            [t0 + 6.0, lat0, lon0, 1900.0, 180.0, 5.0, 4.0, 4.0],
            [t0 + 10.0, lat0 - 20.0 / m_per_deg, lon0, 1896.0, 180.0, 3.0, 4.0, 4.0],
            [t0 + 28.0, lat0 - 23.6 / m_per_deg, lon0, 1895.5, 180.0, 1.2, 4.0, 4.0],
        ])
        v_bound = asl.speed_min_after(pause_pts, t0 + 10.0, 1.0, 10.0)
        self.assertIsNotNone(v_bound)
        assert v_bound is not None
        self.assertLess(v_bound, 0.30)
        self.assertEqual(
            asl.classify_signal_validity(ev_estop, "run", "run_1", "clean_run", t0 + 10.0, pause_pts),
            "valid_estop_moving",
        )

        # Also verify UTC (+00:00) boot-anchored wall_time is normalized to uniform -07:00 in aligned_wall_time
        ev_utc = [{**make_ev("2", 1000, "BOOT", "POWERON"), "unix_s": f"{t0:.3f}", "wall_time": "2026-12-24T19:00:00.000+00:00"}]
        ev_out, _, _ = asl.align_dataset(ev_utc, [], pause_pts, pause_pts, [])
        self.assertTrue(ev_out[0]["aligned_wall_time"].endswith("-07:00"))


if __name__ == "__main__":
    unittest.main()
