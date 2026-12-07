"""`pixowl snake` (registered through the pixowl.cli entry point)."""
from __future__ import annotations

import argparse
import sys
import time

from pixowl import paths
from pixowl.client import PixowlError


def register_cli(sub) -> None:
    p = sub.add_parser("snake", help="play snake on the panel (WASD/arrow keys in this terminal)",
                       description="Play snake on the panel, steering from this terminal.\n\n"
                       "The score shows top-left on the panel (best score top-right), and here with the\n"
                       "speed. Eat the red dots; don't hit the walls or yourself. It speeds up as you eat.\n\n"
                       "  wasd / arrows   steer\n"
                       "  p               pause\n"
                       "  r               play again after a game over\n"
                       "  q               quit and hand the panel back",
                       epilog="examples:\n  pixowl snake\n  pixowl snake --speed 4      a gentler start",
                       formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--speed", type=float, default=6.0, metavar="MOVES",
                   help="starting speed in moves per second, 2-8 (default: 6; it speeds up to 8)")
    p.set_defaults(addon_handler=handle)


class HttpLink:
    """The panel, through the pixowl service's live-drawing API."""
    OWNER = "snake"

    def __init__(self, client):
        self.c = client

    def start(self):
        self.c.request("POST", "/v1/live", {"owner": self.OWNER})

    def pixels(self, batch):
        self.c.request("POST", "/v1/live/pixels", {"owner": self.OWNER, "pixels": batch})

    def stop(self):
        try:
            self.c.request("POST", "/v1/live/stop", {"owner": self.OWNER})
        except PixowlError:
            pass                                   # it ends by itself after 10 s anyway


def _best_file():
    d = paths.state_dir() / "snake"
    d.mkdir(parents=True, exist_ok=True)
    return d / "best"


def handle(a, cfg) -> int:
    from pixowl.cli import _client
    from pixowl_snake.game import Snake
    from pixowl_snake.play import play
    from pixowl_snake.term import Keyboard
    if not sys.stdin.isatty():
        raise ValueError("snake needs a terminal to read the arrow keys from")
    if not 2 <= a.speed <= 8:
        raise ValueError("--speed must be 2-8 moves per second")
    c = _client(cfg)
    c.ensure_service()
    f = _best_file()
    best = int(f.read_text() or 0) if f.exists() else 0

    def show(line):
        sys.stdout.write("\r\x1b[K" + line)
        sys.stdout.flush()
    print("drawing the board… (q quits)")
    try:
        with Keyboard() as kb:
            result = play(HttpLink(c), Snake(start_speed=a.speed), kb.wait, time.monotonic, show, best)
    except KeyboardInterrupt:
        print()
        return 130
    print(f"\nfinal score {result['score']}" + ("  — new best!" if result["score"] > best else ""))
    if result["best"] > best:
        f.write_text(str(result["best"]))
    return 0
