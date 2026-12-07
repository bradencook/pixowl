"""Turn a game into panel pixels, and send only what changed: the panel takes ≈33 pixels/s."""
from __future__ import annotations

from PIL import Image

from pixowl.render.fonts import draw_text3x5, text_width3x5
from pixowl_snake.game import FIELD_TOP

HEAD, BODY, FOOD, DEAD = "8cffb0", "1fb85a", "ff3030", "c02020"
SCORE, BEST, LINE = "ffc000", "4a4a5a", "202838"
OFF = "000000"


def _hex(rgb) -> str:
    return "%02x%02x%02x" % rgb[:3]


def render(game, best: int) -> dict[tuple[int, int], str]:
    """Every lit panel pixel → colour. Score top-left, best top-right, a line, then the field."""
    px: dict[tuple[int, int], str] = {}
    bar = Image.new("RGB", (32, FIELD_TOP - 1))
    draw_text3x5(bar, 1, 0, str(game.score), (255, 192, 0))
    b = str(max(best, game.score))
    draw_text3x5(bar, 31 - text_width3x5(b), 0, b, (74, 74, 90))
    for y in range(bar.height):
        for x in range(32):
            c = bar.getpixel((x, y))
            if any(c):
                px[(x, y)] = _hex(c)
    for x in range(32):
        px[(x, FIELD_TOP - 1)] = LINE
    if game.food:
        px[(game.food[0], game.food[1] + FIELD_TOP)] = FOOD
    for x, y in game.body:
        px[(x, y + FIELD_TOP)] = BODY if game.alive else DEAD
    hx, hy = game.head
    px[(hx, hy + FIELD_TOP)] = HEAD if game.alive else DEAD
    return px


class Painter:
    """Remembers what the panel shows and hands out the differences, game pixels first."""

    def __init__(self):
        self.sent: dict[tuple[int, int], str] = {}

    def next_batch(self, want: dict, budget: int) -> list[list]:
        changes = [(p, c) for p, c in want.items() if self.sent.get(p) != c]
        changes += [(p, OFF) for p in self.sent if p not in want]
        changes.sort(key=lambda pc: pc[0][1] < FIELD_TOP)          # stable: field before score bar
        batch = changes[:max(0, budget)]
        for (x, y), c in batch:
            if c == OFF:
                self.sent.pop((x, y), None)
            else:
                self.sent[(x, y)] = c
        return [[x, y, c] for (x, y), c in batch]
