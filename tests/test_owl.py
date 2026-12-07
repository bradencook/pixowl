import io

from PIL import Image

from pixowl.render import owl


def _all(img):
    return [img.getpixel((x, y)) for y in range(32) for x in range(32)]


def test_owl_frames_32x32():
    frames, durs = owl.owl_frames()
    assert frames and len(frames) == len(durs)
    assert all(f.size == (32, 32) and f.mode == "RGB" for f in frames)


def test_owl_loop_length():
    _, durs = owl.owl_frames()
    assert 9000 <= sum(durs) <= 13000


def test_owl_is_a_big_head():
    """Head only: the front view fills most of the panel, with big detailed eyes."""
    front = owl.owl_frames()[0][0]
    lit = [(x, y) for y in range(32) for x in range(32) if front.getpixel((x, y)) != (0, 0, 0)]
    xs, ys = [p[0] for p in lit], [p[1] for p in lit]
    assert max(xs) - min(xs) >= 27 and max(ys) - min(ys) >= 24
    assert _all(front).count(owl.OWL_PALETTE["eye"]) >= 30      # two eyes, each ~4px across


def test_owl_head_turn_has_back_view():
    frames, _ = owl.owl_frames()
    eye, beak = owl.OWL_PALETTE["eye"], owl.OWL_PALETTE["beak"]
    backs = [f for f in frames if eye not in _all(f) and beak not in _all(f)]
    assert backs, "expected a back-of-head frame with no eyes and no beak"
    assert eye in _all(frames[0]) and beak in _all(frames[0])


def test_owl_gif_small():
    data = owl.owl_gif()
    assert len(data) < 60_000
    assert Image.open(io.BytesIO(data)).n_frames <= 180


def test_owl_has_big_ear_tufts():
    """Tufts reach the top rows of the panel, clearly separate (dark gap between them)."""
    front = owl.owl_frames()[0][0]
    top = [(x, y) for y in range(3) for x in range(32) if front.getpixel((x, y)) != (0, 0, 0)]
    assert len(top) >= 10
    assert all(front.getpixel((x, 0)) == (0, 0, 0) for x in range(12, 20))  # gap between tufts


def test_owl_no_lone_pixels_on_edges():
    """Clean silhouette: no row whose lit run is a single pixel (e.g. the bottom of the curve)."""
    for f in owl.owl_frames()[0]:
        for y in range(32):
            lit = [x for x in range(32) if f.getpixel((x, y)) != (0, 0, 0)]
            if lit:
                assert len(lit) >= 2, f"row {y} has a lone pixel"


def test_owl_plumage_is_blue_so_the_beak_pops():
    r, g, b = owl.OWL_PALETTE["head"]
    br, bg, bb = owl.OWL_PALETTE["beak"]
    assert b > r and b > g and br > bb


def test_owl_neck_runs_straight_off_the_bottom():
    """No curved chin: the bottom rows keep the same width all the way to the panel's edge."""
    front = owl.owl_frames()[0][0]
    widths = [sum(front.getpixel((x, y)) != (0, 0, 0) for x in range(32)) for y in range(27, 32)]
    assert widths[-1] >= 16 and len(set(widths)) == 1


def test_owl_blink_is_closed_lids_not_plumage():
    """A blink shows pale closed lids with a dark lash line, never plumage-coloured holes."""
    frames, _ = owl.owl_frames()
    front, blink = frames[0], frames[1]
    eye = owl.OWL_PALETTE["eye"]
    assert eye not in _all(blink)
    ex, ey = 9, 16                                       # inside the left eye
    region = [blink.getpixel((x, y)) for y in range(ey - 3, ey + 4) for x in range(ex - 3, ex + 4)]
    assert owl.OWL_PALETTE["face"] in region and owl.OWL_PALETTE["rim"] in region
    assert owl.OWL_PALETTE["head"] not in region and "lid" not in owl.OWL_PALETTE


def test_owl_chest_speckles_are_symmetric_facing_front():
    frames, _ = owl.owl_frames()
    im = frames[0].convert("RGB")             # frame 0 faces straight out; column 15 is the centre line
    for y in range(26, 32):
        row = [im.getpixel((x, y)) for x in range(32)]
        for k in range(1, 15):
            assert row[15 - k] == row[15 + k], f"row {y}, ±{k} from centre"


def test_owl_chest_bib_has_rounded_top_corners():
    frames, _ = owl.owl_frames()
    im = frames[0].convert("RGB")
    chest = owl.P["chest"]
    assert im.getpixel((6, 28)) != chest and im.getpixel((24, 28)) != chest     # corners cut
    assert im.getpixel((7, 28)) == chest and im.getpixel((23, 28)) == chest
    assert im.getpixel((6, 29)) == chest and im.getpixel((24, 29)) == chest     # sides stay straight
