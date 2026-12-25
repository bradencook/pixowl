"""The panel link. `BleDevice` talks to real hardware through pypixelcolor; `FakeDevice` records
everything for tests and for developing without a panel (idea credited to ipixel-bridge's demo
mode in CREDITS.md). All use of pypixelcolor internals lives in BleDevice only."""
from __future__ import annotations

import asyncio
import inspect
import logging
import sys
from collections.abc import Sequence
from datetime import datetime
from typing import Protocol

from pixowl import protocol

log = logging.getLogger("pixowl.device")


class DeviceError(Exception):
    """The panel could not be reached or rejected a command."""


class Device(Protocol):
    connected: bool

    async def connect(self) -> None: ...
    async def disconnect(self) -> None: ...
    async def send_raw(self, cmd: bytes, timeout: float = 12) -> None: ...
    async def send_gif(self, data: bytes, slot: int = 0, timeout: float = 30) -> None: ...
    async def play_slots(self, slots: Sequence[int]) -> None: ...
    async def delete_slot(self, n: int) -> None: ...
    async def clock(self, style: int, show_date: bool, h24: bool) -> None: ...
    async def text(self, text: str, color: str = "ffffff", rainbow: int = 0, anim: str = "scroll_left",
                   speed: int = 75, bg: str | None = None) -> None: ...
    async def brightness(self, level: int) -> None: ...
    async def power(self, on: bool) -> None: ...
    async def set_time(self) -> None: ...
    async def ping(self) -> bool: ...                                # does the panel answer right now?
    async def live(self, on: bool) -> None: ...                      # per-pixel drawing mode
    async def pixel(self, x: int, y: int, rgb: str) -> None: ...      # only while live


class BleDevice:
    def __init__(self, address: str, connect_timeout: float = 20):
        self.address, self.connect_timeout = address, connect_timeout
        self.client = None
        self.fast = True                 # send GIF data without waiting for a reply to every chunk
        self._no_reply = False           # true only while such a send is running

    @property
    def connected(self) -> bool:
        # The link can drop on its own (host asleep, panel out of range). pypixelcolor's session
        # hears that from bleak; holding a client object alone doesn't mean the link is up.
        if self.client is None:
            return False
        session = getattr(self.client, "_session", None)
        return bool(getattr(session, "is_connected", True))

    async def connect(self) -> None:
        if self.connected:
            return
        if self.client is not None:          # a link that dropped: let go of it first
            await self.disconnect()
        self.client = await self._open()

    async def _release_stale_bluez_link(self) -> None:
        """Linux: if BlueZ still holds a link to the panel that nobody here owns (a pixowl that
        was killed, or crashed, before disconnecting), drop it. The panel takes one connection,
        so until then every connect times out. Verified on a Pi Zero 2 W, 2026-12-14."""
        if not sys.platform.startswith("linux"):
            return
        try:
            from dbus_fast import BusType, Message
            from dbus_fast.aio import MessageBus
            bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
        except Exception:
            return
        try:
            reply = await bus.call(Message(destination="org.bluez", path="/", member="GetManagedObjects",
                                           interface="org.freedesktop.DBus.ObjectManager"))
            for path, ifaces in (reply.body[0] if reply.body else {}).items():
                dev = ifaces.get("org.bluez.Device1")
                if (dev and str(dev["Address"].value).upper() == self.address.upper()
                        and dev.get("Connected") and dev["Connected"].value):
                    log.info("BlueZ still held a link to the panel from before; dropping it")
                    await bus.call(Message(destination="org.bluez", path=path, member="Disconnect",
                                           interface="org.bluez.Device1"))
                    await asyncio.sleep(1)
        except Exception as e:
            log.info("couldn't check BlueZ for a stale link: %s", e)
        finally:
            bus.disconnect()

    async def _open(self):
        from pypixelcolor import AsyncClient
        await self._release_stale_bluez_link()
        client = AsyncClient(self.address)
        try:
            await asyncio.wait_for(client.connect(), self.connect_timeout)
        except Exception as e:
            try:
                await client.disconnect()
            except Exception:
                pass
            raise DeviceError(f"panel not reachable ({type(e).__name__})") from e
        self._wrap_writes(client)
        return client

    def _wrap_writes(self, client) -> None:
        """pypixelcolor asks the panel to reply to every 244-byte write. For GIF data that is
        wasted time: the panel already ACKs each 12 KB block and checks a CRC over the whole
        file. While `_no_reply` is set, writes go out without that per-chunk reply (as the
        phone app does); measured 4.7 → 7.1 KB/s on a Pi Zero 2 W (DEVICE_NOTES "Transport")."""
        bleak = getattr(getattr(client, "_session", None), "_client", None)
        write = getattr(bleak, "write_gatt_char", None)
        if write is None:
            return

        async def write_gatt_char(char, data, response=True, **kw):
            return await write(char, data, response=response and not self._no_reply, **kw)
        bleak.write_gatt_char = write_gatt_char

    def _can_skip_replies(self) -> bool:
        from pypixelcolor.lib.constants import WRITE_UUID
        bleak = getattr(getattr(self.client, "_session", None), "_client", None)
        for service in getattr(bleak, "services", None) or []:
            for char in service.characteristics:
                if str(char.uuid).lower() == WRITE_UUID:
                    return "write-without-response" in char.properties
        return False

    async def disconnect(self) -> None:
        c, self.client = self.client, None
        if c:
            try:
                await asyncio.wait_for(c.disconnect(), 5)
            except Exception:
                pass

    async def _run(self, plan_fn, timeout: float):
        if not self.client:
            raise DeviceError("not connected")
        try:
            await asyncio.wait_for(self.client._session.execute_command(plan_fn), timeout)
        except Exception as e:
            await self.disconnect()
            raise DeviceError(f"command failed ({type(e).__name__}: {e})") from e

    async def _call(self, name: str, *a, timeout: float = 12, **kw):
        if not self.client:
            raise DeviceError("not connected")
        try:
            await asyncio.wait_for(getattr(self.client, name)(*a, **kw), timeout)
        except Exception as e:
            await self.disconnect()
            raise DeviceError(f"{name} failed ({type(e).__name__}: {e})") from e

    async def ping(self, timeout: float = 3) -> bool:
        """Does the panel answer right now (not just "the OS hasn't reported a drop")? Reads a
        readable GATT characteristic, which the Bluetooth chip answers without the panel's
        firmware acting on it. Never a command: verified 2026-12-08, device info and
        set_brightness both blink the Bluetooth logo (device info also drops what's live).
        With nothing readable, trust the OS's view. No answer means the link is dead: let it go."""
        if not self.connected:
            return False
        bleak = getattr(self.client._session, "_client", None)
        char = self._readable(bleak)
        if char is None:
            return True
        try:
            await asyncio.wait_for(bleak.read_gatt_char(char), timeout)
            return True
        except Exception as e:
            log.info("panel didn't answer a link check (%s)", type(e).__name__)
            await self.disconnect()
            return False

    def _readable(self, bleak):
        for service in getattr(bleak, "services", None) or []:
            for char in service.characteristics:
                if "read" in char.properties:
                    if getattr(self, "_logged_check", None) != char.uuid:
                        self._logged_check = char.uuid
                        log.info("link check reads characteristic %s", char.uuid)
                    return char
        if getattr(self, "_logged_check", None) != "":
            self._logged_check = ""
            log.info("link check: nothing readable on the panel; using the OS's view of the link")
        return None

    async def send_raw(self, cmd: bytes, timeout: float = 12, ack: bool = True) -> None:
        from pypixelcolor.lib.transport.send_plan import single_window_plan
        await self._run(lambda: single_window_plan("raw", cmd, requires_ack=ack), timeout)

    async def live(self, on: bool) -> None:
        await self.send_raw(protocol.live_mode(on))

    async def pixel(self, x: int, y: int, rgb: str) -> None:
        await self.send_raw(protocol.pixel(x, y, rgb), timeout=3, ack=False)

    async def send_gif(self, data: bytes, slot: int = 0, timeout: float = 30) -> None:
        from pypixelcolor.commands.send_image import _build_send_plan

        def plan():
            return _build_send_plan(data, True, plan_name="raw_gif", save_slot=slot)
        if not (self.fast and self.client and self._can_skip_replies()):
            return await self._run(plan, timeout)
        self._no_reply = True
        try:
            return await self._run(plan, timeout)
        except DeviceError as e:
            failed = e
        finally:
            self._no_reply = False
        # The fast way failed. If the plain way works on a fresh link, the fast way is the
        # problem on this computer: stop using it. If not, the panel is simply gone.
        await self.connect()
        await self._run(plan, timeout)
        self.fast = False
        log.warning("sending without per-chunk replies failed (%s); using replies from now on", failed)

    async def play_slots(self, slots: Sequence[int]) -> None:
        await self.send_raw(protocol.playlist(slots))

    async def delete_slot(self, n: int) -> None:
        await self.send_raw(protocol.delete_slot(n))

    async def clock(self, style: int, show_date: bool, h24: bool) -> None:
        await self.send_raw(protocol.clock_mode(style, h24, show_date, datetime.now()))

    async def text(self, text, color="ffffff", rainbow=0, anim="scroll_left", speed=75, bg=None) -> None:
        await self._call("send_text", text, animation=anim, color=color, rainbow_mode=int(rainbow),
                         speed=int(speed), bg_color=bg)

    async def brightness(self, level: int) -> None:
        await self._call("set_brightness", max(0, min(100, int(level))))

    async def power(self, on: bool) -> None:
        await self._call("set_power", bool(on))

    async def set_time(self) -> None:
        """The panel replies with device info instead of an ACK, so a timeout here is success."""
        from pypixelcolor.lib.transport.send_plan import single_window_plan
        if not self.client:
            raise DeviceError("not connected")
        try:
            await asyncio.wait_for(self.client._session.execute_command(
                lambda: single_window_plan("set_time", protocol.set_time(datetime.now()))), 4)
        except (asyncio.TimeoutError, TimeoutError):
            pass


class FakeDevice:
    """In-memory panel. Mirrors firmware quirks we rely on: playing only empty slots is ignored."""

    def __init__(self, fail_connect: bool = False):
        self.fail_connect = fail_connect
        self.ping_fails = False          # tests: the link looks up but the panel doesn't answer
        self.connected = False
        self.calls: list[tuple[str, tuple]] = []
        self.slots: dict[int, bytes] = {}
        self.last_gif: bytes | None = None
        self.playing: list[int] = []
        self.canvas: dict[tuple[int, int], str] = {}   # live mode: lit pixels

    def _need(self):
        if not self.connected:
            raise DeviceError("not connected")

    async def connect(self) -> None:
        if self.fail_connect:
            raise DeviceError("panel not reachable (fake)")
        self.connected = True

    async def disconnect(self) -> None:
        self.connected = False

    async def send_raw(self, cmd: bytes, timeout: float = 12) -> None:
        self._need(); self.calls.append(("send_raw", (cmd,)))

    async def send_gif(self, data: bytes, slot: int = 0, timeout: float = 30) -> None:
        self._need(); self.calls.append(("send_gif", (len(data), slot)))
        self.last_gif = data
        if slot:
            self.slots[slot] = data

    async def play_slots(self, slots) -> None:
        self._need(); self.calls.append(("play_slots", (list(slots),)))
        if any(s in self.slots for s in slots):
            self.playing = list(slots)

    async def delete_slot(self, n: int) -> None:
        self._need(); self.calls.append(("delete_slot", (n,))); self.slots.pop(n, None)

    async def clock(self, style, show_date, h24) -> None:
        self._need(); self.calls.append(("clock", (style, show_date, h24)))

    async def text(self, text, color="ffffff", rainbow=0, anim="scroll_left", speed=75, bg=None) -> None:
        self._need(); self.calls.append(("text", (text, color, rainbow, anim)))

    async def brightness(self, level) -> None:
        self._need(); self.calls.append(("brightness", (level,)))

    async def power(self, on) -> None:
        self._need(); self.calls.append(("power", (on,)))

    async def set_time(self) -> None:
        self._need(); self.calls.append(("set_time", ()))

    async def ping(self) -> bool:
        if not self.connected:
            return False
        self.calls.append(("ping", ()))
        if self.ping_fails:
            self.connected = False
            return False
        return True

    async def live(self, on: bool) -> None:
        self._need(); self.calls.append(("live", (on,))); self.canvas = {}

    async def pixel(self, x: int, y: int, rgb: str) -> None:
        self._need(); self.calls.append(("pixel", (x, y, rgb)))
        protocol.pixel(x, y, rgb)                      # same validation as the real thing
        if rgb.lstrip("#").lower() == "000000":
            self.canvas.pop((x, y), None)
        else:
            self.canvas[(x, y)] = rgb.lstrip("#").lower()

    def names(self) -> list[str]:
        return [c[0] for c in self.calls]


async def scan(timeout: float = 8) -> list[tuple[str, str]]:
    """(address, name) of nearby iPixel panels (BLE names start with LED_BLE)."""
    from bleak import BleakScanner
    found = await BleakScanner.discover(timeout=timeout)
    return sorted((d.address, d.name) for d in found if d.name and d.name.startswith("LED_BLE"))


class SerialDevice:
    """Wraps a Device so only one operation touches the panel at a time. pypixelcolor has no
    lock of its own: two overlapping plans interleave chunks on one ACK stream and can corrupt
    slot data (and two connects would leak a BLE link)."""

    def __init__(self, inner):
        object.__setattr__(self, "_inner", inner)
        object.__setattr__(self, "_lock", asyncio.Lock())

    def __setattr__(self, name, value):
        setattr(self._inner, name, value)

    def __getattr__(self, name):
        attr = getattr(self._inner, name)
        if not inspect.iscoroutinefunction(attr):
            return attr

        async def serialized(*a, **kw):
            async with self._lock:
                return await attr(*a, **kw)
        return serialized
