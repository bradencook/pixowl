"""SpotifyAddon: while Spotify is playing, show the album cover. Pausing or quitting
Spotify takes it off again. Its priority is above the claude add-on's, so music wins the
panel; a layer that needs attention (a session waiting on you) still breaks through."""
from __future__ import annotations

import asyncio
import sys

from pixowl.screen import Layer
from pixowl_spotify import art, source

INTERVAL = 2.0
PRIORITY = 20


class SpotifyAddon:
    name = "spotify"

    def __init__(self):
        self.ctx = None
        self.active = False
        self._last: float | None = None
        self._showing: str | None = None     # artwork url of the cover on the panel
        self._gif: bytes | None = None
        self._track = None

    async def start(self, ctx) -> None:
        self.ctx = ctx
        self.active = sys.platform == "darwin"
        if not self.active:
            ctx.log.info("spotify: not on macOS, staying idle")

    async def tick(self, now: float) -> None:
        if not self.active or (self._last is not None and now - self._last < INTERVAL):
            return
        self._last = now
        track = await asyncio.to_thread(source.now_playing)
        self._track = track
        if track is None:
            self._clear()
            return
        if track.artwork_url != self._showing:
            try:
                self._gif = art.cover_gif(await asyncio.to_thread(art.fetch, track.artwork_url))
            except Exception as e:
                self.ctx.log.warning("spotify: no cover for %s: %s", track.name, e)
                self._clear()
                return
            self._showing = track.artwork_url
        self.ctx.set_layer(Layer(self.name, self._showing, self._gif, active=True, priority=PRIORITY))

    def _clear(self) -> None:
        if self._showing is not None:
            self.ctx.set_layer(None)
        self._showing = self._gif = None

    def info(self) -> dict:
        t = self._track
        return {"playing": None if t is None else f"{t.name} · {t.artist}"}

    async def stop(self) -> None:
        pass
