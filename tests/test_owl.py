import io

from PIL import Image

from pixowl.render import owl


def _all(img):
    return [img.getpixel((x, y)) for y in range(32) for x in range(32)]


def _lit(img):
    return [(x, y) for y in range(32) for x in range(32) if img.getpixel((x, y)) != (0, 0, 0)]


def test_owl_frames_32x32():
    frames, durs = owl.owl_frames()
    assert frames and len(frames) == len(durs)
    assert all(f.size == (32, 32) and f.mode == "RGB" for f in frames)


def test_owl_loop_length():
    _, durs = owl.owl_frames()
    assert 4000 <= sum(durs) <= 7000


def test_owl_is_a_small_head_in_the_middle():
    """A loading icon: a 13x10 head centred on black, not a panel-filling portrait."""
    lit = _lit(owl.owl_frames()[0][0])
    xs, ys = [p[0] for p in lit], [p[1] for p in lit]
    assert (min(xs), max(xs), min(ys), max(ys)) == (9, 21, 11, 20)


def test_owl_eyes_are_most_of_the_face():
    front = owl.owl_frames()[0][0]
    assert _all(front).count(owl.OWL_PALETTE["eye"]) >= 30        # two 5x5 eyes


def test_owl_front_is_symmetric():
    front = owl.owl_frames()[0][0]
    for y in range(32):
        for k in range(1, 7):
            assert front.getpixel((15 - k, y)) == front.getpixel((15 + k, y)), (y, k)


def test_owl_head_turn_has_back_view():
    frames, _ = owl.owl_frames()
    eye, beak, head = owl.OWL_PALETTE["eye"], owl.OWL_PALETTE["beak"], owl.OWL_PALETTE["head"]
    backs = [f for f in frames if eye not in _all(f) and beak not in _all(f)]
    assert backs and head in _all(backs[0])


def test_owl_tufts_move_with_the_turn():
    frames, _ = owl.owl_frames()
    tops = {tuple(x for x in range(32) if f.getpixel((x, 11)) != (0, 0, 0)) for f in frames}
    assert len(tops) >= 3


def test_owl_blink_is_one_thin_line_per_eye():
    frames, _ = owl.owl_frames()
    blink = frames[1]
    eye = owl.OWL_PALETTE["eye"]
    rows = {y for x, y in _lit(blink) if blink.getpixel((x, y)) == eye}
    assert len(rows) == 1


def test_owl_blue_is_bright_enough_to_see():
    r, g, b = owl.OWL_PALETTE["head"]
    assert b >= 150 and b > r and b > g


def test_owl_gif_small():
    data = owl.owl_gif()
    assert len(data) < 20_000
    assert Image.open(io.BytesIO(data)).n_frames <= 180
