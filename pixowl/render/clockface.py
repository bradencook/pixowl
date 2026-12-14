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


def clock_frame(t: float) -> Image.Image:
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


# A sitting puppy, drawn for pixowl: floppy brown ears, cream muzzle, blue collar with a gold tag.
PUP = """
...D.......D...
..DDTTTTTTTDD..
.DDTTTTTTTTTDD.
.DDTTTTTTTTTDD.
.DDTTKTTTKTTDD.
.DDTTKTTTKTTDD.
.DDTTTWWWTTTDD.
.DDTTWWKWWTTDD.
..DTTWWWWWTTD..
...TTTWPWTTT...
....TTTTTTT....
....CCCGCCC....
...TTTTTTTTT...
..TTTTWWWTTTT..
..TTTWWWWWTTT..
.TTTTWWWWWTTTT.
.TTTTTWWWTTTTT.
.TTT.TT.TT.TTT.
.TTT.TT.TT.TTT.
WWWW.WW.WW.WWWW
""".strip().splitlines()
PUP_COLOURS = {"T": (196, 128, 64), "D": (110, 58, 26), "W": (245, 225, 190), "P": (255, 100, 130),
               "C": (40, 120, 255), "G": (255, 200, 0)}


def pup_frame(t: float) -> Image.Image:
    """The puppy bottom left; hours over minutes on the right; weekday top left, day of month bottom right."""
    lt = time.localtime(t)
    img = Image.new("RGB", (W, H))
    dim = not 7 <= lt.tm_hour < 19
    top = H - len(PUP)
    for y, row in enumerate(PUP):
        for x, ch in enumerate(row):
            if ch in PUP_COLOURS:
                c = PUP_COLOURS[ch]
                img.putpixel((x, top + y), tuple(v * 2 // 3 for v in c) if dim else c)
    digits, grey = ((170, 120, 30), (80, 80, 80)) if dim else ((255, 200, 60), (150, 150, 150))
    hh, mm = str(lt.tm_hour % 12 or 12), f"{lt.tm_min:02d}"
    draw_big(img, W - big_width(hh), 1, hh, digits)
    draw_big(img, W - big_width(mm), 13, mm, digits)
    draw_text3x5(img, 1, 2, time.strftime("%a", lt).upper(), grey)
    dd = str(lt.tm_mday)
    draw_text3x5(img, W - text_width3x5(dd), 26, dd, grey)
    return img


FACES = {"custom": clock_frame, "pup": pup_frame}


def clock_gif(start: float, minutes=CLOCK_SPAN_MIN, step=CLOCK_STEP, face: str = "custom") -> bytes:
    """Reads correctly if it starts playing at `start`: the first frame runs to the next
    step boundary so later frames line up. Identical neighbours merged, durations kept exact."""
    frames, durs = [], []
    t, end = start, start + minutes * 60
    while t < end:
        nxt = min((int(t) // step + 1) * step, end)
        frames.append(FACES[face](t))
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
