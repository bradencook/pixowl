import io

from PIL import Image

from glowl.render import owl

HEAD = (6, 0, 26, 15)      # x0, y0, x1, y1 (exclusive) — where the head lives
BODY = (6, 16, 26, 32)


def _region(img, box):
    x0, y0, x1, y1 = box
    return [img.getpixel((x, y)) for y in range(y0, y1) for x in range(x0, x1)]


def test_owl_frames_32x32():
    frames, durs = owl.owl_frames()
    assert frames and len(frames) == len(durs)
    assert all(f.size == (32, 32) and f.mode == "RGB" for f in frames)


def test_owl_loop_length():
    _, durs = owl.owl_frames()
    assert 9000 <= sum(durs) <= 13000


def test_owl_head_turn_has_back_view():
    frames, _ = owl.owl_frames()
    eye, beak = owl.OWL_PALETTE["eye"], owl.OWL_PALETTE["beak"]
    front_body = _region(frames[0], BODY)
    backs = [f for f in frames if eye not in _region(f, HEAD) and beak not in _region(f, HEAD)
             and _region(f, BODY) == front_body]
    assert backs, "expected a back-of-head frame with no eyes and an unchanged body"
    assert eye in _region(frames[0], HEAD)


def test_owl_gif_small():
    data = owl.owl_gif()
    assert len(data) < 60_000
    assert Image.open(io.BytesIO(data)).n_frames <= 180
