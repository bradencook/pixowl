"""`pixowl service run`: start the service in the foreground (launchd/systemd run this)."""
from __future__ import annotations

import asyncio
import logging
import signal
import sys

from pixowl import addons, api, config, lock, paths
from pixowl.device import BleDevice, FakeDevice
from pixowl.service import Service


def stop_on_signals(loop, svc) -> None:
    """SIGTERM (launchd/systemd stopping us) and SIGINT end the run loop normally, so the panel
    is disconnected on the way out. Killed without that, BlueZ keeps the panel's only link open
    and the next start can't connect (DEVICE_NOTES "Host-side notes")."""
    def stop():
        svc.stopping = True
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stop)
        except (NotImplementedError, RuntimeError):     # Windows, or not the main thread
            pass


async def _main(cfg: dict) -> None:
    address = cfg["device"].get("address")
    device = BleDevice(address) if address else FakeDevice(fail_connect=True)
    loaded, errors = addons.load_addons(cfg)
    svc = Service(cfg, config.load_state(), device, addons=loaded)
    svc.addon_errors.update(errors)
    stop_on_signals(asyncio.get_running_loop(), svc)
    await addons.start_addons(svc)
    runner = await api.serve(svc, cfg["api"]["host"], int(cfg["api"]["port"]), cfg["api"].get("token", ""))
    logging.getLogger("pixowl").info("listening on %s:%s", cfg["api"]["host"], cfg["api"]["port"])
    try:
        await svc.run()
    finally:
        await addons.stop_addons(svc)
        await runner.cleanup()


def _setup_logging() -> None:
    """Rotating log file (1 MB x 3). Echo to the terminal only when there is one: under
    launchd/systemd stderr is already captured, and echoing would log every line twice."""
    import logging.handlers
    paths.ensure_dirs()
    handlers: list[logging.Handler] = [
        logging.handlers.RotatingFileHandler(paths.log_path(), maxBytes=1_000_000, backupCount=2)]
    if sys.stderr.isatty():
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s",
                        handlers=handlers, force=True)
    for noisy in ("pypixelcolor", "bleak", "aiohttp.access"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def run_service() -> int:
    paths.ensure_dirs()
    held = lock.single_instance()
    if held is None:
        print("pixowl: the service is already running", file=sys.stderr)
        return 1
    try:
        _setup_logging()
        cfg = config.load_config()
        if cfg.get("_error"):
            logging.getLogger("pixowl").error("config problem, using defaults: %s", cfg["_error"])
        asyncio.run(_main(cfg))
        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        held.release()
