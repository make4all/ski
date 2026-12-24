#!/usr/bin/env python3
"""Unit tests for data/analyze_battery.py (no external dependencies)."""

from __future__ import annotations

import contextlib
import csv
import io
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyze_battery as ab  # noqa: E402


HB_FIELDS = [
    "session_id",
    "ts_ms",
    "wall_time",
    "unix_s",
    "connected",
    "sleeping",
    "charging",
    "screen_on",
    "joy_ok",
    "buttons_ok",
    "alarm_muted",
    "demo_active",
    "steer_mode",
    "stop_btn",
    "estop_mode",
    "speed_mode",
    "fall_mode",
    "batt_pct",
    "batt_mv",
    "temp_c",
    "rssi_avg",
    "rssi_min",
    "rtt_avg_ms",
    "rx_delivery_pct",
    "imu_peak_g",
    "imu_peak_dps",
    "loop_max_us",
]

EV_FIELDS = [
    "session_id",
    "ts_ms",
    "wall_time",
    "unix_s",
    "type",
    "subtype",
    "duration_ms",
    "steer_mode",
    "stop_btn",
    "estop_mode",
    "speed_mode",
    "fall_mode",
    "detail",
    "flags",
    "p0",
    "p1",
    "p2",
]


def make_hb(
    session_id: str,
    ts_ms: int,
    batt_pct: int,
    *,
    batt_mv: int = 3600,
    connected: int = 1,
    sleeping: int = 0,
    charging: int = 0,
    screen_on: int = 0,
    temp_c: float = 30.0,
    imu_peak_g: float = 1.1,
    imu_peak_dps: float = 20.0,
) -> dict[str, object]:
    return {
        "session_id": session_id,
        "ts_ms": ts_ms,
        "wall_time": "",
        "unix_s": "",
        "connected": connected,
        "sleeping": sleeping,
        "charging": charging,
        "screen_on": screen_on,
        "joy_ok": 1,
        "buttons_ok": 1,
        "alarm_muted": 0,
        "demo_active": 0,
        "steer_mode": "RABBIT2",
        "stop_btn": "STICK_CLK",
        "estop_mode": "BOTH_BK_ON",
        "speed_mode": "2-MTR_SWIPE",
        "fall_mode": "FREEFALL",
        "batt_pct": batt_pct,
        "batt_mv": batt_mv,
        "temp_c": temp_c,
        "rssi_avg": -45,
        "rssi_min": -50,
        "rtt_avg_ms": 6,
        "rx_delivery_pct": 95,
        "imu_peak_g": imu_peak_g,
        "imu_peak_dps": imu_peak_dps,
        "loop_max_us": 800,
    }


def make_ev(
    session_id: str,
    ts_ms: int,
    ev_type: str,
    subtype: str,
    *,
    duration_ms: str = "",
    detail: str = "",
) -> dict[str, object]:
    return {
        "session_id": session_id,
        "ts_ms": ts_ms,
        "wall_time": "",
        "unix_s": "",
        "type": ev_type,
        "subtype": subtype,
        "duration_ms": duration_ms,
        "steer_mode": "RABBIT2",
        "stop_btn": "STICK_CLK",
        "estop_mode": "BOTH_BK_ON",
        "speed_mode": "2-MTR_SWIPE",
        "fall_mode": "FREEFALL",
        "detail": detail,
        "flags": 0,
        "p0": 0,
        "p1": 0,
        "p2": 0,
    }


def write_log_dir(log_dir: Path, hbs: list[dict[str, object]], evs: list[dict[str, object]]) -> None:
    log_dir.mkdir(parents=True, exist_ok=True)
    with (log_dir / "heartbeats.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=HB_FIELDS)
        w.writeheader()
        w.writerows(hbs)
    with (log_dir / "events.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=EV_FIELDS)
        w.writeheader()
        w.writerows(evs)


class AnalyzeBatteryTests(unittest.TestCase):
    def test_percentile_basic_and_empty(self) -> None:
        self.assertEqual(ab.percentile([], 0.5), 0.0)
        vals = [40.0, 10.0, 30.0, 20.0]
        self.assertEqual(ab.percentile(vals, 0.25), 20.0)
        self.assertEqual(ab.percentile(vals, 0.50), 30.0)
        self.assertEqual(ab.percentile(vals, 0.75), 40.0)

    def test_find_latest_log_dir_picks_newest_complete(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            older = root / "firmware" / "logs" / "2026-12-21_105248"
            newer = root / "December-26 data" / "2026-12-23_162837"
            incomplete = root / "firmware" / "logs" / "2026-12-25_999999"
            write_log_dir(older, [], [])
            write_log_dir(newer, [], [])
            incomplete.mkdir(parents=True)
            (incomplete / "heartbeats.csv").write_text("", encoding="utf-8")  # missing events.csv

            self.assertEqual(ab.find_latest_log_dir(root), newer)

    def test_end_to_end_synthetic_report(self) -> None:
        # 40-minute unplugged session: battery drops 62% -> 2% (1.50%/min -> ~67 min full)
        hbs = [
            make_hb("7", 0, 62, batt_mv=3800, imu_peak_g=1.80, imu_peak_dps=220.0),
            make_hb("7", 600_000, 47, batt_mv=3680, imu_peak_g=1.10, imu_peak_dps=15.0),
            make_hb("7", 1_200_000, 32, batt_mv=3560, imu_peak_g=1.12, imu_peak_dps=18.0),
            make_hb("7", 1_800_000, 17, batt_mv=3440, imu_peak_g=1.90, imu_peak_dps=260.0),
            make_hb("7", 2_400_000, 2, batt_mv=3200, temp_c=42.5, imu_peak_g=1.08, imu_peak_dps=12.0),
        ]
        # Commands at t=2s, t=302s (300s gap!), t=1802s (1500s gap!), plus FALL -> SKIER_REBOOT
        evs = [
            make_ev("7", 2_000, "STEER", "LEFT", duration_ms="500"),
            make_ev("7", 302_000, "SPEED", "FASTER", duration_ms="400"),
            make_ev("7", 1_802_000, "STEER", "RIGHT", duration_ms="600"),
            make_ev("7", 1_803_000, "FAULT", "FALL_START", detail="peak_g=4.5 mode=FREEFALL"),
            make_ev("7", 1_804_500, "LINK", "LINK_LOST", duration_ms="1000"),
            make_ev("7", 1_806_000, "LINK", "SKIER_REBOOT", detail="prev_uptime_ms=50000 new_uptime_ms=950"),
            make_ev("7", 1_900_000, "SLEEP", "PROMPT", detail="batt_pct=15.0"),
            make_ev("7", 1_900_100, "SLEEP", "SLEEP_GUIDE", detail="batt_pct=15.0"),
            make_ev("7", 1_900_155, "SLEEP", "WAKE_GUIDE", duration_ms="55", detail="batt_pct=15.0"),
        ]

        with tempfile.TemporaryDirectory() as tmp:
            log_dir = Path(tmp) / "2026-12-23_test"
            write_log_dir(log_dir, hbs, evs)

            buf = io.StringIO()
            old_argv = sys.argv
            try:
                sys.argv = ["analyze_battery.py", str(log_dir)]
                with contextlib.redirect_stdout(buf):
                    rc = ab.main()
            finally:
                sys.argv = old_argv

        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertIn("unplugged drain=1.50%/min (~67 min full)", out)
        self.assertIn("max_temp=42.5C", out)
        self.assertIn("Timeout 120s: asleep  26.0m", out)  # (300-120)s + (1500-120)s = 1560s = 26.0m
        self.assertIn("wakes=  2", out)
        self.assertIn("SLEEP_GUIDE", out)
        self.assertIn("WAKE_GUIDE", out)
        self.assertIn("Active (<=10s of cmd, n=   2)", out)
        self.assertIn("Idle   ( >10s of cmd, n=   3)", out)
        self.assertIn("FALL_START connected: 1/1", out)
        self.assertIn("SKIER_REBOOT at t=1806.00s", out)
        self.assertIn("-3000ms  FAULT  FALL_START", out)

    def test_missing_directory_returns_error(self) -> None:
        buf = io.StringIO()
        old_argv = sys.argv
        try:
            sys.argv = ["analyze_battery.py", "/nonexistent/path/to/logs"]
            with contextlib.redirect_stderr(buf):
                rc = ab.main()
        finally:
            sys.argv = old_argv
        self.assertEqual(rc, 1)
        self.assertIn("Error:", buf.getvalue())

    def test_blank_batt_pct_and_sleeping_or_cutoff_imu_zeros_excluded(self) -> None:
        # First HB after boot has batt_pct="" (firmware 255 unknown); later HBs have sleeping=1
        # and 90%-flash cutoff (0.0g, 0.0dps) which must NOT pull idle IMU percentiles down to 0!
        hb0 = make_hb("8", 0, 0, batt_mv=3820, imu_peak_g=1.80, imu_peak_dps=200.0)
        hb0["batt_pct"] = ""
        hbs = [
            hb0,
            make_hb("8", 60_000, 60, batt_mv=3800, imu_peak_g=1.30, imu_peak_dps=40.0),
            make_hb("8", 360_000, 55, batt_mv=3740, sleeping=1, imu_peak_g=0.0, imu_peak_dps=0.0),
            make_hb("8", 660_000, 50, batt_mv=3680, sleeping=0, imu_peak_g=0.0, imu_peak_dps=0.0),
            make_hb("8", 960_000, 45, batt_mv=3620, imu_peak_g=1.34, imu_peak_dps=50.0),
        ]
        evs = [make_ev("8", 1_000, "STEER", "LEFT", duration_ms="400")]

        with tempfile.TemporaryDirectory() as tmp:
            log_dir = Path(tmp) / "2026-12-24_batt_edge"
            write_log_dir(log_dir, hbs, evs)
            buf = io.StringIO()
            old_argv = sys.argv
            try:
                sys.argv = ["analyze_battery.py", str(log_dir)]
                with contextlib.redirect_stdout(buf):
                    rc = ab.main()
            finally:
                sys.argv = old_argv

        self.assertEqual(rc, 0)
        out = buf.getvalue()
        # Drain computed from valid rows (60% at 1.0m -> 45% at 16.0m = 15% / 15m = 1.00%/min)
        self.assertIn("batt=60%(3800mV)->45%(3620mV)", out)
        self.assertIn("unplugged drain=1.00%/min", out)
        self.assertIn("batt=  -%", out)
        # 2 zeroed sleeping/cutoff HBs excluded; remaining 2 idle HBs have g >= 1.30 (not 0.00!)
        self.assertIn("excluded 2 sleeping/90%-cutoff HBs", out)
        self.assertIn("Idle   ( >10s of cmd, n=   2): g p25=1.30 p50=1.34", out)


if __name__ == "__main__":
    unittest.main()
