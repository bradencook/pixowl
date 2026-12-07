"""Messages drawn by pixowl itself, so a short one can sit still on the panel: the biggest
font whose word-wrapped lines fit, centred. Anything longer scrolls. Capitals only: the fonts
are tiny and capitals read best on 32 LEDs. Used by `pixowl say --fit` and the web app, whose
preview is this exact image."""
from __future__ import annotations

import colorsys
import re
from dataclasses import dataclass

from PIL import Image

from pixowl.render import H, W
from pixowl.render.fonts import FONT3x5
from pixowl.render.gif import encode_hold, gif_bytes

MAX_CHARS = 40
STYLES = ("fit", "scroll")
SCROLL_MS = 60

# Original to pixowl. Rows top to bottom, '#' = lit.
FONT5x7 = {
    "A": [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "B": ["####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."],
    "C": [".###.", "#...#", "#....", "#....", "#....", "#...#", ".###."],
    "D": ["####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."],
    "E": ["#####", "#....", "#....", "####.", "#....", "#....", "#####"],
    "F": ["#####", "#....", "#....", "####.", "#....", "#....", "#...."],
    "G": [".###.", "#...#", "#....", "#.###", "#...#", "#...#", ".####"],
    "H": ["#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "I": [".###.", "..#..", "..#..", "..#..", "..#..", "..#..", ".###."],
    "J": ["..###", "...#.", "...#.", "...#.", "...#.", "#..#.", ".##.."],
    "K": ["#...#", "#..#.", "#.#..", "##...", "#.#..", "#..#.", "#...#"],
    "L": ["#....", "#....", "#....", "#....", "#....", "#....", "#####"],
    "M": ["#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"],
    "N": ["#...#", "#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#"],
    "O": [".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "P": ["####.", "#...#", "#...#", "####.", "#....", "#....", "#...."],
    "Q": [".###.", "#...#", "#...#", "#...#", "#.#.#", "#..#.", ".##.#"],
    "R": ["####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"],
    "S": [".####", "#....", "#....", ".###.", "....#", "....#", "####."],
    "T": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."],
    "U": ["#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "V": ["#...#", "#...#", "#...#", "#...#", "#...#", ".#.#.", "..#.."],
    "W": ["#...#", "#...#", "#...#", "#.#.#", "#.#.#", "#.#.#", ".#.#."],
    "X": ["#...#", "#...#", ".#.#.", "..#..", ".#.#.", "#...#", "#...#"],
    "Y": ["#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."],
    "Z": ["#####", "....#", "...#.", "..#..", ".#...", "#....", "#####"],
    "0": [".###.", "#...#", "#..##", "#.#.#", "##..#", "#...#", ".###."],
    "1": ["..#..", ".##..", "..#..", "..#..", "..#..", "..#..", ".###."],
    "2": [".###.", "#...#", "....#", "...#.", "..#..", ".#...", "#####"],
    "3": ["#####", "...#.", "..#..", "...#.", "....#", "#...#", ".###."],
    "4": ["...#.", "..##.", ".#.#.", "#..#.", "#####", "...#.", "...#."],
    "5": ["#####", "#....", "####.", "....#", "....#", "#...#", ".###."],
    "6": ["..##.", ".#...", "#....", "####.", "#...#", "#...#", ".###."],
    "7": ["#####", "....#", "...#.", "..#..", ".#...", ".#...", ".#..."],
    "8": [".###.", "#...#", "#...#", ".###.", "#...#", "#...#", ".###."],
    "9": [".###.", "#...#", "#...#", ".####", "....#", "...#.", ".##.."],
    " ": ["....."] * 7,
    "!": ["..#..", "..#..", "..#..", "..#..", "..#..", ".....", "..#.."],
    "?": [".###.", "#...#", "....#", "...#.", "..#..", ".....", "..#.."],
    ".": [".....", ".....", ".....", ".....", ".....", ".....", "..#.."],
    ",": [".....", ".....", ".....", ".....", ".....", "..#..", ".#..."],
    "'": ["..#..", "..#..", ".....", ".....", ".....", ".....", "....."],
    '"': [".#.#.", ".#.#.", ".....", ".....", ".....", ".....", "....."],
    "-": [".....", ".....", ".....", ".###.", ".....", ".....", "....."],
    "+": [".....", "..#..", "..#..", "#####", "..#..", "..#..", "....."],
    ":": [".....", "..#..", ".....", ".....", ".....", "..#..", "....."],
    "/": ["....#", "....#", "...#.", "..#..", ".#...", "#....", "#...."],
    "%": ["##..#", "##..#", "...#.", "..#..", ".#...", "#..##", "#..##"],
    "$": ["..#..", ".####", "#.#..", ".###.", "..#.#", "####.", "..#.."],
    "&": [".##..", "#..#.", "#.#..", ".#...", "#.#.#", "#..#.", ".##.#"],
    "#": [".#.#.", ".#.#.", "#####", ".#.#.", "#####", ".#.#.", ".#.#."],
    "@": [".###.", "#...#", "#.###", "#.#.#", "#.###", "#....", ".###."],
    "(": ["...#.", "..#..", ".#...", ".#...", ".#...", "..#..", "...#."],
    ")": [".#...", "..#..", "...#.", "...#.", "...#.", "..#..", ".#..."],
    "=": [".....", ".....", "#####", ".....", "#####", ".....", "....."],
    "*": [".....", "#.#.#", ".###.", "#####", ".###.", "#.#.#", "....."],
}


@dataclass(frozen=True)
class Font:
    name: str
    glyph_w: int
    glyph_h: int
    scale: int
    glyphs: dict           # char -> list of rows of "1"/"#" bits

    @property
    def advance(self) -> int:
        return (self.glyph_w + 1) * self.scale - (self.scale - 1)   # one blank LED between letters

    @property
    def line_h(self) -> int:
        return self.glyph_h * self.scale + 1

    @property
    def chars_per_line(self) -> int:
        return (W + 1) // self.advance

    @property
    def max_lines(self) -> int:
        return (H + 1) // self.line_h

    def width(self, text: str) -> int:
        return len(text) * self.advance - 1 if text else 0

    def lit(self, ch: str):
        rows = self.glyphs.get(ch) or self.glyphs[" "]
        for gy, row in enumerate(rows):
            for gx, bit in enumerate(row):
                if bit in "1#":
                    for dx in range(self.scale):
                        for dy in range(self.scale):
                            yield gx * self.scale + dx, gy * self.scale + dy


def _rows3x5(bits: str) -> list[str]:
    return [bits[i:i + 3] for i in range(0, 15, 3)]


_SMALL = {ch: _rows3x5(b) for ch, b in FONT3x5.items() if ch == ch.upper()}
FONTS = (Font("big", 3, 5, 2, _SMALL), Font("medium", 5, 7, 1, FONT5x7), Font("small", 3, 5, 1, _SMALL))


def _clean(text: str) -> str:
    text = str(text or "").upper().replace("\r", "")
    text = "\n".join(re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")).strip()
    if not text.replace("\n", "").strip():
        raise ValueError("message: type something to show")
    if len(text) > MAX_CHARS:
        raise ValueError(f"message: at most {MAX_CHARS} characters (got {len(text)})")
    return text


def _wrap(text: str, per_line: int) -> list[str] | None:
    lines: list[str] = []
    for para in text.split("\n"):
        cur = ""
        for word in para.split(" "):
            if len(word) > per_line:
                return None
            if not cur:
                cur = word
            elif len(cur) + 1 + len(word) <= per_line:
                cur += " " + word
            else:
                lines.append(cur)
                cur = word
        lines.append(cur)
    return lines


def fit_layout(text: str) -> tuple[Font, list[str]] | None:
    """The biggest font whose word-wrapped lines fit on the panel, or None (it must scroll)."""
    text = _clean(text)
    for font in FONTS:
        lines = _wrap(text, font.chars_per_line)
        if lines is not None and len(lines) <= font.max_lines:
            return font, lines
    return None


def _colours(color: str, n: int) -> list[tuple[int, int, int]]:
    if color == "rainbow":
        return [tuple(int(v * 255) for v in colorsys.hsv_to_rgb((i * 0.13) % 1.0, 1.0, 1.0)) for i in range(n)]
    c = str(color or "").lstrip("#").lower()
    if not re.fullmatch(r"[0-9a-f]{6}", c):
        raise ValueError("message: colour must be a hex like ffc800, or rainbow")
    rgb = (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))
    return [rgb] * n


def _draw_line(img: Image.Image, font: Font, x: int, y: int, text: str, colours, first: int) -> None:
    px = img.load()
    for i, ch in enumerate(text):
        for gx, gy in font.lit(ch):
            xx, yy = x + i * font.advance + gx, y + gy
            if 0 <= xx < img.width and 0 <= yy < img.height:
                px[xx, yy] = colours[first + i]


def validate(text: str, color: str = "ffffff", style: str = "fit") -> None:
    """Raise ValueError for anything message_frames would refuse, without drawing."""
    if style not in STYLES:
        raise ValueError(f"message: style must be {' or '.join(STYLES)}")
    _colours(color, 1)
    _clean(text)


def message_frames(text: str, color: str = "ffffff", style: str = "fit"):
    """(frames, durations ms, style used). "fit" scrolls anyway when the text can't fit."""
    if style not in STYLES:
        raise ValueError(f"message: style must be {' or '.join(STYLES)}")
    text = _clean(text)
    colours = _colours(color, len(text))
    layout = fit_layout(text) if style == "fit" else None
    if layout:
        font, lines = layout
        img = Image.new("RGB", (W, H))
        y = (H - (len(lines) * font.line_h - 1)) // 2
        first = 0
        for line in lines:
            _draw_line(img, font, (W - font.width(line)) // 2, y, line, colours, first)
            first += len(line) + 1
            y += font.line_h
        return [img], [1000], "fit"
    font = FONTS[0]
    line = text.replace("\n", " ")
    colours = _colours(color, len(line)) if color == "rainbow" else colours
    strip = Image.new("RGB", (W + font.width(line) + W, H))
    _draw_line(strip, font, W, (H - font.glyph_h * font.scale) // 2, line, colours, 0)
    frames = [strip.crop((x, 0, x + W, H)) for x in range(strip.width - W + 1)]
    return frames, [SCROLL_MS] * len(frames), "scroll"


def message_gif(text: str, color: str = "ffffff", style: str = "fit") -> bytes:
    frames, durs, _ = message_frames(text, color, style)
    if len(frames) == 1:
        return encode_hold(frames * 2, [500, 500])
    return gif_bytes(frames, durs, colors=96)
