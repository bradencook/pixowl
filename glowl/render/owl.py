"""glowl's mascot: an original 32x32 pixel owl on a post whose head turns a full 360°.

The head is drawn as a short cylinder: each facial feature sits at an angle around it and
is projected for the current yaw, so one drawing gives front, ¾, profile and back views.
Colours are kept bright enough to read on LEDs at low brightness (dark browns vanish)."""
import math

from PIL import Image

from glowl.render import H, W
from glowl.render.gif import gif_bytes

OWL_PALETTE = {
    "head": (196, 132, 72),
    "body": (190, 126, 68),
    "wing": (150, 88, 40),
    "chest": (232, 196, 140),
    "face": (238, 206, 150),
    "eye": (255, 176, 0),
    "pupil": (0, 0, 0),
    "glint": (255, 255, 230),
    "lid": (176, 112, 58),
    "beak": (255, 120, 30),
    "tuft": (160, 96, 46),
    "back": (146, 86, 40),
    "feet": (255, 150, 40),
    "post": (130, 86, 48),
    "grain": (98, 62, 32),
}
P = OWL_PALETTE

CX = 15.5            # head/body centre line
HEAD_TOP, HEAD_BOT = 2, 14
R = 7.6              # head "cylinder" radius in px


def _put(px, x, y, c):
    x, y = int(round(x)), int(round(y))
    if 0 <= x < W and 0 <= y < H:
        px[x, y] = c


def _body(img):
    px = img.load()
    for y in range(13, 27):                                   # egg-shaped body
        t = (y - 13) / 13
        half = 6.2 * math.sin(math.pi * (0.25 + 0.75 * t)) + 0.8
        for x in range(W):
            if abs(x + 0.5 - CX) <= half:
                px[x, y] = P["body"]
    for y in range(15, 25):                                   # folded wings on both sides
        for side in (-1, 1):
            for k in range(2):
                _put(px, CX + side * (5.2 - k) - 0.5, y, P["wing"])
    for y in range(16, 25):                                   # pale chest with chevrons
        half = 2.6 if y < 23 else 1.6
        for x in range(W):
            if abs(x + 0.5 - CX) <= half:
                px[x, y] = P["chest"]
    for y in (18, 21):
        for dx in (-1, 0, 1):
            _put(px, CX - 0.5 + dx, y + abs(dx) * 0, P["body"] if dx == 0 else P["chest"])
        _put(px, CX - 1.5, y - 1, P["body"]); _put(px, CX + 0.5, y - 1, P["body"])
    for side in (-1, 1):                                      # feet gripping the post
        for dx in (0, 1):
            _put(px, CX + side * 2 - 0.5 + dx * side, 26, P["feet"])
    for y in range(27, 32):                                   # the post
        for x in range(11, 21):
            px[x, y] = P["post"]
    for x, y0 in ((13, 28), (17, 27), (19, 29)):
        for y in range(y0, min(32, y0 + 3)):
            px[x, y] = P["grain"]


def _proj(yaw, angle):
    """x offset and facing (cos) of a feature at `angle` on the head for this yaw."""
    a = angle - yaw
    return R * math.sin(a), math.cos(a)


def _head(img, yaw, blink=False, bob=0):
    px = img.load()
    top, bot = HEAD_TOP + bob, HEAD_BOT + bob
    cy, ry = (top + bot) / 2, (bot - top) / 2
    mask = set()
    for x in range(W):                                        # shadow where the head meets the body
        if abs(x + 0.5 - CX) <= 5.5:
            px[x, bot + 1] = P["wing"]
    for y in range(top, bot + 1):                             # rounded head silhouette
        dy = (y + 0.5 - cy) / ry
        half = R * math.sqrt(max(0.0, 1 - dy ** 4))
        for x in range(W):
            if abs(x + 0.5 - CX) <= half:
                px[x, y] = P["head"]
                mask.add((x, y))

    def put(x, y, c):                                         # features stay inside the head
        if (int(round(x)), int(round(y))) in mask:
            _put(px, x, y, c)
    # back-of-head markings (visible when facing away)
    for ang, yy in ((math.pi - 0.45, 6), (math.pi + 0.45, 6), (math.pi, 9), (math.pi - 0.5, 11), (math.pi + 0.5, 11)):
        dx, f = _proj(yaw, ang)
        if f > 0.25:
            for k in (-1, 0, 1):
                put(CX - 0.5 + dx + k, yy + bob + abs(k), P["back"])
    # ear tufts
    for ang in (-0.95, 0.95):
        dx, f = _proj(yaw, ang)
        if f > -0.2:
            _put(px, CX - 0.5 + dx, top - 1, P["tuft"]); _put(px, CX - 0.5 + dx * 0.9, top, P["tuft"])
    # face disc
    dx, f = _proj(yaw, 0.0)
    if f > 0.12:
        hw = 6.0 * f
        for y in range(top + 3, bot - 0):
            ddy = (y + 0.5 - (top + 8)) / 5.2
            span = hw * math.sqrt(max(0.0, 1 - ddy * ddy))
            for x in range(W):
                if abs(x + 0.5 - (CX + dx * 0.85)) <= span:
                    put(x, y, P["face"])
    # eyes (back to front so the nearer eye wins)
    eyes = sorted(((_proj(yaw, ang), ang) for ang in (-0.62, 0.62)), key=lambda e: e[0][1])
    for (edx, ef), _ in eyes:
        if ef <= 0.2:
            continue
        ex, ey = CX - 0.5 + edx, top + 6
        wide = ef > 0.55
        if blink:
            for k in (-1, 0, 1) if wide else (0,):
                put(ex + k, ey, P["lid"])
            continue
        for oy in (-1, 0, 1):
            for ox in ((-1, 0, 1) if wide else (0,)):
                put(ex + ox, ey + oy, P["eye"])
        put(ex, ey, P["pupil"])
        if wide:
            put(ex - 1, ey - 1, P["glint"])
    # beak
    bdx, bf = _proj(yaw, 0.0)
    if bf > 0.15:
        bx = CX - 0.5 + bdx * 1.05
        _put(px, bx, top + 8, P["beak"]); _put(px, bx, top + 9, P["beak"])
        if bf > 0.6:
            _put(px, bx + (1 if bdx < 0 else -1) * 0, top + 8, P["beak"])


def _frame(yaw, blink=False, bob=0):
    img = Image.new("RGB", (W, H))
    _body(img)
    _head(img, yaw, blink, bob)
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
    steps = 16
    for i in range(1, steps):
        yaw = 2 * math.pi * i / steps
        add(_frame(yaw), 600 if i == steps // 2 else 120)    # linger facing away
    add(_frame(0, bob=1), 160)
    add(_frame(0), 3600)
    add(_frame(0, blink=True), 140)
    add(_frame(0), 900)
    return frames, durs


def owl_gif() -> bytes:
    frames, durs = owl_frames()
    return gif_bytes(frames, durs, colors=32, reserve=tuple(OWL_PALETTE.values()))
