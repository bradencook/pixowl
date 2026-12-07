import io

from PIL import Image

from glowl.render import owl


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
