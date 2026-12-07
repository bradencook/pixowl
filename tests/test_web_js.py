"""The web app's browser code, run with Node (skipped where Node isn't installed)."""
import base64
import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="node is not installed")


def _node(*args):
    return subprocess.run([NODE, *map(str, args)], cwd=ROOT, capture_output=True, text=True, timeout=60)


def _expected(path: Path) -> dict:
    """Pillow's own reading of the GIF: composed RGBA frames and their delays."""
    frames = []
    with Image.open(path) as im:
        for i in range(im.n_frames):
            im.seek(i)
            frames.append({"rgba": base64.b64encode(im.convert("RGBA").tobytes()).decode(),
                           "delay": im.info.get("duration") or 100})
        return {"width": im.width, "height": im.height, "frames": frames}


def _noise(w, h, seed):
    rnd = random.Random(seed)
    im = Image.new("RGB", (w, h))
    im.putdata([(rnd.randrange(256), rnd.randrange(256), rnd.randrange(256)) for _ in range(w * h)])
    return im


def _cases(d: Path):
    # a still photo-like image: a full 256-colour table, so LZW codes grow to 12 bits and reset
    p = d / "noise.gif"; _noise(97, 61, 1).save(p); yield p
    # animation, one shared palette, a delay per frame
    frames = [Image.new("RGB", (40, 30), c) for c in [(255, 0, 0), (0, 255, 0), (0, 0, 255)]]
    for i, f in enumerate(frames):
        f.paste((255, 255, 255), (i * 10, 5, i * 10 + 8, 20))
    p = d / "anim.gif"
    frames[0].save(p, save_all=True, append_images=frames[1:], duration=[100, 250, 40], loop=0)
    yield p
    # transparency with each disposal mode, and frames smaller than the canvas
    for disposal in (1, 2, 3):
        base = Image.new("P", (32, 32), 0)
        base.putpalette([0, 0, 0, 255, 0, 0, 0, 255, 0, 0, 0, 255] + [0] * 756)
        fr = [base.copy() for _ in range(4)]
        for i, f in enumerate(fr):
            for x in range(4 + i * 6, 10 + i * 6):
                for y in range(4, 28):
                    f.putpixel((x, y), 1 + i % 3)
        p = d / f"disposal{disposal}.gif"
        fr[0].save(p, save_all=True, append_images=fr[1:], duration=80, loop=0, transparency=0,
                   disposal=disposal, optimize=True)
        yield p
    # different palettes per frame (local colour tables)
    fr = [_noise(24, 24, s).quantize(16) for s in range(3)]
    p = d / "local.gif"
    fr[0].save(p, save_all=True, append_images=fr[1:], duration=120, loop=0)
    yield p


def test_gif_decoder_matches_pillow(tmp_path):
    for gif in _cases(tmp_path):
        exp = gif.with_suffix(".json")
        exp.write_text(json.dumps(_expected(gif)))
        r = _node("tests/web/gif_check.mjs", gif, exp)
        assert r.returncode == 0 and r.stdout.strip() == "ok", f"{gif.name}: {r.stdout}{r.stderr}"


def test_browser_unit_tests_pass():
    files = sorted(str(f.relative_to(ROOT)) for f in (ROOT / "tests" / "web").glob("*.test.mjs"))
    assert files
    r = _node("--test", *files)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
