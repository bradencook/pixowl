"""glowl's mascot: an original 32x32 owl head that turns a full 360°.

The head is a rounded cylinder. Every pixel is mapped back to a point on the head's surface
(angle around it + height) and coloured from a hand-designed "unwrapped" face: facial disc,
big eyes, beak, feather speckles, and back-of-head markings. Turning the head is just
changing the yaw, so every view (front, ¾, profile, back) comes from one drawing.
Colours stay bright enough to read on LEDs at low brightness (dark browns vanish)."""
import math

from PIL import Image

from glowl.render import H, W
from glowl.render.gif import gif_bytes

OWL_PALETTE = {
    "head": (196, 132, 72),
    "head_mid": (160, 104, 54),
    "head_dim": (122, 78, 40),
    "speck": (120, 74, 36),
    "chest": (236, 204, 150),
    "face": (240, 214, 162),
    "ruff": (150, 90, 42),
    "rim": (110, 60, 24),
    "eye": (255, 176, 0),
    "pupil": (0, 0, 0),
    "glint": (255, 255, 235),
    "lid": (176, 112, 58),
    "beak": (255, 120, 30),
    "tuft": (170, 104, 50),
    "back": (128, 76, 34),
}
P = OWL_PALETTE

CX, CY = 15.5, 17.5     # head centre
RX, RY = 14.6, 13.6     # silhouette radii (px)
R0 = 13.0               # surface radius used for the face layout (px of arc per radian)
EYE_U, EYE_Y = 6.4, 15.5
EYE_R, PUPIL_R = 4.3, 2.1


def _half_width(y: float) -> float:
    """Head half-width at row y: a squarish superellipse, wider than a circle."""
    dy = (y - CY) / RY
    return RX * max(0.0, 1 - abs(dy) ** 3) ** (1 / 3) if abs(dy) < 1 else 0.0


def _surface(u: float, y: float, blink: bool):
    """Colour key at surface point (u = arc px from the beak line, y = row)."""
    au = abs(u)
    # back of the head (|u| beyond the sides): plain plumage, feathers drawn below
    if au > math.pi * R0 * 0.58:
        return _feathers(u, y, "back")
    # eyes and facial disc on the front
    for side in (-1, 1):
        du, dy = u - side * EYE_U, y - EYE_Y
        d = math.hypot(du, dy)
        if d <= EYE_R:
            if blink:
                return "rim" if abs(dy) < 0.6 else "lid"
            if math.hypot(du + 1.4 * side * 0 + 1.3, dy + 1.4) < 0.8:
                return "glint"
            if d <= PUPIL_R:
                return "pupil"
            return "eye"
        if d <= EYE_R + 0.9:
            return "rim"
    # beak: a downward triangle between and below the eyes
    if 16.5 <= y <= 23.5 and au <= (23.8 - y) / 3.0 + 0.3:
        return "beak"
    # facial disc: two overlapping discs around the eyes, with a dark ruff edge
    dl = math.hypot(u + EYE_U, y - EYE_Y)
    dr = math.hypot(u - EYE_U, y - EYE_Y)
    d = min(dl, dr)
    if d <= 7.6 and y <= 25:
        return "face"
    if d <= 8.8 and y <= 26:
        return "ruff"
    # chest bib at the bottom, speckled
    if y >= 26.5 and au < 10:
        return "speck" if (int(u + 40) % 3 == 0 and int(y) % 2 == 0) else "chest"
    return _feathers(u, y, "speck")


def _feathers(u: float, y: float, edge: str) -> str:
    """Scalloped feather rows: staggered little U shapes, 6 px wide and 4 px tall."""
    row = int(y // 4)
    cell = (u + 60 + (row % 2) * 3) % 6
    yy = y % 4
    if (yy >= 3 and 1 <= cell < 5) or (2 <= yy < 3 and (cell < 1 or cell >= 5)):
        return edge
    return "head"


SHADE = {"head": ("head", "head_mid", "head_dim"), "speck": ("speck", "speck", "back"),
         "back": ("back", "back", "back"), "chest": ("chest", "head", "head_mid"),
         "face": ("face", "chest", "head"), "ruff": ("ruff", "ruff", "back")}


def _draw_head(img, yaw: float, blink: bool = False, bob: int = 0):
    px = img.load()
    for y in range(H):
        hw = _half_width(y + 0.5 - bob)
        if hw <= 0:
            continue
        for x in range(W):
            xn = (x + 0.5 - CX) / hw
            if abs(xn) > 1:
                continue
            a = math.asin(xn)                       # angle on the visible half
            theta = (a + yaw + math.pi) % (2 * math.pi) - math.pi
            key = _surface(theta * R0, y - bob, blink)
            facing = math.cos(a)                    # 1 at centre, 0 at the silhouette edge
            if key in SHADE:
                key = SHADE[key][0 if facing > 0.55 else 1 if facing > 0.28 else 2]
            px[x, y] = P[key]
    # ear tufts: solid triangles rooted in the head, leaning outward, that ride around the top
    top = int(CY - RY) + bob
    for ang in (-0.8, 0.8):
        a = ang - yaw
        if math.cos(a) < -0.3:
            continue
        tx = CX - 0.5 + RX * 0.8 * math.sin(a)
        lean = 1 if math.sin(a) > 0 else -1
        for i, half in enumerate((2.0, 1.5, 1.0, 0.5)):       # rows from the base up
            y = top + 3 - i
            cx = tx + lean * i * 0.7
            for x in range(int(cx - half + 0.5), int(cx + half + 0.5) + 1):
                if 0 <= x < W and 0 <= y < H:
                    px[x, y] = P["tuft"] if i else P["head_mid"]


def _frame(yaw: float, blink: bool = False, bob: int = 0) -> Image.Image:
    img = Image.new("RGB", (W, H))
    _draw_head(img, yaw, blink, bob)
    return img


def owl_frames():
    """(frames, durations ms). Front hold with a blink → full 360° head turn (pause at the
    back) → small settle bob → long pause. ~11 s per loop."""
    frames, durs = [], []

    def add(img, ms):
        frames.append(img); durs.append(ms)

    add(_frame(0), 1800)
    add(_frame(0, blink=True), 140)
    add(_frame(0), 1100)
    steps = 20
    for i in range(1, steps):
        yaw = 2 * math.pi * i / steps
        add(_frame(yaw), 600 if i == steps // 2 else 100)    # linger facing away
    add(_frame(0, bob=1), 160)
    add(_frame(0), 3500)
    add(_frame(0, blink=True), 140)
    add(_frame(0), 900)
    return frames, durs


def owl_gif() -> bytes:
    frames, durs = owl_frames()
    return gif_bytes(frames, durs, colors=32, reserve=tuple(OWL_PALETTE.values()))
