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


def effect_frames(name: str, n: int = 32) -> tuple[list[Image.Image], int]:
    rng = random.Random(1)
    frames = []
    if name == "plasma":
        for t in range(n):
            im = Image.new("RGB", (W, H)); p = im.load()
            for x in range(W):
                for y in range(H):
                    v = math.sin(x / 4 + t * 2 * math.pi / n) + math.sin(y / 5 - t * 2 * math.pi / n) \
                        + math.sin((x + y) / 6 + t * 4 * math.pi / n)
                    p[x, y] = (int(128 + 127 * math.sin(v * 2)), int(128 + 127 * math.sin(v * 2 + 2)),
                               int(128 + 127 * math.sin(v * 2 + 4)))
            frames.append(im)
        return frames, 60
    if name == "fire":
        heat = [[0.0] * W for _ in range(H + 2)]
        for t in range(n + 20):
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
        return frames, 60
    if name == "matrix":
        drops = [(rng.randrange(W), rng.uniform(0, H), rng.uniform(0.5, 1.5)) for _ in range(18)]
        for t in range(n):
            im = Image.new("RGB", (W, H)); p = im.load()
            for x, y0, sp in drops:
                head = (y0 + t * sp * 2) % (H + 10)
                for k in range(10):
                    y = int(head - k)
                    if 0 <= y < H:
                        p[x, y] = (200, 255, 200) if k == 0 else (0, int(220 * (1 - k / 10)), 40)
            frames.append(im)
        return frames, 70
    if name == "starfield":
        stars = [(rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(0.05, 1)) for _ in range(60)]
        for t in range(n):
            im = Image.new("RGB", (W, H)); p = im.load()
            for sx, sy, sz in stars:
                z = (sz - t / n) % 1 + 0.02
                x, y = int(16 + sx / z * 8), int(16 + sy / z * 8)
                if 0 <= x < W and 0 <= y < H:
                    b = int(255 * min(1, (1 - z) * 1.3))
                    p[x, y] = (b, b, min(255, b + 40))
            frames.append(im)
        return frames, 50
    if name == "confetti":
        bits = [(rng.uniform(0, W), rng.uniform(-H, 0), rng.uniform(0.6, 1.4), rng.uniform(0, 6.28),
                 rng.choice(PALETTE))
                for _ in range(45)]
        for t in range(n):
            im = Image.new("RGB", (W, H)); p = im.load()
            for x, y, sp, ph, c in bits:
                yy = int((y + t * sp * (H * 2 / n) * 1.0) % (H + 8)) - 4
                xx = int(x + 2 * math.sin(ph + t / 3)) % W
                if 0 <= yy < H:
                    p[xx, yy] = c
            frames.append(im)
        return frames, 60
    if name == "life":
        g = {(rng.randrange(W), rng.randrange(H)) for _ in range(300)}
        for t in range(n * 2):
            im = Image.new("RGB", (W, H)); p = im.load()
            for x, y in g:
                p[x, y] = mix(WARM, (80, 150, 255), (x + y) / 62)
            frames.append(im)
            cnt = {}
            for x, y in g:
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        if dx or dy:
                            k = ((x + dx) % W, (y + dy) % H)
                            cnt[k] = cnt.get(k, 0) + 1
            g = {c for c, v in cnt.items() if v == 3 or (v == 2 and c in g)}
        return frames, 110
    if name == "spark":
        stars = [(rng.randrange(W), rng.randrange(H), rng.uniform(0, 6.28), rng.choice(PALETTE)) for _ in range(40)]
        for t in range(n):
            im = Image.new("RGB", (W, H)); p = im.load()
            for x, y, ph, c in stars:
                k = max(0.0, math.sin(ph + t * 2 * math.pi / n * 2))
                p[x, y] = tuple(int(v * k) for v in c)
            frames.append(im)
        return frames, 70
    raise ValueError(f"unknown effect {name!r}; choose from {', '.join(EFFECTS)}")


EFFECTS = ("plasma", "fire", "matrix", "starfield", "confetti", "life", "spark")
