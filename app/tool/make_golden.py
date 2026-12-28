#!/usr/bin/env python3
"""Make the reference files for test/parity_test.dart from firmware/tools/pull_logs.py.

Run after changing the log format:  python3 app/tool/make_golden.py
"""
import random
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "firmware" / "tools"))
import pull_logs as pl  # noqa: E402

rng = random.Random(20261228)
s32 = lambda: rng.randint(-(2**31), 2**31 - 1)
out = bytearray()


def rec(t, flags, sid, aux, ts, p0=0, p1=0, p2=0):
    out.extend(struct.pack(pl.RECORD_FMT, 0x53, 1, t, flags, sid, aux, ts, p0, p1, p2))


MODES = 6 | (2 << 3) | (1 << 5) | (2 << 7) | (1 << 10)
for sid in (81, 82, 83, 84):
    rec(1, rng.choice([1, 3, 9, 42]), sid, MODES, 120, 1798500000 if sid == 82 else 0, rng.randint(0, 15), 20261226)
    if sid in (83, 84):
        rec(2, 0, sid, 0, 5000, 1798501234, -25200, 0)
    ts = 6000
    for i in range(400):
        ts += rng.randint(1, 9000)
        if sid == 84 and i == 200:  # second sync, with milliseconds
            rec(2, 0, sid, 0, ts, 1798501234 + ts // 1000, -25200, 437)
        t = rng.choice([3, 4, 4, 4, 5, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 14, 14, 14])
        aux = MODES if rng.random() < 0.7 else rng.randint(0, 0x1FFF)
        if t == 14:
            p = [rng.randint(0, 2**32 - 1) for _ in range(3)]
            rec(t, rng.randint(0, 255), sid, aux, ts, *[v - 2**32 if v >= 2**31 else v for v in p])
        elif t == 4:
            pack = lambda a, b: struct.unpack("<i", struct.pack("<hh", a, b))[0]
            rec(t, rng.randint(0, 7), sid, aux, ts, rng.randint(1, 4000),
                pack(rng.randint(0, 1000), rng.randint(0, 1000)),
                pack(rng.randint(-1000, 1000), rng.randint(-1000, 1000)))
        else:
            flags = rng.randint(0, 12) if t in (3, 9, 10, 11, 12, 13) else rng.randint(0, 255)
            p1 = rng.randint(-50, 9000)
            if t == 10 and flags == 10 and p1 % 2:
                p1 %= 7  # a real reason
            rec(t, flags, sid, aux, ts, rng.randint(-50, 9000), p1, rng.randint(-50, 90000))
    out.extend(bytes(rng.randint(1, 82) for _ in range(rng.randint(1, 30))))  # damage

d = ROOT / "app" / "test" / "golden"
pl.save_decoded(d, bytes(out))
