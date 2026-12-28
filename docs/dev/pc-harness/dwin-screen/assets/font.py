#!/usr/bin/env python3
"""Writes the redesign's font: DejaVu Sans Mono in the panel's ten cell sizes.

    python3 docs/dev/pc-harness/dwin-screen/assets/font.py --original ORIGINAL

ORIGINAL is the panel's own 0T5UIC1.HZK: in MriscocProUI, `display assets/
Aquila Display Firmware/DWIN Font (Original)/0T5UIC1.HZK`.
Only characters 32 to 126 of each size are replaced, in place in a copy of the
original 0T5UIC1.HZK: the rest of the file (the other characters, the Chinese
and large number fonts) has nothing to draw it from. Needs Pillow and the
DejaVu fonts; another version of either may draw a few pixels differently.
"""
import argparse
import os

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../../.."))
OUTPUT = os.path.join(ROOT, "firmware/dwin-set/DWIN_SET/0T5UIC1.HZK")
TYPEFACE = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
# Cell widths of fonts 0-9; each cell is twice as high as wide.
WIDTHS = (6, 8, 10, 12, 14, 16, 20, 24, 28, 32)
# The file holds the sizes in turn, this many glyphs each, one bit a pixel with
# each row padded to a byte.
GLYPHS = 128
CHARACTERS = range(32, 127)


def _fitted(width):
    """The largest type whose digits fit the cell's width and whose brackets and
    descenders fit its height."""
    for size in range(int(width * 2.1), width, -1):
        font = ImageFont.truetype(TYPEFACE, size)
        tall = font.getbbox("g")[3] - font.getbbox("(")[1]
        if round(font.getlength("0")) <= width and tall <= 2 * width:
            return font
    raise ValueError("no size of %s fits %d pixels" % (TYPEFACE, width))


def glyphs(width):
    """{character code: 1-bit image of its cell}.

    A glyph that would lose pixels past the right edge (the leg of an R in some
    sizes) is drawn further left, as far as it has room."""
    height = 2 * width
    font = _fitted(width)
    top = font.getbbox("(", anchor="ls")[1]
    bottom = font.getbbox("g", anchor="ls")[3]
    baseline = (height - (bottom - top)) // 2 - top
    left = (width - round(font.getlength("0"))) // 2
    cells = {}
    for code in CHARACTERS:
        wide = Image.new("1", (2 * width, height))
        draw = ImageDraw.Draw(wide)
        draw.fontmode = "1"
        draw.text((left, baseline), chr(code), fill=1, font=font, anchor="ls")
        ink = wide.getbbox()
        shift = max(0, min(ink[2] - width, ink[0])) if ink else 0
        cells[code] = wide.crop((shift, 0, shift + width, height))
    return cells


def build(original):
    """The font file's bytes: `original` with the ASCII cells redrawn."""
    data = bytearray(original)
    start = 0
    for width in WIDTHS:
        size = (width + 7) // 8 * 2 * width
        for code, cell in glyphs(width).items():
            data[start + code * size:start + (code + 1) * size] = cell.tobytes()
        start += GLYPHS * size
    return bytes(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--original", required=True, help="the panel's own 0T5UIC1.HZK")
    parser.add_argument("--output", default=OUTPUT, help="default: %(default)s")
    args = parser.parse_args()
    with open(args.original, "rb") as f:
        data = build(f.read())
    with open(args.output, "wb") as f:
        f.write(data)


if __name__ == "__main__":
    main()
