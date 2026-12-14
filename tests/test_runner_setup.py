import pytest
from pixowl import config, lock, runner, setup
from pixowl.client import Client


def test_run_service_refuses_second_instance(tmp_home, capsys):
    held = lock.single_instance()
    try:
        assert runner.run_service() == 1
        assert "already running" in capsys.readouterr().err
    finally:
        held.release()


def test_setup_saves_chosen_panel(tmp_home, monkeypatch, capsys):
    async def fake_scan(timeout=8):
        return [("AA-1", "LED_BLE_1"), ("BB-2", "LED_BLE_2")]
    monkeypatch.setattr(setup, "scan", fake_scan)
    monkeypatch.setattr("builtins.input", lambda prompt="": "2")
    sent = []
    monkeypatch.setattr(Client, "ensure_service", lambda self, timeout=5: None)
    monkeypatch.setattr(Client, "reachable", lambda self: False)
    monkeypatch.setattr(Client, "request", lambda self, m, p, b=None, timeout=20: sent.append((m, p, b)) or {})
    assert setup.run_setup(config.load_config(), Client()) == 0
    assert config.load_config()["device"]["address"] == "BB-2"
    assert sent[-1][1] == "/v1/overlay"


def test_setup_no_panels(tmp_home, monkeypatch, capsys):
    async def fake_scan(timeout=8):
        return []
    monkeypatch.setattr(setup, "scan", fake_scan)
    assert setup.run_setup(config.load_config(), Client()) == 1
    assert "No panels found" in capsys.readouterr().err


def test_service_log_rotates_and_is_not_doubled(tmp_home, monkeypatch):
    import logging
    import logging.handlers
    from pixowl import runner
    monkeypatch.setattr("sys.stderr.isatty", lambda: False, raising=False)
    runner._setup_logging()
    hs = logging.getLogger().handlers
    assert any(isinstance(h, logging.handlers.RotatingFileHandler) and h.maxBytes > 0 for h in hs)
    assert not any(type(h) is logging.StreamHandler for h in hs)   # launchd already captures stderr


def test_busy_service_is_not_reported_as_not_running():
    """A service that accepted the connection but hasn't answered yet is busy, not missing."""
    import socket
    from pixowl.client import Client, PixowlError
    srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(8)
    try:
        c = Client(f"http://127.0.0.1:{srv.getsockname()[1]}")
        with pytest.raises(PixowlError) as e:
            c.request("GET", "/v1/status", timeout=0.3)
        assert "busy" in str(e.value) and e.value.status == -1
        assert c.reachable() is True          # don't spawn a second service
    finally:
        srv.close()


async def test_sigterm_stops_the_service_cleanly_so_it_lets_go_of_the_panel():
    """systemd/launchd stop the service with SIGTERM. Dying without disconnecting leaves BlueZ
    holding the panel's only link, and the next start can't connect (seen on a Pi, 2026-12-14)."""
    import asyncio
    import os
    import signal

    class Svc:
        stopping = False
    svc = Svc()
    runner.stop_on_signals(asyncio.get_running_loop(), svc)
    try:
        os.kill(os.getpid(), signal.SIGTERM)
        await asyncio.sleep(0.05)
        assert svc.stopping is True
    finally:
        asyncio.get_running_loop().remove_signal_handler(signal.SIGTERM)
        asyncio.get_running_loop().remove_signal_handler(signal.SIGINT)
