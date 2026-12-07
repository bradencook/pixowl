"""Optional: tint each session's terminal background with its colour (OSC 11; OSC 111 resets).
Off by default (`terminal_tint = true` under [addons.claude] to enable)."""
import os
import subprocess

from pixowl_claude.colors import COLOR_RGB


def tty_of(pid):
    if not pid:
        return None
    out = subprocess.run(["ps", "-o", "tty=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return f"/dev/{out}" if out and out not in ("??", "-") else None


def write_tty(dev, seq) -> bool:
    try:
        fd = os.open(dev, os.O_WRONLY | os.O_NOCTTY | os.O_NONBLOCK)
        try:
            os.write(fd, seq.encode())
        finally:
            os.close(fd)
        return True
    except OSError:
        return False


def tint_seq(color, bg_hex="303446", strength=0.14) -> str:
    if not color or color not in COLOR_RGB:
        return "\033]111\a"
    bg = tuple(int(bg_hex[i:i + 2], 16) for i in (0, 2, 4))
    r, g, b = (int(bg[i] + (COLOR_RGB[color][i] - bg[i]) * strength) for i in range(3))
    return f"\033]11;rgb:{r:02x}/{g:02x}/{b:02x}\a"
