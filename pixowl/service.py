"""The pixowl service: owns the panel link and keeps it showing the right thing.

Callers (the HTTP API, add-ons) change *intent* (pinned mode, overlay, layers, idle choice);
each tick asks pixowl.screen.decide() what should be on the panel and redraws only when that
changes. Everything the panel can do on its own (gallery playlist, owl, built-in clock) is
handed to the panel, so it keeps going when this service or the computer is gone."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import random
import shutil
import time
from pathlib import Path

from pixowl import config as cfgmod
from pixowl import paths
from pixowl.device import SerialDevice, Device, DeviceError
from pixowl.render import clockface, effects, gif, owl
from pixowl.render.gallery import (GALLERY_ENCODER, GALLERY_MAX_SLOTS, OWL_SLOT, VERIFIED_STORAGE_BYTES,
                                  gallery_gif, item_hash)
from pixowl.screen import Layer, Overlay, Screen, ScreenState, decide

log = logging.getLogger("pixowl.service")

MODE_KINDS = ("auto", "clock", "gallery", "show", "playlist", "effect", "say", "emoji", "owl")
OVERLAY_OPS = ("say", "emoji", "show", "effect", "clock")
IDLE_KINDS = ("owl", "clock", "gallery")
CONNECT_TIMEOUT = 15


def _describe(screen) -> str:
    p = screen.payload
    if isinstance(p, dict) and p.get("path"):
        return Path(p["path"]).name
    if isinstance(p, dict) and p.get("kind"):
        return f"the pinned {p['kind']}"
    return f"the {screen.kind} screen"


class ServicePaused(Exception):
    """pixowl is paused (Bluetooth released); resume it first."""


class Service:
    def __init__(self, cfg: dict, state: dict, device: Device, addons: list | None = None, clock=time.time):
        self.cfg, self.state, self.clock = cfg, state, clock
        self.device = device if isinstance(device, SerialDevice) else SerialDevice(device)
        self._draw = asyncio.Lock()      # one screen change at a time (tick vs. commands)
        self.addons = list(addons or [])
        self.addon_errors: dict[str, str] = {}
        self.paused = False
        self.overlay_: Overlay | None = None
        self.layers: dict[str, Layer] = {}
        self.last_active = clock()
        self.last_key: tuple | None = None
        self.screen: Screen | None = None
        self.next_connect = 0.0
        self.backoff = 1.0
        self.conn_error = ""
        self.warnings: list[str] = []
        self.pl_index, self.pl_next = 0, 0.0
        self.idle_since: float | None = None
        self.stopping = False

    # ------------------------------------------------------------------ connection
    async def _connect_now(self) -> None:
        if self.device.connected:
            return
        try:
            await asyncio.wait_for(self.device.connect(), CONNECT_TIMEOUT)
        except (DeviceError, asyncio.TimeoutError, TimeoutError) as e:
            self.conn_error = "panel not reachable"
            raise DeviceError("panel not reachable") from e
        self.conn_error, self.backoff = "", 1.0
        try:
            await self.device.brightness(int(self.cfg["display"]["brightness"]))
            if self.leds_off:
                await self.device.power(False)
        except DeviceError:
            pass
        self.last_key = None

    async def _ensure_connected(self) -> bool:
        if self.paused:                      # Bluetooth belongs to someone else until resume
            return False
        if self.device.connected:
            return True
        now = self.clock()
        if now < self.next_connect:
            return False
        try:
            await self._connect_now()
            return True
        except DeviceError:
            self.next_connect = now + self.backoff
            self.backoff = min(60.0, self.backoff * 2)
            return False

    # ------------------------------------------------------------------ state for decide()
    def _state(self) -> ScreenState:
        d = self.cfg["display"]
        return ScreenState(pinned=self.cfg.get("pinned") or {"kind": "auto"}, overlay=self.overlay_,
                           layers=dict(self.layers), idle=d.get("idle", "owl"),
                           idle_after_s=float(d.get("idle_after_min", 10)) * 60, last_active=self.last_active,
                           gallery_ready=int(self.state.get("gallery_count") or 0) > 0)

    def _custom_clock_style(self, params: dict | None = None) -> bool:
        return str((params or {}).get("style", self.cfg["display"]["clock_style"])) == "custom"

    def _key(self, screen: Screen, now: float) -> tuple:
        key = screen.key
        p = screen.payload
        if screen.kind == "pinned" and p.get("kind") == "clock" and self._custom_clock_style(p):
            key += (int(now // 600),)
        if screen.kind == "pinned" and p.get("kind") == "playlist":
            key += (self._playlist_item(p, now),)
        if screen.kind == "idle" and p == "clock" and self._custom_clock_style():
            key += (int(now // 600),)
        return key

    # ------------------------------------------------------------------ main loop
    async def tick(self) -> None:
        now = self.clock()
        for a in self.addons:
            try:
                await a.tick(now)
                self.addon_errors.pop(getattr(a, "name", "?"), None)
            except DeviceError as e:  # the panel dropped; the draw path reconnects. Not the add-on's fault.
                log.info("add-on %s: panel not reachable (%s)", getattr(a, "name", "?"), e)
            except Exception as e:  # an add-on must never take the service down
                self.addon_errors[getattr(a, "name", "?")] = str(e)
                log.exception("add-on tick failed")
        if any(l.active for l in self.layers.values()):
            self.last_active = now
        if self.paused:
            self.write_status()
            return
        screen = decide(self._state(), now)
        self.screen = screen
        self.idle_since = (self.idle_since or now) if screen.kind == "idle" else None
        key = self._key(screen, now)
        if self.leds_off:                     # `pixowl off`: background activity must not wake the panel
            await self._ensure_connected()
        elif key != self.last_key and not self._draw.locked():   # a command is mid-draw: let it finish
            async with self._draw:
                if await self._ensure_connected():
                    try:
                        await self.apply(screen)
                        self.last_key = key
                        self.warnings = [w for w in self.warnings if not w.startswith("couldn't show")]
                    except DeviceError as e:
                        log.info("draw failed: %s", e)
                    except Exception as e:      # bad content: report once, don't retry 4x a second
                        log.exception("couldn't draw %s", screen.kind)
                        self.last_key = key
                        self.warnings.append(f"couldn't show {_describe(screen)}: {e}")
        exit_min = float(self.cfg["service"].get("exit_after_idle_min") or 0)
        if exit_min and self.idle_since and now - self.idle_since > exit_min * 60:
            await self.prepare_exit()
            self.stopping = True
        self.write_status()

    async def run(self) -> None:
        while not self.stopping:
            try:
                await self.tick()
            except Exception:
                log.exception("tick failed")
            await asyncio.sleep(0.25)
        await self.device.disconnect()

    # ------------------------------------------------------------------ drawing
    async def apply(self, screen: Screen) -> None:
        p = screen.payload
        if screen.kind in ("attention", "layer"):
            if p.gif:
                await self.device.send_gif(p.gif)
        elif screen.kind == "overlay":
            await self.draw(p.op, p.params)
        elif screen.kind == "pinned":
            await self.draw_pinned(p)
        else:
            await self.show_idle(p)

    async def draw(self, op: str, p: dict) -> None:
        d = self.cfg["display"]
        if op == "say":
            await self.device.text(p["text"], color=p.get("color", "ffffff"), rainbow=int(p.get("rainbow", 0)),
                                   anim=p.get("anim", "scroll_left"), speed=int(p.get("speed", 75)), bg=p.get("bg"))
        elif op == "emoji":
            await self.device.text(p["text"], anim="static")
        elif op == "show":
            data = await asyncio.to_thread(gif.prepare_file, p["path"], fit=p.get("fit") == "fit",
                                           knockout=bool(p.get("knockout")))
            await self.device.send_gif(data)
        elif op == "effect":
            frames, ms = await asyncio.to_thread(effects.effect_frames, p["name"])
            await self.device.send_gif(await asyncio.to_thread(gif.gif_bytes, frames, ms, colors=96))
        elif op == "clock":
            if self._custom_clock_style(p):
                await self.custom_clock()
            else:
                await self.device.clock(int(p.get("style", d["clock_style"])),
                                        bool(p.get("date", d.get("clock_show_date", True))),
                                        bool(p.get("h24", d.get("clock_24h", False))))
        else:
            raise ValueError(f"unknown op {op!r}")

    async def draw_pinned(self, pin: dict) -> None:
        kind = pin["kind"]
        if kind == "gallery" and pin.get("saved"):
            await self.show_idle("gallery")                  # play what's on the panel, touch nothing
        elif kind == "gallery":
            await self.sync_gallery(pin)
        elif kind == "playlist":
            path = self._playlist_item(pin, self.clock())
            await self.draw("show", {"path": path, "fit": pin.get("fit"), "knockout": pin.get("knockout")})
        elif kind == "owl":
            await self.show_idle("owl")
        else:
            await self.draw(kind, pin)

    def _saved_gallery(self) -> dict:
        """`mode gallery` with no files: the gallery already on the panel. Re-pin the last gallery
        when its files are still here (so --add keeps working); otherwise just play the saved slots,
        never sync an empty list (that would delete them)."""
        if not int(self.state.get("gallery_count") or 0):
            raise ValueError("no gallery saved on the panel yet; give it some images: "
                             "pixowl mode gallery FILES/FOLDERS")
        last = self.state.get("gallery_pin") or {}
        items = last.get("items") or []
        if len(items) == int(self.state["gallery_count"]) and all(Path(p).exists() for p in items):
            return dict(last)
        return {"kind": "gallery", "saved": True}

    def _gallery_to_extend(self) -> dict:
        """The gallery `--add` appends to. Refuses rather than guess: syncing without the full
        file list would overwrite and delete the slots already on the panel."""
        if not int(self.state.get("gallery_count") or 0):
            return {}
        last = self._saved_gallery()
        if last.get("saved"):
            raise ValueError("can't --add: pixowl doesn't have the files behind the gallery on the panel "
                             "(it was saved by an older version). Give the whole set once: "
                             "pixowl mode gallery FILES/FOLDERS")
        return last

    def _playlist_item(self, pin: dict, now: float) -> str:
        items = pin.get("items") or []
        if now >= self.pl_next:
            if self.pl_next:
                self.pl_index += 1
            self.pl_next = now + float(pin.get("every", 30))
        return items[self.pl_index % len(items)]

    async def custom_clock(self) -> None:
        await self.device.send_gif(await asyncio.to_thread(clockface.clock_gif, self.clock() + 2.0), timeout=30)

    async def builtin_clock(self) -> None:
        d = self.cfg["display"]
        style = d.get("clock_style", 1)
        await self.device.clock(1 if str(style) == "custom" else int(style), bool(d.get("clock_show_date", True)),
                                bool(d.get("clock_24h", False)))

    async def ensure_owl(self) -> None:
        data = await asyncio.to_thread(owl.owl_gif)
        h = hashlib.sha1(data + bytes([OWL_SLOT])).hexdigest()[:16]  # slot in the hash: moving it re-uploads
        if self.state.get("owl_hash") != h:
            await self.device.send_gif(data, slot=OWL_SLOT, timeout=60)
            self.state["owl_hash"] = h
            cfgmod.save_state(self.state)

    async def show_idle(self, kind: str) -> None:
        if kind == "owl":
            await self.ensure_owl()
            await self.device.play_slots([OWL_SLOT])
        elif kind == "gallery":
            await self.device.play_slots(list(range(1, int(self.state["gallery_count"]) + 1)))
        elif self._custom_clock_style():
            await self.custom_clock()
        else:
            await self.builtin_clock()

    async def sync_gallery(self, mode: dict) -> None:
        """Upload only items whose content/options changed, drop leftover slots, then hand the
        rotation to the panel with an explicit playlist (never show-empty-slot)."""
        items = [p for p in mode.get("items", []) if Path(p).exists()]
        max_kb = int(self.cfg["gallery"].get("max_kb", 300))
        opts = [float(mode.get("every", 30)), mode.get("fit", "crop"), bool(mode.get("knockout")),
                GALLERY_ENCODER, max_kb, float(mode.get("tempo", 1.0))]
        have = list(self.state.get("gallery_slots") or [])
        prev = int(self.state.get("gallery_count") or 0)
        new, total = [], 0
        for i, path in enumerate(items, 1):
            h = item_hash(path, opts)
            new.append(h)
            if i <= len(have) and have[i - 1] == h:
                total += int((self.state.get("gallery_sizes") or {}).get(h, 0))
                continue
            data, secs = await asyncio.to_thread(gallery_gif, path, opts[0], opts[1] == "fit", opts[2],
                                                 max_bytes=max_kb * 1024, tempo=opts[5])
            await self.device.send_gif(data, slot=i, timeout=180)
            total += len(data)
            self.state.setdefault("gallery_sizes", {})[h] = len(data)
            have = have[: i - 1] + [h] + have[i:]
            self.state["gallery_slots"] = have
            cfgmod.save_state(self.state)
            log.info("gallery slot %d ← %s (%d B, %.0f s)", i, Path(path).name, len(data), secs)
        for i in range(len(items) + 1, prev + 1):
            await self.device.delete_slot(i)
        self.state.update(gallery_slots=new, gallery_count=len(items),
                          gallery_sig=hashlib.sha1(json.dumps(new).encode()).hexdigest()[:16])
        cfgmod.save_state(self.state)
        self.warnings = [w for w in self.warnings if "verified" not in w]
        if total > VERIFIED_STORAGE_BYTES:
            self.warnings.append(f"gallery is {total / 1e6:.1f} MB; only 3.5 MB of panel storage has been verified")
        if items:
            await self.device.play_slots(list(range(1, len(items) + 1)))

    # ------------------------------------------------------------------ commands
    def _check_paused(self) -> None:
        if self.paused:
            raise ServicePaused("pixowl is paused")

    async def overlay(self, op: str, params: dict, secs: float) -> None:
        self._check_paused()
        if op not in OVERLAY_OPS:
            raise ValueError(f"op must be one of {', '.join(OVERLAY_OPS)}")
        if op == "show":
            gif.validate_image(params["path"])
        if op == "effect" and params.get("name") not in effects.EFFECTS:
            raise ValueError(f"effect must be one of {', '.join(effects.EFFECTS)}")
        async with self._draw:
            await self._connect_now()
            await self._wake_for_command()
            now = self.clock()
            self.overlay_ = Overlay(op, dict(params), now + float(secs), f"{op}-{now}")
            screen = decide(self._state(), now)
            if screen.kind == "overlay":
                await self.apply(screen)
                self.screen, self.last_key = screen, self._key(screen, now)

    def _copy_in(self, kind: str, files: list[str]) -> list[str]:
        d = paths.pinned_dir() / f"{kind}-{int(self.clock() * 1000)}"
        d.mkdir(parents=True, exist_ok=True)
        out = []
        for i, src in enumerate(files):
            dst = d / f"{i:03d}-{Path(src).name}"
            if Path(src).resolve() != dst.resolve():
                shutil.copy2(src, dst)
            out.append(str(dst))
        return out

    async def set_mode(self, mode: dict) -> bool:
        """Validate, store and (if the panel is reachable) apply a pinned mode.
        Returns False when it was saved but the panel is unreachable (applied on reconnect)."""
        self._check_paused()
        mode = dict(mode)
        kind = mode.get("kind", "auto")
        if kind not in MODE_KINDS:
            raise ValueError(f"mode must be one of {', '.join(MODE_KINDS)}")
        if kind == "gallery" and not mode.get("items") and not mode.get("add"):
            mode = self._saved_gallery()
        elif kind in ("gallery", "playlist"):
            items = list(mode.get("items") or [])
            if mode.pop("add", False):
                cur = self.cfg.get("pinned") or {}
                if kind == "gallery":                # add to what's on the panel, whatever is pinned now
                    cur = self._gallery_to_extend()
                if cur.get("kind") == kind:
                    items = [p for p in cur.get("items", []) if Path(p).exists()] + items
                    for k in ("every", "fit", "knockout", "tempo"):
                        mode.setdefault(k, cur.get(k))
            if not items:
                raise ValueError(f"{kind}: no image files given")
            if kind == "gallery" and len(items) > GALLERY_MAX_SLOTS:
                raise ValueError(f"gallery: at most {GALLERY_MAX_SLOTS} items (got {len(items)})")
            for p in items:
                gif.validate_image(p)
            if mode.pop("shuffle", False):
                random.shuffle(items)
            mode["items"] = self._copy_in(kind, items)
            mode["every"] = max(5.0, float(mode.get("every") or 30))
            mode["fit"] = mode.get("fit") or "crop"
            mode["knockout"] = bool(mode.get("knockout"))
            mode["tempo"] = float(mode.get("tempo") or 1.0)
            self.pl_index, self.pl_next = 0, 0.0
            if kind == "gallery":
                self.state["gallery_pin"] = dict(mode)       # so `mode gallery` alone can come back to it
        elif kind == "show":
            gif.validate_image(mode["path"])
            mode["path"] = self._copy_in("show", [mode["path"]])[0]
        elif kind == "effect" and mode.get("name") not in effects.EFFECTS:
            raise ValueError(f"effect must be one of {', '.join(effects.EFFECTS)}")
        elif kind in ("say", "emoji") and not mode.get("text"):
            raise ValueError(f"{kind}: text is required")
        self.cfg["pinned"] = mode
        cfgmod.save_config(self.cfg)
        async with self._draw:
            self.overlay_, self.last_key = None, None
            try:
                await self._connect_now()
            except DeviceError:
                return False
            await self._wake_for_command()
            now = self.clock()
            screen = decide(self._state(), now)
            await self.apply(screen)
            self.screen, self.last_key = screen, self._key(screen, now)
        return True

    def set_idle(self, kind: str | None = None, after_min: float | None = None) -> None:
        """Choose the idle screen and/or how many minutes after the last activity it takes over."""
        if kind is None and after_min is None:
            raise ValueError("give an idle screen (owl, clock, gallery) and/or after_min")
        if kind is not None and kind not in IDLE_KINDS:
            raise ValueError(f"idle must be one of {', '.join(IDLE_KINDS)}")
        if after_min is not None:
            try:
                after_min = float(after_min)
            except (TypeError, ValueError):
                raise ValueError("after_min must be a number of minutes") from None
            if not 0 <= after_min <= 24 * 60:
                raise ValueError("after_min must be 0-1440 minutes")
            self.cfg["display"]["idle_after_min"] = after_min
        if kind is not None:
            self.cfg["display"]["idle"] = kind
        cfgmod.save_config(self.cfg)
        self.last_key = None

    def set_clock_style(self, style) -> None:
        if str(style) != "custom":
            style = int(style)
            if not 0 <= style <= 8:
                raise ValueError("clock style must be 0-8 or custom")
        self.cfg["display"]["clock_style"] = style
        cfgmod.save_config(self.cfg)
        self.last_key = None

    async def apply_brightness(self, level: int) -> None:
        """Set the panel brightness now without changing the saved level (used by add-ons)."""
        if not self.leds_off and await self._ensure_connected():
            await self.device.brightness(int(level))
        self.cfg["display"]["_current_brightness"] = int(level)

    async def set_brightness(self, level: int | None = None, mode: str | None = None) -> None:
        self._check_paused()
        d = self.cfg["display"]
        if mode is not None:
            if mode not in ("auto", "manual"):
                raise ValueError("brightness mode must be auto or manual")
            d["brightness_mode"] = mode
        if level is not None:
            level = int(level)
            if not 0 <= level <= 100:
                raise ValueError("brightness must be 0-100")
            d["brightness"] = level
            if d.get("brightness_mode") == "auto":
                for a in self.addons:
                    if hasattr(a, "on_manual_brightness"):
                        try:
                            a.on_manual_brightness(level)
                        except Exception as e:     # an add-on must never block a core command
                            self.addon_errors[getattr(a, "name", "?")] = str(e)
                            log.exception("add-on on_manual_brightness failed")
            await self._connect_now()
            await self.device.brightness(level)
        cfgmod.save_config(self.cfg)

    @property
    def leds_off(self) -> bool:
        return bool(self.state.get("leds_off"))

    async def set_power(self, on: bool) -> None:
        """Off stays off (it's remembered, even across restarts) until `on` or a command you run."""
        self._check_paused()
        self.state["leds_off"] = not on
        cfgmod.save_state(self.state)
        await self._connect_now()
        await self.device.power(bool(on))
        if on:
            self.last_key = None              # redraw whatever should be showing now

    async def _wake_for_command(self) -> None:
        """A display command you ran means you want to see it: turn the LEDs back on."""
        if self.leds_off:
            await self.set_power(True)

    def set_layer(self, name: str, layer: Layer | None) -> None:
        if layer is None:
            self.layers.pop(name, None)
        else:
            self.layers[name] = layer
            if layer.active:
                self.last_active = self.clock()

    async def pause(self) -> None:
        self.paused = True
        await self.device.disconnect()

    async def resume(self) -> None:
        self.paused, self.next_connect, self.last_key = False, 0.0, None

    async def prepare_exit(self) -> None:
        """Before leaving for good, hand the panel something it can run alone (unless it's off)."""
        if not self.device.connected or self.leds_off:
            return
        pin = self.cfg.get("pinned") or {"kind": "auto"}
        try:
            if pin.get("kind") == "clock" and self._custom_clock_style(pin):
                await self.builtin_clock()
            elif pin.get("kind") in ("auto", "playlist"):
                idle = decide(ScreenState(pinned={"kind": "auto"}, overlay=None, idle=self.cfg["display"]["idle"],
                                          gallery_ready=int(self.state.get("gallery_count") or 0) > 0), 0).payload
                if idle == "clock":
                    await self.builtin_clock()
                else:
                    await self.show_idle(idle)
        except DeviceError:
            pass

    # ------------------------------------------------------------------ status
    def status(self) -> dict:
        d = self.cfg["display"]
        if self.cfg.get("_error"):
            error = f"config error: {self.cfg['_error']}"
        elif not self.cfg["device"].get("address"):
            error = "no panel configured — run pixowl setup"
        else:
            error = self.conn_error
        return {
            "connected": bool(self.device.connected), "paused": self.paused,
            "screen": self.screen.kind if self.screen else None,
            "pinned": self.cfg.get("pinned") or {"kind": "auto"}, "idle": d.get("idle"),
            "power": "off" if self.leds_off else "on",
            "idle_after_min": float(d.get("idle_after_min", 10)),
            "clock_style": d.get("clock_style"),
            "brightness": d.get("_current_brightness", d.get("brightness")),
            "brightness_mode": d.get("brightness_mode"),
            "address": self.cfg["device"].get("address"), "error": error,
            "warnings": list(self.warnings),
            "addons": {a.name: ("error: " + self.addon_errors[a.name] if a.name in self.addon_errors else "ok")
                       for a in self.addons},
            "addon_errors": {k: v for k, v in self.addon_errors.items()
                             if k not in {a.name for a in self.addons}},
            "gallery_count": int(self.state.get("gallery_count") or 0),
        }

    def write_status(self) -> None:
        try:
            p = paths.status_path()
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.status(), indent=2))
            tmp.replace(p)
        except OSError:
            pass
