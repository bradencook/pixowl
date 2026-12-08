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
