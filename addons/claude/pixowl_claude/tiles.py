"""Claude Code session tiles: the spinning spark (thinking), amber ! (needs you), green ✓
(done), red ✗ (error), and the multi-session grid. Ported from the original claude_pixel
renderer."""
from __future__ import annotations

import colorsys
import hashlib
import math
import random

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from pixowl.render.fonts import draw_text3x5, text_width3x5
from pixowl.render.gif import gif_bytes as _gif_bytes
from pixowl_claude.colors import COLOR_RGB as SESSION_COLORS

W = H = 32
NF = 16            # frames per loop
FRAME_MS = 85
SS = 4             # supersampling for anti-aliased shapes

CLAUDE = (217, 119, 87)
CLAUDE_HI = (255, 200, 165)
AMBER = (255, 160, 0)
GREEN = (40, 230, 120)
RED = (255, 50, 50)
GREY = (90, 90, 100)

TOOL_COLORS = [
    (("Read", "Grep", "Glob", "LS"), (70, 130, 255)),          # looking  → blue
    (("Edit", "Write", "MultiEdit", "NotebookEdit"), (255, 205, 40)),  # writing → yellow
    (("Bash",), (150, 255, 70)),                                # running  → lime
    (("Task", "Agent"), (190, 90, 255)),                        # delegating → purple
    (("WebFetch", "WebSearch"), (0, 215, 255)),                 # web      → cyan
    (("TodoWrite", "Skill"), (255, 255, 255)),                  # planning → white
]


def tool_color(name: str) -> tuple:
    if name.startswith("mcp__"):
        return (255, 70, 170)                                   # MCP      → pink
    for names, col in TOOL_COLORS:
        if name in names:
            return col
    return (150, 150, 150)


# Claude Code `/color` names → LED colours (tuned to read like the terminal colours)


def project_hue(key: str) -> tuple:
    h = int(hashlib.md5(key.encode()).hexdigest()[:6], 16) / 0xFFFFFF
    r, g, b = colorsys.hsv_to_rgb(h, 0.75, 1.0)
    return (int(r * 255), int(g * 255), int(b * 255))


def sc(c, k):
    return tuple(max(0, min(255, int(v * k))) for v in c)


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def wave(f, period=NF, phase=0.0):
    """0..1 sine wave over the loop."""
    return 0.5 + 0.5 * math.sin(2 * math.pi * f / period + phase)


# ---------------------------------------------------------------- primitives
def _glow(big: Image.Image, radius: float) -> Image.Image:
    blur = big.filter(ImageFilter.GaussianBlur(radius)).point(lambda v: int(v * 0.7))
    return ImageChops.add(big, blur)


def _down(big: Image.Image, w, h) -> Image.Image:
    return big.resize((w, h), Image.Resampling.BOX)


def spark(w, h, f, base=CLAUDE, hi=CLAUDE_HI, spin=True, energy=1.0, cy=None):
    """Claude-ish 8-ray spark: alternating long/short tapered rays, a glow that chases
    around the rays, slow rotation."""
    big = Image.new("RGB", (w * SS, h * SS))
    d = ImageDraw.Draw(big)
    cx = w * SS / 2
    cy = (cy if cy is not None else h / 2) * SS
    r = (min(w, h) / 2 - 1) * SS
    rot = (f / NF) * (math.pi / 2) if spin else 0.0   # 90° per loop (4-fold symmetric)
    for i in range(8):
        a = rot + i * math.pi / 4
        long_ray = i % 2 == 0
        breathe = 0.86 + 0.14 * math.sin(2 * math.pi * f / NF * 2 + i)
        length = r * (1.0 if long_ray else 0.62) * (breathe if energy > 0 else 1.0)
        chase = wave(f, NF, -i * math.pi / 4) if energy > 0 else 0.5
        col = sc(mix(base, hi, chase * energy), 0.55 + 0.45 * (chase if energy > 0 else 0.6))
        wb = r * (0.30 if long_ray else 0.24)
        wt = r * 0.05
        ux, uy = math.cos(a), math.sin(a)
        px_, py_ = -uy, ux
        b0 = r * 0.10
        pts = [
            (cx + ux * b0 + px_ * wb / 2, cy + uy * b0 + py_ * wb / 2),
            (cx + ux * length + px_ * wt / 2, cy + uy * length + py_ * wt / 2),
            (cx + ux * length - px_ * wt / 2, cy + uy * length - py_ * wt / 2),
            (cx + ux * b0 - px_ * wb / 2, cy + uy * b0 - py_ * wb / 2),
        ]
        d.polygon(pts, fill=col)
    cr = r * 0.16
    d.ellipse((cx - cr, cy - cr, cx + cr, cy + cr), fill=sc(hi, 0.9))
    big = _glow(big, SS * 1.2)
    return _down(big, w, h)


def checkmark(w, h, k=1.0, color=GREEN, progress=1.0, cy=None):
    big = Image.new("RGB", (w * SS, h * SS))
    d = ImageDraw.Draw(big)
    s = min(w, h) * SS
    ox, oy = (w * SS - s) / 2, ((cy if cy is not None else h / 2) * SS) - s / 2
    p1 = (ox + s * 0.18, oy + s * 0.52)
    p2 = (ox + s * 0.42, oy + s * 0.76)
    p3 = (ox + s * 0.84, oy + s * 0.26)
    lw = max(SS, int(s * 0.13))
    col = sc(color, k)
    seg1 = min(1.0, progress / 0.35)
    d.line([p1, (p1[0] + (p2[0] - p1[0]) * seg1, p1[1] + (p2[1] - p1[1]) * seg1)], fill=col, width=lw, joint="curve")
    if progress > 0.35:
        seg2 = (progress - 0.35) / 0.65
        d.line([p2, (p2[0] + (p3[0] - p2[0]) * seg2, p2[1] + (p3[1] - p2[1]) * seg2)], fill=col, width=lw, joint="curve")
    big = _glow(big, SS * 1.0)
    return _down(big, w, h)


def xmark(w, h, k=1.0, color=RED):
    big = Image.new("RGB", (w * SS, h * SS))
    d = ImageDraw.Draw(big)
    m = min(w, h) * SS * 0.25
    lw = max(SS, int(min(w, h) * SS * 0.13))
    d.line([(m, m), (w * SS - m, h * SS - m)], fill=sc(color, k), width=lw)
    d.line([(w * SS - m, m), (m, h * SS - m)], fill=sc(color, k), width=lw)
    return _down(_glow(big, SS), w, h)


def marching_border(img: Image.Image, f, color, dash=4):
    w, h = img.size
    px = img.load()
    perim = [(x, 0) for x in range(w)] + [(w - 1, y) for y in range(1, h)] + \
            [(x, h - 1) for x in range(w - 2, -1, -1)] + [(0, y) for y in range(h - 2, 0, -1)]
    for i, (x, y) in enumerate(perim):
        if ((i - f) // dash) % 2 == 0:
            px[x, y] = color


def bang(w, h, k):
    """Big exclamation mark."""
    big = Image.new("RGB", (w * SS, h * SS))
    d = ImageDraw.Draw(big)
    cx = w * SS / 2
    bw = max(SS * 2, w * SS * 0.16)
    top, bot = h * SS * 0.18, h * SS * 0.62
    d.rounded_rectangle((cx - bw / 2, top, cx + bw / 2, bot), radius=bw / 2, fill=sc(AMBER, k))
    dy = h * SS * 0.76
    d.ellipse((cx - bw / 2, dy, cx + bw / 2, dy + bw), fill=sc(AMBER, k))
    return _down(_glow(big, SS), w, h)


def bang_px(w, h, k):
    """Exclamation mark for small grid tiles, placed pixel by pixel. The smooth version
    (supersampled and glowing) smudges at ~10 px: the bar drifts off-centre and the dot
    runs into it. Here: a solid bar, a one-row gap and a square dot, centred, inside the
    tile's 1 px border."""
    img = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(img)
    bw = 2 if w % 2 == 0 else (3 if w >= 13 else 1)
    x0 = (w - bw) // 2
    col = sc(AMBER, k)
    dot_bot = h - 4                              # border/stripe row, one clear row, then the dot
    dot_top = dot_bot - bw + 1
    top = 2 if h < 14 else 3
    bar_bot = max(top, dot_top - 2)
    d.rectangle((x0, top, x0 + bw - 1, bar_bot), fill=col)
    d.rectangle((x0, dot_top, x0 + bw - 1, dot_bot), fill=col)
    return img


def burst(w, h, f, n=NF, seed=7, color=GREEN):
    """Particles exploding from centre + expanding ring, over n frames."""
    img = Image.new("RGB", (w * SS, h * SS))
    d = ImageDraw.Draw(img)
    rng = random.Random(seed)
    cx, cy = w * SS / 2, h * SS / 2
    t = f / n
    ring = t * max(w, h) * SS * 0.8
    d.ellipse((cx - ring, cy - ring, cx + ring, cy + ring), outline=sc(color, 1 - t), width=SS)
    for _ in range(28):
        a = rng.uniform(0, 2 * math.pi)
        sp = rng.uniform(0.4, 1.0) * max(w, h) * SS * 0.75
        c = mix((255, 255, 255), rng.choice([color, CLAUDE, AMBER, (120, 200, 255)]), min(1, t * 2))
        x, y = cx + math.cos(a) * sp * t, cy + math.sin(a) * sp * t + (t ** 2) * 6 * SS
        s = SS * 0.8 * (1 - t * 0.6)
        d.ellipse((x - s, y - s, x + s, y + s), fill=sc(c, 1 - t * 0.7))
    return _down(_glow(img, SS), w, h)


# ---------------------------------------------------------------- tiles
def tile_frames(sess: dict, w: int, h: int) -> list[Image.Image]:
    """Return NF frames for one session drawn into a w×h tile, with the session's colour
    along the bottom row. One session gets the same tile at 32x32."""
    state = sess.get("view_state", sess.get("state", "idle"))
    hue = SESSION_COLORS.get(sess.get("color") or "") or project_hue(sess.get("cwd", sess.get("id", "")))
    frames = []
    for f in range(NF):
        img = Image.new("RGB", (w, h))
        if state == "thinking":
            img.paste(spark(w, h - 1, f), (0, 0))
        elif state == "attention":
            k = 0.45 + 0.55 * wave(f, NF // 2)
            img.paste(bang(w, h, k) if min(w, h) >= 20 else bang_px(w, h, k), (0, 0))
            marching_border(img, f, AMBER)
        elif state == "done":
            img.paste(burst(w, h, f, NF), (0, 0))
        elif state == "ready":
            k = 0.55 + 0.45 * wave(f)
            if min(w, h) >= 9:
                img.paste(checkmark(w, h, k=k * 0.85), (0, 0))
            else:
                ImageDraw.Draw(img).rectangle((1, 1, w - 2, h - 2), fill=sc(GREEN, k * 0.6))
        elif state == "error":
            k = 0.5 + 0.5 * wave(f, NF // 2)
            img.paste(xmark(w, h, k=k), (0, 0))
        else:  # idle: dormant spark in the project's colour, breathing
            img.paste(spark(w, h, f, base=sc(hue, 0.35), hi=sc(hue, 0.6), spin=False, energy=0.0), (0, 0))
        if h >= 9:  # identity stripe: which session is this?
            ImageDraw.Draw(img).line((0, h - 1, w - 1, h - 1), fill=sc(hue, 0.8))
        frames.append(img)
    return frames


def grid_for(n: int) -> tuple[int, int]:
    if n <= 1: return (1, 1)
    if n == 2: return (2, 1)
    if n <= 4: return (2, 2)
    if n <= 6: return (3, 2)
    if n <= 9: return (3, 3)
    return (4, 4)


def _splits(total, k, gap=1):
    usable = total - gap * (k - 1)
    sizes = [usable // k + (1 if i < usable % k else 0) for i in range(k)]
    out, pos = [], 0
    for s in sizes:
        out.append((pos, s))
        pos += s + gap
    return out


def compose(sessions: list[dict]) -> list[Image.Image]:
    """Full-screen view for 1 session, tiled grid for many."""
    if len(sessions) <= 1:
        s = sessions[0] if sessions else {"state": "idle", "id": "none"}
        return tile_frames(s, W, H)
    cols, rows = grid_for(len(sessions))
    xs, ys = _splits(W, cols), _splits(H, rows)
    frames = [Image.new("RGB", (W, H)) for _ in range(NF)]
    for idx, sess in enumerate(sessions[: cols * rows]):
        (x, w), (y, h) = xs[idx % cols], ys[idx // cols]
        for f, tile in enumerate(tile_frames(sess, w, h)):
            frames[f].paste(tile, (x, y))
    return frames


# ---------------------------------------------------------------- free-form effects


KEY_COLORS = [c for _, c in TOOL_COLORS] + [(255, 70, 170), (150, 150, 150), CLAUDE, CLAUDE_HI, AMBER,
                                            GREEN, RED, (200, 200, 210), (255, 255, 255)]


def gif_bytes(frames, ms=FRAME_MS, colors=40) -> bytes:
    """Shared palette with the status/tool colours reserved so tiny details survive."""
    return _gif_bytes(frames, ms, colors=colors, reserve=KEY_COLORS)
