"""Add-ons: optional plugins that run inside the service (e.g. Claude Code status, macOS
ambient light). Discovered through the `pixowl.addons` entry-point group; CLI subcommands
through `pixowl.cli`. A broken add-on is reported in `pixowl status`, never fatal."""
from __future__ import annotations

import logging
from importlib.metadata import entry_points
from pathlib import Path
from typing import Protocol

from pixowl import config as cfgmod
from pixowl import paths
from pixowl.screen import Layer

log = logging.getLogger("pixowl.addons")


class Addon(Protocol):
    name: str

    async def start(self, ctx: "AddonContext") -> None: ...
    async def tick(self, now: float) -> None: ...
    async def stop(self) -> None: ...
    # optional: def on_manual_brightness(self, level: int) -> None


class AddonContext:
    """What an add-on may touch. Keep it small: this is the public add-on API."""

    def __init__(self, service, name: str):
        self._svc, self.name = service, name
        self.cfg: dict = service.cfg.setdefault("addons", {}).setdefault(name, {})
        self.state_dir: Path = paths.state_dir() / name
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.log = logging.getLogger(f"pixowl.addon.{name}")

    def save_cfg(self) -> None:
        cfgmod.save_config(self._svc.cfg)

    def set_layer(self, layer: Layer | None) -> None:
        if layer is not None and layer.name != self.name:
            layer.name = self.name
        self._svc.set_layer(self.name, layer)

    async def set_brightness(self, level: int) -> None:
        await self._svc.apply_brightness(level)

    @property
    def brightness_mode(self) -> str:
        return self._svc.cfg["display"].get("brightness_mode", "manual")


def _entry_points(group: str):
    return list(entry_points(group=group))


def load_addons(cfg: dict) -> tuple[list, dict[str, str]]:
    """Instantiate enabled add-ons. Returns (add-ons, {name: error}) for ones that failed."""
    out, errors = [], {}
    for ep in _entry_points("pixowl.addons"):
        if (cfg.get("addons", {}).get(ep.name) or {}).get("enabled") is False:
            continue
        try:
            obj = ep.load()()
            obj.name = getattr(obj, "name", ep.name) or ep.name
            out.append(obj)
        except Exception as e:
            log.exception("add-on %s failed to load", ep.name)
            errors[ep.name] = f"{type(e).__name__}: {e}"
    return out, errors


async def start_addons(service) -> None:
    for a in list(service.addons):
        try:
            await a.start(AddonContext(service, a.name))
        except Exception as e:
            log.exception("add-on %s failed to start", a.name)
            service.addon_errors[a.name] = f"{type(e).__name__}: {e}"
            service.addons.remove(a)


async def stop_addons(service) -> None:
    for a in service.addons:
        try:
            await a.stop()
        except Exception:
            log.exception("add-on %s failed to stop", a.name)


def cli_registrars() -> list:
    """Functions `register_cli(subparsers)` from installed add-ons (errors skipped)."""
    out = []
    for ep in _entry_points("pixowl.cli"):
        try:
            out.append(ep.load())
        except Exception:
            log.exception("add-on CLI %s failed to load", ep.name)
    return out
