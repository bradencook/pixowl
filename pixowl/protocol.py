"""Raw command bytes for iPixel panels (stock firmware), verified on a 32x32 panel.

Frame: [total length u16 LE][command u16][payload]. See docs/DEVICE_NOTES.md.
Program/playlist mode 0x8008 matches the slot-list layout documented in
cagcoach/ha-ipixel-color's protocol notes (credited in CREDITS.md).
"""
from collections.abc import Sequence
from datetime import datetime


def _u8(name: str, v: int, lo: int = 0, hi: int = 255) -> int:
    v = int(v)
    if not lo <= v <= hi:
        raise ValueError(f"{name} must be {lo}..{hi} (got {v})")
    return v


def playlist(slots: Sequence[int]) -> bytes:
    """Cycle these saved slots on the device (each held for its GIF's play time).
    Never use show-empty-slot to start rotation; it parks on one slot."""
    s = [_u8("slot", x, 1, 255) for x in slots]
    if not s:
        raise ValueError("playlist needs at least one slot")
    n = len(s)
    return bytes([6 + n, 0, 0x08, 0x80, n & 0xFF, n >> 8, *s])


def delete_slot(n: int) -> bytes:
    return bytes([7, 0, 0x02, 0x01, 0x01, 0x00, _u8("slot", n)])


def clock_mode(style: int, h24: bool, show_date: bool, when: datetime) -> bytes:
    return bytes([11, 0, 0x06, 0x01, _u8("style", style, 0, 8), int(bool(h24)), int(bool(show_date)),
                  when.year % 100, when.month, when.day, when.weekday() + 1])


def set_time(when: datetime) -> bytes:
    """Same packet as 'get device info': the panel answers with info, not an ACK."""
    return bytes([8, 0, 0x01, 0x80, when.hour, when.minute, when.second, 0])
