"""Auto-brightness for the LED matrix.

Source 1: the MacBook's ambient light sensor, read as `AggregatedLux` from
/usr/libexec/corebrightnessdiag (read-only, ~10 ms). Independent of the screen
brightness, so manual screen adjustments don't move the matrix. Lux is mapped on a log
scale: x = log10(lux+1)/4 (0 = pitch dark, ~0.65 = office, 1 = 10k lux daylight).

Source 2 (fallback: lid closed / built-in display inactive): a time-of-day schedule
with a one-hour fade at dawn and dusk.

The mapping is learned: every manual `pixowl brightness N` while in auto mode stores an
anchor (ambient lux → N), or updates the day/night level when on the schedule.
"""
from __future__ import annotations

import math
import re
import subprocess
import time


def ambient_lux():
    """Current ambient light in lux from the built-in sensor, or None."""
    try:
        out = subprocess.run(["/usr/libexec/corebrightnessdiag", "status-info"],
                             capture_output=True, text=True, timeout=3).stdout
        m = re.search(r"<key>AggregatedLux</key>\s*<(?:real|integer)>([-\d.eE+]+)<", out)
        return max(0.0, float(m.group(1))) if m else None
    except Exception:
        return None


def lux_x(lux):
    return max(0.0, min(1.0, math.log10(lux + 1) / 4))


DEFAULT_ANCHORS = [[0.0, 1], [1.0, 70]]
DEFAULT_SCHEDULE = {"day": 35, "night": 1, "dawn_hour": 7, "dusk_hour": 19}


def from_anchors(x: float, anchors) -> int:
    pts = sorted(anchors or DEFAULT_ANCHORS)
    # keep the curve pinned at both ends unless the user has taught something near them
    if pts[0][0] > 0.08:
        pts.insert(0, [0.0, min(DEFAULT_ANCHORS[0][1], pts[0][1])])
    if pts[-1][0] < 0.92:
        pts.append([1.0, max(DEFAULT_ANCHORS[-1][1], pts[-1][1])])
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x0 <= x <= x1:
            t = 0 if x1 == x0 else (x - x0) / (x1 - x0)
            return round(y0 + (y1 - y0) * t)
    return round(pts[-1][1] if x > pts[-1][0] else pts[0][1])


def day_factor(now=None, sched=None):
    """0 at night, 1 during the day, linear one-hour fades at dawn and dusk."""
    s = {**DEFAULT_SCHEDULE, **(sched or {})}
    lt = time.localtime(now)
    h = lt.tm_hour + lt.tm_min / 60
    dawn, dusk = s["dawn_hour"], s["dusk_hour"]
    if dawn <= h < dawn + 1:
        return h - dawn
    if dusk <= h < dusk + 1:
        return 1 - (h - dusk)
    return 1.0 if dawn + 1 <= h < dusk else 0.0


def from_schedule(sched=None, now=None):
    s = {**DEFAULT_SCHEDULE, **(sched or {})}
    k = day_factor(now, s)
    return round(s["night"] + (s["day"] - s["night"]) * k)


def target(cfg):
    """(level, source, reading)"""
    lux = ambient_lux()
    if lux is not None:
        return max(0, min(100, from_anchors(lux_x(lux), cfg.get("brightness_anchors")))), "lux", lux
    return max(0, min(100, from_schedule(cfg.get("brightness_schedule")))), "schedule", None


def learn(cfg, level):
    """Record a manual choice so auto mode reproduces it in similar light."""
    lux = ambient_lux()
    if lux is not None:
        x = lux_x(lux)
        anchors = [a for a in cfg.get("brightness_anchors") or [] if abs(a[0] - x) > 0.06]
        anchors.append([round(x, 3), int(level)])
        cfg["brightness_anchors"] = sorted(anchors)
        return f"anchor {lux:.1f} lux (x={x:.2f})→{level}"
    s = {**DEFAULT_SCHEDULE, **(cfg.get("brightness_schedule") or {})}
    s["day" if day_factor(None, s) >= 0.5 else "night"] = int(level)
    cfg["brightness_schedule"] = s
    return f"schedule {s}"


