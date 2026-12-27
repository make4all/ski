"""Single source of truth for where each Dec 26 video sits on the guide clock.

`t0_ts_ms` is the guide `ts_ms` (session 83) that is video time 0.000 s of that clip. How good each value is
depends on how it was obtained; see docs/logging-and-video-alignment.md section 2.3. Per-clip corrections found
with `timing_review.py` go in `video_sync_overrides.json` next to this file ({"GX010006": {"offset_ms": -40}}),
so a correction is recorded once and every renderer picks it up.

Convention: guide_ts_ms(video_t) = t0_ts_ms + offset_ms + video_t * 1000.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any, Dict

HERE = Path(__file__).resolve().parent
DAY_DIR = HERE / "December-26 data" / "2026-12-26_165248"
SESSION = "83"
TS0_UNIX_S = 1798301194.620  # guide ts_ms = 0 of session 83 as epoch s (anchored to IMG_9786, see align_slopes.py)
TZ = dt.timezone(dt.timedelta(hours=-7))

_GOPRO = "gopro video/DCIM/100GOPRO/{}.MP4"
_PHONE = "third party video/{}.MOV"

CLIPS: Dict[str, Dict[str, Any]] = {
    "IMG_9786": dict(path=_PHONE.format("IMG_9786"), device="iPhone", t0_ts_ms=4972830, uncertainty_ms=30,
                     basis="guide triple-tap matched to video frames"),
    "IMG_9787": dict(path=_PHONE.format("IMG_9787"), device="iPhone", t0_ts_ms=9384830, uncertainty_ms=500,
                     basis="creationdate (whole s) + 0.45 s guess"),
    "IMG_9788": dict(path=_PHONE.format("IMG_9788"), device="iPhone", t0_ts_ms=10540210, uncertainty_ms=100,
                     basis="skier gate shift: IMG_9788 f211 = GX010007 f6253..6258"),
    "GX010005": dict(path=_GOPRO.format("GX010005"), device="GoPro", t0_ts_ms=4992641, uncertainty_ms=500,
                     basis="mvhd + 3.261 s (audio-measured vs IMG_9786)"),
    "GX010006": dict(path=_GOPRO.format("GX010006"), device="GoPro", t0_ts_ms=7994641, uncertainty_ms=500,
                     basis="mvhd + 3.261 s (audio-measured vs IMG_9786)"),
    "GX010007": dict(path=_GOPRO.format("GX010007"), device="GoPro", t0_ts_ms=10444641, uncertainty_ms=500,
                     basis="mvhd + 3.261 s (audio-measured vs IMG_9786)"),
}


def overrides() -> Dict[str, Dict[str, float]]:
    p = HERE / "video_sync_overrides.json"
    return json.loads(p.read_text()) if p.is_file() else {}


def clip_info(name: str) -> Dict[str, Any]:
    c = dict(CLIPS[name])
    c["name"] = name
    c["offset_ms"] = float(overrides().get(name, {}).get("offset_ms", 0.0))
    c["file"] = DAY_DIR / c["path"]
    return c


def guide_ms(info: Dict[str, Any], video_t_s: float) -> float:
    return info["t0_ts_ms"] + info["offset_ms"] + video_t_s * 1000.0


def video_t(info: Dict[str, Any], guide_ts_ms: float) -> float:
    return (guide_ts_ms - info["t0_ts_ms"] - info["offset_ms"]) / 1000.0


def wall_clock(guide_ts_ms: float) -> str:
    return dt.datetime.fromtimestamp(TS0_UNIX_S + guide_ts_ms / 1000.0, tz=TZ).strftime("%H:%M:%S.%f")[:-3]
