from datetime import datetime

import pytest

from pixowl import protocol


def test_playlist_five_slots():
    assert protocol.playlist([1, 2, 3, 4, 5]) == bytes.fromhex("0b00088005000102030405")


def test_playlist_thirty_slots_header():
    assert protocol.playlist(list(range(1, 31)))[:6] == bytes.fromhex("240008801e00")


@pytest.mark.parametrize("bad", [[], [0], [256]])
def test_playlist_rejects_bad_slots(bad):
    with pytest.raises(ValueError):
        protocol.playlist(bad)


def test_delete_slot():
    assert protocol.delete_slot(30) == bytes.fromhex("0700020101001e")


def test_clock_mode():
    assert protocol.clock_mode(1, False, True, datetime(2026, 12, 7, 7, 8)) == bytes.fromhex("0b000601010001" "1a0c0701")


def test_clock_mode_rejects_style():
    with pytest.raises(ValueError):
        protocol.clock_mode(9, False, True, datetime(2026, 12, 7))


def test_set_time():
    assert protocol.set_time(datetime(2026, 12, 7, 7, 8, 25)) == bytes.fromhex("0800018007081900")


def test_live_mode_and_pixel_bytes():
    assert protocol.live_mode(True) == bytes([5, 0, 4, 1, 1])
    assert protocol.live_mode(False) == bytes([5, 0, 4, 1, 0])
    assert protocol.pixel(3, 31, "ff8000") == bytes([10, 0, 5, 1, 0, 0xFF, 0x80, 0x00, 3, 31])
    with pytest.raises(ValueError):
        protocol.pixel(32, 0, "ffffff")
    with pytest.raises(ValueError):
        protocol.pixel(0, 0, "fff")
