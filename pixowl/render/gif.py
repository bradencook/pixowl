"""GIF encoding tuned for a slow BLE link (~5-7 KB/s) and the panel's GIF player."""
import io
import os
from pathlib import Path

from PIL import Image, ImageOps, ImageSequence

from pixowl.render import H, W
from pixowl.render.knockout import knockout_bg

MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_SIDE = 2048


class InvalidImage(ValueError):
    """The file can't be shown on the panel (not an image, empty, too big)."""


def validate_image(path) -> None:
    p = Path(path)
    try:
        size = os.path.getsize(p)
    except OSError as e:
        raise InvalidImage(f"can't read {p.name}: {e.strerror}") from e
    if size > MAX_FILE_BYTES:
        raise InvalidImage(f"{p.name} is {size // 1_048_576} MB; the limit is 20 MB")
    try:
        with Image.open(p) as im:
            w, h = im.size
            if max(w, h) > MAX_SIDE:
                raise InvalidImage(f"{p.name} is {w}x{h}; the limit is {MAX_SIDE} px per side")
            n = 0
            for frame in ImageSequence.Iterator(im):   # decode every frame: catches truncated files
                frame.load()
                n += 1
    except InvalidImage:
        raise
    except Exception as e:
        raise InvalidImage(f"{p.name} isn't an image pixowl can read (damaged or unsupported)") from e
    if n < 1:
        raise InvalidImage(f"{p.name} has no frames")


def gif_bytes(frames, ms=85, colors=40, reserve=()) -> bytes:
    """ONE shared palette, no dithering: ~3-5x smaller than per-frame palettes.
    `reserve` = colours that must survive quantization exactly (small UI details)."""
    sheet = Image.new("RGB", (W * len(frames), H + (4 if reserve else 0)))
    for i, fr in enumerate(frames):
        sheet.paste(fr, (i * W, 0))
    if reserve:
        sw = max(1, sheet.width // len(reserve))
        for i, c in enumerate(reserve):
            sheet.paste(tuple(c), (i * sw, H, (i + 1) * sw, H + 4))
    pal = sheet.quantize(colors, method=Image.Quantize.MEDIANCUT)
    q = [fr.quantize(palette=pal, dither=Image.Dither.NONE) for fr in frames]
    b = io.BytesIO()
    q[0].save(b, "GIF", save_all=True, append_images=q[1:], duration=ms, loop=0, optimize=False, disposal=1)
    return b.getvalue()


def encode_hold(frames, durs, colors=96) -> bytes:
    """Shared-palette GIF where consecutive frames are never byte-identical, so Pillow can't
    merge them: the palette's upper half mirrors the lower half and every other frame flips
    one pixel to its mirror index (same colour). Lets a still hold for N seconds on the panel."""
    sheet = Image.new("RGB", (W * len(frames), H))
    for i, fr in enumerate(frames):
        sheet.paste(fr, (i * W, 0))
    pal = sheet.quantize(min(colors, 127), method=Image.Quantize.MEDIANCUT)
    base = (pal.getpalette() or [])[: 128 * 3]
    base += [0] * (128 * 3 - len(base))
    q = []
    for i, fr in enumerate(frames):
        p = fr.quantize(palette=pal, dither=Image.Dither.NONE)
        p.putpalette(base + base)
        if i % 2:
            p.putpixel((W - 1, H - 1), p.getpixel((W - 1, H - 1)) + 128)
        q.append(p)
    b = io.BytesIO()
    q[0].save(b, "GIF", save_all=True, append_images=q[1:], duration=durs, loop=0, optimize=False, disposal=1)
    return b.getvalue()


def _grid_lines(dark: list[float]) -> list[float]:
    """Centres of runs where a row/column is mostly dark (a grid line)."""
    runs: list[list[int]] = []
    for i, d in enumerate(dark):
        if d > 0.9:                  # a grid line crosses the whole picture; dark art never does
            if runs and i - runs[-1][-1] <= 1:
                runs[-1].append(i)
            else:
                runs.append([i])
    return [sum(r) / len(r) for r in runs]


def _grid_cells(img: Image.Image) -> tuple[Image.Image, tuple]:
    """Grid-paper pixel art (squares separated by dark lines) → one pixel per square, and the
    most common square colour (its background)."""
    rgb = img.convert("RGB")
    lum = rgb.convert("L")
    w, h = rgb.size
    px = lum.load()
    cols = _grid_lines([sum(px[x, y] < 80 for y in range(0, h, 2)) / len(range(0, h, 2)) for x in range(w)])
    rows = _grid_lines([sum(px[x, y] < 80 for x in range(0, w, 2)) / len(range(0, w, 2)) for y in range(h)])
    if len(cols) < 3 or len(rows) < 3:
        raise ValueError("no grid found in that picture (--grid is for pixel art drawn on grid paper)")
    out = Image.new("RGB", (len(cols) - 1, len(rows) - 1))
    counts: dict[tuple, int] = {}
    for j, (y0, y1) in enumerate(zip(rows, rows[1:])):
        for i, (x0, x1) in enumerate(zip(cols, cols[1:])):
            cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, max(1, (x1 - x0) / 4), max(1, (y1 - y0) / 4)
            region = rgb.crop((int(cx - rx), int(cy - ry), int(cx + rx) + 1, int(cy + ry) + 1))
            data = sorted(region.convert("RGB").tobytes()[k:k + 3] for k in range(0, region.width * region.height * 3, 3))
            c = tuple(data[len(data) // 2])                                     # median-ish: ignores stray lines
            out.putpixel((i, j), c)
            counts[c] = counts.get(c, 0) + 1
    return out, max(counts, key=counts.get)


def _differs(a, b) -> bool:
    return sum(abs(x - y) for x, y in zip(a, b)) > 60


def ungrid(img: Image.Image) -> Image.Image:
    """Grid-paper pixel art → the art at its true size, cropped to what's drawn."""
    cells, bg = _grid_cells(img)
    xs = [(x, y) for y in range(cells.height) for x in range(cells.width) if _differs(cells.getpixel((x, y)), bg)]
    if not xs:
        return cells
    return cells.crop((min(x for x, _ in xs), min(y for _, y in xs), max(x for x, _ in xs) + 1, max(y for _, y in xs) + 1))


def load_frames(path, fit=False, knockout=False, grid=False):
    """Any image/GIF → (32x32 RGB frames, durations ms). Transparent areas become black.
    grid: the picture is pixel art drawn on grid paper; keep it pixel for pixel, centred on its background."""
    validate_image(path)
    if grid:
        with Image.open(path) as im:
            cells, bg = _grid_cells(im)
            art = ungrid(im)
        if art.width > W or art.height > H:
            return [ImageOps.pad(art, (W, H), Image.Resampling.LANCZOS, color=bg)], [1000]
        frame = Image.new("RGB", (W, H), bg)
        frame.paste(art, ((W - art.width) // 2, (H - art.height) // 2))
        return [frame], [1000]
    frames, durs = [], []
    with Image.open(path) as im:
        for fr in ImageSequence.Iterator(im):
            rgba = fr.convert("RGBA")
            bg = Image.new("RGB", rgba.size)
            bg.paste(rgba, mask=rgba.getchannel("A"))
            if knockout:
                bg = knockout_bg(bg)
            frames.append(ImageOps.pad(bg, (W, H), Image.Resampling.LANCZOS, color=(0, 0, 0)) if fit
                          else ImageOps.fit(bg, (W, H), Image.Resampling.LANCZOS))
            durs.append(int(fr.info.get("duration", im.info.get("duration", 100)) or 100))
    return frames, durs


def prepare_file(path, fit=False, max_frames=48, knockout=False) -> bytes:
    """Any image/GIF → compact 32x32 GIF bytes for a one-off show."""
    frames, durs = load_frames(path, fit, knockout)
    if len(frames) == 1:
        return encode_hold(frames * 2, [500, 500])
    step = max(1, -(-len(frames) // max_frames))
    frames, ms = frames[::step], [sum(durs[i:i + step]) for i in range(0, len(durs), step)]
    return gif_bytes(frames, ms, colors=96)
