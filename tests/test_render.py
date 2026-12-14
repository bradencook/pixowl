import hashlib
import io
import json

import pytest
from PIL import Image

from pixowl.render import clockface, gallery, gif, knockout


def _png(path, size=(32, 32), color=(200, 40, 40)):
    Image.new("RGB", size, color).save(path)
    return path


def _anim(path, n):
    frames = []
    for i in range(n):
        im = Image.new("RGB", (32, 32))
        for x in range(32):
            for y in range(32):
                im.putpixel((x, y), ((x * 8 + i * 3) % 256, (y * 8 + i * 5) % 256, (i * 7) % 256))
        frames.append(im)
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=40, loop=0)
    return path


def _frames(data):
    im = Image.open(io.BytesIO(data)); d = []
    try:
        while True:
            d.append(im.info.get("duration", 0)); im.seek(im.tell() + 1)
    except EOFError:
        pass
    return d


def test_gallery_still_is_30s(tmp_path):
    data, secs = gallery.gallery_gif(_png(tmp_path / "s.png"))
    d = _frames(data)
    assert abs(secs - 30) <= 0.5 and abs(sum(d) / 1000 - 30) <= 0.5
    assert len(d) <= 30


def test_gallery_long_animation_capped(tmp_path):
    data, _ = gallery.gallery_gif(_anim(tmp_path / "a.gif", 400))
    assert len(_frames(data)) <= 180
    assert len(data) <= 150_000


def test_item_hash_matches_legacy(tmp_path):
    p = _png(tmp_path / "s.png")
    opts = [30.0, "crop", True, "v8-30s-180f", 300, 0.6]
    legacy = hashlib.sha1(p.read_bytes() + json.dumps(opts).encode()).hexdigest()[:16]
    assert gallery.item_hash(p, opts) == legacy
    assert gallery.GALLERY_ENCODER == "v8-30s-180f"
    assert (gallery.GALLERY_MAX_SLOTS, gallery.OWL_SLOT) == (29, 30)  # panel has exactly 30 slots


def test_knockout_white_bg_keeps_white_body():
    im = Image.new("RGB", (32, 32), (255, 255, 255))
    for x in range(8, 24):
        for y in range(8, 24):
            edge = x in (8, 23) or y in (8, 23)
            im.putpixel((x, y), (0, 0, 0) if edge else (255, 255, 255))
    out = knockout.knockout_bg(im)
    assert out.getpixel((0, 0)) == (0, 0, 0)
    assert out.getpixel((16, 16)) == (255, 255, 255)


def test_clock_gif_first_frame_aligns():
    data = clockface.clock_gif(start=1000.0 + 3.0)
    d = _frames(data)
    assert d[0] == 7000
    assert abs(sum(d) / 1000 - 30 * 60) <= 1


def test_validate_rejects_non_image(tmp_path):
    p = tmp_path / "x.gif"; p.write_text("definitely not a gif")
    with pytest.raises(gif.InvalidImage):
        gif.validate_image(p)


def test_validate_rejects_huge(tmp_path):
    p = _png(tmp_path / "big.png", size=(4000, 4000))
    with pytest.raises(gif.InvalidImage):
        gif.validate_image(p)


def test_validate_accepts_normal(tmp_path):
    gif.validate_image(_png(tmp_path / "ok.png", size=(64, 64)))


def test_clock_faces_include_the_pup_and_it_tells_the_time():
    import time as _t
    from pixowl.render import clockface
    assert set(clockface.FACES) >= {"custom", "pup"}
    a = clockface.FACES["pup"](_t.mktime((2026, 12, 14, 10, 48, 0, 0, 0, -1)))
    b = clockface.FACES["pup"](_t.mktime((2026, 12, 14, 10, 49, 0, 0, 0, -1)))
    assert a.size == (32, 32) and a.tobytes() != b.tobytes()
    assert a.crop((0, 10, 16, 32)).tobytes() == b.crop((0, 10, 16, 32)).tobytes()   # the pup stays put
    assert clockface.clock_gif(0, minutes=1, face="pup")[:3] == b"GIF"
