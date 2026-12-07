"""Reading single keys from the terminal without waiting for Enter (macOS/Linux)."""
from __future__ import annotations

import os
import select
import sys
import termios
import tty

ARROWS = {b"A": "up", b"B": "down", b"C": "right", b"D": "left"}
LETTERS = {"w": "up", "s": "down", "a": "left", "d": "right", "q": "q", "p": "p", "r": "r"}


def parse_keys(data: bytes) -> list[str]:
    keys, i = [], 0
    while i < len(data):
        if data[i:i + 2] == b"\x1b[" and i + 2 < len(data):
            if (k := ARROWS.get(data[i + 2:i + 3])):
                keys.append(k)
            i += 3
            continue
        if (k := LETTERS.get(chr(data[i]).lower())):
            keys.append(k)
        i += 1
    return keys


class Keyboard:
    """`with Keyboard() as kb: kb.wait(0.1)` → keys pressed within 0.1 s (or sooner)."""

    def __enter__(self):
        self.fd = sys.stdin.fileno()
        self.saved = termios.tcgetattr(self.fd)
        tty.setcbreak(self.fd)                 # keys arrive one by one; Ctrl-C still works
        return self

    def wait(self, timeout: float) -> list[str]:
        ready, _, _ = select.select([self.fd], [], [], timeout)
        return parse_keys(os.read(self.fd, 64)) if ready else []

    def __exit__(self, *exc):
        termios.tcsetattr(self.fd, termios.TCSADRAIN, self.saved)
