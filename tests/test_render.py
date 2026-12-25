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


def test_gallery_still_holds_ten_seconds_in_a_small_file(tmp_path):
    data, secs = gallery.gallery_gif(_png(tmp_path / "s.png"))
    d = _frames(data)
    assert secs == 10 and sum(d) == 10_000 and len(data) < 10_000
    two = tmp_path / "two.gif"                                  # how the library saves a still
    two.write_bytes(gif.encode_hold([Image.new("RGB", (32, 32), (200, 40, 40))] * 2, [500, 500]))
    assert gallery.gallery_gif(two)[1] == 10


def test_gallery_long_animation_capped(tmp_path):
    data, secs = gallery.gallery_gif(_anim(tmp_path / "a.gif", 400))
    assert len(_frames(data)) <= 180 and secs <= 30


def test_gallery_animation_is_one_loop_at_its_own_speed(tmp_path):
    # the turn comes from repeating the slot in the playlist, not from copies in the file
    src = _anim(tmp_path / "a.gif", 150)
    want = _frames(src.read_bytes())
    data, secs = gallery.gallery_gif(src)
    assert _frames(data) == want and abs(secs - sum(want) / 1000) < 0.01


def test_gallery_short_loop_is_sent_once_and_counted_as_the_panel_plays_it(tmp_path):
    # Verified 2026-12-24: the panel played a 2 s GIF three times per playlist entry.
    src = _anim(tmp_path / "a.gif", 50)                             # 2 s
    data, secs = gallery.gallery_gif(src)
    assert _frames(data) == _frames(src.read_bytes()) and secs == 6.0


def test_playlist_repeats_a_slot_to_fill_its_turn():
    assert gallery.playlist_entries([(1, 30.0), (2, 10.0), (30, None)]) == [1, 2, 2, 2, 30]
    assert gallery.playlist_entries([(1, 6.0)]) == [1] * 5


def test_playlist_stays_within_what_the_panel_is_known_to_take():
    many = gallery.playlist_entries([(s, 5.0) for s in range(1, 11)])
    assert len(many) == gallery.PLAYLIST_MAX_ENTRIES and set(many) == set(range(1, 11))
    assert many == sorted(many)                                       # still one run per slot
    full = gallery.playlist_entries([(s, 5.0) for s in range(1, 30)] + [(30, None)])
    assert full == list(range(1, 31))


def test_item_hash_is_the_file_and_the_encoder(tmp_path):
    p = _png(tmp_path / "s.png")
    opts = ["v10-loop", 300]
    assert gallery.item_hash(p, opts) == hashlib.sha1(p.read_bytes() + json.dumps(opts).encode()).hexdigest()[:16]
    assert gallery.GALLERY_ENCODER == "v10-loop"     # bumping this re-uploads everyone's saved slots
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



def _grid_art(cells, cell=20, line=2):
    """Grid-paper pixel art like the ones online: white squares, dark grid lines, some cells filled."""
    from PIL import Image
    rows, cols = len(cells), len(cells[0])
    img = Image.new("RGB", (cols * cell + line, rows * cell + line), (250, 250, 250))
    px = img.load()
    pal = {"K": (0, 0, 0), "R": (230, 20, 10), ".": (250, 250, 250)}
    for y in range(img.height):
        for x in range(img.width):
            if x % cell < line or y % cell < line:
                px[x, y] = (20, 20, 20)
            else:
                px[x, y] = pal[cells[y // cell][x // cell]]
    return img


ART = ["......",
       ".KKK..",
       ".K.R..",
       ".KKK..",
       "......"]


def test_ungrid_reads_grid_paper_pixel_art_at_its_true_size():
    from pixowl.render.gif import ungrid
    small = ungrid(_grid_art(ART))
    assert small.size == (3, 3)                                     # cropped to what's drawn
    assert small.getpixel((0, 0)) == (0, 0, 0) and small.getpixel((2, 1))[0] > 200
    assert min(small.getpixel((1, 1))) > 200                        # the white cell stays white


def test_add_with_grid_keeps_the_art_pixel_for_pixel(tmp_path):
    from pixowl.render.gif import load_frames
    f = tmp_path / "art.png"
    _grid_art(ART).save(f)
    (frame,), _ = load_frames(f, grid=True)
    assert frame.size == (32, 32)
    assert frame.getpixel((0, 0))[0] > 200                          # sits on its own background
    assert frame.getpixel((14, 14)) == (0, 0, 0) and frame.getpixel((16, 15))[0] > 200


def test_picture_clock_puts_the_picture_beside_the_time_on_a_light_background():
    import time as _t
    from PIL import Image
    from pixowl.render import clockface
    assert set(clockface.FACES) == {"custom", "picture"}
    pic = Image.new("RGB", (32, 32), (255, 255, 255))
    for y in range(10, 22):
        pic.putpixel((8, y), (0, 0, 0))                             # a dark line on white
    t = _t.mktime((2026, 12, 14, 10, 48, 0, 0, 0, -1))
    a = clockface.FACES["picture"](t, pic)
    b = clockface.FACES["picture"](t + 60, pic)
    assert a.getpixel((0, 31)) == clockface.PIC_BG                  # the picture's white becomes the background
    assert (0, 0, 0) in [a.getpixel((x, y)) for x in range(18) for y in range(32)]
    assert a.crop((0, 0, 18, 32)).tobytes() == b.crop((0, 0, 18, 32)).tobytes()
    assert a.crop((19, 0, 32, 32)).tobytes() != b.crop((19, 0, 32, 32)).tobytes()
    assert {a.getpixel((x, y)) for x in range(19, 32) for y in range(32)} == {clockface.PIC_BG, (0, 0, 0)}
    rows = [y for y in range(32) if any(a.getpixel((x, y)) == (0, 0, 0) for x in range(19, 32))]
    assert 22 <= rows[-1] - rows[0] + 1 <= 26                       # two 11-row lines with a gap
    assert clockface.clock_gif(t, minutes=1, face="picture", picture=pic)[:3] == b"GIF"


def test_picture_clock_keeps_a_one_pixel_border_around_the_picture_and_the_time():
    import time as _t
    from PIL import Image
    from pixowl.render import clockface
    pic = Image.new("RGB", (19, 26), (255, 255, 255))               # white around a dark 17x24 shape
    pic.paste((0, 0, 0), (1, 1, 18, 25))
    for hm in ((10, 48), (12, 0), (9, 5)):
        img = clockface.FACES["picture"](_t.mktime((2026, 12, 14, *hm, 0, 0, 0, -1)), pic)
        edge = [img.getpixel((x, y)) for x in range(32) for y in range(32) if x in (0, 31) or y in (0, 31)]
        assert set(edge) == {clockface.PIC_BG}
        assert {img.getpixel((18, y)) for y in range(32)} == {clockface.PIC_BG}   # picture and time never touch
        assert {img.getpixel((30, y)) for y in range(32)} == {clockface.PIC_BG}   # time sits 1px in from the border
        for x0, x1 in ((0, 18), (19, 32)):                          # no date; both centred top to bottom
            rows = [y for y in range(32) if any(img.getpixel((x, y)) != clockface.PIC_BG for x in range(x0, x1))]
            assert abs(rows[0] - (31 - rows[-1])) <= 1


def test_picture_clock_keeps_white_inside_the_drawing_and_turns_the_outside_sky():
    import time as _t
    from PIL import Image
    from pixowl.render import clockface
    pic = Image.new("RGB", (32, 32), (255, 255, 255))
    for i in range(10, 21):                                          # a dark square ring with white inside
        for a, b in ((i, 10), (i, 20), (10, i), (20, i)):
            pic.putpixel((a, b), (0, 0, 0))
    img = clockface.FACES["picture"](_t.mktime((2026, 12, 14, 10, 48, 0, 0, 0, -1)), pic)
    assert clockface.PIC_BG[2] > clockface.PIC_BG[0]                 # sky blue
    assert img.getpixel((0, 0)) == clockface.PIC_BG
    ring = [(x, y) for x in range(18) for y in range(32) if img.getpixel((x, y)) == (0, 0, 0)]
    cx = (min(x for x, _ in ring) + max(x for x, _ in ring)) // 2
    cy = (min(y for _, y in ring) + max(y for _, y in ring)) // 2
    assert img.getpixel((cx, cy)) == (255, 255, 255)


def test_clock_digits_have_one_pixel_strokes_and_a_plain_zero():
    from pixowl.render import clockface
    assert set(clockface.CLOCK_DIGITS) == set("0123456789")
    for d, rows in clockface.CLOCK_DIGITS.items():
        assert len(rows) == 11 and all(len(r) == 5 for r in rows), d
        lit = {(x, y) for y, r in enumerate(rows) for x, ch in enumerate(r) if ch == "#"}
        assert not any({(x + 1, y), (x, y + 1), (x + 1, y + 1)} <= lit for x, y in lit), d   # no 2x2 blobs
    zero = clockface.CLOCK_DIGITS["0"]
    assert all(r[1:4] == "..." for r in zero[1:-1])                                         # no slash
