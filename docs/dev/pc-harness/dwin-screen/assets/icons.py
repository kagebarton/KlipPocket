#!/usr/bin/env python3
"""Writes the redesign's icon library, 9.ICO.

    python3 docs/dev/pc-harness/dwin-screen/assets/icons.py --pack PACK

PACK is the Voxelab Red 9.ICO: in MriscocProUI, `display assets/Aquila Display
Firmware/Firmware Sets/DWIN_SET (Voxelab Red)/9.ICO`.
Marlin's icons restyled in place: the numbers and pixel sizes of the Voxelab Red
pack, plus 94 (sound) and 95 (raise Z), which Marlin leaves empty. Line glyphs on
a 24-unit grid, drawn by a headless Chromium. From the pack itself come the logo
(number 0, unchanged) and the Chinese text buttons (recoloured). Needs Pillow,
Playwright with its Chromium, and the DejaVu fonts.
"""
import argparse
import io
import os
import sys

from PIL import Image
from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import panel  # noqa: E402

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../../.."))
OUTPUT = os.path.join(ROOT, "firmware/dwin-set/DWIN_SET/9.ICO")

QUALITY = 92

BLACK, CORNER = "#000000", "#080808"
CARD, ACCENT, IDLE = "#1B2329", "#0C6C86", "#293942"
INK, BIG_INK, WHITE = "#E8EDF0", "#DCE3E7", "#FFFFFF"

# A letter in the left of the cell and a mark in the right: the per-axis rows of
# Marlin's motion menus.
LETTERS = {
    "X": "M3 6l9 12M12 6l-9 12",
    "Y": "M3 6l4.500 6L12 6M7.500 12v6",
    "Z": "M3 6h9l-9 12h9",
    "E": "M12 6H4v12h8M4 12h7",
}
MARKS = {
    "acceleration": "M15.500 11l3-3.500 3 3.500M15.500 17l3-3.500 3 3.500",
    "jerk": "M20 5l-4.500 7h5.500L16.500 19",
    "steps": "M14.500 19v-4h3.500v-4h3.500V7",
}

HEAT = (
    "M7 4c-2 2.500 2 4.500 0 7.500M12 4c-2 2.500 2 4.500 0 7.500M17 4c-2 2.500 2 4.500 0 7.500")

GEAR = (
    '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 '
    '2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 '
    '1-2 2 2 2 0 0 1-2-2v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 '
    '1-2.83 0 2 2 0 0 1 0-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 '
    '1-2-2 2 2 0 0 1 2-2h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 '
    '0-2.83 2 2 0 0 1 2.83 0l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 '
    '2-2 2 2 0 0 1 2 2v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 '
    '0 2 2 0 0 1 0 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 2 '
    '2 2 2 0 0 1-2 2h-.09a1.65 1.65 0 0 0-1.51 1z"/>'
)


def _path(d, width=None):
    return '<path d="%s"%s/>' % (d, ' stroke-width="%s"' % width if width else "")


def _corner(x, y):
    """The bed from above with one point marked."""
    return '<rect x="3" y="3" width="18" height="18" rx="1"/>' \
        '<circle cx="%s" cy="%s" r="2.500" fill="currentColor"/>' % (x, y)


GLYPHS = {
    "nozzle": _path("M7 3h10v7l-3.500 5h-3L7 10z") + _path("M5 21h14"),
    "nozzle_hot": '<path d="M7 3h10v7l-3.500 5h-3L7 10z" fill="currentColor"/>' + _path("M5 21h14"),
    "bed": _path("M3 20h18") + _path("M3 16h18") + _path(HEAT),
    "bed_hot": '<rect x="3" y="15" width="18" height="6" fill="currentColor"/>' + _path(HEAT),
    "speed": _path("M4.500 18a9 9 0 1 1 15 0") + _path("M12 14l4.500-5"),
    "max_speed": _path("M4.500 18a9 9 0 1 1 15 0") + _path("M12 14h6"),
    "acceleration": _path("M5 5l7 7-7 7M13 5l7 7-7 7"),
    "jerk": _path("M2 12h4l3-7 6 14 3-7h4"),
    "zoff": _path("M3 20h18") + _path("M12 3v12M8 7l4-4 4 4M8 11l4 4 4-4"),
    "back": _path("M20 12H5M11 5l-7 7 7 7"),
    "file": _path("M6 3h8l5 5v13H6z") + _path("M14 3v5h5"),
    "clock": '<circle cx="12" cy="12" r="9"/>' + _path("M12 7v5l3.500 2.500"),
    "remain": _path("M6 3h12M6 21h12M7 3c0 6 10 7 10 18M17 3c0 6-10 7-10 18"),
    "more": _path("M9 5l7 7-7 7"),
    "axis": _path("M12 3v18M3 12h18M9 6l3-3 3 3M9 18l3 3 3-3M6 9l-3 3 3 3M18 9l3 3-3 3"),
    "motor": '<rect x="4" y="6" width="16" height="12" rx="2"/>' + _path("M4 21L20 3"),
    "home": _path("M3 11l9-8 9 8M6 9v11h12V9M10 20v-6h4v6"),
    "set_home": '<circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="1.500" fill="currentColor"/>'
    + _path("M12 2v4M12 18v4M2 12h4M18 12h4"),
    "cool": _path("M12 2v20M3.500 7l17 10M20.500 7l-17 10M9 4l3 3 3-3M9 20l3-3 3 3"),
    "sliders": _path("M5 3v18M12 3v18M19 3v18") + _path("M2.500 9h5M9.500 15h5M16.500 7h5", 3),
    "mx": _path("M3 5l7 9M10 5l-7 9") + _path("M4 20h16M17 17l3 3-3 3"),
    "my": _path("M3 5l3.500 4L10 5M6.500 9v5") + _path("M18 21V5M15 8l3-3 3 3"),
    "mz": _path("M3 5h7l-7 9h7") + _path("M18 21V5M15 8l3-3 3 3M15 18l3 3 3-3"),
    "extrude": _path("M8 2v5h8V2") + _path("M8 7l3 4h2l3-4") + _path("M12 14v7M9 18l3 3 3-3"),
    "thermo": _path("M10 14V5a2 2 0 0 1 4 0v9a4 4 0 1 1-4 0z"),
    "gear": GEAR,
    "save": _path("M4 14v6h16v-6") + _path("M12 3v12M7 10l5 5 5-5"),
    "load": _path("M4 14v6h16v-6") + _path("M12 15V3M7 8l5-5 5 5"),
    "restart": _path("M20 12a8 8 0 1 1-2.500-5.800") + _path("M20 2.500V7h-4.500"),
    "restore": _path("M4 12a8 8 0 1 0 2.500-5.800") + _path("M4 2.500V7h4.500")
    + '<circle cx="12" cy="12" r="1.500" fill="currentColor"/>',
    "info": '<circle cx="12" cy="12" r="9"/>' + _path("M12 11v6M12 7v.500"),
    "fan": '<circle cx="12" cy="12" r="1.500"/>' + _path(
        "M12 10c-3-7 5-9 5-4 0 2-3 3-3.500 5M14 12c7-3 9 5 4 5-2 0-3-3-5-3.500M12 14c3 7-5 9-5 4 "
        "0-2 3-3 3.500-5M10 12c-7 3-9-5-4-5 2 0 3 3 5 3.500"),
    "size": _path("M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5"),
    "version": _path("M3 12V3h9l9 9-9 9z") + '<circle cx="8" cy="8" r="1.500" fill="currentColor"/>',
    "tram": _path("M3 17h18") + _path("M6 21v-4M18 21v-4") + _path("M12 3v9M9 9l3 3 3-3"),
    "value": _path("M4 7h16M4 12h10M4 17h13"),
    "lx": _path("M6 4l12 16M18 4L6 20"),
    "ly": _path("M6 4l6 8 6-8M12 12v8"),
    "lz": _path("M6 4h12L6 20h12"),
    "le": _path("M17 4H7v16h10M7 12h9"),
    "flow": _path("M12 3c4 5.500 6 8 6 11a6 6 0 0 1-12 0c0-3 2-5.500 6-11z"),
    "mesh": _path("M3 7c6-4 12 3 18 0M3 12c6-4 12 3 18 0M3 17c6-4 12 3 18 0M7 5v12M12 6v12M17 7v11"),
    "sun": '<circle cx="12" cy="12" r="4"/>' + _path(
        "M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M19 5l-2 2M7 17l-2 2"),
    "sound": _path("M4 9v6h4l5 4V5L8 9z") + _path("M16.500 9a4 4 0 0 1 0 6M19 6a8 8 0 0 1 0 12"),
    "swap": _path("M4 8h15M15 4l4 4-4 4M20 16H5M9 12l-4 4 4 4"),
    "up": _path("M12 15V3M7 8l5-5 5 5") + _path("M4 20h16"),
    "to_bed": _path("M12 3v13M7 11l5 5 5-5") + _path("M4 20h16"),
    "printer": _path("M4 21h16M5 21V3h14v18") + _path("M5 8h14")
    + _path("M9.500 8v3l2.500 3 2.500-3V8") + _path("M9 18h6"),
    "level": _path("M3 19h18M3 15l18-4") + '<circle cx="12" cy="6" r="2.500"/>',
    "pause": _path("M8 5v14M16 5v14", 4),
    "play": '<path d="M7 4l13 8-13 8z" fill="currentColor"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="1" fill="currentColor"/>',
    "warn": _path("M12 3l10 18H2z") + _path("M12 10v5M12 18v.300"),
    "box": '<rect x="4" y="4" width="16" height="16" rx="2"/>',
    "box_checked": '<rect x="4" y="4" width="16" height="16" rx="2"/>' + _path("M8 12l3 3 5-6"),
    "fade": _path("M3 20h18M5 15h14M8 10h8M10.500 5h3"),
    "tilt": _path("M3 19h18M3 19l17-8M15 19a12 12 0 0 0-1.100-5"),
    "probe": '<rect x="8" y="3" width="8" height="9" rx="1"/>' + _path("M12 12v5") + _path("M5 21h14"),
    "point_br": _corner(16, 16),
    "point_tr": _corner(16, 8),
    "point_bl": _corner(8, 16),
    "point_tl": _corner(8, 8),
    "point_c": _corner(12, 12),
}
for letter, stroke in LETTERS.items():
    for mark, d in MARKS.items():
        GLYPHS["%s_%s" % (mark, letter)] = _path(stroke) + _path(d)

# Menu row icons, by number, as ProUI and the screen use them: proui/dwinui.h
# renames several of dwin_set.h's (74 is Flow, 54 tramming, 57 the PID and MPC
# values). ProUI swaps 46 for 9 and 10 for 47 to show a heater on, so the two of
# a pair must not look alike.
ROW = {
    9: "nozzle", 10: "bed_hot", 11: "speed", 12: "zoff", 13: "back", 14: "file", 26: "more",
    27: "axis", 28: "motor", 29: "home", 30: "set_home", 33: "cool", 34: "sliders", 35: "mx",
    36: "my", 37: "mz", 38: "extrude", 40: "thermo", 41: "swap", 42: "save", 43: "load",
    44: "restart", 45: "info", 46: "nozzle_hot", 47: "bed", 48: "fan", 51: "max_speed",
    52: "acceleration", 53: "jerk", 54: "tram", 55: "size", 56: "version", 57: "value",
    58: "restore", 59: "lx", 60: "ly", 61: "lz", 62: "le",
    63: "acceleration_X", 64: "acceleration_Y", 65: "acceleration_Z", 66: "acceleration_E",
    67: "jerk_X", 68: "jerk_Y", 69: "jerk_Z", 70: "jerk_E",
    71: "steps_X", 72: "steps_Y", 73: "steps_Z", 74: "flow", 75: "speed", 76: "zoff",
    94: "sound", 95: "up", 200: "box", 201: "box_checked", 202: "fade", 203: "mesh",
    204: "tilt", 205: "sun", 206: "probe", 249: "to_bed", 250: "point_br", 251: "point_tr",
    252: "point_bl", 253: "point_tl", 254: "point_c",
}
# The print screen's two time captions.
TIME = {15: "clock", 16: "remain"}
# Big buttons, plain and selected: the number given and the one after it.
BUTTONS = {
    1: "printer", 3: "sliders", 5: "gear", 7: "level", 90: "info",
    17: "sliders", 19: "pause", 21: "play", 23: "stop",
}
POPUPS = {78: "tram", 79: "thermo", 80: "mesh", 81: "warn"}
BARS = (25, 77)
# Preheat rows: lettering, and whether it has the heat waves under it.
MATERIALS = {31: ("PLA", False), 32: ("ABS", False), 49: ("PLA", True), 50: ("ABS", True)}
# Text buttons with English words.
WORDS = {
    83: ("No longer prompt", IDLE, 11), 85: ("Continue", ACCENT, 15),
    87: ("Cancel", IDLE, 15), 89: ("Confirm", ACCENT, 15),
}
# Text buttons with Chinese words: the pack's own, on these backgrounds.
CHINESE = {82: IDLE, 84: ACCENT, 86: IDLE, 88: ACCENT}
# 5x7 capitals for lettering too small to be drawn from a typeface.
PIXEL_FONT = {
    "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "B": ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
    "L": ("10000", "10000", "10000", "10000", "10000", "10000", "11111"),
    "P": ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    "S": ("01111", "10000", "10000", "01110", "00001", "00001", "11110"),
}
# The printer of number 93, on its 110x100 cell.
PRINTER = (
    _path("M27 70V14h56v56") + _path("M27 36h56") + _path("M49 30h12v12l-4 5h-4l-4-5z")
    + _path("M34 58h42") + _path("M20 70h70v16H20z") + _path("M66 75h16v6H66z")
)


def _svg(body, width, height, color, stroke, view="0 0 24 24"):
    return (
        '<svg width="%d" height="%d" viewBox="%s" fill="none" stroke="%s" color="%s" '
        'stroke-width="%s" stroke-linecap="round" stroke-linejoin="round" style="display:block">'
        "%s</svg>" % (width, height, view, color, color, stroke, body)
    )


def _cell(width, height, background, body="", style=""):
    return '<div id="icon" style="width:%dpx;height:%dpx;overflow:hidden;background:%s;%s">%s</div>' % (
        width, height, background, style, body)


def _card(width, height, background, art, top):
    """A rounded button face with its art `top` pixels down."""
    face = (
        '<div style="width:%dpx;height:%dpx;background:%s;border-radius:6px;display:flex;'
        'justify-content:center;padding-top:%dpx;box-sizing:border-box">%s</div>'
        % (width, height, background, top, art))
    return _cell(width, height, CORNER, face)


def _lettering(text, waves):
    top = 3 if waves else 6
    pixels = "".join(
        '<rect x="%d" y="%d" width="1" height="1"/>' % (1 + 6 * i + x, top + y)
        for i, char in enumerate(text)
        for y, row in enumerate(PIXEL_FONT[char])
        for x, bit in enumerate(row) if bit == "1")
    art = '<g fill="%s" stroke="none" shape-rendering="crispEdges">%s</g>' % (INK, pixels)
    if waves:
        art += _path("M2 14q4-3 8 0t8 0M2 17q4-3 8 0t8 0", 1.2)
    return _svg(art, 20, 20, INK, 1.2, view="0 0 20 20")


def pages(sizes):
    """{icon number: HTML of an element with id "icon"} for all that are drawn,
    at the pixel sizes in `sizes`."""
    html = {}
    for number, name in ROW.items():
        width, height = sizes[number]
        html[number] = _cell(width, height, BLACK, _svg(GLYPHS[name], width, height, INK, 2))
    for number, name in TIME.items():
        width, height = sizes[number]
        html[number] = _cell(width, height, BLACK, _svg(GLYPHS[name], width, height, INK, 1.9))
    for first, name in BUTTONS.items():
        for number, face, ink in ((first, CARD, BIG_INK), (first + 1, ACCENT, WHITE)):
            width, height = sizes[number]
            side = 44 if width > 80 else 38
            html[number] = _card(width, height, face, _svg(GLYPHS[name], side, side, ink, 1.7), 16)
    for number, name in POPUPS.items():
        width, height = sizes[number]
        html[number] = _cell(
            width, height, BLACK, _svg(GLYPHS[name], 62, 62, INK, 1.5),
            "display:flex;justify-content:center")
    for number in BARS:
        html[number] = _cell(*sizes[number], ACCENT)
    for number, (text, waves) in MATERIALS.items():
        width, height = sizes[number]
        html[number] = _cell(width, height, BLACK, _lettering(text, waves))
    for number, (words, _, size) in WORDS.items():
        width, height = sizes[number]
        # White on black: build() puts it on the button's colour, through its
        # brightness alone, which drops the browser's coloured text smoothing.
        html[number] = _cell(
            width, height, BLACK, words,
            "color:%s;font:%dpx 'DejaVu Sans';line-height:%dpx;text-align:center;white-space:nowrap"
            % (WHITE, size, height))
    width, height = sizes[93]
    art = _svg(PRINTER, width, height, BIG_INK, 2, view="0 0 110 100")
    html[93] = _card(width, height, CARD, art, 0)
    return html


def render(html):
    """{number: RGB image} of each element, as Chromium draws it."""
    images = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 300, "height": 120})
        for number, body in html.items():
            page.set_content('<body style="margin:0">' + body)
            shot = page.locator("#icon").screenshot()
            images[number] = Image.open(io.BytesIO(shot)).convert("RGB")
        browser.close()
    return images


def recolored(image, background):
    """A button's white words, moved from its flat colour onto `background`."""
    old = max(image.getcolors(image.width * image.height))[1]
    # The pack's JPEGs are not quite flat: what is this close to the face is face.
    face = Image.new("RGB", (1, 1), old).convert("L").getpixel((0, 0)) + 16
    ink = image.convert("L").point(lambda v: max(0, (v - face) * 255 // (255 - face)))
    result = Image.new("RGB", image.size, background)
    result.paste(WHITE, mask=ink)
    return result


def pack(jpegs):
    """The bytes of an ICO library holding `jpegs`, laid out as panel.py reads it:
    the directory, then the JPEGs in the order of their numbers."""
    directory = bytearray(panel.ENTRIES * panel.ENTRY_SIZE)
    body = bytearray()
    for number, jpeg in sorted(jpegs.items()):
        width, height = Image.open(io.BytesIO(jpeg)).size
        entry = (
            width.to_bytes(2, "big") + height.to_bytes(2, "big")
            + (len(directory) + len(body)).to_bytes(4, "big") + len(jpeg).to_bytes(3, "big"))
        at = number * panel.ENTRY_SIZE
        directory[at:at + len(entry)] = entry
        body += jpeg
    return bytes(directory + body)


def _jpeg(image):
    data = io.BytesIO()
    image.save(data, "JPEG", quality=QUALITY, subsampling=0)
    return data.getvalue()


def build(original):
    """The new library's JPEGs, from those of the Voxelab Red pack."""
    old = {number: Image.open(io.BytesIO(data)) for number, data in original.items()}
    sizes = {number: image.size for number, image in old.items()}
    sizes[94] = sizes[95] = (20, 20)
    images = render(pages(sizes))
    for number, (_, face, _) in WORDS.items():
        images[number] = recolored(images[number], face)
    for number, face in CHINESE.items():
        images[number] = recolored(old[number].convert("RGB"), face)
    jpegs = {number: _jpeg(image) for number, image in images.items()}
    jpegs[0] = original[0]
    missing = set(sizes) - set(jpegs)
    if missing:
        raise ValueError("no drawing for icons %s" % sorted(missing))
    return jpegs


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--pack", required=True, help="the Voxelab Red 9.ICO")
    parser.add_argument("--output", default=OUTPUT, help="default: %(default)s")
    args = parser.parse_args()
    original = {number: jpeg for number, (_, jpeg) in panel.read_library(args.pack).items()}
    data = pack(build(original))
    with open(args.output, "wb") as f:
        f.write(data)
    print("%d bytes" % len(data))


if __name__ == "__main__":
    main()
