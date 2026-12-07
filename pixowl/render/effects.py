"""Full-screen procedural effects (all loop seamlessly)."""
import math
import random

from PIL import Image

from pixowl.render import H, W

WARM = (217, 119, 87)
GREEN = (40, 230, 120)
AMBER = (255, 160, 0)
PALETTE = [WARM, GREEN, AMBER, (80, 150, 255), (255, 80, 180), (255, 255, 255)]


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


# Every effect loops without a visible seam:
# - "path" effects are a pure function of the frame number t that repeats every LOOP[name] frames
#   (things move a whole number of laps per loop), so frame LOOP is frame 0 again;
# - simulations (fire, life) can't repeat, so the last frames run on into a crossfade back to the start.
LOOP = {"plasma": 32, "starfield": 32, "spark": 32, "matrix": 84, "confetti": 40}
MS = {"plasma": 60, "starfield": 50, "spark": 70, "matrix": 60, "confetti": 60, "fire": 60, "life": 110}
PERIODIC = tuple(LOOP)
MATRIX_LAP = H + 10          # a drop's head runs from the top to 10 px below the bottom (its tail clears)
CONFETTI_LAP = H + 8


def _state(name: str):
    rng = random.Random(1)
    if name == "matrix":      # 84 frames x 1, 1.5 or 2 px/frame = 2, 3 or 4 whole laps of 42 px
        return [(rng.randrange(W), rng.randrange(MATRIX_LAP), rng.choice((1.0, 1.5, 2.0))) for _ in range(18)]
    if name == "starfield":
        return [(rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(0.05, 1)) for _ in range(60)]
    if name == "confetti":    # laps per loop (1 or 2) and sway cycles per loop (1 or 2) are whole numbers
        return [(rng.uniform(0, W), rng.randrange(CONFETTI_LAP), rng.choice((1, 1, 2)), rng.uniform(0, 6.28),
                 rng.choice((1, 2)), rng.choice(PALETTE)) for _ in range(45)]
    if name == "spark":
        return [(rng.randrange(W), rng.randrange(H), rng.uniform(0, 6.28), rng.choice(PALETTE)) for _ in range(40)]
    return None


def _draw(name: str, t: int, st) -> Image.Image:
    n = LOOP[name]
    t %= n                  # exact repeat, no float drift in sin(2*pi*t/n)
    im = Image.new("RGB", (W, H)); p = im.load()
    if name == "plasma":
        for x in range(W):
            for y in range(H):
                v = math.sin(x / 4 + t * 2 * math.pi / n) + math.sin(y / 5 - t * 2 * math.pi / n) \
                    + math.sin((x + y) / 6 + t * 4 * math.pi / n)
                p[x, y] = (int(128 + 127 * math.sin(v * 2)), int(128 + 127 * math.sin(v * 2 + 2)),
                           int(128 + 127 * math.sin(v * 2 + 4)))
    elif name == "matrix":
        for x, y0, sp in st:
            head = (y0 + t * sp) % MATRIX_LAP          # t * sp * n is a whole number of laps
            for k in range(10):
                y = int(head - k)
                if 0 <= y < H:
                    p[x, y] = (200, 255, 200) if k == 0 else (0, int(220 * (1 - k / 10)), 40)
    elif name == "starfield":
        for sx, sy, sz in st:
            z = (sz - t / n) % 1 + 0.02
            x, y = int(16 + sx / z * 8), int(16 + sy / z * 8)
            if 0 <= x < W and 0 <= y < H:
                b = int(255 * min(1, (1 - z) * 1.3))
                p[x, y] = (b, b, min(255, b + 40))
    elif name == "confetti":
        for x, y0, laps, ph, sway, c in st:
            yy = (y0 + t * laps * CONFETTI_LAP // n) % CONFETTI_LAP - 4
            xx = int(x + 2 * math.sin(ph + 2 * math.pi * sway * t / n)) % W
            if 0 <= yy < H:
                p[xx, yy] = c
    elif name == "spark":
        for x, y, ph, c in st:
            k = max(0.0, math.sin(ph + t * 2 * math.pi / n * 2))
            p[x, y] = tuple(int(v * k) for v in c)
    return im


def frame_at(name: str, t: int) -> Image.Image:
    """Frame t of a path effect; frame_at(name, t + LOOP[name]) is the same picture."""
    return _draw(name, t, _state(name))


def _crossfade_loop(sim: list[Image.Image], n: int, k: int) -> list[Image.Image]:
    """Turn n + k simulated frames into an n-frame loop: the last frame runs straight on into
    frame n of the simulation, which then fades into the start over the first k frames."""
    out = list(sim[:n])
    for i in range(k):
        out[i] = Image.blend(sim[n + i], sim[i], (i + 1) / (k + 1))
    return out


def _fire(n: int, k: int) -> list[Image.Image]:
    rng = random.Random(1)
    heat = [[0.0] * W for _ in range(H + 2)]
    frames = []
    for t in range(n + k + 20):
        for x in range(W):
            heat[H + 1][x] = rng.random() ** 0.6
        for y in range(H + 1):
            for x in range(W):
                heat[y][x] = max(0, (heat[y + 1][(x - 1) % W] + heat[y + 1][x] + heat[y + 1][(x + 1) % W]
                                     + heat[min(H + 1, y + 2)][x]) / 4.25 - 0.012)
        if t >= 20:
            im = Image.new("RGB", (W, H)); p = im.load()
            for y in range(H):
                for x in range(W):
                    v = heat[y][x]
                    p[x, y] = (int(min(255, v * 600)), int(min(255, max(0, v - 0.3) * 500)),
                               int(min(255, max(0, v - 0.65) * 700)))
            frames.append(im)
    return frames


def _life(n: int, k: int) -> list[Image.Image]:
    rng = random.Random(1)
    g = {(rng.randrange(W), rng.randrange(H)) for _ in range(300)}
    frames = []
    for _ in range(n + k):
        im = Image.new("RGB", (W, H)); p = im.load()
        for x, y in g:
            p[x, y] = mix(WARM, (80, 150, 255), (x + y) / 62)
        frames.append(im)
        cnt = {}
        for x, y in g:
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    if dx or dy:
                        c = ((x + dx) % W, (y + dy) % H)
                        cnt[c] = cnt.get(c, 0) + 1
        g = {c for c, v in cnt.items() if v == 3 or (v == 2 and c in g)}
    return frames


def effect_frames(name: str) -> tuple[list[Image.Image], int]:
    """One seamless loop of the effect and its frame time in ms."""
    if name in LOOP:
        st = _state(name)
        return [_draw(name, t, st) for t in range(LOOP[name])], MS[name]
    if name == "fire":
        return _crossfade_loop(_fire(32, 10), 32, 10), MS[name]
    if name == "life":
        return _crossfade_loop(_life(64, 16), 64, 16), MS[name]
    raise ValueError(f"unknown effect {name!r}; choose from {', '.join(EFFECTS)}")


EFFECTS = ("plasma", "fire", "matrix", "starfield", "confetti", "life", "spark")
