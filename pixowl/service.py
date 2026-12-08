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

from PIL import Image

from pixowl import config as cfgmod
from pixowl import paths
from pixowl.device import SerialDevice, Device, DeviceError
from pixowl.render import clockface, effects, gif, message, owl
from pixowl import protocol
from pixowl.gallerymap import GalleryMap
from pixowl.library import Library
from pixowl.render.gallery import (GALLERY_ENCODER, GALLERY_MAX_SLOTS, OWL_SLOT, VERIFIED_STORAGE_BYTES,
                                  gallery_gif, item_hash)
from pixowl.screen import Layer, Overlay, Screen, ScreenState, decide

log = logging.getLogger("pixowl.service")

LIVE_LEASE_SECS = 10.0     # a live session that sends nothing for this long is ended
LIVE_MAX_PIXELS = 256      # per request
BLE_BYTES_PER_S = 6000     # measured 4.5-7 KB/s (DEVICE_NOTES); for "about N s left"
MODE_KINDS = ("auto", "clock", "gallery", "show", "playlist", "effect", "say", "emoji", "owl", "message",
              "library")
OVERLAY_OPS = ("say", "emoji", "show", "effect", "clock", "message")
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


class PanelBusy(ValueError):
    """Another program is drawing on the panel live."""


class Service:
    def __init__(self, cfg: dict, state: dict, device: Device, addons: list | None = None, clock=time.time):
        self.cfg, self.state, self.clock = cfg, state, clock
        self.device = device if isinstance(device, SerialDevice) else SerialDevice(device)
        self._draw = asyncio.Lock()      # one screen change at a time (tick vs. commands)
        self.addons = list(addons or [])
        self.addon_errors: dict[str, str] = {}
        self.paused = False
        self.live_owner: str | None = None       # a program drawing pixels live (e.g. a game)
        self.live_seen = 0.0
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
        self.sending: dict | None = None         # {"done", "total", "eta_s"} while a pick is being sent
        # The link can drop on its own (unplugged, out of range, host asleep) and the panel can't
        # tell us what it did meanwhile. Until we draw something new, we don't know what it shows.
        self.link_up = False                     # we hold a link we opened and haven't let go of
        self.has_connected = False               # set up brightness/power once per run, not per reconnect
        self.link_dropped_at: float | None = None   # wall time of the drop; None once we know again
        self.link_checked_at: float | None = None   # wall time the panel last answered a link check
        self.library_shown: list[str] | None = None   # the library pick the panel has confirmed
        self._library: Library | None = None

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
        self.link_up = True
        if self.has_connected:
            # A reconnect sends nothing: what the panel shows now is unknown, and re-sending what
            # we last sent would be a guess. The next new screen or command is drawn as usual.
            log.info("reconnected to the panel; nothing re-sent")
            return
        self.has_connected = True
        try:
            await self.device.brightness(int(self.cfg["display"]["brightness"]))
            if self.leds_off:
                await self.device.power(False)
        except DeviceError:
            pass
        self.last_key = None

    async def check_link(self) -> bool:
        """For `pixowl status`: does the panel answer right now? Never connects (that would flash
        the Bluetooth logo); a link that doesn't answer is treated as dropped."""
        self._notice_drop()
        if self.paused or not self.device.connected:
            return False
        if self._draw.locked():              # something is being sent: the link is evidently working
            return True
        async with self._draw:
            ok = await self.device.ping()
        if ok:
            self.link_checked_at = time.time()
        else:
            self._notice_drop()
        return ok

    def _notice_drop(self) -> None:
        if not (self.link_up and not self.device.connected):
            return
        self.link_up = False
        self.link_dropped_at = time.time()
        log.warning("the panel's Bluetooth link dropped; not guessing what it shows until something new is sent")
        if self.leds_off:                    # unplugging turns it back on, so "off" can't be assumed
            self.state["leds_off"] = False
            cfgmod.save_state(self.state)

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
                           gallery_ready=bool(self.gallery.slots()))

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
        self._notice_drop()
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
        if self.live_owner:                   # a live session owns the screen until it stops or goes quiet
            if now - self.live_seen > LIVE_LEASE_SECS:
                log.info("live session %s went quiet; taking the panel back", self.live_owner)
                await self._live_end()
        elif self.leds_off:                   # `pixowl off`: background activity must not wake the panel
            await self._ensure_connected()
        elif key != self.last_key and not self._draw.locked():   # a command is mid-draw: let it finish
            async with self._draw:
                # A command may have run while we waited for the lock: decide again, or we'd draw
                # a stale screen and then redraw the right one (seen as a doubled message).
                screen = decide(self._state(), now)
                self.screen, key = screen, self._key(screen, now)
                if key != self.last_key and await self._ensure_connected():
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
        self.link_dropped_at = None              # we drew something: we know what it shows again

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
        elif op == "message":
            await self.device.send_gif(await asyncio.to_thread(
                message.message_gif, p["text"], p.get("color", "ffffff"), p.get("style", "fit")))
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
        if kind == "gallery":
            await self._gallery_apply_pending(pin)
            await self._gallery_play()
        elif kind == "playlist":
            path = self._playlist_item(pin, self.clock())
            await self.draw("show", {"path": path, "fit": pin.get("fit"), "knockout": pin.get("knockout")})
        elif kind == "owl":
            await self.show_idle("owl")
        elif kind == "library":
            await self._library_play(pin.get("items") or [])
        else:
            await self.draw(kind, pin)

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
            await self._gallery_play()
        elif self._custom_clock_style():
            await self.custom_clock()
        else:
            await self.builtin_clock()

    # ------------------------------------------------------------------ gallery (saved on the panel)
    @property
    def gallery(self) -> GalleryMap:
        return GalleryMap(self.state)

    def gallery_list(self) -> list[dict]:
        """[{"slot": 1, "name": "cat.gif"}, ...]; name is None for images saved by an older pixowl."""
        return self.gallery.listing()

    def _gallery_opts(self, op: dict) -> list:
        max_kb = int(self.cfg["gallery"].get("max_kb", 300))
        return [float(op.get("every", 30)), op.get("fit", "crop"), bool(op.get("knockout")),
                GALLERY_ENCODER, max_kb, float(op.get("tempo", 1.0))]

    async def _gallery_upload(self, slot: int, path: str, name: str | None, opts: list, h: str) -> None:
        data, secs = await asyncio.to_thread(gallery_gif, path, opts[0], opts[1] == "fit", opts[2],
                                             max_bytes=opts[4] * 1024, tempo=opts[5])
        await self.device.send_gif(data, slot=slot, timeout=180)
        self.gallery.put(slot, h, name, len(data))
        cfgmod.save_state(self.state)
        log.info("gallery slot %d ← %s (%d B, %.0f s)", slot, name, len(data), secs)

    async def _gallery_apply_pending(self, pin: dict) -> None:
        """Run an upload the pinned gallery still owes the panel. It is saved with the pin, so an
        upload cut short (panel dropped, computer slept) carries on at the next draw."""
        op = pin.get("pending")
        if op is None and pin.get("items"):          # pinned by an older pixowl: same as a replace
            op = {"op": "replace", "items": pin["items"],
                  "names": [Path(p).name.split("-", 1)[-1] for p in pin["items"]],
                  **{k: pin[k] for k in ("every", "fit", "knockout", "tempo") if k in pin}}
        if not op:
            return
        opts = self._gallery_opts(op)
        g = self.gallery
        if op["op"] == "replace":                    # slots 1..n become exactly these; same content stays
            items = [(p, n) for p, n in zip(op["items"], op["names"]) if Path(p).exists()]
            for slot, (path, name) in enumerate(items, 1):
                h = item_hash(path, opts)
                if g.hash(slot) != h:
                    await self._gallery_upload(slot, path, name, opts, h)
                elif g.name(slot) is None:               # same image, now we know its name
                    g.put(slot, h, name, g.size(slot))
            for slot in [s for s in g.slots() if s > len(items)]:
                await self.device.delete_slot(slot)
                g.drop(slot)
                cfgmod.save_state(self.state)
        else:                                        # add: one at a time, crossing each off as it lands
            while op["items"]:
                path, name = op["items"][0], op["names"][0]
                if Path(path).exists():
                    free = g.free_slots(1)
                    if not free:
                        raise ValueError(f"gallery is full ({GALLERY_MAX_SLOTS} images)")
                    await self._gallery_upload(free[0], path, name, opts, item_hash(path, opts))
                op["items"], op["names"] = op["items"][1:], op["names"][1:]
                cfgmod.save_config(self.cfg)
        pin.pop("pending", None)
        for k in ("items", "every", "fit", "knockout", "tempo"):
            pin.pop(k, None)
        cfgmod.save_config(self.cfg)
        self.warnings = [w for w in self.warnings if "verified" not in w]
        if g.total_bytes() > VERIFIED_STORAGE_BYTES:
            self.warnings.append(f"gallery is {g.total_bytes() / 1e6:.1f} MB; "
                                 "only 3.5 MB of panel storage has been verified")

    async def _gallery_play(self) -> None:
        slots = self.gallery.slots()
        if slots:
            await self.device.play_slots(slots)    # an explicit list: never "show an empty slot"

    def _gallery_showing(self) -> bool:
        s = self.screen
        return bool(s and ((s.kind == "pinned" and s.payload.get("kind") == "gallery")
                           or (s.kind == "idle" and s.payload == "gallery")))

    async def gallery_remove(self, slots: list[int]) -> None:
        """Delete saved images by slot. The others stay where they are; nothing is re-uploaded."""
        self._check_paused()
        have = set(self.gallery.slots())
        missing = [s for s in slots if s not in have]
        if missing:
            raise ValueError(f"slot {', '.join(map(str, missing))} isn't in the gallery "
                             f"(it has {', '.join(map(str, sorted(have))) or 'nothing'}); see pixowl gallery")
        async with self._draw:
            await self._connect_now()
            for s in slots:
                await self.device.delete_slot(s)
                self.gallery.drop(s)
                cfgmod.save_state(self.state)
            if not self.gallery.slots():
                if (self.cfg.get("pinned") or {}).get("kind") == "gallery":
                    self.cfg["pinned"] = {"kind": "auto"}
                    cfgmod.save_config(self.cfg)
                self.last_key = None
            elif self._gallery_showing():
                await self._gallery_play()

    # ------------------------------------------------------------------ library (the web app's saved things)
    @property
    def library(self) -> Library:
        if self._library is None:
            self._library = Library(paths.state_dir() / "library")
        return self._library

    def _check_pick(self, ids) -> list[str]:
        if not isinstance(ids, list) or not ids:
            raise ValueError("pick at least one thing to show")
        ids = list(dict.fromkeys(str(i) for i in ids))
        for i in ids:
            self.library.get(i)
        if "b-clock" in ids and len(ids) > 1:
            raise ValueError("the clock shows on its own; pick it by itself")
        if len([i for i in ids if i != "b-owl"]) > GALLERY_MAX_SLOTS:
            raise ValueError(f"pick at most {GALLERY_MAX_SLOTS} things to take turns")
        return ids

    async def show_library(self, ids) -> None:
        """Pin saved things: one, or several taking turns. Returns at once; the tick puts them on
        the panel (uploading what isn't there yet), and `sending` reports progress meanwhile."""
        self._check_paused()
        ids = self._check_pick(ids)
        self.cfg["pinned"] = {"kind": "library", "items": ids}
        cfgmod.save_config(self.cfg)
        self.overlay_, self.last_key = None, None
        self.library_shown = None
        self._pick_t = time.monotonic()
        log.info("library: picked %s", ids)
        if self.leds_off:
            try:
                await self._wake_for_command()
            except DeviceError:
                pass

    async def library_delete(self, item_id: str) -> None:
        """Delete a saved thing. If it was showing it leaves the cycle; its panel slot is freed
        (just forgotten: we always play explicit slot lists, so it is never shown again)."""
        self.library.delete(item_id)
        pin = self.cfg.get("pinned") or {}
        if pin.get("kind") == "library" and item_id in (pin.get("items") or []):
            rest = [i for i in pin["items"] if i != item_id]
            self.cfg["pinned"] = {"kind": "library", "items": rest} if rest else {"kind": "auto"}
            cfgmod.save_config(self.cfg)
            self.last_key, self.library_shown = None, None
        g = self.gallery
        for s in [s for s in g.slots() if g.lib(s) == item_id]:
            g.drop(s)
        cfgmod.save_state(self.state)

    def _library_exists(self, item_id: str) -> bool:
        try:
            self.library.get(item_id)
            return True
        except ValueError:
            return False

    async def _library_play(self, ids: list[str]) -> None:
        """Put the pick on the panel.
        One thing: play its slot if it's already saved there, else send a single loop live
        (as `pixowl show` does: a few seconds). Several: each needs a saved slot holding about
        30 s of play, so turns are even. Slots are a cache: same content (item_hash) stays put;
        new things go into free slots, then into slots the pick doesn't use."""
        pick = list(ids)
        lib = self.library
        ids = [i for i in ids if self._library_exists(i)]
        if not ids:
            return
        if ids == ["b-clock"]:
            await self.show_idle("clock")
            self._library_done(pick, [])
            return
        opts = self._gallery_opts({"every": 30})
        plan = []
        for i in ids:
            path = None if i == "b-owl" else await asyncio.to_thread(lib.panel_file, i)
            plan.append((i, path, item_hash(path, opts) if path else None))
        g = self.gallery
        by_hash = {g.hash(s): s for s in g.slots()}
        if len(plan) == 1 and plan[0][1] and plan[0][2] not in by_hash:
            data = await asyncio.to_thread(lib.preview, plan[0][0])
            self.sending = {"done": 0, "total": 1, "eta_s": round(len(data) / BLE_BYTES_PER_S)}
            try:
                await self.device.send_gif(data, timeout=120)
            finally:
                self.sending = None
            self._library_done(pick, [0], len(data))
            return
        keep = {by_hash[h] for _, p, h in plan if p and h in by_hash}
        need = [(i, p, h) for i, p, h in plan if p and h not in by_hash]
        need = list({h: (i, p, h) for i, p, h in need}.values())        # same content twice: one upload
        sent = 0
        if need:
            self.sending = {"done": 0, "total": len(need), "eta_s": None}       # None: still preparing
            try:
                encoded = []
                for i, path, h in need:
                    min_tempo = 1.0 if lib.get(i)["kind"] == "message" else 0.3   # don't slow text down
                    data, secs = await asyncio.to_thread(gallery_gif, path, opts[0], False, False,
                                                         max_bytes=opts[4] * 1024, tempo=opts[5], min_tempo=min_tempo)
                    encoded.append((i, h, data, secs))
                left = sum(len(e[2]) for e in encoded)
                for n, (i, h, data, secs) in enumerate(encoded):
                    self.sending = {"done": n, "total": len(need), "eta_s": round(left / BLE_BYTES_PER_S)}
                    t0 = time.monotonic()
                    used = set(g.slots())
                    free = [s for s in range(1, GALLERY_MAX_SLOTS + 1) if s not in used]
                    slot = free[0] if free else min(s for s in used if s not in keep)
                    await self.device.send_gif(data, slot=slot, timeout=180)
                    g.put(slot, h, lib.get(i)["name"], len(data), lib=i)
                    cfgmod.save_state(self.state)
                    log.info("library %s → slot %d (%d B, %.0f s of play) in %.1f s", i, slot, len(data), secs,
                             time.monotonic() - t0)
                    keep.add(slot)
                    by_hash[h] = slot
                    left -= len(data)
                    sent += len(data)
            finally:
                self.sending = None
        slots = []
        for i, path, h in plan:
            if i == "b-owl":
                await self.ensure_owl()
                slots.append(OWL_SLOT)
            else:
                slots.append(by_hash[h])
        slots = list(dict.fromkeys(slots))
        await self.device.play_slots(slots)        # an explicit list, never an empty slot
        self._library_done(pick, slots, sent)

    def _library_done(self, pick: list[str], slots: list[int], sent: int = 0) -> None:
        self.library_shown = list(pick)
        log.info("library: showing %s (slots %s, %d B sent) %.1f s after the pick", pick, slots, sent,
                 time.monotonic() - getattr(self, "_pick_t", time.monotonic()))

    def library_view(self) -> dict:
        """What the web app needs: everything saved, what's showing (as item ids), upload progress."""
        pin = self.cfg.get("pinned") or {"kind": "auto"}
        sc = self.screen
        showing: list[str] = []
        pending = None
        if pin.get("kind") == "library":
            items = list(pin.get("items") or [])
            if self.library_shown == items and sc and sc.kind == "pinned":
                showing = items
            else:                                  # picked, but the panel hasn't confirmed it yet
                pending = {"items": items, "sending": self.sending}
        elif sc and sc.kind in ("pinned", "idle"):
            what = sc.payload.get("kind") if isinstance(sc.payload, dict) else sc.payload
            if what in ("owl", "clock"):
                showing = [f"b-{what}"]
            elif what == "effect":
                showing = [f"b-{sc.payload.get('name')}"]
        return {"items": self.library.items(), "showing": showing, "pending": pending, "sending": self.sending,
                "showing_text": self._showing(), "connected": bool(self.device.connected),
                "paused": self.paused, "power": "off" if self.leds_off else "on"}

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
        if op == "message":
            message.validate(params.get("text"), params.get("color", "ffffff"), params.get("style", "fit"))
        async with self._draw:
            await self._connect_now()
            await self._wake_for_command()
            now = self.clock()
            self.overlay_ = Overlay(op, dict(params), now + float(secs), f"{op}-{now}")
            screen = decide(self._state(), now)
            if screen.kind == "overlay":
                await self.apply(screen)
                self.screen, self.last_key = screen, self._key(screen, now)

    def _gallery_mode(self, mode: dict) -> dict:
        """mode gallery            → play what's saved on the panel
        mode gallery FILES      → the gallery becomes exactly FILES
        mode gallery FILES add  → FILES go into free slots; the rest stay as they are"""
        items = list(mode.get("items") or [])
        add = bool(mode.get("add"))
        if not items:
            if add:
                raise ValueError("gallery: no image files given to add")
            if not self.gallery.slots():
                raise ValueError("no gallery saved on the panel yet; give it some images: "
                                 "pixowl mode gallery FILES/FOLDERS")
            return {"kind": "gallery"}
        room = len(self.gallery.free_slots(GALLERY_MAX_SLOTS)) if add else GALLERY_MAX_SLOTS
        if len(items) > room:
            raise ValueError(f"gallery: room for {room} more (got {len(items)}); "
                             "remove some with pixowl gallery remove SLOT" if add else
                             f"gallery: at most {GALLERY_MAX_SLOTS} items (got {len(items)})")
        for p in items:
            gif.validate_image(p)
        if mode.get("shuffle"):
            random.shuffle(items)
        op = {"op": "add" if add else "replace", "items": self._copy_in("gallery", items),
              "names": [Path(p).name for p in items], "every": max(5.0, float(mode.get("every") or 30)),
              "fit": mode.get("fit") or "crop", "knockout": bool(mode.get("knockout")),
              "tempo": float(mode.get("tempo") or 1.0)}
        return {"kind": "gallery", "pending": op}

    # ------------------------------------------------------------------ live drawing
    async def live_start(self, owner: str) -> None:
        """Hand the screen to a program that draws pixel by pixel (≈ 33 pixels/s on the panel).
        It keeps it until live_stop, or until it sends nothing for LIVE_LEASE_SECS."""
        self._check_paused()
        owner = str(owner or "").strip()
        if not owner:
            raise ValueError("live: owner (a short name) is required")
        if self.live_owner and self.live_owner != owner:
            raise PanelBusy(f"the panel is being drawn by {self.live_owner}; try again when it's done")
        async with self._draw:
            await self._connect_now()
            await self._wake_for_command()
            black = await asyncio.to_thread(gif.gif_bytes, [Image.new("RGB", (32, 32))], 1000)
            await self.device.send_gif(black)       # start from a dark canvas whatever was showing
            await self.device.live(True)
            self.live_owner, self.live_seen = owner, self.clock()

    def _check_live_owner(self, owner: str) -> None:
        if not self.live_owner:
            raise ValueError("no live session; start one first")
        if owner != self.live_owner:
            raise PanelBusy(f"the panel is being drawn by {self.live_owner}")

    async def live_pixels(self, owner: str, pixels: list) -> None:
        """[[x, y, "rrggbb"], ...]; "000000" turns a pixel off. An empty list just keeps the
        session alive. Everything is checked before anything is sent."""
        self._check_live_owner(owner)
        if not isinstance(pixels, list) or len(pixels) > LIVE_MAX_PIXELS:
            raise ValueError(f"pixels must be a list of at most {LIVE_MAX_PIXELS} [x, y, colour] entries")
        try:
            checked = [(int(x), int(y), str(c)) for x, y, c in pixels]
            for x, y, c in checked:
                protocol.pixel(x, y, c)
        except (TypeError, ValueError) as e:
            raise ValueError(f"bad pixel: {e}") from None
        self.live_seen = self.clock()
        async with self._draw:
            for x, y, c in checked:
                await self.device.pixel(x, y, c)
        self.live_seen = self.clock()

    async def live_stop(self, owner: str) -> None:
        if self.live_owner is None:
            return
        self._check_live_owner(owner)
        async with self._draw:
            await self._live_end()

    async def _live_end(self) -> None:
        self.live_owner, self.last_key = None, None
        try:
            await self.device.live(False)
        except DeviceError:
            pass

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
        if kind == "gallery":
            mode = self._gallery_mode(mode)
        elif kind == "playlist":
            items = list(mode.get("items") or [])
            if mode.pop("add", False):
                cur = self.cfg.get("pinned") or {}
                if cur.get("kind") == kind:
                    items = [p for p in cur.get("items", []) if Path(p).exists()] + items
                    for k in ("every", "fit", "knockout", "tempo"):
                        mode.setdefault(k, cur.get(k))
            if not items:
                raise ValueError(f"{kind}: no image files given")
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
        elif kind == "show":
            gif.validate_image(mode["path"])
            mode["path"] = self._copy_in("show", [mode["path"]])[0]
        elif kind == "effect" and mode.get("name") not in effects.EFFECTS:
            raise ValueError(f"effect must be one of {', '.join(effects.EFFECTS)}")
        elif kind == "message":
            message.validate(mode.get("text"), mode.get("color", "ffffff"), mode.get("style", "fit"))
        elif kind == "library":
            mode = {"kind": "library", "items": self._check_pick(mode.get("items"))}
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
        self.paused, self.link_up = True, False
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
                                          gallery_ready=bool(self.gallery.slots())), 0).payload
                if idle == "clock":
                    await self.builtin_clock()
                else:
                    await self.show_idle(idle)
        except DeviceError:
            pass

    # ------------------------------------------------------------------ status
    def _addon_info(self) -> dict:
        """Add-ons may describe what they're sending (an optional `info()` returning JSON-able
        data); `pixowl status` and add-on CLIs show it."""
        out = {}
        for a in self.addons:
            if hasattr(a, "info"):
                try:
                    out[getattr(a, "name", "?")] = a.info()
                except Exception as e:      # never let an add-on break status
                    out[getattr(a, "name", "?")] = {"error": str(e)}
        return out

    def _showing(self) -> str:
        """What's on the panel, in words, for `pixowl status`."""
        if self.live_owner:
            return f"{self.live_owner} (live)"
        if self.link_dropped_at is not None:
            return None
        sc = self.screen
        if not sc:
            return "-"
        p = sc.payload
        if sc.kind == "attention":
            return f"{p.name} needs you (add-on screen)"
        if sc.kind == "layer":
            return f"{p.name} (add-on screen)"
        if sc.kind == "overlay":
            return f"{p.op} (for a few seconds)"
        if sc.kind == "pinned" and p.get("kind") == "library":
            ids = [i for i in p.get("items") or [] if self._library_exists(i)]
            if len(ids) == 1:
                return f"{self.library.get(ids[0])['name']} (pinned)"
            return f"{len(ids)} saved things taking turns (pinned)"
        if sc.kind == "pinned":
            return f"{p.get('kind')} (pinned)"
        return f"{p} (idle screen)"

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
            "showing": self._showing(),
            "addon_info": self._addon_info(),
            "pinned": self.cfg.get("pinned") or {"kind": "auto"}, "idle": d.get("idle"),
            "power": "unknown" if self.link_dropped_at is not None else "off" if self.leds_off else "on",
            "link_dropped_at": self.link_dropped_at, "link_checked_at": self.link_checked_at,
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
            "gallery_count": len(self.gallery.slots()),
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
