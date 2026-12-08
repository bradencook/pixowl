"""BleDevice's view of the link, without a panel: a stand-in for pypixelcolor's client."""
import asyncio

from pixowl.device import BleDevice


class _Session:
    def __init__(self):
        self.is_connected = True


class _Client:
    def __init__(self):
        self._session = _Session()
        self.disconnects = 0

    async def disconnect(self):
        self.disconnects += 1


def test_a_link_that_dropped_on_its_own_is_not_connected():
    # The panel went away (Mac asleep, out of range): pypixelcolor notices, so must we, or
    # status keeps saying "connected" and the next command fails as "panel not reachable".
    dev = BleDevice("00:00:00:00:00:00")
    dev.client = _Client()
    assert dev.connected
    dev.client._session.is_connected = False
    assert not dev.connected


def test_connect_replaces_a_dropped_link():
    dev = BleDevice("00:00:00:00:00:00")
    old = _Client()
    old._session.is_connected = False
    dev.client = old
    fresh = _Client()

    async def fake_connect():
        return fresh

    dev._open = fake_connect
    asyncio.run(dev.connect())
    assert dev.client is fresh and old.disconnects == 1


class _PanelClient(_Client):
    def __init__(self):
        super().__init__()
        self.sent = []
        self._session._fetch_device_info = self._info

    async def _info(self):
        self.sent.append(("device_info",))

    async def set_brightness(self, level):
        self.sent.append(("set_brightness", level))


def test_the_link_check_resends_the_current_brightness_not_device_info():
    # Verified 2026-12-08: asking for device info mid-connection flashes the Bluetooth logo and
    # sends the panel back to its saved mode. Re-setting the brightness it already has is quiet.
    dev = BleDevice("00:00:00:00:00:00")
    dev.client = _PanelClient()
    asyncio.run(dev.brightness(26))
    assert asyncio.run(dev.ping()) is True
    assert dev.client.sent == [("set_brightness", 26), ("set_brightness", 26)]


def test_without_a_known_brightness_the_link_check_sends_nothing():
    dev = BleDevice("00:00:00:00:00:00")
    dev.client = _PanelClient()
    assert asyncio.run(dev.ping()) is True          # nothing quiet to send: trust the OS's view
    assert dev.client.sent == []
