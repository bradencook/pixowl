import pytest

from pixowl.device import DeviceError, FakeDevice


async def test_fake_records_calls():
    d = FakeDevice()
    await d.connect()
    await d.play_slots([1, 2])
    assert ("play_slots", ([1, 2],)) in d.calls


async def test_fake_connect_failure():
    d = FakeDevice(fail_connect=True)
    with pytest.raises(DeviceError):
        await d.connect()
    assert not d.connected


async def test_fake_stores_slots():
    d = FakeDevice()
    await d.connect()
    await d.send_gif(b"GIF89a-test", slot=3)
    assert d.slots[3] == b"GIF89a-test"
    await d.send_gif(b"GIF89a-live")
    assert d.last_gif == b"GIF89a-live" and 0 not in d.slots


async def test_fake_requires_connection():
    d = FakeDevice()
    with pytest.raises(DeviceError):
        await d.power(True)


async def test_fake_live_canvas():
    d = FakeDevice()
    await d.connect()
    await d.live(True)
    await d.pixel(1, 2, "ff0000")
    await d.pixel(1, 2, "000000")
    await d.pixel(5, 5, "00ff00")
    assert d.canvas == {(5, 5): "00ff00"}
    await d.live(False)
    assert d.canvas == {} and d.names() == ["live", "pixel", "pixel", "pixel", "live"]
