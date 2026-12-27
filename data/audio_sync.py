#!/usr/bin/env python3
"""Measure the time offset between two recordings of the same scene from their audio (cross-correlation).

  python3 data/audio_sync.py REFERENCE_CLIP OTHER_CLIP [--win 20] [--step 30]

Prints, for windows of REFERENCE_CLIP, where that audio appears in OTHER_CLIP:
    OTHER_t = REFERENCE_t + lag
Only windows whose correlation is clearly above the noise floor (about 0.04) are meaningful; if several of them
agree to a few ms, that is the offset. Audio is extracted by data/extract_audio.swift (no ffmpeg on the Mac).
"""
from __future__ import annotations

import argparse
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from scipy.signal import butter, fftconvolve, sosfiltfilt

HERE = Path(__file__).resolve().parent
SR = 16000


def audio(clip: Path) -> np.ndarray:
    tool = HERE / ".build" / "extract_audio"
    src = HERE / "extract_audio.swift"
    if not tool.exists() or tool.stat().st_mtime < src.stat().st_mtime:
        tool.parent.mkdir(exist_ok=True)
        subprocess.run(["swiftc", "-O", "-o", str(tool), str(src)], check=True)
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "a.f32"
        subprocess.run([str(tool), str(clip), str(out)], check=True, stdout=subprocess.DEVNULL)
        x = np.fromfile(out, dtype="<f4")
    return sosfiltfilt(butter(4, [300, 3500], btype="band", fs=SR, output="sos"), x)


def ncc(win: np.ndarray, sig: np.ndarray) -> np.ndarray:
    a = (win - win.mean()) / (win.std() + 1e-9)
    n = len(a)
    num = fftconvolve(sig, a[::-1], mode="valid")
    c1 = np.cumsum(np.insert(sig, 0, 0))
    c2 = np.cumsum(np.insert(sig ** 2, 0, 0))
    m = (c1[n:] - c1[:-n]) / n
    v = (c2[n:] - c2[:-n]) / n - m ** 2
    return num / (n * np.sqrt(np.maximum(v, 1e-12)))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("reference", type=Path)
    ap.add_argument("other", type=Path)
    ap.add_argument("--win", type=float, default=20.0)
    ap.add_argument("--step", type=float, default=30.0)
    ap.add_argument("--min-corr", type=float, default=0.10)
    a = ap.parse_args()
    r, o = audio(a.reference), audio(a.other)
    good = []
    t = 0.0
    while t + a.win <= len(r) / SR:
        c = ncc(r[int(t * SR):int((t + a.win) * SR)], o)
        i = int(np.argmax(c))
        lag = i / SR - t
        tag = "" if c[i] >= a.min_corr else "  (noise)"
        print(f"reference {t:6.1f}-{t + a.win:6.1f} s: other_t = ref_t + {lag:9.4f} s   corr {c[i]:.3f}{tag}")
        if c[i] >= a.min_corr:
            good.append(lag)
        t += a.step
    if good:
        print(f"\n{len(good)} windows above {a.min_corr}: median lag {np.median(good):.4f} s, spread {np.ptp(good) * 1000:.1f} ms")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
