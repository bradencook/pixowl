"""A tiny 3x5 pixel font (digits, capitals, a few symbols) and a 2x 'big' variant for clocks."""
from PIL import Image

FONT3x5 = {
    "0": "111101101101111", "1": "010110010010111", "2": "111001111100111",
    "3": "111001111001111", "4": "101101111001001", "5": "111100111001111",
    "6": "111100111101111", "7": "111001010010010", "8": "111101111101111",
    "9": "111101111001111", ":": "000010000010000", "m": "000111111101101",
    "s": "000011010001110", "h": "100100111101101", "!": "010010010000010",
    " ": "000000000000000", "+": "000010111010000", "/": "001001010100100",
    ".": "000000000000010",
    "A": "010101111101101", "B": "110101110101110", "C": "011100100100011", "D": "110101101101110",
    "E": "111100110100111", "F": "111100110100100", "G": "011100101101011", "H": "101101111101101",
    "I": "111010010010111", "J": "001001001101010", "K": "101101110101101", "L": "100100100100111",
    "M": "101111111101101", "N": "110101101101101", "O": "010101101101010", "P": "110101110100100",
    "Q": "010101101110011", "R": "110101110101101", "S": "011100010001110", "T": "111010010010010",
    "U": "101101101101111", "V": "101101101101010", "W": "101101111111101", "X": "101101010101101",
    "Y": "101101010010010", "Z": "111001010100111",
}


def draw_text3x5(img: Image.Image, x: int, y: int, text: str, color) -> None:
    px = img.load()
    for ch in text:
        g = FONT3x5.get(ch, FONT3x5[" "])
        for i, bit in enumerate(g):
            if bit == "1":
                xx, yy = x + i % 3, y + i // 3
                if 0 <= xx < img.width and 0 <= yy < img.height:
                    px[xx, yy] = color
        x += 4


def text_width3x5(text: str) -> int:
    return len(text) * 4 - 1


def draw_big(img: Image.Image, x: int, y: int, text: str, color) -> None:
    """3x5 glyphs at 2x (6x10 per digit, 2px-wide colon)."""
    for ch in text:
        g = FONT3x5.get(ch, FONT3x5[" "])
        cols = 1 if ch == ":" else 3
        for i, bit in enumerate(g):
            if bit == "1":
                cx = 0 if ch == ":" else i % 3
                for dx in range(2):
                    for dy in range(2):
                        img.putpixel((x + cx * 2 + dx, y + (i // 3) * 2 + dy), color)
        x += cols * 2 + 1


def big_width(text: str) -> int:
    return sum(3 if ch == ":" else 7 for ch in text) - 1
