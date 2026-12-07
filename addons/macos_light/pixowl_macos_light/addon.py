"""MacLightAddon: while brightness mode is `auto`, follow the ambient light every 30 s;
a manual `pixowl brightness N` in auto mode teaches the curve. Anchors and the fallback
schedule are stored in the config under [addons.macos_light]."""
from __future__ import annotations

import asyncio
import sys

from pixowl_macos_light import ambient

INTERVAL = 30.0


class MacLightAddon:
    name = "macos_light"

    def __init__(self):
        self.ctx = None
        self.active = False
        self._last: float | None = None

    async def start(self, ctx) -> None:
        self.ctx = ctx
        self.active = sys.platform == "darwin"
        if not self.active:
            ctx.log.info("macos_light: not on macOS, staying idle")

    async def tick(self, now: float) -> None:
        if not self.active or self.ctx.brightness_mode != "auto":
            return
        if self._last is not None and now - self._last < INTERVAL:
            return
        self._last = now
        level, _source, _reading = await asyncio.to_thread(ambient.target, self.ctx.cfg)  # sensor read can take 3 s
        await self.ctx.set_brightness(level)

    def on_manual_brightness(self, level: int) -> None:
        if not self.active:
            return
        self.ctx.log.info("macos_light learned %s", ambient.learn(self.ctx.cfg, level))
        self.ctx.save_cfg()

    async def stop(self) -> None:
        pass
