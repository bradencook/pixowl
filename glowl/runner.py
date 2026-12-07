"""`glowl service run`: start the service in the foreground (launchd/systemd run this)."""
from __future__ import annotations

import asyncio
import logging
import sys

from glowl import addons, api, config, lock, paths
from glowl.device import BleDevice, FakeDevice
from glowl.service import Service


async def _main(cfg: dict) -> None:
    address = cfg["device"].get("address")
    device = BleDevice(address) if address else FakeDevice(fail_connect=True)
    loaded, errors = addons.load_addons(cfg)
    svc = Service(cfg, config.load_state(), device, addons=loaded)
    svc.addon_errors.update(errors)
    await addons.start_addons(svc)
    runner = await api.serve(svc, cfg["api"]["host"], int(cfg["api"]["port"]), cfg["api"].get("token", ""))
    logging.getLogger("glowl").info("listening on %s:%s", cfg["api"]["host"], cfg["api"]["port"])
    try:
        await svc.run()
    finally:
        await addons.stop_addons(svc)
        await runner.cleanup()


def run_service() -> int:
    paths.ensure_dirs()
    held = lock.single_instance()
    if held is None:
        print("glowl: the service is already running", file=sys.stderr)
        return 1
    try:
        log = paths.log_path()
        if log.exists() and log.stat().st_size > 1_000_000:
            log.write_text("")
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s",
                            handlers=[logging.FileHandler(log), logging.StreamHandler()], force=True)
        for noisy in ("pypixelcolor", "bleak", "aiohttp.access"):
            logging.getLogger(noisy).setLevel(logging.WARNING)
        cfg = config.load_config()
        if cfg.get("_error"):
            logging.getLogger("glowl").error("config problem, using defaults: %s", cfg["_error"])
        asyncio.run(_main(cfg))
        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        held.release()
