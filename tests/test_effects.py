import pytest
from PIL import ImageChops, ImageStat

from pixowl.render import effects
from pixowl.render.gif import gif_bytes


def _diff(a, b):
    return sum(ImageStat.Stat(ImageChops.difference(a.convert("RGB"), b.convert("RGB"))).mean)


@pytest.mark.parametrize("name", effects.PERIODIC)
def test_path_effects_repeat_exactly(name):
    """The frame after the last one is the first one again, so the loop has no seam."""
    frames, _ = effects.effect_frames(name)
    assert effects.frame_at(name, len(frames)).tobytes() == frames[0].tobytes()
    assert effects.frame_at(name, 1).tobytes() == frames[1].tobytes()


@pytest.mark.parametrize("name", [e for e in effects.EFFECTS if e not in effects.PERIODIC])
def test_simulations_wrap_no_harder_than_a_normal_step(name):
    frames, _ = effects.effect_frames(name)
    steps = [_diff(frames[i], frames[i + 1]) for i in range(len(frames) - 1)]
    assert _diff(frames[-1], frames[0]) <= max(steps)
    assert _diff(frames[-1], frames[0]) <= 1.5 * sorted(steps)[len(steps) // 2]


def test_every_effect_is_covered():
    assert {"plasma", "starfield", "spark", "matrix", "confetti"} <= set(effects.PERIODIC)


@pytest.mark.parametrize("name", effects.EFFECTS)
def test_effect_gifs_stay_small(name):
    frames, ms = effects.effect_frames(name)
    assert len(gif_bytes(frames, ms, colors=96)) < 120_000
