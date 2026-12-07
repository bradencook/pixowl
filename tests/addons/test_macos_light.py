import sys

import pytest

from pixowl_macos_light import ambient
from pixowl_macos_light.addon import MacLightAddon


def test_from_anchors_interpolates():
    assert ambient.from_anchors(0.5, [[0.0, 1], [1.0, 70]]) == 36


def test_learn_replaces_nearby_anchor(monkeypatch):
    monkeypatch.setattr(ambient, "ambient_lux", lambda: 99.0)  # x = log10(100)/4 = 0.5
    cfg = {"brightness_anchors": [[0.0, 1], [0.52, 40], [1.0, 70]]}
    ambient.learn(cfg, 25)
    assert cfg["brightness_anchors"] == [[0.0, 1], [0.5, 25], [1.0, 70]]


class Ctx:
    def __init__(self, mode="auto"):
        self.cfg, self.brightness_mode, self.sets, self.saved = {}, mode, [], 0
        import logging
        self.log = logging.getLogger("test")

    async def set_brightness(self, level):
        self.sets.append(level)

    def save_cfg(self):
        self.saved += 1


async def test_addon_noop_off_macos(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    a, ctx = MacLightAddon(), Ctx()
    await a.start(ctx)
    await a.tick(1000.0)
    a.on_manual_brightness(30)
    assert ctx.sets == [] and ctx.saved == 0


async def test_addon_sets_target_in_auto_every_30s(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(ambient, "ambient_lux", lambda: 99.0)
    a, ctx = MacLightAddon(), Ctx()
    await a.start(ctx)
    await a.tick(1000.0)
    await a.tick(1010.0)
    await a.tick(1031.0)
    assert ctx.sets == [36, 36]


async def test_addon_idle_in_manual(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(ambient, "ambient_lux", lambda: 99.0)
    a, ctx = MacLightAddon(), Ctx(mode="manual")
    await a.start(ctx)
    await a.tick(1000.0)
    assert ctx.sets == []


async def test_manual_brightness_learns_and_saves(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(ambient, "ambient_lux", lambda: 99.0)
    a, ctx = MacLightAddon(), Ctx()
    await a.start(ctx)
    a.on_manual_brightness(20)
    assert [0.5, 20] in ctx.cfg["brightness_anchors"] and ctx.saved == 1
