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


class _Char:
    def __init__(self, uuid, props):
        self.uuid, self.properties = uuid, props


class _Bleak:
    def __init__(self, chars):
        self.services = [type("S", (), {"characteristics": chars})()]
        self.reads = []

    async def read_gatt_char(self, char):
        self.reads.append(char.uuid)
        return b"x"


class _PanelClient(_Client):
    def __init__(self, chars):
        super().__init__()
        self.sent = []
        self._session._client = _Bleak(chars)
        self._session._fetch_device_info = self._info

    async def _info(self):
        self.sent.append(("device_info",))

    async def set_brightness(self, level):
        self.sent.append(("set_brightness", level))


def test_the_link_check_only_reads_it_never_sends_a_command():
    # Verified 2026-12-08: device info AND set_brightness both blink the Bluetooth logo.
    dev = BleDevice("00:00:00:00:00:00")
    dev.client = _PanelClient([_Char("fa02", ["write-without-response"]), _Char("2a29", ["read"])])
    assert asyncio.run(dev.ping()) is True
    assert dev.client.sent == [] and dev.client._session._client.reads == ["2a29"]


def test_with_nothing_readable_the_link_check_trusts_the_os():
    dev = BleDevice("00:00:00:00:00:00")
    dev.client = _PanelClient([_Char("fa02", ["write"]), _Char("fa03", ["notify"])])
    assert asyncio.run(dev.ping()) is True
    assert dev.client.sent == []
