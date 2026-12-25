"""pixowl's mascot and loading icon: a small owl head in the middle of the panel, mostly big
eyes and a beak. It blinks, turns its head all the way round (ear tufts riding with it), blinks
again and holds. Hand-drawn pixel art: one string per row, one character per pixel."""
from PIL import Image

from pixowl.render import H, W
from pixowl.render.gif import gif_bytes

OWL_PALETTE = {
    "head": (26, 66, 160),
    "eye": (255, 206, 0),
    "pupil": (0, 0, 0),          # unlit LEDs
    "beak": (255, 84, 0),
}
P = OWL_PALETTE
_KEY = {"b": "head", "Y": "eye", "K": "pupil", "O": "beak"}
_W = 13


def _tufts(row0: set, row1: set) -> list[str]:
    return ["".join("b" if x in row0 else "." for x in range(_W)),
            "".join("b" if x in row1 else "." for x in range(_W)),
            ".bbbbbbbbbbb."]


FRONT = _tufts({1, 11}, {1, 2, 10, 11}) + [
    "bbYYYbbbYYYbb",
    "bYYYYYbYYYYYb",
    "bYYKKYbYKKYYb",
    "bYYKKYbYKKYYb",
    "bbYYYOOOYYYbb",
    ".bbbbbObbbbb.",
    "..bbbbbbbbb.."]
THREE_QUARTER = _tufts({3, 11}, {3, 4, 11}) + [    # turned to its left (our right)
    "bbbbYYYbbbYbb",
    "bbbYYYYYbYYYb",
    "bbbYYKKYbKYYb",
    "bbbYYKKYbKYYb",
    "bbbbYYYOOOYbb",
    ".bbbbbbbObbb.",
    "..bbbbbbbbb.."]
PROFILE = _tufts({6}, {6, 7, 11}) + [
    "bbbbbbbbbYYbb",
    "bbbbbbbbYYYYb",
    "bbbbbbbbYYKYb",
    "bbbbbbbbYYKYb",
    "bbbbbbbbbYYOO",
    ".bbbbbbbbbbO.",
    "..bbbbbbbbb.."]
BACK = _tufts({1, 11}, {1, 2, 10, 11}) + ["b" * _W] * 5 + [".bbbbbbbbbbb.", "..bbbbbbbbb.."]
_LID_ROW = 6                     # a blink leaves one yellow line, on the pupils' lower row


def _mirror(art: list[str]) -> list[str]:
    return [r[::-1] for r in art]


def _blink(art: list[str]) -> list[str]:
    return [r.replace("K", "Y") if i == _LID_ROW else r.replace("Y", "b").replace("K", "b")
            for i, r in enumerate(art)]


def _frame(art: list[str]) -> Image.Image:
    img = Image.new("RGB", (W, H))
    ox, oy = (W - len(art[0])) // 2, (H - len(art)) // 2
    for y, row in enumerate(art):
        for x, c in enumerate(row):
            if c in _KEY:
                img.putpixel((ox + x, oy + y), P[_KEY[c]])
    return img


def owl_frames():
    """(frames, durations ms): hold, blink, full head turn, blink, hold. About 5 s per loop."""
    seq = [(FRONT, 1400), (_blink(FRONT), 140), (FRONT, 900),
           (THREE_QUARTER, 110), (PROFILE, 110), (BACK, 130),
           (_mirror(PROFILE), 110), (_mirror(THREE_QUARTER), 110),
           (FRONT, 700), (_blink(FRONT), 140), (FRONT, 1200)]
    return [_frame(a) for a, _ in seq], [ms for _, ms in seq]


def owl_gif() -> bytes:
    frames, durs = owl_frames()
    return gif_bytes(frames, durs, colors=32, reserve=tuple(OWL_PALETTE.values()))
