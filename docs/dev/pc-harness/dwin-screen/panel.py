"""The T5UIC1 panel: paints the frames dwin_display sends, with the font and
icons of a display card.

It takes only the commands screen.py sends, in the layout screen.py gives
them. Anything else raises: a frame this painter does not know must not pass
for a blank.
"""
import io
import os

from PIL import Image, ImageDraw

WIDTH, HEIGHT = 272, 480
TAIL = b"\xcc\x33\xc3\x3c"
# Glyph widths of fonts 0-9; each is twice as high as wide.
FONT_WIDTHS = (6, 8, 10, 12, 14, 16, 20, 24, 28, 32)
# The font file holds these sizes in turn, this many glyphs each, one bit a
# pixel with each row padded to a byte.
GLYPHS = 128
ICON_LIB = 9
# 9.ICO: a 4 KB directory of 256 entries (width, height, offset, length of the
# JPEG, padding), then the JPEGs.
ENTRIES, ENTRY_SIZE = 256, 16
# Without its background, an icon's pixels this dark are left out. The panel's
# own rule is not known: a guess.
DARK = 40


def _rgb(color):
    return (color >> 11) * 255 // 31, (color >> 5 & 63) * 255 // 63, (color & 31) * 255 // 31


def _word(data, i):
    return int.from_bytes(data[i:i + 2], "big")


def read_font(path):
    """{font number: [a 1-bit image for each of the 128 characters]}."""
    with open(path, "rb") as f:
        data = f.read()
    fonts, at = {}, 0
    for font, width in enumerate(FONT_WIDTHS):
        height = 2 * width
        size = (width + 7) // 8 * height
        fonts[font] = [
            Image.frombytes("1", (width, height), data[at + c * size:at + (c + 1) * size])
            for c in range(GLYPHS)
        ]
        at += GLYPHS * size
    return fonts


def read_library(path):
    """{icon number: ((width, height), JPEG bytes)} for the numbers the library
    fills. The size is the directory's."""
    with open(path, "rb") as f:
        data = f.read()
    entries = {}
    for number in range(ENTRIES):
        entry = data[number * ENTRY_SIZE:(number + 1) * ENTRY_SIZE]
        offset, length = int.from_bytes(entry[4:8], "big"), int.from_bytes(entry[8:11], "big")
        if length:
            size = _word(entry, 0), _word(entry, 2)
            entries[number] = size, data[offset:offset + length]
    return entries


def read_icons(path):
    """{icon number: RGB image} for the numbers the library fills."""
    return {
        number: Image.open(io.BytesIO(jpeg)).convert("RGB")
        for number, (_, jpeg) in read_library(path).items()
    }


class Panel:
    """The screen's two buffers and its backlight. Drawing goes to the canvas;
    the update frame shows it."""

    def __init__(self, card):
        """`card`: a folder holding 0T5UIC1.HZK and 9.ICO, as a DWIN_SET does."""
        self.fonts = read_font(os.path.join(card, "0T5UIC1.HZK"))
        self.icons = read_icons(os.path.join(card, "9.ICO"))
        self.canvas = Image.new("RGB", (WIDTH, HEIGHT))
        self.shown = self.canvas.copy()
        # The level it powers on at; the module sets its own with the first page.
        self.level = 255
        self._commands = {
            0x00: self._handshake, 0x01: self._clear, 0x05: self._rectangle,
            0x11: self._string, 0x23: self._icon, 0x30: self._brightness,
            0x34: self._direction, 0x3D: self._update,
        }

    def image(self):
        """What is seen. The backlight only goes off here, it does not dim."""
        return self.shown if self.level else Image.new("RGB", (WIDTH, HEIGHT))

    def feed(self, data):
        """Paint a stream of whole frames."""
        *frames, rest = data.split(TAIL)
        if rest:
            raise ValueError("stream ends inside a frame: %r" % rest)
        for frame in frames:
            # A bare tail ends whatever frame a dropped write cut short.
            if not frame:
                continue
            if frame[0] != 0xAA or len(frame) < 2 or frame[1] not in self._commands:
                raise ValueError("unknown frame: %s" % frame.hex(" "))
            self._commands[frame[1]](frame[2:])

    def _handshake(self, args):
        pass

    def _clear(self, args):
        self.canvas.paste(_rgb(_word(args, 0)), (0, 0, WIDTH, HEIGHT))

    def _rectangle(self, args):
        mode, color = args[0], _rgb(_word(args, 1))
        if mode not in (0, 1):
            raise ValueError("unknown rectangle mode %d" % mode)
        box = [_word(args, i) for i in (3, 5, 7, 9)]
        ImageDraw.Draw(self.canvas).rectangle(
            box, fill=color if mode else None, outline=color)

    def _string(self, args):
        flags, font = args[0], args[0] & 0x0F
        if flags & ~0x4F or font not in self.fonts:
            raise ValueError("unknown string flags 0x%02x" % flags)
        color, background = _rgb(_word(args, 1)), _rgb(_word(args, 3))
        x, y, text = _word(args, 5), _word(args, 7), args[9:]
        width = FONT_WIDTHS[font]
        if flags & 0x40:
            self.canvas.paste(background, (x, y, x + width * len(text), y + 2 * width))
        for i, char in enumerate(text):
            self.canvas.paste(color, (x + i * width, y), self.fonts[font][char])

    def _icon(self, args):
        x, y, flags, number = _word(args, 0), _word(args, 2), args[4], args[5]
        if flags not in (0x80 | ICON_LIB, 0x20 | ICON_LIB):
            raise ValueError("unknown icon flags 0x%02x" % flags)
        if number not in self.icons:
            raise ValueError("icon %d is not in the library" % number)
        icon = self.icons[number]
        mask = None
        if not flags & 0x80:
            mask = icon.convert("L").point(lambda v: 255 if v > DARK else 0)
        self.canvas.paste(icon, (x, y), mask)

    def _brightness(self, args):
        self.level = args[0]

    def _direction(self, args):
        # Portrait is all the module uses, and all this paints.
        if args != b"\x5a\xa5\x01":
            raise ValueError("unknown screen direction: %s" % args.hex(" "))

    def _update(self, args):
        self.shown = self.canvas.copy()
