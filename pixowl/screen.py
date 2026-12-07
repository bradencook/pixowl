"""What should the panel show right now? A pure function, so the priority rules are easy to test.

Order (decided with Braden, "option B"):
  1. attention layers (an add-on needs the user) — even over a pinned mode
  2. a timed overlay (one-off message/emoji/GIF/effect/clock)
  3. the pinned base mode, if any (ordinary add-on layers stay hidden)
  4. auto: the top add-on layer while anything is active or was recently
  5. idle: owl | clock | gallery (gallery only once it is on the panel)
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field


@dataclass
class Layer:
    name: str
    key: str
    gif: bytes | None
    attention: bool = False
    active: bool = True
    priority: int = 0


@dataclass
class Overlay:
    op: str
    params: dict
    until: float
    key: str


@dataclass
class ScreenState:
    pinned: dict
    overlay: Overlay | None
    layers: dict[str, Layer] = field(default_factory=dict)
    idle: str = "owl"
    idle_after_s: float = 600
    last_active: float = 0.0
    gallery_ready: bool = False


@dataclass(frozen=True)
class Screen:
    kind: str          # attention | overlay | pinned | layer | idle
    key: tuple
    payload: object


def _top(layers):
    return max(layers, key=lambda l: (l.priority, l.name))


def decide(state: ScreenState, now: float) -> Screen:
    layers = list(state.layers.values())
    attn = [l for l in layers if l.attention]
    if attn:
        top = _top(attn)
        return Screen("attention", ("attention", top.name, top.key), top)
    ov = state.overlay
    if ov and now < ov.until:
        return Screen("overlay", ("overlay", ov.key), ov)
    pin = state.pinned or {"kind": "auto"}
    if pin.get("kind", "auto") != "auto":
        return Screen("pinned", ("pinned", json.dumps(pin, sort_keys=True)), pin)
    if layers and (any(l.active for l in layers) or now - state.last_active < state.idle_after_s):
        top = _top(layers)
        return Screen("layer", ("layer", top.name, top.key), top)
    idle = state.idle
    if idle == "gallery" and not state.gallery_ready:
        idle = "clock"
    elif idle not in ("owl", "clock", "gallery"):
        idle = "owl"
    return Screen("idle", ("idle", idle), idle)
