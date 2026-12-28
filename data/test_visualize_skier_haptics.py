#!/usr/bin/env python3
"""Unit tests for data/visualize_skier_haptics.py."""

from __future__ import annotations

import contextlib
import csv
import io
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_analyze_battery import EV_FIELDS, make_ev  # noqa: E402
import visualize_skier_haptics as vsh  # noqa: E402


class VisualizeSkierHapticsTests(unittest.TestCase):
    def test_motor_waveforms_banners_and_front_back_controller_lighting(self) -> None:
        evs = [
            make_ev("10", 0, "BOOT", "POWERON", detail="joy=1 peer=1 demo=0 wdt=1 fw=20261226"),
            # 1. STEER LEFT (1-SIDE mode): Chest L buzzes, Front stick pushed left
            {
                **make_ev(
                    "10", 1_000, "STEER", "LEFT", duration_ms="400",
                    detail="peak_x=1.00 mean_x=0.95 peak_y=-0.40 mean_y=-0.30 conn=1 with_speed=0",
                ),
                "steer_mode": "1-SIDE",
                "speed_mode": "SPLIT_HI/LO",
                "stop_btn": "FRONT_M5",
            },
            # 2. SPEED FASTER (SPLIT_HI/LO, hold=120ms, latched=520ms): Lower Left Arm (slot 3) buzzes;
            #    Back Top (Blue) is 'pressed' at +50ms and 'latched' at +350ms!
            {
                **make_ev("10", 2_000, "SPEED", "FASTER", duration_ms="120", detail="hold_ms=120 held=0 conn=1"),
                "steer_mode": "1-SIDE",
                "speed_mode": "SPLIT_HI/LO",
                "stop_btn": "FRONT_M5",
            },
            # 3. SPEED SLOWER (SPLIT_HI/LO): Upper Left Arm (slot 2) buzzes; Back Bottom (Red) pressed!
            {
                **make_ev("10", 3_000, "SPEED", "SLOWER", duration_ms="180", detail="hold_ms=180 held=0 conn=1"),
                "steer_mode": "1-SIDE",
                "speed_mode": "SPLIT_HI/LO",
                "stop_btn": "FRONT_M5",
            },
            # 4. STOP with FRONT_M5 (fw=20261226): BOTH left_arm (2) + left_arm_2 (3) pulse; Front M5 lit!
            {
                **make_ev("10", 4_000, "STOP", "STOP", duration_ms="1050", detail="hold_ms=200 conn=1 btn=FRONT_M5"),
                "steer_mode": "1-SIDE",
                "speed_mode": "SPLIT_HI/LO",
                "stop_btn": "FRONT_M5",
            },
            # 5. STOP with STICK_CLK: Front Stick Click lit!
            {
                **make_ev("10", 6_000, "STOP", "STOP", duration_ms="1050", detail="hold_ms=200 conn=1 btn=STICK_CLK"),
                "steer_mode": "1-SIDE",
                "speed_mode": "SPLIT_HI/LO",
                "stop_btn": "STICK_CLK",
            },
            # 6. ESTOP BOTH_BACK: Right Arm (slot 4) pulses 6.25 Hz; BOTH Back Top + Back Bottom lit!
            {
                **make_ev("10", 8_000, "ESTOP", "START_BOTH_BACK", detail="conn=1 both_arms=0"),
                "stop_btn": "FRONT_M5",
            },
            {
                **make_ev("10", 8_000, "ESTOP", "END_BOTH_BACK", duration_ms="1200", detail="conn=1 both_arms=0"),
                "stop_btn": "FRONT_M5",
            },
            # 7. ESTOP DEDICATED_BTN when stop_btn=FRONT_M5 -> dedicated E-Stop is Stick Click!
            {
                **make_ev("10", 10_000, "ESTOP", "START_DEDICATED_BTN", detail="conn=1 both_arms=0"),
                "stop_btn": "FRONT_M5",
            },
            # 8. FALL_START: Brownout-safe alternating 3-motor siren (Beat 0: Chest L+R + Right Arm; Beat 1: L-Arms + Right Arm)
            make_ev("10", 12_000, "FAULT", "FALL_START", detail="peak_g=5.20 peak_dps=410.0 mode=FREEFALL"),
        ]

        ext = vsh.extract_haptic_cues(evs)
        self.assertEqual(ext["default_session_id"], "10")
        sdata = ext["sessions"][0]

        # 1. STEER LEFT at 1015 ms
        st1 = vsh.evaluate_haptics_at_ms(sdata, 1015.0)
        self.assertEqual(st1["signal_banner"], "STEER LEFT")
        self.assertEqual(st1["amp_pct"][0], 100)  # Chest L buzzing at 100%
        self.assertEqual(st1["amp_pct"][1], 0)    # Chest R silent (0% bleed)
        self.assertTrue(st1["controller"]["stick_pushed"])
        self.assertLess(st1["controller"]["stick_x"], -0.9)
        self.assertEqual(st1["controller"]["back_top_blue"], "off")

        # 2. SPEED FASTER at 2050 ms (pressed) vs 2360 ms (tap-latched after release)
        st2_press = vsh.evaluate_haptics_at_ms(sdata, 2050.0)
        self.assertEqual(st2_press["signal_banner"], "FASTER")
        self.assertEqual(st2_press["duty"][3], 10)  # Lower left arm (wrist) ONLY
        self.assertEqual(st2_press["duty"][2], 0)
        self.assertEqual(st2_press["controller"]["back_top_blue"], "pressed")
        self.assertEqual(st2_press["controller"]["back_bot_red"], "off")

        st2_latch = vsh.evaluate_haptics_at_ms(sdata, 2360.0)
        self.assertEqual(st2_latch["duty"][3], 10)
        self.assertEqual(st2_latch["controller"]["back_top_blue"], "latched")

        # 3. SPEED SLOWER at 3050 ms -> Upper left arm (elbow, slot 2) ONLY; Back Bottom Red pressed
        st3 = vsh.evaluate_haptics_at_ms(sdata, 3050.0)
        self.assertEqual(st3["signal_banner"], "SLOWER")
        self.assertEqual(st3["amp_pct"][2], 100)
        self.assertEqual(st3["amp_pct"][3], 0)
        self.assertEqual(st3["controller"]["back_bot_red"], "pressed")

        # 4. STOP (FRONT_M5) at 4050 ms -> both left_arm (2) and left_arm_2 (3) on fw=20261226; Front M5 pressed
        st4 = vsh.evaluate_haptics_at_ms(sdata, 4050.0)
        self.assertEqual(st4["amp_pct"][2], 100)
        self.assertEqual(st4["amp_pct"][3], 100)
        self.assertEqual(st4["controller"]["front_m5"], "pressed")
        self.assertEqual(st4["controller"]["stick_click"], "off")

        # 5. STOP (STICK_CLK) at 6050 ms -> Stick Click pressed
        st5 = vsh.evaluate_haptics_at_ms(sdata, 6050.0)
        self.assertEqual(st5["controller"]["stick_click"], "pressed")
        self.assertEqual(st5["controller"]["front_m5"], "off")

        # 6. ESTOP BOTH_BACK at 8050 ms -> Right Arm (4) 100%; BOTH Back Top & Back Bottom pressed!
        st6 = vsh.evaluate_haptics_at_ms(sdata, 8050.0)
        self.assertIn("E-STOP", st6["signal_banner"])
        self.assertEqual(st6["amp_pct"][4], 100)
        self.assertTrue(st6["controller"]["both_back_estop"])
        self.assertEqual(st6["controller"]["back_top_blue"], "pressed")
        self.assertEqual(st6["controller"]["back_bot_red"], "pressed")

        # 7. ESTOP DEDICATED_BTN (with stop_btn=FRONT_M5) at 10050 ms -> Stick Click pressed!
        st7 = vsh.evaluate_haptics_at_ms(sdata, 10050.0)
        self.assertEqual(st7["controller"]["stick_click"], "pressed")
        self.assertEqual(st7["controller"]["front_m5"], "off")

        # 8. FALL_START alternating 3-motor siren: Beat 0 (12050 ms) vs Beat 1 (12250 ms)
        st8_b0 = vsh.evaluate_haptics_at_ms(sdata, 12050.0)
        self.assertEqual(st8_b0["amp_pct"], [100, 100, 0, 0, 100])
        st8_b1 = vsh.evaluate_haptics_at_ms(sdata, 12250.0)
        self.assertEqual(st8_b1["amp_pct"], [0, 0, 100, 100, 100])

    def test_unplugged_right_chest_repurposed_stop_and_cli_html_png_and_bin(self) -> None:
        evs = [
            {
                **make_ev("58", 0, "BOOT", "POWERON", detail="fw=20261224"),
                "segment": "run_2",
                "category": "run",
            },
            # Unplugged right chest steer -> 0% delivered on chest_right, flagged unplugged
            {
                **make_ev("58", 1_000, "STEER", "RIGHT", duration_ms="400", detail="peak_x=1.00 mean_x=0.95 mean_y=-0.10 conn=1"),
                "steer_mode": "DYN-PAN",
                "segment": "run_2",
                "category": "run",
                "signal_validity": "unplugged_motor_no_haptic",
            },
            # Repurposed STOP as RIGHT -> pulses left_arm (slot 2) on fw=20261224, banner shows STOP -> STEER RIGHT
            {
                **make_ev("58", 2_000, "STOP", "STOP", duration_ms="1050", detail="hold_ms=220 conn=1 btn=FRONT_M5"),
                "steer_mode": "DYN-PAN",
                "stop_btn": "FRONT_M5",
                "segment": "run_2",
                "category": "run",
                "signal_validity": "repurposed_stop_as_right",
            },
        ]
        ext = vsh.extract_haptic_cues(evs)
        sdata = ext["sessions"][0]

        st_unp = vsh.evaluate_haptics_at_ms(sdata, 1050.0)
        self.assertTrue(st_unp["unplugged_right_chest"])
        self.assertEqual(st_unp["amp_pct"], [0, 0, 0, 0, 0])
        self.assertTrue(st_unp["controller"]["stick_pushed"])

        st_rep = vsh.evaluate_haptics_at_ms(sdata, 2050.0)
        self.assertEqual(st_rep["signal_banner"], "STOP -> STEER RIGHT")
        self.assertEqual(st_rep["amp_pct"][2], 100)  # single left_arm on fw=20261224
        self.assertEqual(st_rep["amp_pct"][3], 0)
        self.assertEqual(st_rep["controller"]["front_m5"], "pressed")

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp) / "raw_guide_pull"
            tdir.mkdir()
            with (tdir / "events.csv").open("w", newline="", encoding="utf-8") as f:
                fields = EV_FIELDS + ["segment", "category", "signal_validity"]
                w = csv.DictWriter(f, fieldnames=fields)
                w.writeheader()
                w.writerows(evs)

            old_argv = sys.argv
            try:
                sys.argv = ["visualize_skier_haptics.py", str(tdir), "--png"]
                with contextlib.redirect_stdout(io.StringIO()):
                    rc = vsh.main()
            finally:
                sys.argv = old_argv

            self.assertEqual(rc, 0)
            html_p = tdir / "skier_haptic_viz.html"
            png_p = tdir / "skier_haptic_snapshot.png"
            self.assertTrue(html_p.is_file())
            self.assertTrue(png_p.is_file())
            self.assertGreater(png_p.stat().st_size, 15_000)
            html_txt = html_p.read_text(encoding="utf-8")
            self.assertIn("FRONT (Thumb)", html_txt)
            self.assertIn("BACK (Fingers)", html_txt)

            # Also verify direct loading of a raw 24-byte binary ski_log.bin record!
            bin_p = Path(tmp) / "bench_log.bin"
            rec = struct.pack("<BBBBHHIiii", 0x53, 1, 4, 1, 7, 1, 500, 350, (100 << 16) | 100, 1)
            bin_p.write_bytes(rec)
            b_evs, _, _, b_lbl = vsh.load_any_guide_log(bin_p)
            self.assertEqual(b_lbl, "bench_log.bin")
            self.assertEqual(len(b_evs), 1)
            self.assertEqual(b_evs[0]["type"], "STEER")

    def test_dec26_2mtr_split_fw_upgrade_and_frame_tsv_and_qt_metadata(self) -> None:
        # Session 83 on Dec 26 carried unbumped fw=20261224 in BOOT but ran 2-MTR_SPLIT + RABBIT2 + dual-arm STOP!
        evs = [
            {
                **make_ev("83", 0, "BOOT", "POWERON", detail="fw=20261224"),
                "aligned_unix_s": "1798301198.900",
            },
            {
                **make_ev("83", 1_000, "SPEED", "FASTER", duration_ms="460", detail="hold_ms=140 held=0 conn=1"),
                "steer_mode": "RABBIT2",
                "speed_mode": "2-MTR_SPLIT",
                "stop_btn": "FRONT_M5",
                "category": "run",
                "segment": "run_5",
                "aligned_unix_s": "1798301199.900",
            },
            {
                **make_ev("83", 2_000, "SPEED", "SLOWER", duration_ms="320", detail="hold_ms=150 held=0 conn=1"),
                "steer_mode": "RABBIT2",
                "speed_mode": "2-MTR_SPLIT",
                "stop_btn": "FRONT_M5",
                "category": "run",
                "segment": "run_5",
                "aligned_unix_s": "1798301200.900",
            },
            {
                **make_ev("83", 3_000, "STOP", "STOP", duration_ms="1050", detail="hold_ms=220 conn=1 btn=FRONT_M5"),
                "steer_mode": "RABBIT2",
                "speed_mode": "2-MTR_SPLIT",
                "stop_btn": "FRONT_M5",
                "category": "run",
                "segment": "run_5",
                "aligned_unix_s": "1798301201.900",
            },
        ]
        ext = vsh.extract_haptic_cues(evs)
        sdata = ext["sessions"][0]
        self.assertEqual(sdata["fw"], 20261226)
        self.assertAlmostEqual(sdata["session_ts0_unix_s"], 1798301198.900, places=3)

        # 2-MTR_SPLIT FASTER -> Lower Left Arm (slot 3) at 100%, Upper (slot 2) silent
        st_fast = vsh.evaluate_haptics_at_ms(sdata, 1050.0)
        self.assertEqual(st_fast["amp_pct"], [0, 0, 0, 100, 0])
        self.assertEqual(st_fast["controller"]["back_top_blue"], "pressed")

        # 2-MTR_SPLIT SLOWER -> Upper Left Arm (slot 2) at 100%, Lower (slot 3) silent
        st_slow = vsh.evaluate_haptics_at_ms(sdata, 2050.0)
        self.assertEqual(st_slow["amp_pct"], [0, 0, 100, 0, 0])
        self.assertEqual(st_slow["controller"]["back_bot_red"], "pressed")

        # Dual-left-arm STOP -> BOTH slot 2 and slot 3 at 100%
        st_stop = vsh.evaluate_haptics_at_ms(sdata, 3050.0)
        self.assertEqual(st_stop["amp_pct"], [0, 0, 100, 100, 0])

        with tempfile.TemporaryDirectory() as tmp:
            tsv_p = Path(tmp) / "frames.tsv"
            lead = vsh.build_movie_frames_tsv(
                sdata, tsv_p, start_ms=900.0, end_ms=3400.0, sample_hz=20.0, lead_s=0.5, video_t0_ts_ms=800.0
            )
            self.assertEqual(lead, 10)
            rows = [ln.split("\t") for ln in tsv_p.read_text(encoding="utf-8").splitlines() if ln]
            self.assertGreater(len(rows), 60)
            self.assertTrue(all(len(r) == 25 for r in rows))

            # Build a minimal synthetic QuickTime moov/mvhd/meta box to verify probe_video_metadata()
            fake_mov = Path(tmp) / "clip.mov"
            mvhd_payload = struct.pack(">BBBBIIII", 0, 0, 0, 0, 2082844800 + 1798310000, 0, 1000, 30600) + b"\x00" * 80
            mvhd_box = struct.pack(">I4s", 8 + len(mvhd_payload), b"mvhd") + mvhd_payload
            meta_payload = b"creationdate\x002026-12-26T11:42:59-0700\x00"
            meta_box = struct.pack(">I4s", 8 + len(meta_payload), b"meta") + meta_payload
            moov_box = struct.pack(">I4s", 8 + len(mvhd_box) + len(meta_box), b"moov") + mvhd_box + meta_box
            fake_mov.write_bytes(moov_box)

            meta = vsh.probe_video_metadata(fake_mov)
            self.assertAlmostEqual(meta["duration_s"], 30.6, places=2)
            self.assertEqual(meta["creation_iso"], "2026-12-26T11:42:59-0700")
            t0_ms, _ = vsh.resolve_video_t0_ts_ms(sdata, fake_mov, Path(tmp))
            self.assertAlmostEqual(t0_ms, (meta["creation_unix_s"] + 0.45 - 1798301198.900) * 1000.0, delta=1.0)

    def test_brief_link_drop_under_2s_does_not_mask_steer_with_watchdog_siren(self) -> None:
        evs = [
            make_ev("83", 0, "BOOT", "POWERON", detail="fw=20261226"),
            make_ev("83", 5_000, "LINK", "LINK_LOST", duration_ms="19908"),
            make_ev("83", 5_128, "LINK", "LINK_UP", duration_ms="128"),
            {
                **make_ev("83", 5_128, "STEER", "LEFT", duration_ms="1359", detail="peak_x=1.00 mean_x=0.95 conn=1"),
                "steer_mode": "1-SIDE",
            },
            make_ev("83", 9_000, "LINK", "LINK_LOST", duration_ms="3872"),
        ]
        sdata = vsh.extract_haptic_cues(evs)["sessions"][0]
        # 128 ms drop reconnected before 2s watchdog -> STEER LEFT at 5300 ms is NOT masked by LINK_LOST!
        st_steer = vsh.evaluate_haptics_at_ms(sdata, 5300.0)
        self.assertEqual(st_steer["signal_banner"], "STEER LEFT")
        self.assertFalse(st_steer["disconnected"])
        # Unclosed LINK_LOST at 9000 ms still triggers local watchdog siren
        st_lost = vsh.evaluate_haptics_at_ms(sdata, 9500.0)
        self.assertIn("LINK LOST", st_lost["signal_banner"])

    def test_dec26_video_sync_table_and_gopro_3261_offset(self) -> None:
        sdata = {"session_id": "83", "session_ts0_unix_s": 1798301194.620}
        dec26_dir = Path("/tmp/2026-12-26_165248")

        # Listed clips resolve directly through video_sync.py (+3.261 s GoPro & gate-shift IMG_9788)
        t0_gp6, src_gp6 = vsh.resolve_video_t0_ts_ms(sdata, Path("GX010006.MP4"), dec26_dir)
        self.assertAlmostEqual(t0_gp6, 7994641.0, places=1)
        self.assertIn("video_sync.py", src_gp6)

        t0_9788, src_9788 = vsh.resolve_video_t0_ts_ms(sdata, Path("IMG_9788.MOV"), dec26_dir)
        self.assertAlmostEqual(t0_9788, 10540210.0, places=1)
        self.assertIn("video_sync.py", src_9788)

        # Unlisted Dec 26 GoPro clip falls back to mvhd + 3.261 s (not old +2.620 s)
        with tempfile.TemporaryDirectory() as tmp:
            fake_gp = Path(tmp) / "GX010099.MP4"
            v_unix = 1798312000
            mvhd_payload = struct.pack(">BBBBIIII", 0, 0, 0, 0, 2082844800 + v_unix, 0, 1000, 10000) + b"\x00" * 80
            mvhd_box = struct.pack(">I4s", 8 + len(mvhd_payload), b"mvhd") + mvhd_payload
            moov_box = struct.pack(">I4s", 8 + len(mvhd_box), b"moov") + mvhd_box
            fake_gp.write_bytes(moov_box)
            t0_unlisted, src_unlisted = vsh.resolve_video_t0_ts_ms(sdata, fake_gp, dec26_dir)
            self.assertAlmostEqual(t0_unlisted, (v_unix + 3.261 - 1798301194.620) * 1000.0, delta=1.0)
            self.assertIn("+3.261s", src_unlisted)


if __name__ == "__main__":
    unittest.main()
