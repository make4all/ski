#!/usr/bin/env python3
"""Build a self-contained web page for checking, by eye, how well the guide log lines up with a video.

For every logged press (stick deflection, FASTER/SLOWER paddle, STOP button, E-Stop) the page jumps to the
video moment where the LOG says the press began, with the video time and guide time burned in over the
picture. You step frame by frame, press S where you actually SEE the press start (E for the end), and the
page tells you how far off the log is, and whether that error is a constant offset or a drift over the clip.

There is NO motor simulation. The side panel only shows what the log says was pressed, a small stick
circle, and a stick figure with a red dot where the cue would be felt (steady for the whole press; the
real pulse pattern is not shown).

  python3 data/timing_review.py LOG_DIR --video CLIP.mp4 --t0-ts-ms 7994000 [--session 83]
  python3 data/timing_review.py LOG_DIR --video CLIP.mp4 --auto          # t0 from the existing rules

LOG_DIR needs events.csv (raw log decode, ts_ms is enough). --t0-ts-ms is the guide ts_ms that is video
time 0 (see docs/logging-and-video-alignment.md, table in 2.3). Prefer a small H.264 proxy for GoPro
(the .LRV next to each .MP4): browsers cannot play GoPro 4K HEVC smoothly. Open the page in Safari or
Chrome from the same folder structure (the video is referenced by relative path).
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

HERE = Path(__file__).resolve().parent


def parse_kv(detail: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for tok in (detail or "").split():
        if "=" in tok:
            k, v = tok.split("=", 1)
            out[k] = v
    return out


def load_events(events_csv: Path, session: Optional[str]) -> List[Dict[str, Any]]:
    """One review row per press. ts is the logged start; end_ms is the end of the PHYSICAL press when the log
    has it (paddle hold_ms) or the end of the stick deflection; E-Stop end is the cue latch, not the squeeze."""
    rows = list(csv.DictReader(events_csv.open()))
    if session is None:
        session = max({r["session_id"] for r in rows}, key=lambda s: sum(1 for r in rows if r["session_id"] == s))
    rows = [r for r in rows if r["session_id"] == session]
    out: List[Dict[str, Any]] = []
    estop_end: Dict[int, int] = {}
    for r in rows:
        if r["type"] == "ESTOP" and r["subtype"].startswith("END"):
            estop_end[int(r["ts_ms"])] = int(r["duration_ms"] or 0)
    for r in rows:
        t, sub = r["type"], r["subtype"]
        ts = int(r["ts_ms"])
        dur = int(r["duration_ms"] or 0)
        kv = parse_kv(r["detail"])
        ev: Optional[Dict[str, Any]] = None
        if t == "STEER":
            x = float(kv.get("peak_x", "1.0"))
            ev = dict(kind="STEER", sub=sub, end_ms=ts + dur, end_kind="stick back inside dead zone",
                      x=x if sub == "RIGHT" else -x, mode=r["steer_mode"])
        elif t in ("SPEED", "STOP"):
            hold = int(float(kv["hold_ms"])) if "hold_ms" in kv else dur
            ev = dict(kind=t, sub=sub, end_ms=ts + hold, end_kind="button released", mode=r["steer_mode"],
                      btn=kv.get("btn", ""))
        elif t == "ESTOP" and sub.startswith("START"):
            ev = dict(kind="ESTOP", sub=sub.replace("START_", ""), end_ms=ts + estop_end.get(ts, 0),
                      end_kind="E-Stop cue ends (not the release)", mode=r["steer_mode"])
        if ev:
            ev.update(ts=ts, dur=ev["end_ms"] - ts)
            out.append(ev)
    out.sort(key=lambda e: e["ts"])
    for i, e in enumerate(out):
        prev_end = out[i - 1]["end_ms"] if i else -10**9
        nxt = out[i + 1]["ts"] if i + 1 < len(out) else 10**9
        e["id"] = i
        e["clean"] = bool((e["ts"] - prev_end) >= 800 and (nxt - e["end_ms"]) >= 800)
    return out


def probe_video(path: Path) -> Dict[str, float]:
    try:
        import cv2

        cap = cv2.VideoCapture(str(path))
        fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
        n = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0
        cap.release()
        if fps > 0 and n > 0:
            return {"fps": float(fps), "duration_s": float(n / fps)}
    except Exception:
        pass
    return {"fps": 30.0, "duration_s": 0.0}


def auto_t0(log_dir: Path, video: Path, session: Optional[str]) -> float:
    sys.path.insert(0, str(HERE))
    import visualize_skier_haptics as V  # heavy import, only for --auto

    ex = V.extract_log(log_dir) if hasattr(V, "extract_log") else None
    if ex is None:
        raise SystemExit("--auto needs visualize_skier_haptics.extract_log(); pass --t0-ts-ms instead")
    sdata = next(s for s in ex["sessions"] if session is None or s["session_id"] == session)
    t0, src = V.resolve_video_t0_ts_ms(sdata, video, log_dir, None)
    print(f"auto t0 = {t0:.0f} ts_ms ({src})")
    return t0


# ---------------------------------------------------------------------------------------------------------
# Page. CORE_JS holds the pure maths (also exercised by a node test); APP_JS is the DOM code.
# ---------------------------------------------------------------------------------------------------------
CORE_JS = r"""
const Core = {
  // observed - expected, in ms, for every mark of one edge ('start' | 'end'); t is expected video time in s.
  fit(points) {
    const n = points.length;
    if (n === 0) return null;
    const ds = points.map(p => p.d).sort((a, b) => a - b);
    const median = n % 2 ? ds[(n - 1) / 2] : (ds[n / 2 - 1] + ds[n / 2]) / 2;
    const mean = ds.reduce((s, v) => s + v, 0) / n;
    const out = { n, median, mean, slopePerMin: null, interceptAt0: mean, resid: null, spreadS: 0 };
    if (n >= 3) {
      const ts = points.map(p => p.t);
      const tm = ts.reduce((s, v) => s + v, 0) / n;
      let sxx = 0, sxy = 0;
      for (const p of points) { sxx += (p.t - tm) ** 2; sxy += (p.t - tm) * (p.d - mean); }
      out.spreadS = Math.max(...ts) - Math.min(...ts);
      if (sxx > 1e-9 && out.spreadS >= 5) {
        const slope = sxy / sxx;             // ms per second of video
        out.slopePerMin = slope * 60;
        out.interceptAt0 = mean - slope * tm;
        let ss = 0;
        for (const p of points) ss += (p.d - (out.interceptAt0 + slope * p.t)) ** 2;
        out.resid = Math.sqrt(ss / Math.max(1, n - 2));
      } else {
        out.resid = Math.sqrt(ds.reduce((s, v) => s + (v - mean) ** 2, 0) / Math.max(1, n - 1));
      }
    }
    return out;
  },
  expectedVt(ts, t0, offsetMs) { return (ts - t0 - offsetMs) / 1000; },
  fmtT(s) {
    const sign = s < 0 ? '-' : '';
    s = Math.abs(s);
    const m = Math.floor(s / 60);
    return sign + (m ? m + ':' : '') + (s - 60 * m).toFixed(3).padStart(m ? 6 : 1, '0');
  },
};
if (typeof module !== 'undefined') module.exports = Core;
"""

APP_JS = r"""
const D = window.REVIEW;
const v = document.getElementById('v');
const $ = id => document.getElementById(id);
const KEY = 'timing_review::' + D.videoName + '::' + D.t0;
let st = Object.assign({ marks: {}, offsetMs: 0, sel: 0, loop: false }, JSON.parse(localStorage.getItem(KEY) || '{}'));
const save = () => localStorage.setItem(KEY, JSON.stringify(st));
const evs = D.events;
let showClean = evs.filter(e => e.clean).length >= 8, lastGuideMs = 0;  // fast races have few isolated events: show all then

const BODY = {  // x,y in the 100x220 figure
  chestL: [38, 70], chestR: [62, 70], armLup: [18, 78], armLlo: [10, 112], armRwr: [90, 112],
};
function dotsFor(e) {
  if (!e) return [];
  if (e.kind === 'STEER') {
    const left = e.x < 0;
    if (e.mode === '2-ARM') return [left ? 'armLlo' : 'armRwr'];
    return [left ? 'chestL' : 'chestR'];
  }
  if (e.kind === 'SPEED') return [e.sub === 'FASTER' ? 'armLlo' : 'armLup'];
  if (e.kind === 'STOP') return ['armLup', 'armLlo'];
  if (e.kind === 'ESTOP') return ['chestL', 'chestR', 'armLup', 'armLlo', 'armRwr'];
  return [];
}
function chipsFor(e) {
  if (!e) return [];
  if (e.kind === 'STEER') return ['Stick ' + e.sub + ' (x ' + e.x.toFixed(2) + ')'];
  if (e.kind === 'SPEED') return [e.sub === 'FASTER' ? 'Blue paddle: FASTER' : 'Red paddle: SLOWER'];
  if (e.kind === 'STOP') return ['Front M5: STOP'];
  if (e.kind === 'ESTOP') return ['BOTH back paddles: E-STOP'];
  return [];
}
function expVt(e, edge) {
  return Core.expectedVt(edge === 'end' ? e.end_ms : e.ts, D.t0, st.offsetMs);
}
function activeAt(ms) {
  return evs.filter(e => ms >= e.ts && ms < e.end_ms);
}

function drawBody(active) {
  const names = new Set();
  active.forEach(e => dotsFor(e).forEach(n => names.add(n)));
  for (const [n, [x, y]] of Object.entries(BODY)) {
    const c = $('dot_' + n);
    c.setAttribute('cx', x); c.setAttribute('cy', y);
    c.style.opacity = names.has(n) ? 1 : 0.0;
  }
}
function drawStick(active) {
  const s = active.find(e => e.kind === 'STEER');
  $('stickdot').setAttribute('cx', 50 + (s ? 40 * s.x : 0));
  $('stickdot').setAttribute('cy', 50);
  $('stickdot').setAttribute('fill', s ? '#dc2626' : '#94a3b8');
}
function render(vt) {
  const ms = D.t0 + st.offsetMs + vt * 1000;
  lastGuideMs = ms;
  const act = activeAt(ms);
  $('hud_t').textContent = 'video ' + Core.fmtT(vt) + ' s   frame ' + Math.round(vt * D.fps);
  $('hud_g').textContent = 'guide ts_ms ' + Math.round(ms) + (st.offsetMs ? '  (offset ' + st.offsetMs.toFixed(0) + ' ms)' : '');
  const e = evs[st.sel];
  let edgeTxt = '';
  if (e) {
    const ds = (ms - e.ts), de = (ms - e.end_ms);
    if (Math.abs(ds) < 120) edgeTxt = 'LOG: ' + e.kind + ' START ' + (ds >= 0 ? '+' : '') + ds.toFixed(0) + ' ms';
    else if (Math.abs(de) < 120) edgeTxt = 'LOG: ' + e.kind + ' END ' + (de >= 0 ? '+' : '') + de.toFixed(0) + ' ms';
  }
  $('hud_edge').textContent = edgeTxt;
  $('flash').style.opacity = edgeTxt ? 1 : 0;
  const chips = []; act.forEach(a => chips.push(...chipsFor(a)));
  $('chips').innerHTML = chips.length ? chips.map(c => '<span class="chip on">' + c + '</span>').join('') : '<span class="chip">nothing pressed (per log)</span>';
  drawBody(act); drawStick(act);
  if (st.loop && e) {
    const a = expVt(e, 'start') - 1.0, b = expVt(e, 'end') + 0.8;
    if (vt > Math.max(b, a + 2.2)) v.currentTime = Math.max(0, a);
  }
}
function tick(now, meta) {
  render(meta ? meta.mediaTime : v.currentTime);
  if (v.requestVideoFrameCallback) v.requestVideoFrameCallback(tick);
}
if (v.requestVideoFrameCallback) v.requestVideoFrameCallback(tick);
else setInterval(() => render(v.currentTime), 40);
v.addEventListener('seeked', () => render(v.currentTime));
v.addEventListener('timeupdate', () => render(v.currentTime));

function step(n) { v.pause(); v.currentTime = Math.max(0, (Math.round(v.currentTime * D.fps) + n + 0.5) / D.fps); }
function select(i, seek = true) {
  st.sel = Math.max(0, Math.min(evs.length - 1, i)); save(); table();
  if (seek && evs[st.sel]) { v.currentTime = Math.max(0, expVt(evs[st.sel], 'start') - 1.0); }
}
function mark(edge) {
  const e = evs[st.sel]; if (!e) return;
  if (Math.abs(v.currentTime - expVt(e, edge)) > 3) {
    alert('The video is ' + (v.currentTime - expVt(e, edge)).toFixed(1) + ' s from the selected event (#' + e.id + ' ' + e.kind + ' ' + e.sub +
          ', expected ' + expVt(e, edge).toFixed(1) + ' s). Click that event\'s row, or press j/k, to select the press you are marking, then press s again. Nothing was marked.');
    return;
  }
  v.pause();
  const vt = (Math.round(v.currentTime * D.fps) + 0.0) / D.fps;
  st.marks[e.id + ':' + edge] = vt; save(); table();
}
function unmark(edge) { delete st.marks[evs[st.sel].id + ':' + edge]; save(); table(); }
function deltas(edge) {
  const pts = [];
  for (const e of evs) {
    const k = e.id + ':' + edge;
    if (k in st.marks) pts.push({ t: expVt(e, edge), d: (st.marks[k] - expVt(e, edge)) * 1000, id: e.id });
  }
  return pts;
}
function table() {
  const rows = [];
  for (const e of evs) {
    if (showClean && !e.clean && e.id !== st.sel) continue;
    const ds = st.marks[e.id + ':start'], de = st.marks[e.id + ':end'];
    const dS = ds === undefined ? '' : ((ds - expVt(e, 'start')) * 1000).toFixed(0);
    const dE = de === undefined ? '' : ((de - expVt(e, 'end')) * 1000).toFixed(0);
    rows.push('<tr class="' + (e.id === st.sel ? 'sel' : '') + '" data-i="' + e.id + '"><td>' + e.id + '</td><td>' + e.kind + ' ' + e.sub +
      '</td><td>' + Core.fmtT(expVt(e, 'start')) + '</td><td>' + (e.dur / 1000).toFixed(2) + '</td><td>' + (e.clean ? '' : 'busy') +
      '</td><td class="num">' + dS + '</td><td class="num">' + dE + '</td></tr>');
  }
  $('rows').innerHTML = rows.join('');
  document.querySelectorAll('#rows tr').forEach(tr => tr.onclick = () => select(+tr.dataset.i));
  summary();
}
function summary() {
  const out = [];
  for (const edge of ['start', 'end']) {
    const f = Core.fit(deltas(edge));
    if (!f) { out.push('<div><b>' + edge + '</b>: no marks yet</div>'); continue; }
    let t = '<div><b>' + edge + '</b>: n=' + f.n + ', median ' + f.median.toFixed(0) + ' ms, mean ' + f.mean.toFixed(0) + ' ms';
    if (f.slopePerMin !== null) {
      t += ', drift ' + f.slopePerMin.toFixed(0) + ' ms per minute of video, residual ' + f.resid.toFixed(0) + ' ms (marks span ' + f.spreadS.toFixed(0) + ' s)';
    } else if (f.n >= 3) t += ', marks span under 5 s: spread them across the clip to measure drift';
    t += '</div>';
    out.push(t);
  }
  const fs = Core.fit(deltas('start'));
  out.push('<div class="hint">Positive = the press appears LATER in the video than the log says (log early). ' +
    (fs ? '<button id="apply">Apply start median (' + (-fs.median).toFixed(0) + ' ms) to the page offset</button>' : '') + '</div>');
  $('summary').innerHTML = out.join('');
  const b = $('apply'); if (b) b.onclick = () => { st.offsetMs += -fs.median; save(); table(); render(v.currentTime); };
}
function exportCsv() {
  const L = ['event_id,kind,sub,edge,log_ts_ms,expected_video_s,observed_video_s,delta_ms,video,t0_ts_ms,page_offset_ms'];
  for (const e of evs) for (const edge of ['start', 'end']) {
    const k = e.id + ':' + edge; if (!(k in st.marks)) continue;
    const ts = edge === 'end' ? e.end_ms : e.ts, ex = expVt(e, edge);
    L.push([e.id, e.kind, e.sub, edge, ts, ex.toFixed(3), st.marks[k].toFixed(4), ((st.marks[k] - ex) * 1000).toFixed(0), D.videoName, D.t0, st.offsetMs].join(','));
  }
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([L.join('\n')], { type: 'text/csv' }));
  a.download = 'timing_marks_' + D.videoName + '.csv'; a.click();
}
document.addEventListener('keydown', ev => {
  if (ev.target.tagName === 'INPUT') return;
  const k = ev.key;
  if (k === ' ') { ev.preventDefault(); v.paused ? v.play() : v.pause(); }
  else if (k === 'ArrowRight' || k === '.') { ev.preventDefault(); step(ev.shiftKey ? 10 : 1); }
  else if (k === 'ArrowLeft' || k === ',') { ev.preventDefault(); step(ev.shiftKey ? -10 : -1); }
  else if (k === 'k' || k === 'ArrowDown') { ev.preventDefault(); select(st.sel + 1); }
  else if (k === 'j' || k === 'ArrowUp') { ev.preventDefault(); select(st.sel - 1); }
  else if (k === 's') mark('start');
  else if (k === 'e') mark('end');
  else if (k === 'x') unmark(ev.shiftKey ? 'end' : 'start');
  else if (k === 'l') { st.loop = !st.loop; $('loopbtn').classList.toggle('on', st.loop); save(); }
  else if (k === 'g') select(st.sel);
});
$('speed').onchange = e => { v.playbackRate = +e.target.value; };
$('loopbtn').onclick = () => { st.loop = !st.loop; $('loopbtn').classList.toggle('on', st.loop); save(); };
$('cleanbtn').onclick = () => { showClean = !showClean; $('cleanbtn').classList.toggle('on', showClean); table(); };
$('csv').onclick = exportCsv;
$('reset').onclick = () => { if (confirm('Clear all marks and the offset?')) { st.marks = {}; st.offsetMs = 0; save(); table(); render(v.currentTime); } };
$('loopbtn').classList.toggle('on', st.loop); $('cleanbtn').classList.toggle('on', showClean);
v.src = D.videoSrc;
v.addEventListener('loadedmetadata', () => {
  table();
  const h = location.hash.match(/sel=(\d+)(?:&at=([-\d.]+))?/);  // #sel=6&at=0.3 : open at event 6, 0.3 s after its logged start
  if (h) { select(+h[1], false); v.currentTime = Math.max(0, expVt(evs[st.sel], 'start') + (h[2] ? +h[2] : -1)); }
  else select(st.sel);
});
"""

PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Timing review: __TITLE__</title>
<style>
 body{margin:0;font:13px/1.35 -apple-system,Helvetica,Arial,sans-serif;background:#0f172a;color:#e2e8f0;display:flex;height:100vh}
 #left{flex:1 1 60%;display:flex;flex-direction:column;min-width:0;padding:8px}
 #right{flex:0 0 440px;display:flex;flex-direction:column;padding:8px;border-left:1px solid #1e293b;overflow:hidden}
 #stage{position:relative;background:#000;flex:1;min-height:0;display:flex;align-items:center;justify-content:center}
 video{max-width:100%;max-height:100%}
 #hud{position:absolute;left:8px;top:8px;font:600 15px ui-monospace,Menlo,monospace;background:#000b;padding:4px 8px;border-radius:6px}
 #hud_edge{color:#fde047}
 #flash{position:absolute;inset:0;border:6px solid #facc15;pointer-events:none;opacity:0;transition:opacity .03s}
 #side{display:flex;gap:10px;align-items:flex-start;margin-top:8px}
 #chips{display:flex;flex-wrap:wrap;gap:6px;min-height:26px;margin:6px 0}
 .chip{padding:3px 8px;border-radius:12px;background:#1e293b;color:#94a3b8}.chip.on{background:#dc2626;color:#fff;font-weight:600}
 button,select{background:#1e293b;color:#e2e8f0;border:1px solid #334155;border-radius:6px;padding:4px 8px;font:inherit;cursor:pointer}
 button.on{background:#2563eb;border-color:#3b82f6}
 #bar{display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-top:6px}
 table{border-collapse:collapse;width:100%}th,td{padding:2px 6px;text-align:left;border-bottom:1px solid #1e293b}
 td.num{text-align:right;font-variant-numeric:tabular-nums}tr.sel{background:#1d4ed8}tr{cursor:pointer}
 #tbl{flex:1;overflow:auto;margin-top:6px}#summary div{margin:2px 0}.hint{color:#94a3b8}
 kbd{background:#1e293b;border:1px solid #334155;border-radius:4px;padding:0 4px}
 svg{background:#0b1220;border-radius:8px}
</style></head><body>
<div id="left">
  <div id="stage"><video id="v" playsinline muted preload="auto"></video>
    <div id="hud"><div id="hud_t"></div><div id="hud_g"></div><div id="hud_edge"></div></div><div id="flash"></div></div>
  <div id="bar">
    <button onclick="step(-10)">&laquo; 10</button><button onclick="step(-1)">&lsaquo; frame</button>
    <button onclick="v.paused?v.play():v.pause()">play / pause</button>
    <button onclick="step(1)">frame &rsaquo;</button><button onclick="step(10)">10 &raquo;</button>
    <select id="speed"><option value="1">1x</option><option value="0.5">0.5x</option><option value="0.25" selected>0.25x</option><option value="0.1">0.1x</option></select>
    <button id="loopbtn">loop around event (l)</button>
    <button onclick="mark('start')"><kbd>s</kbd> mark START</button><button onclick="mark('end')"><kbd>e</kbd> mark END</button>
  </div>
  <div id="side">
    <div><div id="chips"></div>
     <div class="hint">What the LOG says is pressed. No simulation: the red dot is steady for the whole press, at an approximate
     body location; the real buzz pattern is not shown.</div></div>
    <svg width="92" height="92" viewBox="0 0 100 100"><circle cx="50" cy="50" r="46" fill="none" stroke="#475569" stroke-width="3"/>
      <line x1="4" y1="50" x2="96" y2="50" stroke="#334155"/><line x1="50" y1="4" x2="50" y2="96" stroke="#334155"/>
      <circle id="stickdot" cx="50" cy="50" r="8" fill="#94a3b8"/></svg>
    <svg width="92" height="150" viewBox="0 0 100 220"><g stroke="#cbd5e1" stroke-width="5" fill="none" stroke-linecap="round">
      <circle cx="50" cy="22" r="16"/><line x1="50" y1="38" x2="50" y2="120"/><line x1="50" y1="56" x2="14" y2="78"/><line x1="14" y1="78" x2="10" y2="112"/>
      <line x1="50" y1="56" x2="86" y2="78"/><line x1="86" y1="78" x2="90" y2="112"/><line x1="50" y1="120" x2="30" y2="200"/><line x1="50" y1="120" x2="70" y2="200"/></g>
      __DOTS__</svg>
  </div>
</div>
<div id="right">
  <div><b>__TITLE__</b></div>
  <div class="hint">Keys: <kbd>j</kbd>/<kbd>k</kbd> prev/next event &middot; <kbd>,</kbd> <kbd>.</kbd> or arrows = 1 frame (shift = 10) &middot;
   <kbd>space</kbd> play &middot; <kbd>s</kbd> mark START &middot; <kbd>e</kbd> mark END &middot; <kbd>x</kbd> clear mark &middot; <kbd>l</kbd> loop &middot; <kbd>g</kbd> go to event.
   Logged START = the moment the stick crossed the dead zone / the paddle went down, a few tens of ms after the thumb begins to move.
   Judge by whether the error is <i>constant</i> or <i>grows</i> across the clip.</div>
  <div id="summary"></div>
  <div id="bar"><button id="cleanbtn">only isolated events</button><button id="csv">export marks (CSV)</button><button id="reset">reset</button></div>
  <div id="tbl"><table><thead><tr><th>#</th><th>event</th><th>expected video s</th><th>len s</th><th></th><th>&Delta;start ms</th><th>&Delta;end ms</th></tr></thead><tbody id="rows"></tbody></table></div>
</div>
<script>window.REVIEW = __DATA__;</script>
<script>__CORE__</script>
<script>__APP__</script>
</body></html>
"""


def build_page(events: List[Dict[str, Any]], video_src: str, video_name: str, t0: float, fps: float, title: str) -> str:
    dots = "".join(
        f'<circle id="dot_{n}" r="7" fill="#ef4444" stroke="#fff" stroke-width="2" style="opacity:0"/>'
        for n in ("chestL", "chestR", "armLup", "armLlo", "armRwr")
    )
    data = {"events": events, "videoSrc": video_src, "videoName": video_name, "t0": t0, "fps": fps}
    return (
        PAGE.replace("__TITLE__", html.escape(title))
        .replace("__DOTS__", dots)
        .replace("__DATA__", json.dumps(data))
        .replace("__CORE__", CORE_JS)
        .replace("__APP__", APP_JS)
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("log_dir", type=Path)
    ap.add_argument("--video", type=Path, required=True)
    ap.add_argument("--t0-ts-ms", type=float, default=None, help="guide ts_ms that is video time 0")
    ap.add_argument("--auto", action="store_true", help="derive t0 with visualize_skier_haptics rules")
    ap.add_argument("--session", default=None)
    ap.add_argument("--fps", type=float, default=None)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--pad-s", type=float, default=1.5, help="keep events within this many s of the clip")
    args = ap.parse_args()

    events_csv = args.log_dir / "events.csv"
    if not events_csv.is_file():
        raise SystemExit(f"no events.csv in {args.log_dir}")
    if args.t0_ts_ms is None and not args.auto:
        raise SystemExit("give --t0-ts-ms (see docs/logging-and-video-alignment.md 2.3) or --auto")
    t0 = args.t0_ts_ms if args.t0_ts_ms is not None else auto_t0(args.log_dir, args.video, args.session)

    meta = probe_video(args.video)
    fps = args.fps or meta["fps"]
    dur = meta["duration_s"]
    events = load_events(events_csv, args.session)
    lo = t0 - args.pad_s * 1000
    hi = t0 + ((dur if dur > 0 else 1e6) + args.pad_s) * 1000
    events = [e for e in events if lo <= e["ts"] <= hi]
    for i, e in enumerate(events):
        e["id"] = i
    out = args.out or (args.log_dir / f"timing_review_{args.video.stem}.html")
    video_path = args.video.resolve()
    if video_path.suffix.lower() not in (".mp4", ".mov", ".m4v", ".webm"):
        # Browsers pick the player from the file extension (GoPro proxies are .LRV); link it under an .mp4 name.
        link = out.parent / f"{video_path.stem}_proxy.mp4"
        if link.is_symlink() or link.exists():
            link.unlink()
        link.symlink_to(video_path)
        video_path = link
    rel = os.path.relpath(video_path, out.parent.resolve())
    page = build_page(events, rel.replace(os.sep, "/"), args.video.name, t0, fps, f"{args.video.name} vs guide log")
    out.write_text(page)
    clean = sum(1 for e in events if e["clean"])
    print(f"{len(events)} events in clip ({clean} isolated), fps {fps:.3f}, duration {dur:.1f} s, t0 {t0:.0f} ms")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
