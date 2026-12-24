#!/usr/bin/env python3
"""Post-session battery, sleep, IMU, and fall/reboot analysis for Ski Guide logs.

Reads `heartbeats.csv` and `events.csv` produced by `firmware/tools/pull_logs.py`
and prints a diagnostic report covering:
  1. Per-session battery trajectories, charging/screen/sleep breakdowns, and unplugged drain rate.
  2. Idle-gap histograms and auto-sleep runtime simulations.
  3. Sleep/wake and sleep-prompt event diagnostics.
  4. Active-vs-idle IMU motion percentiles (for tuning moving-only fall detection).
  5. Fall alarm and skier-reboot event correlations.

Usage:
  python3 data/analyze_battery.py [LOG_DIR] [--session ID] [--min-hb N]

If LOG_DIR is omitted, the newest folder containing `heartbeats.csv` under
`firmware/logs/` or `December-26 data/` is selected automatically.
"""

from __future__ import annotations

import argparse
import collections
import csv
from pathlib import Path
import sys

INPUT_EVENT_TYPES = {"STEER", "SPEED", "STOP", "ESTOP", "CHECK", "CONFIG"}
CMD_EVENT_TYPES = {"STEER", "SPEED", "STOP", "ESTOP"}


def find_latest_log_dir(repo_root: Path) -> Path | None:
    candidates: list[Path] = []
    for base in (repo_root / "data", repo_root / "firmware" / "logs", repo_root / "December-26 data"):
        if not base.is_dir():
            continue
        for child in base.iterdir():
            if not child.is_dir():
                continue
            if (child / "heartbeats.csv").is_file() and (child / "events.csv").is_file():
                candidates.append(child)
            for grand in child.iterdir():
                if grand.is_dir() and (grand / "heartbeats.csv").is_file() and (grand / "events.csv").is_file():
                    candidates.append(grand)
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.name)


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, int(len(s) * p)))
    return s[idx]


def load_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _parse_opt_int(val: str | None) -> int | None:
    if val is None:
        return None
    s = val.strip()
    return int(s) if s else None


def _measured_unplugged_drain_rate(rows: list[dict[str, str]]) -> float | None:
    if not rows or any(r.get("charging") == "1" for r in rows):
        return None
    valid = [(int(r["ts_ms"]) / 60000.0, bp) for r in rows if (bp := _parse_opt_int(r.get("batt_pct"))) is not None]
    if len(valid) < 2:
        return None
    t0_m, b0 = valid[0]
    t1_m, b1 = valid[-1]
    dur_m = t1_m - t0_m
    if dur_m >= 5.0 and b0 > b1:
        return (b0 - b1) / dur_m
    return None


def analyze_battery_sessions(
    hbs_by_session: dict[str, list[dict[str, str]]],
    session_ids: list[str],
) -> None:
    print("=== 1. BATTERY & POWER TRAJECTORIES ===")
    for sid in session_ids:
        rows = hbs_by_session.get(sid, [])
        if not rows:
            continue
        n = len(rows)
        t0_m = int(rows[0]["ts_ms"]) / 60000.0
        t1_m = int(rows[-1]["ts_ms"]) / 60000.0
        dur_m = max(0.0, t1_m - t0_m)
        chg = sum(1 for r in rows if r["charging"] == "1")
        scr = sum(1 for r in rows if r["screen_on"] == "1")
        slp = sum(1 for r in rows if r["sleeping"] == "1")
        max_temp = max(float(r["temp_c"]) for r in rows)

        valid_batt = [
            (r, bp)
            for r in rows
            if (bp := _parse_opt_int(r.get("batt_pct"))) is not None
        ]
        if valid_batt:
            r_first, b0 = valid_batt[0]
            r_last, b1 = valid_batt[-1]
            batt_summary = f"batt={b0}%({r_first['batt_mv']}mV)->{b1}%({r_last['batt_mv']}mV)"
        else:
            batt_summary = "batt=unknown"

        drain_note = ""
        rate = _measured_unplugged_drain_rate(rows)
        if rate is not None and rate > 0:
            proj_min = 100.0 / rate
            drain_note = f" | unplugged drain={rate:.2f}%/min (~{proj_min:.0f} min full)"

        print(
            f"\nSession {sid}: {t0_m:.1f}->{t1_m:.1f} min ({dur_m:.1f} min, n={n} HBs) | "
            f"{batt_summary} | chg={chg}/{n} scr={scr}/{n} slp={slp}/{n} | "
            f"max_temp={max_temp:.1f}C{drain_note}"
        )
        step = max(1, n // 10)
        for i in range(0, n, step):
            r = rows[i]
            bp = _parse_opt_int(r.get("batt_pct"))
            bp_str = f"{bp:3d}%" if bp is not None else "  -%"
            print(
                f"  t={int(r['ts_ms'])/60000.0:6.1f}m  batt={bp_str} "
                f"{r['batt_mv']:>4}mV  chg={r['charging']}  scr={r['screen_on']}  "
                f"slp={r['sleeping']}  link={r['connected']}  temp={r['temp_c']}C"
            )


def analyze_idle_and_autosleep(
    evs_by_session: dict[str, list[dict[str, str]]],
    hbs_by_session: dict[str, list[dict[str, str]]],
    session_ids: list[str],
) -> None:
    print("\n=== 2. IDLE-GAP DISTRIBUTION & AUTO-SLEEP SIMULATION ===")
    buckets = [(0, 10), (10, 30), (30, 60), (60, 120), (120, 300), (300, 100000)]
    for sid in session_ids:
        se = evs_by_session.get(sid, [])
        rows = hbs_by_session.get(sid, [])
        if not rows:
            continue
        total_ms = max(1, int(rows[-1]["ts_ms"]) - int(rows[0]["ts_ms"]))
        inp = sorted(int(e["ts_ms"]) for e in se if e["type"] in INPUT_EVENT_TYPES)
        if len(inp) < 2:
            continue
        gaps_s = [(inp[i + 1] - inp[i]) / 1000.0 for i in range(len(inp) - 1)]
        print(f"\nSession {sid} ({total_ms/60000.0:.1f} min, {len(inp)} input events):")
        for lo, hi in buckets:
            g = [x for x in gaps_s if lo <= x < hi]
            label = f"{lo:3d}-{hi:3d}s" if hi < 10000 else f"  >={lo:3d}s"
            print(f"  Gap {label}: count={len(g):4d}, total={sum(g)/60.0:5.1f} min")

        # Simulate auto-sleep savings using session's measured unplugged awake drain when available
        # (falling back to 1.5%/min on USB-powered sessions) vs Wi-Fi-stopped (~0.22%/min) and Light Sleep (~0.12%/min).
        measured_rate = _measured_unplugged_drain_rate(rows)
        awake_rate = measured_rate if (measured_rate is not None and measured_rate > 0.3) else 1.5
        rate_src = "measured" if measured_rate is not None and measured_rate > 0.3 else "nominal"
        print(
            f"  Auto-sleep simulation ({rate_src} ~{awake_rate:.2f}%/min awake -> ~0.22% wifi-off / ~0.12% light-sleep; "
            f"fw defaults: 120s connected / 180s disconnected):"
        )
        for timeout_s in (30, 45, 60, 90, 120, 180):
            t_ms = timeout_s * 1000
            sleep_ms = 0
            wakes = 0
            for i in range(len(inp) - 1):
                gap = inp[i + 1] - inp[i]
                if gap > t_ms:
                    sleep_ms += gap - t_ms
                    wakes += 1
            sleep_frac = min(1.0, sleep_ms / total_ms)
            awake_frac = 1.0 - sleep_frac
            hrs_wifi = (100.0 / (awake_rate * awake_frac + 0.22 * sleep_frac)) / 60.0
            hrs_light = (100.0 / (awake_rate * awake_frac + 0.12 * sleep_frac)) / 60.0
            print(
                f"    Timeout {timeout_s:3d}s: asleep {sleep_ms/60000.0:5.1f}m ({sleep_frac*100:4.1f}%), "
                f"wakes={wakes:3d}, est runtime: {hrs_wifi:.1f}h (wifi-off) / {hrs_light:.1f}h (light-sleep)"
            )


def analyze_sleep_events(evs: list[dict[str, str]], session_ids: list[str]) -> None:
    print("\n=== 3. SLEEP & PROMPT DIAGNOSTICS ===")
    keep = set(session_ids)
    sp = [e for e in evs if e["session_id"] in keep and e["type"] == "SLEEP"]
    if not sp:
        print("  No SLEEP events recorded.")
        return
    counts = collections.Counter((e["session_id"], e["subtype"]) for e in sp)
    for (sid, sub), cnt in sorted(counts.items()):
        print(f"  Session {sid:>2}  {sub:<14}  count={cnt}")
    transitions = [e for e in sp if e["subtype"] in ("SLEEP_GUIDE", "WAKE_GUIDE", "SLEEP_SKIER", "WAKE_SKIER")]
    if transitions:
        print("  Sleep/wake transitions:")
        for e in transitions[:20]:
            print(
                f"    S{e['session_id']} t={int(e['ts_ms'])/1000.0:8.2f}s  "
                f"{e['subtype']:<12} dur={e['duration_ms'] or '-':>5}ms  {e['detail']}"
            )


def analyze_imu_motion(
    evs_by_session: dict[str, list[dict[str, str]]],
    hbs_by_session: dict[str, list[dict[str, str]]],
    session_ids: list[str],
) -> None:
    print("\n=== 4. ACTIVE VS IDLE IMU MOTION (5 s HEARTBEAT PEAKS) ===")
    for sid in session_ids:
        rows = hbs_by_session.get(sid, [])
        if not rows:
            continue
        se = evs_by_session.get(sid, [])
        cmds = sorted(int(e["ts_ms"]) for e in se if e["type"] in CMD_EVENT_TYPES)
        if not cmds:
            continue

        active_g: list[float] = []
        idle_g: list[float] = []
        active_d: list[float] = []
        idle_d: list[float] = []
        skipped_zero = 0
        ci = 0
        for r in rows:
            g = float(r["imu_peak_g"])
            d = float(r["imu_peak_dps"])
            # Exclude heartbeats where IMU polling was disabled (sleeping=1 or >=90% flash cutoff -> 0.0g, 0 dps)
            if r.get("sleeping") == "1" or (g == 0.0 and d == 0.0):
                skipped_zero += 1
                continue
            t = int(r["ts_ms"])
            while ci + 1 < len(cmds) and cmds[ci + 1] <= t:
                ci += 1
            near = abs(cmds[ci] - t) <= 10000 or (ci + 1 < len(cmds) and abs(cmds[ci + 1] - t) <= 10000)
            if near:
                active_g.append(g)
                active_d.append(d)
            else:
                idle_g.append(g)
                idle_d.append(d)

        skip_note = f" (excluded {skipped_zero} sleeping/90%-cutoff HBs)" if skipped_zero else ""
        print(f"\nSession {sid}{skip_note}:")
        print(
            f"  Active (<=10s of cmd, n={len(active_g):4d}): "
            f"g p25={percentile(active_g, 0.25):.2f} p50={percentile(active_g, 0.50):.2f} p75={percentile(active_g, 0.75):.2f} | "
            f"dps p25={percentile(active_d, 0.25):4.0f} p50={percentile(active_d, 0.50):4.0f} p75={percentile(active_d, 0.75):4.0f}"
        )
        print(
            f"  Idle   ( >10s of cmd, n={len(idle_g):4d}): "
            f"g p25={percentile(idle_g, 0.25):.2f} p50={percentile(idle_g, 0.50):.2f} p75={percentile(idle_g, 0.75):.2f} | "
            f"dps p25={percentile(idle_d, 0.25):4.0f} p50={percentile(idle_d, 0.50):4.0f} p75={percentile(idle_d, 0.75):4.0f}"
        )


def analyze_falls_and_reboots(
    evs_by_session: dict[str, list[dict[str, str]]],
    hbs_by_session: dict[str, list[dict[str, str]]],
    session_ids: list[str],
) -> None:
    print("\n=== 5. FALL ALARMS & SKIER REBOOT CORRELATIONS ===")
    for sid in session_ids:
        se = evs_by_session.get(sid, [])
        rows = hbs_by_session.get(sid, [])
        falls = [e for e in se if e["subtype"] == "FALL_START"]
        reboots = [e for e in se if e["subtype"] == "SKIER_REBOOT"]
        if not falls and not reboots:
            continue

        print(f"\nSession {sid}: {len(falls)} FALL_START, {len(reboots)} SKIER_REBOOT")
        if falls and rows:
            cmds = sorted(int(e["ts_ms"]) for e in se if e["type"] in CMD_EVENT_TYPES)
            conn_cnt = 0
            since_cmd: list[float] = []
            for f_ev in falls:
                t = int(f_ev["ts_ms"])
                hb = min(rows, key=lambda r: abs(int(r["ts_ms"]) - t))
                if hb["connected"] == "1":
                    conn_cnt += 1
                prior = [c for c in cmds if c <= t]
                if prior:
                    since_cmd.append((t - prior[-1]) / 1000.0)
            within10 = sum(1 for x in since_cmd if x <= 10.0)
            within20 = sum(1 for x in since_cmd if x <= 20.0)
            over30 = sum(1 for x in since_cmd if x > 30.0)
            print(
                f"  FALL_START connected: {conn_cnt}/{len(falls)} | "
                f"time since last cmd: <=10s:{within10}, <=20s:{within20}, >30s:{over30}"
            )

        for rb in reboots:
            t = int(rb["ts_ms"])
            print(f"  SKIER_REBOOT at t={t/1000.0:.2f}s ({rb['detail']}):")
            for x in se:
                xt = int(x["ts_ms"])
                if t - 6000 <= xt <= t + 2000:
                    print(f"    {xt - t:+6d}ms  {x['type']:<6} {x['subtype']:<16} {x['duration_ms']:>5}  {x['detail']}")


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("log_dir", nargs="?", help="Directory containing heartbeats.csv and events.csv")
    parser.add_argument("--session", help="Analyze only a single session_id")
    parser.add_argument("--min-hb", type=int, default=5, help="Skip tiny boot sessions with fewer than N heartbeats (default: 5)")
    args = parser.parse_args()

    log_dir = Path(args.log_dir) if args.log_dir else find_latest_log_dir(repo_root)
    if log_dir is None or not (log_dir / "heartbeats.csv").is_file() or not (log_dir / "events.csv").is_file():
        print("Error: could not find heartbeats.csv and events.csv. Pass a log directory path.", file=sys.stderr)
        return 1

    print(f"Analyzing log directory: {log_dir}\n")
    hbs = load_csv(log_dir / "heartbeats.csv")
    evs = load_csv(log_dir / "events.csv")

    hbs_by_session: dict[str, list[dict[str, str]]] = collections.defaultdict(list)
    for r in hbs:
        hbs_by_session[r["session_id"]].append(r)

    evs_by_session: dict[str, list[dict[str, str]]] = collections.defaultdict(list)
    for e in evs:
        evs_by_session[e["session_id"]].append(e)

    if args.session:
        session_ids = [args.session]
    else:
        session_ids = sorted(
            (sid for sid, rows in hbs_by_session.items() if len(rows) >= args.min_hb),
            key=lambda s: int(s) if s.isdigit() else 0,
        )

    if not session_ids:
        print(f"No sessions found with >= {args.min_hb} heartbeats.")
        return 0

    analyze_battery_sessions(hbs_by_session, session_ids)
    analyze_idle_and_autosleep(evs_by_session, hbs_by_session, session_ids)
    analyze_sleep_events(evs, session_ids)
    analyze_imu_motion(evs_by_session, hbs_by_session, session_ids)
    analyze_falls_and_reboots(evs_by_session, hbs_by_session, session_ids)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
