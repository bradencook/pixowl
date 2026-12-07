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


def load_frames(path, fit=False, knockout=False):
    """Any image/GIF → (32x32 RGB frames, durations ms). Transparent areas become black."""
    validate_image(path)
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
