"""The redesign's display card, firmware/dwin-set/DWIN_SET/: what is flashed
into the DWIN panel. Its generators are in
docs/dev/pc-harness/dwin-screen/assets/ and do not run here. Needs Pillow.

What the files must keep from the Voxelab Red card they restyle is pinned
here, so these tests do not need that card.
"""
import hashlib
import io
import os
import sys
import unittest

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "docs", "dev", "pc-harness", "dwin-screen"))
import panel  # noqa: E402

CARD = os.path.join(ROOT, "firmware", "dwin-set", "DWIN_SET")

# The font file: ten cell sizes of 128 glyphs, then fonts we have no glyphs for.
FONT_LENGTH = 392769
FONT_WIDTHS = (6, 8, 10, 12, 14, 16, 20, 24, 28, 32)
# SHA-256 of the original file with the cells of characters 32 to 126 zeroed.
FONT_REST_SHA256 = "f74c2a846db061aee6b1d66a76a595b692c574c7d2c0759b9c281437e2cc1d9c"

# The pack's icon numbers by pixel size, plus 94 and 95, which it leaves empty.
ICON_SIZES = {
    (130, 26): [0],
    (110, 100): [*range(1, 9), 90, 91, 93],
    (20, 20): [
        *range(9, 15), *range(26, 39), *range(40, 77), 94, 95, *range(200, 207),
        *range(249, 255)],
    (24, 24): [15, 16],
    (80, 100): [*range(17, 25)],
    (242, 20): [25],
    (14, 52): [77],
    (73, 66): [*range(78, 82)],
    (100, 38): [*range(82, 90)],
}
# The panel's largest icon library for this display is just under this.
ICONS_MAX_LENGTH = 224 * 1024
LOGO_SHA256 = "7860b2c2d1504f7d867b4236a60989f2d9e832722a05f0ec9fde335a697e3842"


def _read(name):
    with open(os.path.join(CARD, name), "rb") as f:
        return f.read()


class FontTests(unittest.TestCase):
    def test_only_the_ascii_cells_are_redrawn(self):
        data = bytearray(_read("0T5UIC1.HZK"))
        self.assertEqual(len(data), FONT_LENGTH)
        start = 0
        for width in FONT_WIDTHS:
            size = (width + 7) // 8 * 2 * width
            data[start + 32 * size:start + 127 * size] = bytes(95 * size)
            start += 128 * size
        self.assertEqual(hashlib.sha256(data).hexdigest(), FONT_REST_SHA256)

    def test_every_character_but_the_space_has_a_glyph(self):
        data = _read("0T5UIC1.HZK")
        start = 0
        for width in FONT_WIDTHS:
            size = (width + 7) // 8 * 2 * width
            for code in range(33, 127):
                cell = data[start + code * size:start + (code + 1) * size]
                self.assertTrue(any(cell), "no %r at width %d" % (chr(code), width))
            start += 128 * size


class IconTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.icons = panel.read_library(os.path.join(CARD, "9.ICO"))

    def test_every_number_has_its_size(self):
        wanted = {number: size for size, numbers in ICON_SIZES.items() for number in numbers}
        self.assertEqual({number: size for number, (size, _) in self.icons.items()}, wanted)
        for number, (size, jpeg) in self.icons.items():
            with self.subTest(number), Image.open(io.BytesIO(jpeg)) as image:
                self.assertEqual((image.format, image.size), ("JPEG", size))

    def test_a_heater_on_looks_unlike_a_heater_off(self):
        """Marlin's status line shows the state by swapping these."""
        for on, off in ((46, 9), (10, 47)):
            with self.subTest(on):
                self.assertNotEqual(self.icons[on], self.icons[off])

    def test_the_library_fits_the_screen(self):
        self.assertLessEqual(len(_read("9.ICO")), ICONS_MAX_LENGTH)

    def test_the_logo_is_the_original(self):
        self.assertEqual(hashlib.sha256(self.icons[0][1]).hexdigest(), LOGO_SHA256)
