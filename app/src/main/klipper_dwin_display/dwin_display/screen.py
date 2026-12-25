# Drawing primitives for the DWIN T5UIC1 screen (Ender-3 V2 class).
#
# Adapted from DWIN_Screen.py of odwdinc/DWIN_T5UIC1_LCD
# (https://github.com/odwdinc/DWIN_T5UIC1_LCD), GPL-3.0: the command set and
# the parameter documentation. The serial port and the per-call send are gone:
# each call appends one frame to a buffer, and take() hands the buffer to
# link.Link as a single flush. Byte layouts were checked against Marlin's
# lcd/dwin/common/dwin_api.cpp (the ProUI the screen's assets are built for),
# which differs from DWIN_Screen.py in the icon flags and the string flags.
#
# The original carries no copyright line; its repository is licensed GPL-3.0,
# and this derived file is too.

TAIL = b"\xcc\x33\xc3\x3c"
WIDTH, HEIGHT = 272, 480

# Fonts 0-9 are 6x12 ... 32x64; only the ones the screens use are named.
FONT_6X12, FONT_8X16, FONT_10X20, FONT_12X24, FONT_16X32, FONT_28X56 = 0, 1, 2, 3, 5, 8
FONT_SIZE = {
    font: (w, 2 * w) for font, w in enumerate((6, 8, 10, 12, 14, 16, 20, 24, 28, 32))
}

# ProUI draws every icon from this library (MRiscoC's 9.ICO on the screen).
ICON_LIB = 9

RECT_FRAME, RECT_FILL = 0, 1

CMD_HANDSHAKE = 0x00
CMD_CLEAR = 0x01
CMD_RECTANGLE = 0x05
CMD_STRING = 0x11
CMD_ICON = 0x23
CMD_BRIGHTNESS = 0x30
CMD_DIRECTION = 0x34
CMD_UPDATE = 0x3D


def _word(value):
    return value.to_bytes(2, "big")


class Screen:
    """Collects frames; take() returns them as one byte string and empties it."""

    def __init__(self):
        self._buf = bytearray()

    @property
    def pending(self):
        """Whether any frame is waiting to be taken."""
        return bool(self._buf)

    def take(self):
        data = bytes(self._buf)
        self._buf.clear()
        return data

    def _frame(self, cmd, *args):
        self._buf += b"\xaa" + bytes([cmd]) + b"".join(args) + TAIL

    def handshake(self):
        self._frame(CMD_HANDSHAKE)

    def set_portrait(self):
        """Portrait, 272x480, as ProUI sets it (direction 1 of 0-3)."""
        self._frame(CMD_DIRECTION, b"\x5a\xa5\x01")

    def brightness(self, level):
        """Backlight level, 0 (dark) to 255; ProUI runs 1 to 250."""
        self._frame(CMD_BRIGHTNESS, bytes([level]))

    def update(self):
        self._frame(CMD_UPDATE)

    def clear(self, color):
        self._frame(CMD_CLEAR, _word(color))

    def rectangle(self, mode, color, x1, y1, x2, y2):
        """mode: 0 frame, 1 fill. (x2, y2) is the lower right pixel, inclusive."""
        self._frame(
            CMD_RECTANGLE,
            bytes([mode]),
            _word(color),
            _word(x1),
            _word(y1),
            _word(x2),
            _word(y2),
        )

    def box(self, mode, color, x, y, w, h):
        """ProUI's dwinDrawBox: a rectangle from its corner and size."""
        self.rectangle(mode, color, x, y, x + w - 1, y + h - 1)

    def string(self, font, color, bg, x, y, text, show_bg=False):
        """show_bg paints the glyph cells in bg; otherwise bg is ignored.

        Text past the right edge is cut off here, so no frame is longer than
        the screen can show.
        """
        text = text[:max(0, (WIDTH - x) // FONT_SIZE[font][0])]
        self._frame(
            CMD_STRING,
            bytes([(0x40 if show_bg else 0) | font]),
            _word(color),
            _word(bg),
            _word(x),
            _word(y),
            text.encode("ascii", "replace"),
        )

    def icon(self, icon_id, x, y, with_background=False):
        """Draw icon_id of the ICO library.

        with_background keeps the icon's own background; without it the
        background is filtered out and drawn with the enhanced filter, as
        ProUI's drawIcon / drawIconWB do.
        """
        flags = 0x80 if with_background else 0x20
        self._frame(
            CMD_ICON, _word(x), _word(y), bytes([flags | ICON_LIB, icon_id])
        )
