"""The Claude add-on: turns open Claude Code sessions into a screen layer.
attention (a session needs you) breaks through any pinned mode; thinking/done/ready show
only when nothing is pinned."""
from __future__ import annotations

import json
from pathlib import Path

from pixowl.screen import Layer
from pixowl_claude import tiles
from pixowl_claude.keepawake import KeepAwake
from pixowl_claude.sessions import Sessions, status_key
from pixowl_claude.tint import tint_seq, tty_of, write_tty

STATE_WORDS = {"thinking": "working", "attention": "needs you", "done": "just finished",
               "ready": "finished", "error": "error", "idle": "idle"}
DEFAULTS = {"keep_awake": True, "terminal_tint": False, "terminal_bg": "303446", "tint_strength": 0.14}


class ClaudeAddon:
    name = "claude"

    async def start(self, ctx) -> None:
        self.ctx = ctx
        for k, v in DEFAULTS.items():
            ctx.cfg.setdefault(k, v)
        (ctx.state_dir / "sessions").mkdir(parents=True, exist_ok=True)
        self.sessions = Sessions(ctx.state_dir / "sessions")
        self.awake = KeepAwake()
        self.tinted: dict = {}
        self.cache: tuple | None = None
        self.colors_written: dict | None = None
        self.last: list[dict] = []

    async def tick(self, now: float) -> None:
        cfg = self.ctx.cfg
        ss = self.sessions.load(now)
        self.last = ss
        colors = {s["id"]: s["color"] for s in ss}
        if colors != self.colors_written:
            (self.ctx.state_dir / "colors.json").write_text(json.dumps(colors))
            self.colors_written = colors
        if cfg.get("terminal_tint"):
            self._tint(ss)
        self.awake.update(any(s["view_state"] == "thinking" for s in ss), now, bool(cfg.get("keep_awake", True)))
        if not ss:
            self.ctx.set_layer(None)
            return
        key = status_key(ss)
        if not self.cache or self.cache[0] != key:
            self.cache = (key, tiles.gif_bytes(tiles.compose(ss)))
        states = {s["view_state"] for s in ss}
        self.ctx.set_layer(Layer(self.name, str(hash(key)), self.cache[1], attention="attention" in states,
                                 active=bool(states & {"thinking", "attention", "done"}), priority=10))

    def info(self) -> dict:
        """What's on the panel for each open session (for `pixowl claude` / `pixowl status`)."""
        return {"sessions": [{"id": s["id"], "kind": s.get("kind", "session"),
                              "project": Path(s.get("cwd") or "?").name or s.get("cwd"),
                              "name": s.get("title"),
                              "state": STATE_WORDS.get(s["view_state"], s["view_state"]),
                              "tool": (s.get("tools") or [None])[-1] if s["view_state"] == "thinking" else None,
                              "color": s.get("color")} for s in self.last]}

    def _tint(self, ss) -> None:
        cfg = self.ctx.cfg
        for s in ss:
            want, prev = s.get("color"), self.tinted.get(s["id"])
            if prev and prev[1] == want:
                continue
            dev = prev[0] if prev else tty_of(s.get("pid"))
            if dev and write_tty(dev, tint_seq(want, cfg["terminal_bg"], cfg["tint_strength"])):
                self.tinted[s["id"]] = (dev, want)

    async def stop(self) -> None:
        self.awake.stop()
        for dev, _ in self.tinted.values():
            write_tty(dev, tint_seq(None))
