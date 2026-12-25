import io

import pytest
from PIL import Image

from pixowl.render import message


def lit_rows(img):
    return [y for y in range(32) if any(img.getpixel((x, y)) != (0, 0, 0) for x in range(32))]


def lit_cols(img):
    return [x for x in range(32) if any(img.getpixel((x, y)) != (0, 0, 0) for y in range(32))]


def test_short_word_uses_the_big_font_on_one_line():
    font, lines = message.fit_layout("open")
    assert font.name == "big" and lines == ["OPEN"]


def test_three_short_words_stack_in_the_big_font():
    font, lines = message.fit_layout("HALF OFF RUGS")
    assert font.name == "big" and lines == ["HALF", "OFF", "RUGS"]


def test_a_longer_message_steps_down_to_a_smaller_font():
    font, lines = message.fit_layout("SALE ENDS SUNDAY")
    assert font.name in ("medium", "small")
    assert all(len(l) <= font.chars_per_line for l in lines) and len(lines) <= font.max_lines


def test_words_too_long_for_every_font_do_not_fit():
    assert message.fit_layout("EXTRAORDINARILY") is None


def test_too_many_words_do_not_fit():
    assert message.fit_layout("one two three four five six seven eight") is None


def test_user_line_breaks_are_kept():
    font, lines = message.fit_layout("HI\nYOU")
    assert lines == ["HI", "YOU"]


def test_fit_frame_is_centred():
    frames, durs, style = message.message_frames("OPEN", "28e678", "fit")
    assert style == "fit" and len(frames) == 1
    rows, cols = lit_rows(frames[0]), lit_cols(frames[0])
    assert abs(rows[0] - (31 - rows[-1])) <= 1 and abs(cols[0] - (31 - cols[-1])) <= 1
    assert frames[0].getpixel((cols[0], rows[0])) in ((0x28, 0xE6, 0x78), (0, 0, 0))


def test_fit_falls_back_to_scrolling_when_it_cannot_fit():
    frames, durs, style = message.message_frames("EXTRAORDINARILY", "ffffff", "fit")
    assert style == "scroll" and len(frames) > 32


def test_scroll_moves_one_pixel_per_frame_and_starts_and_ends_blank():
    frames, durs, style = message.message_frames("HI", "ffffff", "scroll")
    assert style == "scroll"
    assert not lit_cols(frames[0]) and not lit_cols(frames[-1])
    mid = len(frames) // 2
    a, b = lit_cols(frames[mid]), lit_cols(frames[mid + 1])
    assert a[0] - b[0] == 1


def test_rainbow_gives_letters_different_colours():
    frames, _, _ = message.message_frames("ABC", "rainbow", "fit")
    colours = {frames[0].getpixel((x, y)) for x in range(32) for y in range(32)} - {(0, 0, 0)}
    assert len(colours) >= 3


def test_message_gif_is_a_32x32_gif():
    data = message.message_gif("OPEN", "ffc800", "fit")
    with Image.open(io.BytesIO(data)) as im:
        assert im.format == "GIF" and im.size == (32, 32)


@pytest.mark.parametrize("bad", ["", "   ", "x" * 41])
def test_bad_text_is_rejected(bad):
    with pytest.raises(ValueError):
        message.message_frames(bad, "ffffff", "fit")


def test_bad_colour_and_style_are_rejected():
    with pytest.raises(ValueError):
        message.message_frames("HI", "orange", "fit")
    with pytest.raises(ValueError):
        message.message_frames("HI", "ffffff", "wobble")


def test_every_medium_glyph_is_5x7():
    for ch, rows in message.FONT5x7.items():
        assert len(rows) == 7 and all(len(r) == 5 and set(r) <= {".", "#"} for r in rows), ch


def test_lowercase_and_unknown_characters_render_without_error():
    frames, _, _ = message.message_frames("café ☕ $5!", "ffffff", "fit")
    assert frames
