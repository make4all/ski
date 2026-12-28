#!/usr/bin/env python3
"""Pull, verify, decode, and summarize M5StickS3 on-device ski telemetry logs.

Usage:
  python3 tools/pull_logs.py info   [--port /dev/cu.usbmodem*]
  python3 tools/pull_logs.py sync   [--port /dev/cu.usbmodem*]
  python3 tools/pull_logs.py pull   [--port /dev/cu.usbmodem*] [--out logs]
  python3 tools/pull_logs.py clear  [--port /dev/cu.usbmodem*] [--yes]
  python3 tools/pull_logs.py format [--port /dev/cu.usbmodem*] [--yes]
  python3 tools/pull_logs.py decode <path/to/ski_log.bin> [--out logs/decoded]
"""

from __future__ import annotations

import argparse
import base64
import csv
import datetime as dt
import fcntl
import glob
import os
import select
import struct
import sys
import termios
import time
import zlib
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

RECORD_FMT = "<BBBBHH I iii".replace(" ", "")
RECORD_SIZE = struct.calcsize(RECORD_FMT)
assert RECORD_SIZE == 24

LOG_MAGIC = 0x53
LOG_VERSION = 1

REC_TYPES = {
    1: "BOOT",
    2: "TIME_SYNC",
    3: "CONFIG",
    4: "STEER",
    5: "SPEED",
    6: "STOP",
    7: "ESTOP",
    8: "CHECK",
    9: "SLEEP",
    10: "LINK",
    11: "FAULT",
    12: "DEMO",
    13: "POWER_OFF",
    14: "HEARTBEAT",
}

STEER_NAMES = {1: "RABBIT", 2: "SWIPE", 3: "2-ARM", 4: "PHANTOM", 5: "DYN-PAN", 6: "RABBIT2", 7: "1-SIDE"}
STOP_BTN_NAMES = {1: "STICK_CLK", 2: "FRONT_M5"}
ESTOP_MODE_NAMES = {1: "BOTH_BK_ON", 2: "BOTH_BK_OFF", 3: "LATCH_5S"}
SPEED_NAMES = {1: "SPLIT_HI/LO", 2: "2-MTR_SPLIT", 3: "SPLIT_RAMP", 4: "SPLIT_PULSE"}
FALL_NAMES = {1: "OFF", 2: "IMPACT", 3: "FREEFALL", 4: "IMP+STILL", 5: "SPIN+IMP", 6: "VERT_DROP", 7: "SKI+FALL"}

CFG_EVENTS = {0: "ENTER", 1: "CHANGE", 2: "SAVED", 3: "TIMEOUT"}
SLEEP_EVENTS = {0: "PROMPT", 1: "SLEEP_GUIDE", 2: "SLEEP_SKIER", 3: "WAKE_GUIDE", 4: "WAKE_SKIER"}
LINK_EVENTS = {
    0: "LINK_UP",
    1: "LINK_LOST",
    2: "ALARM_MUTED",
    3: "ALARM_REARMED",
    4: "FAKE_DISCONNECT",
    5: "INPUT_WHILE_DOWN",
    6: "SKIER_REBOOT",
    7: "PAIR_FALLBACK_OPEN",
    8: "PEER_LEARNED",
    9: "PHONE_ON",
    10: "PHONE_OFF",
}
FAULT_EVENTS = {
    0: "JOY_FAULT_START",
    1: "JOY_FAULT_CLEAR",
    2: "BTN_FAULT_START",
    3: "BTN_FAULT_CLEAR",
    4: "LOW_BATTERY",
    5: "HIGH_G_IMPACT",
    6: "FALL_START",
    7: "FALL_END",
    8: "STICK_GLITCH",
    9: "FLUSH_SLOW",
    10: "RADIO_RESUME_FAIL",
    11: "SLEEP_NO_ACK",
}
DEMO_EVENTS = {
    0: "START_BOOT",
    1: "START_SKIER",
    2: "EXIT_GUIDE",
    3: "EXIT_SKIER",
    4: "COMPLETED",
    5: "REFUSED_BUSY",
    6: "START_APP",
}
PHONE_OFF_REASONS = {0: "SKIING", 1: "DONE", 2: "TIMEOUT", 3: "BUTTON", 4: "COMMAND", 5: "FAILED"}
ESTOP_SOURCES = {0: "DEDICATED_BTN", 1: "BOTH_BACK", 2: "STICK_FAULT"}
POWER_OFF_EVENTS = {0: "CLEAN", 1: "AUTO_SLEEP"}
RESET_REASONS = {
    0: "UNKNOWN",
    1: "POWERON",
    3: "SW",
    4: "PANIC",
    5: "INT_WDT",
    6: "TASK_WDT",
    7: "WDT",
    8: "DEEPSLEEP",
    9: "BROWNOUT",
    11: "USB",
    12: "JTAG",
}


def unpack_modes(aux: int) -> Dict[str, str]:
    steer = aux & 0x07
    stop_b = (aux >> 3) & 0x03
    estop = (aux >> 5) & 0x03
    speed = (aux >> 7) & 0x07
    fall = (aux >> 10) & 0x07
    return {
        "steer_mode": STEER_NAMES.get(steer, str(steer)),
        "stop_btn": STOP_BTN_NAMES.get(stop_b, str(stop_b)),
        "estop_mode": ESTOP_MODE_NAMES.get(estop, str(estop)),
        "speed_mode": SPEED_NAMES.get(speed, str(speed)),
        "fall_mode": FALL_NAMES.get(fall, str(fall)),
    }


def s8(v: int) -> int:
    v &= 0xFF
    return v - 256 if v >= 128 else v


def s16(v: int) -> int:
    v &= 0xFFFF
    return v - 65536 if v >= 32768 else v


def decode_temp_c(enc: int) -> float:
    return round((enc & 0xFF) * 0.5 - 40.0, 1)


class SerialLink:
    """Zero-dependency serial port helper (uses pyserial if available, else POSIX termios)."""

    def __init__(self, port: str, baud: int = 115200):
        self.port = port
        self.baud = baud
        self._pyserial = None
        self._fd: Optional[int] = None
        self._buf = bytearray()

    def __enter__(self) -> "SerialLink":
        try:
            import serial  # type: ignore

            # Open with DTR=True, RTS=False so ESP32-S3 USB-Serial/JTAG streams output
            # without triggering an RTS hardware reset.
            ser = serial.Serial()
            ser.port = self.port
            ser.baudrate = self.baud
            ser.timeout = 0.1
            ser.dtr = True
            ser.rts = False
            ser.open()
            self._pyserial = ser
            time.sleep(0.2)
            self._pyserial.reset_input_buffer()
        except ImportError:
            self._fd = os.open(self.port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
            attrs = termios.tcgetattr(self._fd)
            attrs[0] = 0  # iflag
            attrs[1] = 0  # oflag
            attrs[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
            attrs[3] = 0  # lflag (raw)
            spd = getattr(termios, f"B{self.baud}", termios.B115200)
            attrs[4] = spd
            attrs[5] = spd
            termios.tcsetattr(self._fd, termios.TCSANOW, attrs)
            # Assert DTR=1, RTS=0 (ESP32-S3 HWCDC requires DTR high to transmit).
            try:
                tiocmbis = getattr(termios, "TIOCMBIS", 0x8004746C)
                tiocmbic = getattr(termios, "TIOCMBIC", 0x8004746B)
                tiocm_dtr = getattr(termios, "TIOCM_DTR", 0x002)
                tiocm_rts = getattr(termios, "TIOCM_RTS", 0x004)
                fcntl.ioctl(self._fd, tiocmbis, struct.pack("I", tiocm_dtr))
                fcntl.ioctl(self._fd, tiocmbic, struct.pack("I", tiocm_rts))
            except OSError:
                pass
            time.sleep(0.2)
            termios.tcflush(self._fd, termios.TCIFLUSH)
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._pyserial is not None:
            self._pyserial.close()
        if self._fd is not None:
            os.close(self._fd)

    def write_line(self, line: str) -> None:
        data = (line.rstrip("\r\n") + "\n").encode("ascii")
        if self._pyserial is not None:
            self._pyserial.write(data)
            self._pyserial.flush()
        else:
            assert self._fd is not None
            os.write(self._fd, data)

    def read_line(self, timeout_s: float = 2.0) -> Optional[str]:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            nl = self._buf.find(b"\n")
            if nl >= 0:
                raw = bytes(self._buf[:nl]).rstrip(b"\r")
                del self._buf[: nl + 1]
                return raw.decode("utf-8", errors="replace")
            rem = max(0.01, deadline - time.monotonic())
            if self._pyserial is not None:
                chunk = self._pyserial.read(max(1, self._pyserial.in_waiting))
                if chunk:
                    self._buf.extend(chunk)
            else:
                assert self._fd is not None
                r, _, _ = select.select([self._fd], [], [], min(0.1, rem))
                if r:
                    try:
                        chunk = os.read(self._fd, 4096)
                        if chunk:
                            self._buf.extend(chunk)
                    except BlockingIOError:
                        pass
        return None


def find_port(explicit: Optional[str]) -> str:
    if explicit:
        return explicit
    candidates = sorted(glob.glob("/dev/cu.usbmodem*") + glob.glob("/dev/ttyACM*"))
    if not candidates:
        sys.exit("No USB serial port found (/dev/cu.usbmodem* or /dev/ttyACM*). Plug in M5StickS3 or pass --port.")
    return candidates[0]


def parse_kv(text: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for tok in text.split():
        if "=" in tok:
            k, v = tok.split("=", 1)
            out[k] = v
    return out


def decode_records(
    blob: bytes,
    anchor_session: Optional[int] = None,
    anchor_uptime_ms: Optional[int] = None,
    anchor_epoch: Optional[int] = None,
    anchor_tz: Optional[int] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], int]:
    """Decode raw 24-byte records into structured (events, heartbeats, skipped_bytes)."""
    raw_recs: List[Tuple[int, int, int, int, int, int, int, int]] = []
    skipped = 0
    pos = 0
    n = len(blob)
    while pos + RECORD_SIZE <= n:
        magic, ver, rtype, flags, sid, aux, ts_ms, p0, p1, p2 = struct.unpack_from(RECORD_FMT, blob, pos)
        if magic != LOG_MAGIC or ver != LOG_VERSION or rtype not in REC_TYPES:
            pos += 1
            skipped += 1
            continue
        raw_recs.append((rtype, flags, sid, aux, ts_ms, p0, p1, p2))
        pos += RECORD_SIZE
    skipped += n - pos

    # Build per-session wall-clock anchors from TIME_SYNC or BOOT epoch (or evening pull anchor).
    # Each record uses the TIME_SYNC nearest to it. The phone app stores the sync's milliseconds in
    # p2; laptop syncs leave p2 = 0. Keep this in step with app/lib/core/log_record.dart.
    session_syncs: Dict[int, List[Tuple[int, int, int, int]]] = defaultdict(list)  # sid -> (ts_ms, epoch_s, tz_s, ms)
    session_anchors: Dict[int, Tuple[int, int, int]] = {}  # sid -> (ref_ts_ms, epoch_s, tz_s)
    for rtype, _flags, sid, _aux, ts_ms, p0, p1, p2 in raw_recs:
        if rtype == 2 and p0 > 1700000000:  # TIME_SYNC
            session_syncs[sid].append((ts_ms, p0, p1, p2 if 0 <= p2 < 1000 else 0))
            session_anchors[sid] = (ts_ms, p0, p1)
        elif rtype == 1 and p0 > 1700000000 and sid not in session_anchors:  # BOOT with synced epoch
            session_anchors[sid] = (ts_ms, p0, 0)

    if (
        anchor_session is not None
        and anchor_uptime_ms is not None
        and anchor_epoch is not None
        and anchor_epoch > 1700000000
        and anchor_session not in session_anchors
    ):
        session_anchors[anchor_session] = (anchor_uptime_ms, anchor_epoch, anchor_tz or 0)

    def fmt_wall(sid: int, ts_ms: int) -> Tuple[str, str]:
        anc = session_anchors.get(sid)
        if not anc:
            return "", ""
        ref_ms, ep_s, tz_s = anc
        sync_ms = 0
        if session_syncs.get(sid):
            ref_ms, ep_s, tz_s, sync_ms = min(session_syncs[sid], key=lambda s: abs(s[0] - ts_ms))
        t_s = ep_s + (ts_ms - ref_ms + sync_ms) / 1000.0
        tz = dt.timezone(dt.timedelta(seconds=tz_s))
        return dt.datetime.fromtimestamp(t_s, tz=tz).isoformat(timespec="milliseconds"), f"{t_s:.3f}"

    events: List[Dict[str, Any]] = []
    heartbeats: List[Dict[str, Any]] = []

    for rtype, flags, sid, aux, ts_ms, p0, p1, p2 in raw_recs:
        modes = unpack_modes(aux)
        wall, unix_s = fmt_wall(sid, ts_ms)
        if rtype == 14:  # HEARTBEAT
            p0u = p0 & 0xFFFFFFFF
            p1u = p1 & 0xFFFFFFFF
            p2u = p2 & 0xFFFFFFFF
            batt_mv = p0u & 0xFFFF
            batt_pct_raw = (p0u >> 16) & 0xFF
            temp_c = decode_temp_c((p0u >> 24) & 0xFF)
            rssi_avg = s8(p1u & 0xFF)
            rssi_min = s8((p1u >> 8) & 0xFF)
            rtt_avg_ms = (p1u >> 16) & 0xFF
            rx_pct = (p1u >> 24) & 0xFF
            imu_peak_g = round((p2u & 0xFFF) / 100.0, 2)
            imu_peak_dps = (p2u >> 12) & 0x3FF
            loop_max_us = ((p2u >> 22) & 0x3FF) * 10
            heartbeats.append(
                {
                    "session_id": sid,
                    "ts_ms": ts_ms,
                    "wall_time": wall,
                    "unix_s": unix_s,
                    "connected": int(bool(flags & 0x01)),
                    "sleeping": int(bool(flags & 0x02)),
                    "charging": int(bool(flags & 0x04)),
                    "screen_on": int(bool(flags & 0x08)),
                    "joy_ok": int(bool(flags & 0x10)),
                    "buttons_ok": int(bool(flags & 0x20)),
                    "alarm_muted": int(bool(flags & 0x40)),
                    "demo_active": int(bool(flags & 0x80)),
                    **modes,
                    "batt_pct": "" if batt_pct_raw == 255 else batt_pct_raw,
                    "batt_mv": batt_mv,
                    "temp_c": temp_c,
                    "rssi_avg": rssi_avg,
                    "rssi_min": rssi_min,
                    "rtt_avg_ms": rtt_avg_ms,
                    "rx_delivery_pct": rx_pct,
                    "imu_peak_g": imu_peak_g,
                    "imu_peak_dps": imu_peak_dps,
                    "loop_max_us": loop_max_us,
                }
            )
            continue

        tname = REC_TYPES[rtype]
        subtype = ""
        dur_ms: Any = ""
        detail = ""

        if rtype == 1:  # BOOT
            subtype = RESET_REASONS.get(flags, f"REASON_{flags}")
            detail = f"joy={int(bool(p1 & 1))} peer={int(bool(p1 & 2))} demo={int(bool(p1 & 4))} wdt={int(bool(p1 & 8))} fw={p2}"
        elif rtype == 2:  # TIME_SYNC
            subtype = "SYNC"
            detail = f"epoch={p0} tz_s={p1}"
        elif rtype == 3:  # CONFIG
            subtype = CFG_EVENTS.get(flags, str(flags))
            dur_ms = p1 if flags in (2, 3) else ""
            detail = f"step={p0}" if p0 else ""
        elif rtype == 4:  # STEER
            subtype = "RIGHT" if (flags & 0x01) else "LEFT"
            dur_ms = p0
            pk_x = (p1 & 0xFFFF) / 1000.0
            mn_x = ((p1 >> 16) & 0xFFFF) / 1000.0
            pk_y = s16(p2 & 0xFFFF) / 1000.0
            mn_y = s16((p2 >> 16) & 0xFFFF) / 1000.0
            detail = f"peak_x={pk_x:.2f} mean_x={mn_x:.2f} peak_y={pk_y:+.2f} mean_y={mn_y:+.2f} conn={int(bool(flags & 2))} with_speed={int(bool(flags & 4))}"
        elif rtype == 5:  # SPEED
            subtype = "SLOWER" if (flags & 0x01) else "FASTER"
            dur_ms = p1  # active cue duration
            detail = f"hold_ms={p0} held={int(bool(flags & 8))} conn={int(bool(flags & 2))} with_steer={int(bool(flags & 4))}"
        elif rtype == 6:  # STOP
            subtype = "STOP"
            dur_ms = p1
            detail = f"hold_ms={p0} conn={int(bool(flags & 1))} btn={'FRONT_M5' if (flags & 2) else 'STICK_CLK'}"
        elif rtype == 7:  # ESTOP
            edge = "END" if (flags & 0x80) else "START"
            src = ESTOP_SOURCES.get(flags & 0x03, str(flags & 0x03))
            subtype = f"{edge}_{src}"
            dur_ms = p0 if (flags & 0x80) else ""
            detail = f"conn={int(bool(flags & 4))} both_arms={int(bool(flags & 8))} rssi={p1} rtt_ms={p2}"
        elif rtype == 8:  # CHECK
            subtype = "OK" if (flags & 1) else "NO_LINK"
            detail = f"rssi={p0} rtt_ms={p1}"
        elif rtype == 9:  # SLEEP
            subtype = SLEEP_EVENTS.get(flags, str(flags))
            dur_ms = p0 if flags in (3, 4) else ""
            detail = f"batt_pct={p1 / 10.0:.1f}" if p1 >= 0 else ""
        elif rtype == 10:  # LINK
            subtype = LINK_EVENTS.get(flags, str(flags))
            if flags in (0, 1, 4, 10):
                dur_ms = p0
            if flags == 0:
                detail = f"outage_ms={p0} rssi={p1} rtt_ms={p2}"
            elif flags == 1:
                detail = f"up_ms={p0} rssi={p1} rtt_ms={p2 & 0xFFFF} skier_lost={int(bool(p2 & 0x10000))}"
            elif flags == 6:
                detail = f"prev_uptime_ms={p0} new_uptime_ms={p1} rssi={p2}"
            elif flags == 9:
                detail = f"pairing={p0}"
            elif flags == 10:
                detail = f"reason={PHONE_OFF_REASONS.get(p1, p1)} stop_ms={p2}"
            elif flags == 8:
                mac_bytes = [
                    (p1 >> 8) & 0xFF,
                    p1 & 0xFF,
                    (p0 >> 24) & 0xFF,
                    (p0 >> 16) & 0xFF,
                    (p0 >> 8) & 0xFF,
                    p0 & 0xFF,
                ]
                detail = "mac=" + ":".join(f"{b:02X}" for b in mac_bytes)
        elif rtype == 11:  # FAULT
            subtype = FAULT_EVENTS.get(flags, str(flags))
            if flags == 4:
                detail = f"batt_pct={p0 / 10.0:.1f} batt_mv={p1}"
            elif flags == 5:
                detail = f"peak_g={p0 / 1000.0:.2f} peak_dps={p1 / 10.0:.1f} fall_fired={p2}"
            elif flags == 6:
                detail = f"peak_g={p0 / 1000.0:.2f} peak_dps={p1 / 10.0:.1f} mode={FALL_NAMES.get(p2, p2)}"
            elif flags == 7:
                dur_ms = p0
                detail = f"peak_g={p1 / 1000.0:.2f} mode={FALL_NAMES.get(p2, p2)}"
            elif flags == 8:
                detail = f"err_delta={p0} wrap_delta={p1}"
        elif rtype == 12:  # DEMO
            subtype = DEMO_EVENTS.get(flags, str(flags))
            dur_ms = p1 if p1 > 0 else ""
            detail = f"segments={p0}" if p0 > 0 else ""
        elif rtype == 13:  # POWER_OFF
            subtype = POWER_OFF_EVENTS.get(flags, str(flags))
            detail = f"batt_pct={p0 / 10.0:.1f} batt_mv={p1} temp_c={p2 / 10.0:.1f}"

        events.append(
            {
                "session_id": sid,
                "ts_ms": ts_ms,
                "wall_time": wall,
                "unix_s": unix_s,
                "type": tname,
                "subtype": subtype,
                "duration_ms": dur_ms,
                **modes,
                "detail": detail,
                "flags": flags,
                "p0": p0,
                "p1": p1,
                "p2": p2,
            }
        )

    return events, heartbeats, skipped


def write_csv(path: Path, rows: List[Dict[str, Any]], fieldnames: List[str]) -> None:
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for row in rows:
            w.writerow(row)


def build_summary(events: List[Dict[str, Any]], heartbeats: List[Dict[str, Any]], skipped: int) -> str:
    sessions = sorted({r["session_id"] for r in events} | {r["session_id"] for r in heartbeats})
    lines: List[str] = [
        "# Ski Guide Session Summary",
        "",
        f"- **Generated:** {dt.datetime.now().isoformat(timespec='seconds')}",
        f"- **Sessions:** {len(sessions)} ({', '.join(str(s) for s in sessions) if sessions else 'none'})",
        f"- **Records decoded:** {len(events)} events, {len(heartbeats)} heartbeats"
        + (f" ({skipped} corrupt/tail bytes skipped)" if skipped else ""),
        "",
    ]

    # Per-session overview
    if sessions:
        lines.append("## Sessions & Active Time")
        lines.append("| Session | Boot Reason | Duration | Awake HBs | Sleep HBs | Link Up % | Batt Start→End | Max Temp |")
        lines.append("|---:|---|---:|---:|---:|---:|---|---:|")
        for sid in sessions:
            sev = [e for e in events if e["session_id"] == sid]
            shb = [h for h in heartbeats if h["session_id"] == sid]
            boot = next((e["subtype"] for e in sev if e["type"] == "BOOT"), "?")
            ts_all = [r["ts_ms"] for r in sev] + [r["ts_ms"] for r in shb]
            span_s = (max(ts_all) - min(ts_all)) / 1000.0 if len(ts_all) >= 2 else 0.0
            awake_hb = sum(1 for h in shb if not h["sleeping"])
            sleep_hb = sum(1 for h in shb if h["sleeping"])
            link_pct = (100.0 * sum(1 for h in shb if h["connected"]) / len(shb)) if shb else 0.0
            batts = [h["batt_pct"] for h in shb if h["batt_pct"] != ""]
            bstr = f"{batts[0]}% → {batts[-1]}%" if batts else "?"
            max_t = max((h["temp_c"] for h in shb), default=0.0)
            lines.append(
                f"| {sid} | {boot} | {span_s / 60.0:.1f} min | {awake_hb} | {sleep_hb} | "
                f"{link_pct:.0f}% | {bstr} | {max_t:.1f} °C |"
            )
        lines.append("")

    # Command counts & durations
    lines.append("## Commands Used")
    cmd_counts: Counter[Tuple[str, str]] = Counter()
    cmd_dur: Dict[Tuple[str, str], List[int]] = defaultdict(list)
    by_mode: Counter[Tuple[str, str, str]] = Counter()

    for e in events:
        t = e["type"]
        sub = e["subtype"]
        if t in ("STEER", "SPEED", "STOP", "CHECK", "SLEEP", "DEMO"):
            cmd_counts[(t, sub)] += 1
            if isinstance(e["duration_ms"], int):
                cmd_dur[(t, sub)].append(e["duration_ms"])
            if t == "STEER":
                by_mode[(t, sub, e["steer_mode"])] += 1
            elif t == "SPEED":
                by_mode[(t, sub, e["speed_mode"])] += 1
        elif t == "ESTOP" and sub.startswith("END_"):
            cmd_counts[(t, sub[4:])] += 1
            if isinstance(e["duration_ms"], int):
                cmd_dur[(t, sub[4:])].append(e["duration_ms"])

    if cmd_counts:
        lines.append("| Command | Subtype | Count | Total Time | Mean Dur | Max Dur |")
        lines.append("|---|---|---:|---:|---:|---:|")
        for (t, sub), cnt in sorted(cmd_counts.items()):
            durs = cmd_dur.get((t, sub), [])
            if durs:
                tot = f"{sum(durs) / 1000.0:.1f} s"
                avg = f"{sum(durs) / len(durs):.0f} ms"
                mx = f"{max(durs)} ms"
            else:
                tot = avg = mx = "-"
            lines.append(f"| {t} | {sub} | {cnt} | {tot} | {avg} | {mx} |")
    else:
        lines.append("_No commands recorded yet._")
    lines.append("")

    if by_mode:
        lines.append("### Steering & Speed Breakdown by Active Mode")
        lines.append("| Command | Direction | Active Mode | Count |")
        lines.append("|---|---|---|---:|")
        for (t, sub, m), cnt in sorted(by_mode.items()):
            lines.append(f"| {t} | {sub} | {m} | {cnt} |")
        lines.append("")

    # Radio, faults, IMU highlights
    link_drops = [e for e in events if e["type"] == "LINK" and e["subtype"] == "LINK_LOST"]
    skier_reboots = [e for e in events if e["type"] == "LINK" and e["subtype"] == "SKIER_REBOOT"]
    faults = Counter(e["subtype"] for e in events if e["type"] == "FAULT")
    conn_hbs = [h for h in heartbeats if h["connected"] and h["rssi_avg"] < 0]
    lines.append("## Radio, Hardware & IMU Highlights")
    if conn_hbs:
        rssis = sorted(h["rssi_avg"] for h in conn_hbs)
        rtts = sorted(h["rtt_avg_ms"] for h in conn_hbs)
        p50_rssi = rssis[len(rssis) // 2]
        p10_rssi = rssis[max(0, len(rssis) // 10)]
        p50_rtt = rtts[len(rtts) // 2]
        p95_rtt = rtts[min(len(rtts) - 1, int(len(rtts) * 0.95))]
        lines.append(f"- **RSSI:** median {p50_rssi} dBm, 10th-percentile {p10_rssi} dBm, min {min(h['rssi_min'] for h in conn_hbs)} dBm")
        lines.append(f"- **RTT:** median {p50_rtt} ms, p95 {p95_rtt} ms")
    lines.append(f"- **Link drops:** {len(link_drops)} · **Skier reboots detected:** {len(skier_reboots)}")
    if heartbeats:
        max_g = max(h["imu_peak_g"] for h in heartbeats)
        max_dps = max(h["imu_peak_dps"] for h in heartbeats)
        max_loop = max(h["loop_max_us"] for h in heartbeats)
        lines.append(f"- **Peak IMU (5 s windows):** {max_g:.2f} g, {max_dps} °/s · **Max loop pass:** {max_loop} µs")
    if faults:
        fstr = ", ".join(f"{k}={v}" for k, v in sorted(faults.items()))
        lines.append(f"- **Faults & impacts:** {fstr}")
    lines.append("")
    return "\n".join(lines)


def save_decoded(
    out_dir: Path,
    blob: bytes,
    anchor_session: Optional[int] = None,
    anchor_uptime_ms: Optional[int] = None,
    anchor_epoch: Optional[int] = None,
    anchor_tz: Optional[int] = None,
) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "ski_log.bin").write_bytes(blob)
    events, heartbeats, skipped = decode_records(
        blob, anchor_session, anchor_uptime_ms, anchor_epoch, anchor_tz
    )
    event_cols = [
        "session_id", "ts_ms", "wall_time", "unix_s", "type", "subtype", "duration_ms",
        "steer_mode", "stop_btn", "estop_mode", "speed_mode", "fall_mode",
        "detail", "flags", "p0", "p1", "p2",
    ]
    hb_cols = [
        "session_id", "ts_ms", "wall_time", "unix_s", "connected", "sleeping", "charging",
        "screen_on", "joy_ok", "buttons_ok", "alarm_muted", "demo_active",
        "steer_mode", "stop_btn", "estop_mode", "speed_mode", "fall_mode",
        "batt_pct", "batt_mv", "temp_c", "rssi_avg", "rssi_min", "rtt_avg_ms",
        "rx_delivery_pct", "imu_peak_g", "imu_peak_dps", "loop_max_us",
    ]
    write_csv(out_dir / "events.csv", events, event_cols)
    write_csv(out_dir / "heartbeats.csv", heartbeats, hb_cols)
    summary = build_summary(events, heartbeats, skipped)
    (out_dir / "summary.md").write_text(summary)
    print(f"Saved {len(events)} events + {len(heartbeats)} heartbeats ({len(blob)} B) to {out_dir}")
    print("\n" + summary)
    return out_dir


def send_and_wait(
    ser: SerialLink,
    cmd: str,
    prefixes: Tuple[str, ...],
    timeout_s: float = 8.0,
    retry_s: float = 1.2,
) -> str:
    """Send a command and retry every `retry_s` until a matching response line arrives."""
    deadline = time.monotonic() + timeout_s
    next_send = 0.0
    seen: List[str] = []
    while time.monotonic() < deadline:
        now = time.monotonic()
        if now >= next_send:
            ser.write_line(cmd)
            next_send = now + retry_s
        line = ser.read_line(0.3)
        if not line:
            continue
        for p in prefixes:
            if line.startswith(p):
                return line
        if len(seen) < 6:
            seen.append(line)
    hint = (
        f" (saw serial lines: {seen!r})"
        if seen
        else " (no serial output at all — make sure StickS3 is powered on and out of program mode)"
    )
    sys.exit(f"Timed out waiting for {'/'.join(prefixes)} from M5StickS3{hint}")


def cmd_info(port: str) -> None:
    with SerialLink(port) as ser:
        print(send_and_wait(ser, "LOG INFO", ("LOGINFO ",)))


def cmd_sync(port: str) -> None:
    now_local = dt.datetime.now().astimezone()
    epoch_s = int(now_local.timestamp())
    tz_s = int(now_local.utcoffset().total_seconds()) if now_local.utcoffset() else 0
    with SerialLink(port) as ser:
        line = send_and_wait(ser, f"LOG SYNC {epoch_s} {tz_s}", ("LOGSYNC_",))
        print(f"{line} ({now_local.isoformat(timespec='seconds')})")


def cmd_pull(port: str, out_root: Path) -> None:
    now_local = dt.datetime.now().astimezone()
    pull_epoch = int(now_local.timestamp())
    pull_tz = int(now_local.utcoffset().total_seconds()) if now_local.utcoffset() else 0

    with SerialLink(port) as ser:
        begin_line = send_and_wait(
            ser, "LOG DUMP", ("LOGDUMP_BEGIN ", "LOGDUMP_ERR"), timeout_s=12.0, retry_s=6.0
        )
        if begin_line.startswith("LOGDUMP_ERR"):
            sys.exit(f"Device error: {begin_line}")
        meta = parse_kv(begin_line[len("LOGDUMP_BEGIN ") :])

        expected_bytes = int(meta.get("bytes", "0"))
        print(f"Downloading {expected_bytes} bytes from {port}...")
        buf = bytearray()
        end_meta: Optional[Dict[str, str]] = None
        idle_deadline = time.monotonic() + 10.0
        while time.monotonic() < idle_deadline:
            line = ser.read_line(1.0)
            if line is None:
                continue
            idle_deadline = time.monotonic() + 10.0
            if line.startswith("LD:"):
                buf.extend(base64.b64decode(line[3:]))
            elif line.startswith("LOGDUMP_END "):
                end_meta = parse_kv(line[len("LOGDUMP_END ") :])
                break
        if end_meta is None:
            sys.exit(f"Download interrupted after {len(buf)} / {expected_bytes} bytes.")

        got_crc = zlib.crc32(buf) & 0xFFFFFFFF
        want_crc = int(end_meta.get("crc32", "0"), 16)
        want_bytes = int(end_meta.get("bytes", "0"))
        if len(buf) != want_bytes or got_crc != want_crc:
            sys.exit(
                f"CRC/size mismatch! got {len(buf)} B (crc {got_crc:08x}), "
                f"expected {want_bytes} B (crc {want_crc:08x}). Flash was NOT cleared; retry pull."
            )

    stamp = now_local.strftime("%Y-%m-%d_%H%M%S")
    out_dir = out_root / stamp
    anchor_sid = int(meta["session"]) if "session" in meta else None
    anchor_up = int(meta["uptime"]) if "uptime" in meta else None
    dev_epoch = int(meta.get("epoch", "0"))
    use_epoch = dev_epoch if dev_epoch > 1700000000 else pull_epoch
    use_tz = int(meta.get("tz", "0")) if dev_epoch > 1700000000 else pull_tz
    save_decoded(out_dir, bytes(buf), anchor_sid, anchor_up, use_epoch, use_tz)
    print(f"Verified CRC32 ({got_crc:08x}). Flash untouched; run `make logs-clear` when ready to wipe.")


def cmd_clear(port: str, yes: bool) -> None:
    if not yes:
        ans = input("Erase all stored logs on the M5StickS3 flash? [y/N]: ").strip().lower()
        if ans != "y":
            print("Cancelled.")
            return
    with SerialLink(port) as ser:
        print(send_and_wait(ser, "LOG CLEAR", ("LOGCLEAR_",), timeout_s=12.0, retry_s=6.0))


def cmd_format(port: str, yes: bool) -> None:
    if not yes:
        ans = input("Format unmounted LittleFS partition on the M5StickS3? [y/N]: ").strip().lower()
        if ans != "y":
            print("Cancelled.")
            return
    with SerialLink(port) as ser:
        print(send_and_wait(ser, "LOG FORMAT", ("LOGFORMAT_",), timeout_s=20.0, retry_s=10.0))


def main() -> None:
    ap = argparse.ArgumentParser(description="Pull and decode M5StickS3 ski telemetry logs.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    for name in ("info", "sync"):
        p = sub.add_parser(name)
        p.add_argument("--port", default=None)

    p_pull = sub.add_parser("pull")
    p_pull.add_argument("--port", default=None)
    p_pull.add_argument("--out", default="logs")

    p_clear = sub.add_parser("clear")
    p_clear.add_argument("--port", default=None)
    p_clear.add_argument("--yes", action="store_true")

    p_fmt = sub.add_parser("format")
    p_fmt.add_argument("--port", default=None)
    p_fmt.add_argument("--yes", action="store_true")

    p_dec = sub.add_parser("decode")
    p_dec.add_argument("binfile")
    p_dec.add_argument("--out", default="logs/decoded")

    args = ap.parse_args()
    if args.cmd == "decode":
        blob = Path(args.binfile).read_bytes()
        save_decoded(Path(args.out), blob)
        return

    port = find_port(args.port)
    if args.cmd == "info":
        cmd_info(port)
    elif args.cmd == "sync":
        cmd_sync(port)
    elif args.cmd == "pull":
        cmd_pull(port, Path(args.out))
    elif args.cmd == "clear":
        cmd_clear(port, args.yes)
    elif args.cmd == "format":
        cmd_format(port, args.yes)


if __name__ == "__main__":
    main()
