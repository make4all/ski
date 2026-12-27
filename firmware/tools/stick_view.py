#!/usr/bin/env python3
"""Live joystick viewer for the guide: a big circle with the recent track of the stick inside it.

Reads the guide's USB serial `STICK ...` stream (50 Hz) and plots the shaped stick position the
firmware actually uses (sx, sy: +x right, +y up), with a fading trail of the last few seconds.

  python3 tools/stick_view.py                    # auto-detect port, live window
  python3 tools/stick_view.py --port /dev/cu.usbmodemXXXX
  python3 tools/stick_view.py --raw              # plot the raw int8 stick (x, y)/127 instead
  python3 tools/stick_view.py --trail 5          # seconds of trail (default 3)
  python3 tools/stick_view.py --demo             # synthetic stick, no hardware needed
  python3 tools/stick_view.py --demo --snapshot out.png   # render one frame headless and exit

Close the window or press Ctrl-C to quit. The viewer turns the stream on if it is off and turns it
back off when it exits (the stream is a toggle: a single `s` over serial).
"""

from __future__ import annotations

import argparse
import collections
import math
import re
import sys
import time
from pathlib import Path
from typing import Deque, NamedTuple, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

STICK_RE = re.compile(
    r"STICK t=(\d+) x=\s*(-?\d+) y=\s*(-?\d+) sx=([+-]?\d*\.?\d+) sy=([+-]?\d*\.?\d+) click=(\d) ok=(\d)"
    r"(?: blue=(\d) red=(\d) a=(\d) b=(\d))?"  # button fields: firmware built 2026-12-24 or later
)
def _cfg_const(name: str, default: float) -> float:
    """Read a float constant from ski_config.h so the tools never drift from the firmware."""
    hdr = Path(__file__).resolve().parent.parent / "libraries" / "SkiControl" / "src" / "ski_config.h"
    try:
        m = re.search(rf"constexpr\s+float\s+{name}\s*=\s*([0-9.]+)f?\s*;", hdr.read_text())
        return float(m.group(1)) if m else default
    except OSError:
        return default


DEADZONE = _cfg_const("kSteerDeadzone", 0.20)  # radius below this = centred / minimum |x| to steer
CROSS_Y_SPLIT = _cfg_const("kCrossYSplit", 0.75)  # |y| beyond this = speed push, below = y snaps to 0
CROSS_Y_HYST = _cfg_const("kCrossYHysteresis", 0.05)
CROSS_X_SPLIT = _cfg_const("kCrossXSplit", 0.25)  # |x| must reach this to count as a steer
CROSS_X_HYST = _cfg_const("kCrossXHysteresis", 0.05)


def _cfg_define(name: str, default: float) -> float:
    hdr = Path(__file__).resolve().parent.parent / "libraries" / "SkiControl" / "src" / "ski_config.h"
    try:
        m = re.search(rf"#define\s+{name}\s+([0-9.]+)", hdr.read_text())
        return float(m.group(1)) if m else default
    except OSError:
        return default


CROSS_AVG_MS = _cfg_define("SKI_CROSS_AVG_MS", 100.0)  # kCrossAvgMs: running-average time constant


class CrossFilter:
    """Mirror of PlanEngine::snapCross(): snaps raw (x, y) onto the cross axes FIRST (clearing
    immediately when raw radius < DEADZONE), then smooths the snapped vector with a time-based EMA."""

    def __init__(self, tau_ms: float = CROSS_AVG_MS) -> None:
        self.tau = tau_ms
        self.valid = False
        self.t = 0.0
        self.x = self.y = 0.0
        self.vertical = False
        self.horizontal = False
        self.action = "NONE"

    def step(self, t_s: float, x: float, y: float):
        if math.hypot(x, y) < DEADZONE:
            self.vertical = False
            self.horizontal = False
            self.x = self.y = 0.0
            self.t = t_s
            self.valid = True
            self.action = "NONE"
            return 0.0, 0.0

        self.vertical = (abs(y) > CROSS_Y_SPLIT - CROSS_Y_HYST) if self.vertical else (abs(y) > CROSS_Y_SPLIT)
        if self.vertical:
            self.horizontal = False
            sx, sy = 0.0, y
        else:
            self.horizontal = (abs(x) >= CROSS_X_SPLIT - CROSS_X_HYST) if self.horizontal else (abs(x) >= CROSS_X_SPLIT)
            sx, sy = (x if self.horizontal else 0.0), 0.0

        dt_ms = (t_s - self.t) * 1000.0
        if self.tau <= 0 or not self.valid or dt_ms > 500:
            self.x, self.y = sx, sy
        elif dt_ms > 0:
            a = 1.0 - math.exp(-dt_ms / self.tau)
            self.x += a * (sx - self.x)
            self.y += a * (sy - self.y)
        self.t = t_s
        self.valid = True

        y_fire = 0.5 * CROSS_Y_SPLIT
        if self.vertical and abs(self.y) >= y_fire:
            self.action = "FASTER" if self.y > 0 else "SLOWER"
            return 0.0, self.y
        out_x = self.x if abs(self.x) >= DEADZONE else 0.0
        self.action = ("LEFT" if out_x < 0 else "RIGHT") if out_x != 0.0 else "NONE"
        return out_x, 0.0


class Sample(NamedTuple):
    t: float  # seconds since the first sample
    x: float  # plotted stick x (shaped, or raw/127 with --raw)
    y: float
    click: bool
    ok: bool
    rx: float = 0.0  # raw int8 stick / 127 (always)
    ry: float = 0.0
    blue: bool = False
    red: bool = False
    a: bool = False  # front M5 button
    b: bool = False  # side button

    @property
    def any_button(self) -> bool:
        return self.click or self.blue or self.red or self.a or self.b

    def buttons(self) -> str:
        names = [n for n, v in (("CLICK", self.click), ("BLUE", self.blue), ("RED", self.red),
                                ("FRONT", self.a), ("SIDE", self.b)) if v]
        return "+".join(names)


class DemoSource:
    """Synthetic stick: figure-eight sweeps, a hard-left rail hold, then a flick right."""

    def __init__(self) -> None:
        self.t0 = time.monotonic()

    def poll(self) -> list[Sample]:
        t = time.monotonic() - self.t0
        out = []
        for k in range(1):
            tt = t + k * 0.02
            phase = tt % 12.0
            if phase < 6.0:
                x = 0.85 * math.sin(phase * 1.3)
                y = 0.6 * math.sin(phase * 2.6)
            elif phase < 9.0:
                x, y = -1.0, 0.1  # hard left against the rail
            else:
                x = 0.5 * math.sin((phase - 9.0) * 3.0) + 0.3
                y = 0.45
            out.append(Sample(tt, x, y, 6.0 < phase < 6.5, True, x, y))
        return out

    def close(self) -> None:
        pass


class SerialSource:
    def __init__(self, port: Optional[str], raw: bool) -> None:
        from pull_logs import SerialLink, find_port

        self.raw = raw
        self.port = find_port(port)
        self.link = SerialLink(self.port).__enter__()
        self.turned_on = False
        self.t0_ms: Optional[int] = None
        # If the stream is already running, leave it alone (sending `s` would turn it off).
        if not self._sees_stream(0.6):
            self.link.write_line("s")
            if not self._sees_stream(1.5):
                self.link.write_line("s")  # first `s` may have toggled it off
                self._sees_stream(1.5)
            self.turned_on = True

    def _sees_stream(self, seconds: float) -> bool:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            line = self.link.read_line(0.1)
            if line and STICK_RE.search(line):
                return True
        return False

    def poll(self) -> list[Sample]:
        out: list[Sample] = []
        for _ in range(60):
            line = self.link.read_line(0.002)
            if not line:
                break
            m = STICK_RE.search(line)
            if not m:
                continue
            t_ms = int(m.group(1))
            if self.t0_ms is None:
                self.t0_ms = t_ms
            rx, ry = int(m.group(2)) / 127.0, int(m.group(3)) / 127.0
            x, y = (rx, ry) if self.raw else (float(m.group(4)), float(m.group(5)))
            btn = [g == "1" for g in m.group(8, 9, 10, 11)] if m.group(8) is not None else [False] * 4
            out.append(Sample((t_ms - self.t0_ms) / 1000.0, x, y, m.group(6) == "1", m.group(7) == "1",
                              rx, ry, *btn))
        return out

    def close(self) -> None:
        try:
            if self.turned_on:
                self.link.write_line("s")
        finally:
            self.link.__exit__(None, None, None)


OUT_COLOR = "#C026D3"  # magenta = snapped output (what the engine acts on); blue/green = raw input


def snap_point(x: float, y: float):
    """Where the cross-snap layer puts the stick: steer -> (x, 0) on the x axis, speed push -> (0, y)
    on the y axis, centred -> (0, 0). Returns (sx, sy, action)."""
    if math.hypot(x, y) < DEADZONE:
        return 0.0, 0.0, "NONE"
    if abs(y) > CROSS_Y_SPLIT:
        return 0.0, y, "FASTER" if y > 0 else "SLOWER"
    if abs(x) < max(DEADZONE, CROSS_X_SPLIT):
        return 0.0, 0.0, "NONE"
    return x, 0.0, "LEFT" if x < 0 else "RIGHT"


def update_output(ax, trail, last) -> str:
    """Draw the snapped-and-averaged output trail and marker (magenta, hollow diamond), mirroring
    PlanEngine::snapCross() (cross-snap first, then running average)."""
    import numpy as np

    lc, dot = ax._out_lc, ax._out_dot
    action = "NONE"
    if len(trail) >= 2 and last is not None:
        filt = CrossFilter()
        pts = np.array([filt.step(q.t, q.x, q.y) for q in trail])
        ages = np.array([last.t - q.t for q in trail])
        segs = np.stack([pts[:-1], pts[1:]], axis=1)
        fade = np.clip(1.0 - ages[1:] / max(ages.max(), 1e-6), 0.0, 1.0)
        cols = np.zeros((len(segs), 4))
        cols[:, 0], cols[:, 1], cols[:, 2] = 0.753, 0.149, 0.827
        cols[:, 3] = 0.10 + 0.8 * fade
        lc.set_segments(segs)
        lc.set_color(cols)
        sx, sy = pts[-1]
        action = filt.action
        dot.set_offsets([[sx, sy]])
    elif last is not None:
        sx, sy, action = snap_point(last.x, last.y)
        dot.set_offsets([[sx, sy]])
    return action


def build_figure(trail_s: float, title: str):
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection
    from matplotlib.lines import Line2D
    from matplotlib.patches import Circle

    fig, ax = plt.subplots(figsize=(7.4, 7.9))
    fig.patch.set_facecolor("white")
    ax.set_aspect("equal")
    ax.set_xlim(-1.12, 1.12)
    ax.set_ylim(-1.12, 1.12)
    ax.set_xticks([])
    ax.set_yticks([])
    for sp in ax.spines.values():
        sp.set_visible(False)

    ax.add_patch(Circle((0, 0), 1.0, fc="#F8FAFC", ec="#0F172A", lw=2.6, zorder=1))
    ax.add_patch(Circle((0, 0), 0.5, fc="none", ec="#CBD5E1", lw=1.0, ls=":", zorder=2))
    ax.add_patch(Circle((0, 0), DEADZONE, fc="#E2E8F0", ec="#94A3B8", lw=1.0, ls="--", zorder=2))
    ax.plot([-1, 1], [0, 0], color="#CBD5E1", lw=1.0, zorder=2)
    ax.plot([0, 0], [-1, 1], color="#CBD5E1", lw=1.0, zorder=2)
    # Cross-snap zones: inside |y| <= CROSS_Y_SPLIT the stick is read on the x axis only (steering);
    # beyond +-CROSS_Y_SPLIT it is a speed push (up = FASTER, down = SLOWER) with x ignored.
    from matplotlib.patches import Wedge  # noqa: F401  (kept for clarity of zone drawing)
    import numpy as np
    xs = np.linspace(-1, 1, 200)
    rim = np.sqrt(np.clip(1 - xs**2, 0, None))
    ax.fill_between(xs, CROSS_Y_SPLIT, rim, where=rim > CROSS_Y_SPLIT, color="#DCFCE7", alpha=0.9, zorder=1.5)
    ax.fill_between(xs, -rim, -CROSS_Y_SPLIT, where=rim > CROSS_Y_SPLIT, color="#FEE2E2", alpha=0.9, zorder=1.5)
    for yy in (CROSS_Y_SPLIT, -CROSS_Y_SPLIT):
        ax.plot([-1, 1], [yy, yy], color="#94A3B8", lw=1.0, ls="--", zorder=2)
    ax.text(0, 0.89, "FASTER", ha="center", va="center", fontsize=10, fontweight="bold", color="#15803D", zorder=3)
    ax.text(0, -0.89, "SLOWER", ha="center", va="center", fontsize=10, fontweight="bold", color="#B91C1C", zorder=3)
    ax.text(-0.62, 0.05, "steer L", ha="center", va="bottom", fontsize=8, color="#64748B", zorder=3)
    ax.text(0.62, 0.05, "steer R", ha="center", va="bottom", fontsize=8, color="#64748B", zorder=3)
    ax.text(0.0, 1.06, "UP", ha="center", va="bottom", fontsize=9, color="#64748B")
    ax.text(-1.06, 0.0, "L", ha="right", va="center", fontsize=11, fontweight="bold", color="#64748B")
    ax.text(1.06, 0.0, "R", ha="left", va="center", fontsize=11, fontweight="bold", color="#64748B")

    lc = LineCollection([], linewidths=3.0, capstyle="round", zorder=4)
    ax.add_collection(lc)
    dot = ax.scatter([0], [0], s=230, c="#16A34A", edgecolor="white", linewidth=1.8, zorder=6)
    # Snapped output (what the engine acts on): magenta trail + hollow diamond, snapped onto the axes.
    ax._out_lc = LineCollection([], linewidths=2.6, capstyle="round", zorder=5)
    ax.add_collection(ax._out_lc)
    ax._out_dot = ax.scatter([0], [0], s=210, marker="D", facecolors="none", edgecolors=OUT_COLOR,
                             linewidths=2.8, zorder=7)
    ax.legend(handles=[
        Line2D([], [], marker="o", color="w", markerfacecolor="#16A34A", markersize=10, label="input (raw stick)"),
        Line2D([], [], marker="D", color="w", markerfacecolor="none", markeredgecolor=OUT_COLOR,
               markeredgewidth=2.4, markersize=9, label="output (snapped)")],
        loc="upper left", bbox_to_anchor=(0.0, 1.0), fontsize=8, frameon=False)
    readout = ax.text(0.0, -1.1, "", ha="center", va="top", fontsize=10, family="monospace",
                      color="#0F172A")
    ax.set_title(title, fontsize=12, fontweight="bold", color="#0F172A", pad=10)
    return plt, fig, ax, lc, dot, readout


def run(source, trail_s: float, snapshot: Optional[str], raw: bool) -> int:
    import numpy as np

    if snapshot:
        import matplotlib

        matplotlib.use("Agg")

    title = ("Guide joystick — " + ("raw int8 / 127" if raw else "shaped (what the firmware uses)")
             if not isinstance(source, DemoSource) else "Guide joystick — DEMO input")
    plt, fig, ax, lc, dot, readout = build_figure(trail_s, title)
    trail: Deque[Sample] = collections.deque()
    last: list[Optional[Sample]] = [None]

    def ingest() -> None:
        for s in source.poll():
            trail.append(s)
            last[0] = s
        if last[0] is not None:
            t_now = last[0].t
            while trail and t_now - trail[0].t > trail_s:
                trail.popleft()

    def draw(_frame=None):
        ingest()
        if len(trail) >= 2 and last[0] is not None:
            pts = np.array([[s.x, s.y] for s in trail])
            ages = np.array([last[0].t - s.t for s in trail])
            segs = np.stack([pts[:-1], pts[1:]], axis=1)
            fade = np.clip(1.0 - ages[1:] / trail_s, 0.0, 1.0)
            colors = np.zeros((len(segs), 4))
            colors[:, 0], colors[:, 1], colors[:, 2] = 0.15, 0.39, 0.92  # blue
            colors[:, 3] = 0.12 + 0.88 * fade
            lc.set_segments(segs)
            lc.set_color(colors)
        if last[0] is not None:
            x, y, click, ok = last[0].x, last[0].y, last[0].click, last[0].ok
            dot.set_offsets([[x, y]])
            dot.set_color("#DC2626" if click else ("#16A34A" if ok else "#F59E0B"))
            r = math.hypot(x, y)
            btns = last[0].buttons()
            flags = (f"  BTN: {btns}" if btns else "") + ("" if ok else "  JOY FAULT")
            act = update_output(ax, trail, last[0])
            sx, sy = (float(v) for v in ax._out_dot.get_offsets()[0])
            readout.set_text(f"in x={x:+.2f} y={y:+.2f} r={r:.2f}  ->  out x={sx:+.2f} y={sy:+.2f}  sends {act}{flags}")
        return lc, dot, readout

    if snapshot:
        t_end = time.monotonic() + 6.5
        while time.monotonic() < t_end:
            ingest()
            time.sleep(0.02)
        draw()
        fig.savefig(snapshot, dpi=140)
        print(f"Saved {snapshot}")
        source.close()
        return 0

    from matplotlib.animation import FuncAnimation

    anim = FuncAnimation(fig, draw, interval=20, blit=False, cache_frame_data=False)
    try:
        plt.show()
    finally:
        del anim
        source.close()
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", default=None, help="serial port (default: auto-detect)")
    ap.add_argument("--raw", action="store_true", help="plot raw int8 stick values instead of shaped")
    ap.add_argument("--trail", type=float, default=3.0, help="seconds of trail to show (default 3)")
    ap.add_argument("--demo", action="store_true", help="synthetic input, no hardware")
    ap.add_argument("--snapshot", metavar="PNG", help="render one frame to PNG and exit (headless)")
    args = ap.parse_args()

    source = DemoSource() if args.demo else SerialSource(args.port, args.raw)
    return run(source, max(0.5, args.trail), args.snapshot, args.raw)


if __name__ == "__main__":
    raise SystemExit(main())
