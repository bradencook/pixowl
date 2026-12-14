"""pixowl's own clock faces. The panel can't keep time for a GIF, so the service pre-renders
the next 30 minutes and re-sends it every 10. FACES maps a clock_style name to its frame drawer."""
import io
import time

from PIL import Image

from pixowl.render import H, W
from pixowl.render.fonts import big_width, draw_big, draw_text3x5, text_width3x5

CLOCK_STEP = 10
CLOCK_SPAN_MIN = 30
WARM = (217, 119, 87)
WARM_NIGHT = (150, 82, 60)


def clock_frame(t: float, picture: Image.Image | None = None) -> Image.Image:
    lt = time.localtime(t)
    img = Image.new("RGB", (W, H))
    hm = f"{lt.tm_hour % 12 or 12}:{lt.tm_min:02d}"
    day = 7 <= lt.tm_hour < 19
    tc = WARM if day else WARM_NIGHT
    draw_big(img, (W - big_width(hm)) // 2 + 1, 10, hm, tc)
    date = f"{time.strftime('%a', lt).upper()} {lt.tm_mday}"
    draw_text3x5(img, (W - text_width3x5(date)) // 2 + 1, 2, date, (110, 100, 95) if day else (70, 62, 58))
    seg = lt.tm_sec // 10                       # minute progress, one segment per 10 s
    for k in range(6):
        c = tc if k < seg else ((40, 30, 26) if k > seg else tuple(v // 2 for v in tc))
        for x in range(2 + k * 5, 6 + k * 5):
            img.putpixel((x, 25), c)
    img.putpixel((2, 28) if lt.tm_hour < 12 else (29, 28), (90, 80, 160))   # am left / pm right
    return img


PIC_BG = (110, 185, 240)                        # sky blue
PIC_BG_NIGHT = (40, 70, 95)
PIC_TIME = (0, 0, 0)                            # unlit LEDs: the most contrast on the sky
PIC_BOX = (1, 1, 18, 31)                        # where the picture goes: left side, 1px border


def _outside(pic: Image.Image, bg) -> set:
    """Pixels joined to the picture's edge through background-coloured pixels: what's around the
    drawing, as opposed to the same colour enclosed inside it."""
    differs = lambda c: sum(abs(x - y) for x, y in zip(c, bg)) > 60
    w, h = pic.size
    todo = [(x, y) for x in range(w) for y in (0, h - 1)] + [(x, y) for x in (0, w - 1) for y in range(h)]
    seen: set = set()
    while todo:
        x, y = todo.pop()
        if (x, y) in seen or not (0 <= x < w and 0 <= y < h) or differs(pic.getpixel((x, y))):
            continue
        seen.add((x, y))
        todo += [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]
    return seen


def _place_picture(img: Image.Image, pic: Image.Image, night: bool) -> None:
    """Put the picture's drawing centred in PIC_BOX, pixel for pixel when it fits. Its background
    (the corner colour, wherever it reaches from the edge) becomes the sky; the same colour enclosed
    inside the drawing is kept."""
    pic = pic.convert("RGB")
    corners = [pic.getpixel(c) for c in ((0, 0), (pic.width - 1, 0), (0, pic.height - 1), (pic.width - 1, pic.height - 1))]
    bg = max(set(corners), key=corners.count)
    outside = _outside(pic, bg)
    pts = [(x, y) for y in range(pic.height) for x in range(pic.width) if (x, y) not in outside]
    if not pts:
        return
    box = (min(x for x, _ in pts), min(y for _, y in pts), max(x for x, _ in pts) + 1, max(y for _, y in pts) + 1)
    mask = Image.new("L", pic.size, 0)
    for xy in pts:
        mask.putpixel(xy, 255)
    pic, mask = pic.crop(box), mask.crop(box)
    bw, bh = PIC_BOX[2] - PIC_BOX[0], PIC_BOX[3] - PIC_BOX[1]
    if pic.width > bw or pic.height > bh:
        k = min(bw / pic.width, bh / pic.height)
        size = (max(1, round(pic.width * k)), max(1, round(pic.height * k)))
        pic, mask = pic.resize(size, Image.Resampling.LANCZOS), mask.resize(size, Image.Resampling.NEAREST)
    ox, oy = PIC_BOX[0] + (bw - pic.width) // 2, PIC_BOX[1] + (bh - pic.height) // 2
    for y in range(pic.height):
        for x in range(pic.width):
            if mask.getpixel((x, y)):
                c = pic.getpixel((x, y))
                img.putpixel((ox + x, oy + y), tuple(v // 2 for v in c) if night else c)


def picture_frame(t: float, picture: Image.Image | None = None) -> Image.Image:
    """A light face: a saved picture on the left, hours over minutes on the right, both centred top to bottom."""
    lt = time.localtime(t)
    night = not 7 <= lt.tm_hour < 19
    img = Image.new("RGB", (W, H), PIC_BG_NIGHT if night else PIC_BG)
    if picture is not None:
        _place_picture(img, picture, night)
    hh, mm = str(lt.tm_hour % 12 or 12), f"{lt.tm_min:02d}"
    top = (H - 25) // 2                                             # two 11-row lines, 3 rows apart
    _draw_digits(img, W - 2 - _width5x7(hh), top + 1, hh, PIC_TIME)
    _draw_digits(img, W - 2 - _width5x7(mm), top + 14, mm, PIC_TIME)
    return img


# The picture clock's digits: 5x11, every stroke one pixel thick, middles on row 5.
CLOCK_DIGITS = {
    "0": [".###.", "#...#", "#...#", "#...#", "#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "1": ["..#..", ".##..", "#.#..", "..#..", "..#..", "..#..", "..#..", "..#..", "..#..", "..#..", "#####"],
    "2": [".###.", "#...#", "....#", "....#", "....#", "...#.", "..#..", ".#...", "#....", "#....", "#####"],
    "3": [".###.", "#...#", "....#", "....#", "....#", "..##.", "....#", "....#", "....#", "#...#", ".###."],
    "4": ["...#.", "..##.", ".#.#.", ".#.#.", "#..#.", "#..#.", "#####", "...#.", "...#.", "...#.", "...#."],
    "5": ["#####", "#....", "#....", "#....", "#....", "####.", "....#", "....#", "....#", "#...#", ".###."],
    "6": [".###.", "#...#", "#....", "#....", "#....", "####.", "#...#", "#...#", "#...#", "#...#", ".###."],
    "7": ["#####", "....#", "....#", "...#.", "...#.", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."],
    "8": [".###.", "#...#", "#...#", "#...#", "#...#", ".###.", "#...#", "#...#", "#...#", "#...#", ".###."],
    "9": [".###.", "#...#", "#...#", "#...#", "#...#", ".####", "....#", "....#", "....#", "#...#", ".###."],
}


def _width5x7(text: str) -> int:
    return len(text) * 6 - 1


def _draw_digits(img: Image.Image, x: int, y: int, text: str, color) -> None:
    for i, ch in enumerate(text):
        for gy, row in enumerate(CLOCK_DIGITS[ch]):
            for gx, bit in enumerate(row):
                if bit == "#":
                    img.putpixel((x + i * 6 + gx, y + gy), color)


FACES = {"custom": clock_frame, "picture": picture_frame}


def clock_gif(start: float, minutes=CLOCK_SPAN_MIN, step=CLOCK_STEP, face: str = "custom",
              picture: Image.Image | None = None) -> bytes:
    """Reads correctly if it starts playing at `start`: the first frame runs to the next
    step boundary so later frames line up. Identical neighbours merged, durations kept exact."""
    frames, durs = [], []
    t, end = start, start + minutes * 60
    while t < end:
        nxt = min((int(t) // step + 1) * step, end)
        frames.append(FACES[face](t, picture))
        durs.append(max(20, int(round((nxt - t) * 100)) * 10))
        t = nxt
    out_f, out_d = [frames[0]], [durs[0]]
    for f, d in zip(frames[1:], durs[1:]):
        if f.tobytes() == out_f[-1].tobytes():
            out_d[-1] += d
        else:
            out_f.append(f); out_d.append(d)
    b = io.BytesIO()
    out_f[0].save(b, "GIF", save_all=True, append_images=out_f[1:], duration=out_d, loop=0,
                  optimize=False, disposal=1)
    return b.getvalue()
