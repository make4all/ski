#!/usr/bin/env python3
"""Guided joystick matching test for the cross-snap input layer.

The screen shows a target ring; you move the stick onto it and hold steady for 1 s, then return
to centre. Seven targets, shuffled each round:

  FULL LEFT / FULL RIGHT    stick on the rail (x = -1 / +1): must steer fully, must NOT tip into a
                            speed push when your thumb droops (that is the key thing to test)
  LITTLE LEFT / RIGHT       gentle steer, x about -/+0.5 (set with --little-x)
  CENTRE                    rest the stick: nothing may be sent
  UP (FASTER) / DOWN (SLOWER)  push past the speed split: must register as a speed push

For each trial it records what the firmware's cross-snap layer would DO with your held position
(steer left/right, FASTER, SLOWER, or nothing), whether that matches the target, how far x was
from the target, and how much margin you had to the steer/speed split line (y beyond the split
turns a steer into a speed push). Any button press (stick click, Blue, Red, front M5, side) during
a trial is flagged as accidental. Thresholds are read from libraries/SkiControl/src/ski_config.h.

  python3 tools/stick_cal.py                      # live, auto-detect port, 3 rounds
  python3 tools/stick_cal.py --rounds 5 --little-x 0.4
  python3 tools/stick_cal.py --sim --rounds 1     # simulated user, no hardware
  python3 tools/stick_cal.py --sim --headless     # same, no window (writes results.png)

Results go to firmware/logs/stick_cal/<timestamp>/ (samples.csv, trials.csv, summary.json, results.png).
Classification runs on the same running average of the stick as the firmware (kCrossAvgMs), but ignores the
split hysteresis, so it is slightly stricter than the firmware.

NOTE: run this with the guide linked to the skier OFF or the skier unpowered, or the stick
cues will buzz the skier while you practise.
"""

from __future__ import annotations

import argparse
import collections
import csv
import datetime as dt
import json
import math
import random
import statistics
import sys
import time
from pathlib import Path
from typing import Deque, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
from stick_view import CROSS_X_SPLIT, CROSS_Y_SPLIT, CrossFilter, DEADZONE, Sample, SerialSource, build_figure, snap_point, update_output  # noqa: E402

HOLD_S = 1.0  # steady time needed to record a trial
WINDOW_S = 0.5  # window for the steadiness test
MIN_R = DEADZONE + 0.1  # non-centre targets: must be pushed out at least this far to count
MAX_POS_STD = 0.05  # steadiness: std of x and of y over the window
MATCH_FRAC = 0.95  # fraction of held samples that must give the target's action
CENTER_R = 0.2  # return inside this between trials
CENTER_S = 0.3
RESULT_SHOW_S = 1.4
TRIAL_TIMEOUT_S = 25.0  # give up on a trial (and record it as missed)


def effective_signal(x: float, y: float) -> float:
    """Signed steering amount in [-1, 1] as PlanEngine::computeSteer() gives it after the cross-snap."""
    x = max(-1.0, min(1.0, x))
    y = max(-1.0, min(1.0, y))
    if classify(x, y) not in ("LEFT", "RIGHT"):
        return 0.0
    rad = min(1.0, abs(x))  # y is snapped to 0, so the radius is |x|
    r_mag = max(0.0, min(1.0, (rad - DEADZONE) / (1.0 - DEADZONE)))
    return math.copysign(r_mag, x)


def classify(x: float, y: float) -> str:
    """What the cross-snap layer does with this stick position: LEFT, RIGHT, FASTER, SLOWER or NONE."""
    if math.hypot(x, y) < DEADZONE:
        return "NONE"
    if abs(y) > CROSS_Y_SPLIT:
        return "FASTER" if y > 0 else "SLOWER"
    if abs(x) < max(DEADZONE, CROSS_X_SPLIT):
        return "NONE"
    return "LEFT" if x < 0 else "RIGHT"


def circ_mean_deg(angles: List[float]) -> float:  # kept for callers/tests of older results
    sx = sum(math.sin(math.radians(a)) for a in angles)
    cx = sum(math.cos(math.radians(a)) for a in angles)
    return math.degrees(math.atan2(sx, cx))


class Target:
    def __init__(self, name: str, x: float, y: float, expect: str, tol_x: float, hint: str) -> None:
        self.name = name
        self.x = x  # ideal stick position
        self.y = y
        self.expect = expect  # the action the firmware must produce here
        self.tol_x = tol_x  # allowed |mean x - target x| (steer targets)
        self.hint = hint
        self.ideal_signal = effective_signal(x, y)


def make_targets(little_x: float) -> List[Target]:
    speed_y = min(1.0, CROSS_Y_SPLIT + (1.0 - CROSS_Y_SPLIT) * 0.7)
    return [
        Target("FULL LEFT", -1.0, 0.0, "LEFT", 0.05, "rail, thumb level: must not droop into SLOWER"),
        Target("FULL RIGHT", 1.0, 0.0, "RIGHT", 0.05, "rail, thumb level: must not droop into SLOWER"),
        Target("LITTLE LEFT", -little_x, 0.0, "LEFT", 0.08, "gentle steer"),
        Target("LITTLE RIGHT", little_x, 0.0, "RIGHT", 0.08, "gentle steer"),
        Target("CENTRE", 0.0, 0.0, "NONE", 1.0, "rest: nothing sent"),
        Target("UP (FASTER)", 0.0, speed_y, "FASTER", 1.0, "push up past the line"),
        Target("DOWN (SLOWER)", 0.0, -speed_y, "SLOWER", 1.0, "push down past the line"),
    ]


class SimUser:
    """Simulated human for headless testing: drifts to the prompted target with some error."""

    def __init__(self, seed: int = 1) -> None:
        self.rng = random.Random(seed)
        self.t0 = time.monotonic()
        self.last = 0.0
        self.x = self.y = 0.0
        self.goal = (0.0, 0.0)
        self.offset = (0.0, 0.0)
        self.fumble_at: Optional[float] = None

    def set_target(self, target: Optional[Target]) -> None:
        if target is None:
            self.goal = (0.0, 0.0)
            return
        self.offset = (self.rng.gauss(0, 0.04), self.rng.gauss(0, 0.04))
        gx, gy = target.x, target.y
        if target.name.startswith("FULL"):
            gy = self.rng.uniform(-0.85, 0.25)  # thumb droop on the rails (sometimes too much)
        self.goal = (max(-1.0, min(1.0, gx + self.offset[0])), max(-1.0, min(1.0, gy + self.offset[1])))
        if self.rng.random() < 0.25:
            self.fumble_at = time.monotonic() + 0.9  # an accidental button press mid-trial

    def poll(self) -> List[Sample]:
        now = time.monotonic() - self.t0
        out: List[Sample] = []
        while self.last + 0.02 <= now:
            self.last += 0.02
            for _ in range(1):
                dx, dy = self.goal[0] - self.x, self.goal[1] - self.y
                dist = math.hypot(dx, dy)
                step = 0.02 * 3.2
                if dist > step:
                    self.x += dx / dist * step
                    self.y += dy / dist * step
                else:
                    self.x, self.y = self.goal
            jx, jy = self.rng.gauss(0, 0.006), self.rng.gauss(0, 0.006)
            press = self.fumble_at is not None and 0.0 <= time.monotonic() - self.fumble_at < 0.15
            if self.fumble_at is not None and time.monotonic() - self.fumble_at >= 0.15:
                self.fumble_at = None
            px = max(-1.0, min(1.0, self.x + jx))
            py = max(-1.0, min(1.0, self.y + jy))
            out.append(Sample(self.last, px, py, False, True, px, py, False, False, press, False))
        return out

    def close(self) -> None:
        pass


class Trial:
    def __init__(self, idx: int, round_no: int, target: Target) -> None:
        self.idx = idx
        self.round_no = round_no
        self.target = target
        self.samples: List[Sample] = []
        self.buttons: collections.Counter = collections.Counter()
        self.started = time.monotonic()
        self.result: Optional[dict] = None


def summarize(trial: Trial, held: List[Sample], missed: bool, filt: Optional[dict] = None) -> dict:
    tg = trial.target
    base = {
        "trial": trial.idx,
        "round": trial.round_no,
        "target": tg.name,
        "expected_action": tg.expect,
        "target_x": round(tg.x, 3),
        "target_y": round(tg.y, 3),
        "ideal_signal": round(tg.ideal_signal, 3),
        "missed": int(missed),
        "button_presses": "+".join(sorted(trial.buttons)) if trial.buttons else "",
    }
    blank = ["action", "action_match_pct", "x", "y", "radius", "x_error", "signal", "signal_error",
             "y_margin", "x_jitter", "y_jitter"]
    if missed or not held:
        return {**base, **{k: "" for k in blank}, "within_tolerance": 0}
    fpts = [filt.get(q.t, (*snap_point(q.x, q.y)[:2], classify(q.x, q.y))) if filt
            else (*snap_point(q.x, q.y)[:2], classify(q.x, q.y)) for q in held]
    acts = [act for _, _, act in fpts]
    match = sum(1 for a in acts if a == tg.expect) / len(acts)
    action = collections.Counter(acts).most_common(1)[0][0]
    mx = statistics.fmean(q.x for q in held)
    my = statistics.fmean(q.y for q in held)
    sig = statistics.fmean(
        math.copysign(max(0.0, min(1.0, (min(1.0, abs(fx)) - DEADZONE) / (1.0 - DEADZONE))), fx)
        if act in ("LEFT", "RIGHT") else 0.0
        for fx, _, act in fpts
    )
    if tg.expect in ("LEFT", "RIGHT"):
        margin = CROSS_Y_SPLIT - abs(my)  # raw vertical room before the steer crosses CROSS_Y_SPLIT
        in_tol = match >= MATCH_FRAC and abs(mx - tg.x) <= tg.tol_x
        x_err = mx - tg.x
    elif tg.expect in ("FASTER", "SLOWER"):
        margin = abs(my) - CROSS_Y_SPLIT  # how far past the line
        in_tol = match >= MATCH_FRAC
        x_err = mx
    else:
        margin = ""
        in_tol = match >= MATCH_FRAC
        x_err = mx
    return {
        **base,
        "action": action,
        "action_match_pct": round(100 * match),
        "x": round(mx, 3),
        "y": round(my, 3),
        "radius": round(statistics.fmean(math.hypot(q.x, q.y) for q in held), 3),
        "x_error": round(x_err, 3),
        "signal": round(sig, 3),
        "signal_error": round(sig - tg.ideal_signal, 3),
        "y_margin": round(margin, 3) if margin != "" else "",
        "x_jitter": round(statistics.pstdev(q.x for q in held), 3),
        "y_jitter": round(statistics.pstdev(q.y for q in held), 3),
        "within_tolerance": int(in_tol),
    }


class Session:
    WAIT_CENTER, ACTIVE, SHOW = "wait_center", "active", "show"

    def __init__(self, source, targets: List[Target], rounds: int, out_dir: Path, seed: Optional[int]) -> None:
        self.source = source
        rng = random.Random(seed)
        self.queue: List[tuple] = []
        for r in range(1, rounds + 1):
            order = targets[:]
            rng.shuffle(order)
            self.queue += [(r, t) for t in order]
        self.total = len(self.queue)
        self.out_dir = out_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        self.samples_f = (out_dir / "samples.csv").open("w", newline="")
        self.samples_w = csv.writer(self.samples_f)
        self.samples_w.writerow(["t_s", "phase", "trial", "target", "x", "y", "raw_x", "raw_y",
                                 "click", "blue", "red", "front", "side", "ok"])
        self.trials: List[dict] = []
        self.state = self.WAIT_CENTER
        self.cur: Optional[Trial] = None
        self.idx = 0
        self.center_since: Optional[float] = None
        self.window: Deque[Sample] = collections.deque()
        self.steady_since: Optional[float] = None
        self.show_until = 0.0
        self.last: Optional[Sample] = None
        self.cf = CrossFilter()  # same running average as the firmware's cross-snap
        self.fmap: dict = {}  # sample time -> averaged (x, y)
        self.stray_buttons = 0
        self.done = False
        self.message = "Return the stick to centre to start"
        if hasattr(source, "set_target"):
            source.set_target(None)

    @property
    def target(self) -> Optional[Target]:
        return self.cur.target if self.cur and self.state == self.ACTIVE else None

    def _log(self, s: Sample, phase: str) -> None:
        self.samples_w.writerow([
            f"{s.t:.3f}", phase, self.cur.idx if self.cur and phase == "trial" else "",
            self.cur.target.name if self.cur and phase == "trial" else "",
            f"{s.x:.4f}", f"{s.y:.4f}", f"{s.rx:.4f}", f"{s.ry:.4f}",
            int(s.click), int(s.blue), int(s.red), int(s.a), int(s.b), int(s.ok),
        ])

    def feed(self, s: Sample) -> None:
        self.last = s
        ox, oy = self.cf.step(s.t, s.x, s.y)
        self.fmap[s.t] = (ox, oy, self.cf.action)
        r = math.hypot(s.x, s.y)
        if self.done:
            return
        if self.state == self.WAIT_CENTER:
            self._log(s, "between")
            if s.any_button:
                self.stray_buttons += 1
            if r < CENTER_R:
                self.center_since = self.center_since if self.center_since is not None else s.t
                if s.t - self.center_since >= CENTER_S:
                    self._start_next(s)
            else:
                self.center_since = None
        elif self.state == self.ACTIVE:
            assert self.cur is not None
            self._log(s, "trial")
            self.cur.samples.append(s)
            for name, v in (("CLICK", s.click), ("BLUE", s.blue), ("RED", s.red),
                            ("FRONT", s.a), ("SIDE", s.b)):
                if v:
                    self.cur.buttons[name] += 1
            self.window.append(s)
            while self.window and s.t - self.window[0].t > WINDOW_S:
                self.window.popleft()
            if self._steady():
                self.steady_since = self.steady_since if self.steady_since is not None else s.t
                if s.t - self.steady_since >= HOLD_S:
                    held = [q for q in self.cur.samples if s.t - q.t <= HOLD_S]
                    self._finish(s, held, missed=False)
            else:
                self.steady_since = None
            if time.monotonic() - self.cur.started > TRIAL_TIMEOUT_S:
                self._finish(s, [], missed=True)
        elif self.state == self.SHOW:
            self._log(s, "between")
            if time.monotonic() >= self.show_until:
                if self.idx >= self.total:
                    self.done = True
                    self.message = "Done. Results saved."
                else:
                    self.state = self.WAIT_CENTER
                    self.center_since = None
                    self.message = "Return the stick to centre"
                    if hasattr(self.source, "set_target"):
                        self.source.set_target(None)

    def _steady(self) -> bool:
        if len(self.window) < 8 or self.window[-1].t - self.window[0].t < WINDOW_S * 0.9:
            return False
        if statistics.pstdev(q.x for q in self.window) > MAX_POS_STD:
            return False
        if statistics.pstdev(q.y for q in self.window) > MAX_POS_STD:
            return False
        r = statistics.fmean(math.hypot(q.x, q.y) for q in self.window)
        if self.cur is not None and self.cur.target.expect == "NONE":
            return r < CENTER_R  # resting stick
        return r >= MIN_R

    def _start_next(self, s: Sample) -> None:
        r, tg = self.queue[self.idx]
        self.idx += 1
        self.cur = Trial(self.idx, r, tg)
        self.state = self.ACTIVE
        self.window.clear()
        self.steady_since = None
        self.message = f"Trial {self.idx}/{self.total}: {tg.name} ({tg.hint}) — hold steady {HOLD_S:.0f} s"
        if hasattr(self.source, "set_target"):
            self.source.set_target(tg)

    def _finish(self, s: Sample, held: List[Sample], missed: bool) -> None:
        assert self.cur is not None
        row = summarize(self.cur, held, missed, self.fmap)
        self.cur.result = row
        self.trials.append(row)
        if missed:
            self.message = f"{self.cur.target.name}: MISSED (no steady position)"
        else:
            flag = f"   BUTTON: {row['button_presses']}" if row["button_presses"] else ""
            ok = "OK" if row["within_tolerance"] else "OFF"
            self.message = (f"{self.cur.target.name}: {ok}  sends {row['action']} "
                            f"({row['action_match_pct']}% match), x {row['x']:+.2f}{flag}")
        self.state = self.SHOW
        self.show_until = time.monotonic() + RESULT_SHOW_S

    def finish_files(self) -> dict:
        self.samples_f.close()
        fields = ["trial", "round", "target", "expected_action", "action", "action_match_pct",
                  "target_x", "target_y", "x", "y", "radius", "x_error", "ideal_signal", "signal",
                  "signal_error", "y_margin", "x_jitter", "y_jitter", "within_tolerance", "missed",
                  "button_presses"]
        with (self.out_dir / "trials.csv").open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(self.trials)
        return self.report()

    def report(self) -> dict:
        by: dict = {}
        for row in self.trials:
            by.setdefault(row["target"], []).append(row)
        out = {"split": CROSS_Y_SPLIT, "deadzone": DEADZONE,
               "stray_button_samples_between_trials": self.stray_buttons, "targets": {}}
        for name, rows in by.items():
            ok = [r for r in rows if not r["missed"]]
            xe = [r["x_error"] for r in ok]
            sg = [r["signal_error"] for r in ok]
            mg = [r["y_margin"] for r in ok if r["y_margin"] != ""]
            out["targets"][name] = {
                "trials": len(rows),
                "missed": len(rows) - len(ok),
                "action_correct": sum(1 for r in ok if r["action"] == r["expected_action"]),
                "mean_x_error": round(statistics.fmean(xe), 3) if xe else None,
                "worst_abs_x_error": round(max(abs(e) for e in xe), 3) if xe else None,
                "mean_signal_error": round(statistics.fmean(sg), 3) if sg else None,
                "min_y_margin": round(min(mg), 3) if mg else None,
                "mean_radius": round(statistics.fmean(r["radius"] for r in ok), 2) if ok else None,
                "within_tolerance": sum(r["within_tolerance"] for r in ok),
                "button_trials": sum(1 for r in rows if r["button_presses"]),
            }
        return out


def print_report(rep: dict, out_dir: Path) -> None:
    print("\n=== STICK MATCHING TEST (cross-snap: split %.2f, deadzone %.2f) ===" % (rep["split"], rep["deadzone"]))
    print(f"{'target':14s} {'n':>2s} {'miss':>4s} {'action ok':>9s} {'x err avg':>9s} {'|x err| max':>11s} "
          f"{'min y margin':>12s} {'in tol':>6s} {'btn':>3s}")
    for name, st in rep["targets"].items():
        def f(v, fmt):
            return "-" if v is None else format(v, fmt)
        n_ok = st["trials"] - st["missed"]
        print(f"{name:14s} {st['trials']:>2d} {st['missed']:>4d} {st['action_correct']:>6d}/{n_ok:<2d} "
              f"{f(st['mean_x_error'], '+9.3f')} {f(st['worst_abs_x_error'], '11.3f')} "
              f"{f(st['min_y_margin'], '+12.3f')} {st['within_tolerance']:>3d}/{n_ok:<2d} {st['button_trials']:>3d}")
    print("y margin: steer targets = room left before |y| tips into a speed push (negative = it tipped);")
    print("          speed targets = how far past the split line you pushed.")
    print(f"Button samples while returning to centre: {rep['stray_button_samples_between_trials']}")
    print(f"Saved to {out_dir}")


def save_results_png(session: Session, targets: List[Target], out_png: Path) -> None:
    import matplotlib.pyplot as plt
    from matplotlib.patches import Circle

    fig, ax = plt.subplots(figsize=(7.2, 7.2))
    ax.set_aspect("equal")
    ax.set_xlim(-1.15, 1.15)
    ax.set_ylim(-1.15, 1.15)
    ax.axis("off")
    ax.add_patch(Circle((0, 0), 1.0, fc="#F8FAFC", ec="#0F172A", lw=2.4))
    ax.add_patch(Circle((0, 0), DEADZONE, fc="#E2E8F0", ec="#94A3B8", ls="--", lw=1))
    ax.axhline(CROSS_Y_SPLIT, color="#94A3B8", ls="--", lw=1)
    ax.axhline(-CROSS_Y_SPLIT, color="#94A3B8", ls="--", lw=1)
    palette = ["#7C3AED", "#EA580C", "#2563EB", "#DB2777", "#0F766E", "#16A34A", "#DC2626"]
    colors = {t.name: palette[i % len(palette)] for i, t in enumerate(targets)}
    for t in targets:
        ax.scatter([t.x], [t.y], s=260, facecolors="none", edgecolors=colors[t.name], linewidths=2.2)
        dy = -0.12 if t.y < -0.5 else 0.12  # label above the ring (below it for the bottom target)
        ax.text(t.x, t.y + dy, t.name, ha="center", va="center", fontsize=8, color=colors[t.name])
    for row in session.trials:
        if row["missed"]:
            continue
        ax.scatter([row["x"]], [row["y"]], s=46, color=colors[row["target"]], edgecolor="white", zorder=5,
                   marker="X" if row["button_presses"] else ("o" if row["within_tolerance"] else "s"))
    ax.set_title("Stick matching test: rings = targets, dots = held positions (square = off target, X = button pressed)",
                 fontsize=10)
    fig.savefig(out_png, dpi=140, bbox_inches="tight")
    plt.close(fig)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", default=None)
    ap.add_argument("--rounds", type=int, default=3, help="rounds of all 7 targets (default 3)")
    ap.add_argument("--little-x", type=float, default=0.5, help="stick x for 'a little' left/right (default 0.5)")
    ap.add_argument("--out", default=None, help="output folder (default firmware/logs/stick_cal/<stamp>)")
    ap.add_argument("--seed", type=int, default=None, help="shuffle seed")
    ap.add_argument("--sim", action="store_true", help="simulated user, no hardware")
    ap.add_argument("--headless", action="store_true", help="no window (with --sim)")
    args = ap.parse_args()

    targets = make_targets(args.little_x)
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    out_dir = Path(args.out) if args.out else Path(__file__).resolve().parent.parent / "logs" / "stick_cal" / stamp
    source = SimUser() if args.sim else SerialSource(args.port, raw=False)
    session = Session(source, targets, max(1, args.rounds), out_dir, args.seed)

    if args.headless:
        import matplotlib
        matplotlib.use("Agg")
        t_end = time.monotonic() + 600
        while not session.done and time.monotonic() < t_end:
            for s in source.poll():
                session.feed(s)
            time.sleep(0.01)
    else:
        import numpy as np
        from matplotlib.animation import FuncAnimation
        from matplotlib.patches import Circle

        plt, fig, ax, lc, dot, readout = build_figure(3.0, "Stick matching test")
        prompt = ax.text(0.0, 1.2, "", ha="center", va="bottom", fontsize=13, fontweight="bold",
                         color="#0F172A")
        ring = Circle((0, 0), 0.07, fc="none", ec="#DC2626", lw=3.2, zorder=7, visible=False)
        ray = ax.plot([], [], color="#DC2626", lw=2, ls="--", zorder=3)[0]
        ax.add_patch(ring)
        ax.set_ylim(-1.18, 1.3)
        trail: Deque[Sample] = collections.deque()

        def update(_f=None):
            for s in source.poll():
                session.feed(s)
                trail.append(s)
                while trail and s.t - trail[0].t > 3.0:
                    trail.popleft()
            tg = session.target
            ring.set_visible(tg is not None)
            if tg is not None:
                ring.center = (tg.x, tg.y)
                ray.set_data([0, tg.x], [0, tg.y])
            else:
                ray.set_data([], [])
            prompt.set_text(session.message)
            if session.last is not None:
                s = session.last
                dot.set_offsets([[s.x, s.y]])
                held = session.steady_since is not None and session.state == session.ACTIVE
                dot.set_color("#DC2626" if s.any_button else ("#16A34A" if held else "#F59E0B"))
                btns = s.buttons()
                readout.set_text(f"x={s.x:+.2f} y={s.y:+.2f}  sends {classify(s.x, s.y)}  steer={effective_signal(s.x, s.y):+.2f}"
                                 + (f"   BUTTON: {btns}" if btns else ""))
            if len(trail) >= 2:
                pts = np.array([[q.x, q.y] for q in trail])
                segs = np.stack([pts[:-1], pts[1:]], axis=1)
                fade = np.clip(1.0 - (trail[-1].t - np.array([q.t for q in trail])[1:]) / 3.0, 0, 1)
                cols = np.zeros((len(segs), 4))
                cols[:, 0], cols[:, 1], cols[:, 2], cols[:, 3] = 0.15, 0.39, 0.92, 0.12 + 0.88 * fade
                lc.set_segments(segs)
                lc.set_color(cols)
            if session.last is not None:
                update_output(ax, trail, session.last)
            if session.done:
                anim.event_source.stop()
            return lc, dot

        anim = FuncAnimation(fig, update, interval=20, blit=False, cache_frame_data=False)
        plt.show()
        del anim

    rep = session.finish_files()
    (out_dir / "summary.json").write_text(json.dumps(rep, indent=2))
    save_results_png(session, targets, out_dir / "results.png")
    print_report(rep, out_dir)
    source.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
