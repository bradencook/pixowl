"""pixowl's mascot: an original 32x32 owl head that turns a full 360°.

The head is a rounded cylinder. Every pixel is mapped back to a point on the head's surface
(angle around it + height) and coloured from a hand-designed "unwrapped" face: facial disc,
big eyes, beak, feather speckles, and back-of-head markings. Turning the head is just
changing the yaw, so every view (front, ¾, profile, back) comes from one drawing.
Colours stay bright enough to read on LEDs at low brightness (dark browns vanish)."""
import math

from PIL import Image

from pixowl.render import H, W
from pixowl.render.gif import gif_bytes

OWL_PALETTE = {                 # bold and flat: blue plumage so the orange beak and yellow eyes pop
    "head": (40, 110, 235),
    "head_mid": (28, 76, 180),
    "head_dim": (18, 48, 120),
    "speck": (10, 26, 84),
    "chest": (255, 226, 168),
    "face": (255, 242, 206),
    "ruff": (16, 40, 120),
    "rim": (4, 8, 30),
    "eye": (255, 206, 0),
    "pupil": (0, 0, 0),
    "glint": (255, 255, 255),
    "beak": (255, 84, 0),
    "tuft": (48, 118, 240),
    "tuft_dark": (14, 34, 104),
    "back": (10, 26, 84),
}
P = OWL_PALETTE

CX, CY = 15.5, 18.6     # head centre (low, to leave room for the tufts)
RX, RY = 14.6, 12.9     # silhouette radii (px)
NECK_Y = CY + 0.5 * RY  # sides go straight down from here
R0 = 13.0               # surface radius used for the face layout (px of arc per radian)
EYE_U, EYE_Y = 6.4, 16.4
EYE_R, PUPIL_R = 4.3, 2.1


def _half_width(y: float) -> float:
    """Head half-width at row y: a squarish superellipse on top; below NECK_Y the sides run
    straight down as a neck, off the bottom of the panel."""
    if y > NECK_Y:
        y = NECK_Y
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
            if blink:                                       # closed: pale lid, curved lash line ︶
                lash = 0.9 - (du * du) / (EYE_R * 1.9)
                return "rim" if abs(dy - lash) < 0.6 and abs(du) < EYE_R - 0.4 else "face"
            if math.hypot(du + 1.4 * side * 0 + 1.3, dy + 1.4) < 0.8:
                return "glint"
            if d <= PUPIL_R:
                return "pupil"
            return "eye"
        if d <= EYE_R + 0.9:
            return "rim"
    # beak: a downward triangle between and below the eyes
    if 17.4 <= y <= 24.4 and au <= (24.7 - y) / 3.0 + 0.3:
        return "beak"
    # facial disc: two overlapping discs around the eyes, with a dark ruff edge
    dl = math.hypot(u + EYE_U, y - EYE_Y)
    dr = math.hypot(u - EYE_U, y - EYE_Y)
    d = min(dl, dr)
    if d <= 7.6 and y <= 26:
        return "face"
    if d <= 8.8 and y <= 27:
        return "ruff"
    # chest bib at the bottom, speckled; its top row is a little narrower so the corners look rounded
    if y >= 27.5 and au < (8.6 if y < 28.5 else 10):
        return "speck" if (int(au + 0.5) % 3 == 1 and int(y) % 2 == 0) else "chest"
    return _feathers(u, y, "speck")


def _feathers(u: float, y: float, edge: str) -> str:
    """Scalloped feather rows: staggered little U shapes, 6 px wide and 4 px tall."""
    row = int(y // 4)
    cell = (u + 60 + (row % 2) * 3) % 6
    yy = y % 4
    if (yy >= 3 and 1 <= cell < 5) or (2 <= yy < 3 and (cell < 1 or cell >= 5)):
        return edge
    return "head"


SHADE = {"head": ("head", "head_mid", "head_dim"), "chest": ("chest", "chest", "head"),
         "face": ("face", "face", "chest")}


def _draw_head(img, yaw: float, blink: bool = False, bob: int = 0):
    px = img.load()
    for y in range(H):
        hw = _half_width(y + 0.5 - bob)
        if hw < 1.5:                                # skip the curve's 1-pixel tip: cleaner outline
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
                key = SHADE[key][0 if facing > 0.42 else 1 if facing > 0.18 else 2]
            px[x, y] = P[key]
    # ear tufts: tall triangles rooted in the head, leaning outward, riding around the top
    top = int(CY - RY) + bob
    for ang in (-0.86, 0.86):
        a = ang - yaw                                         # visible from every side
        tx = CX - 0.5 + RX * 0.7 * math.sin(a)
        lean = 1 if math.sin(a) > 0 else -1
        rows = 7
        for i in range(rows):                                 # base (in the head) → tip (row 0)
            y = top + 2 - i
            half = 3.0 * (1 - i / rows) + 0.3
            cx = tx + lean * i * 0.75
            for x in range(int(math.floor(cx - half + 0.5)), int(math.floor(cx + half + 0.5)) + 1):
                if 0 <= x < W and 0 <= y < H:
                    outer = (x - cx) * lean > half - 1.2      # dark outer edge and tip
                    px[x, y] = P["tuft_dark"] if outer or i >= rows - 2 else P["tuft"]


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
