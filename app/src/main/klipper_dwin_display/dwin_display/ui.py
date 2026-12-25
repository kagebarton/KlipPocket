# The look: colors, geometry and the drawing helpers the screens are built from.
# Plan: docs/dev/dwin-redesign-plan.md; positions are its mockup's (sim.js).
from .screen import (
    FONT_10X20, FONT_12X24, FONT_16X32, FONT_28X56, FONT_6X12, FONT_8X16, FONT_SIZE, RECT_FILL,
    RECT_FRAME, WIDTH,
)

# Colors, RGB565.
BACKGROUND, CARD, LINE = 0x0841, 0x1905, 0x2166
TEXT, SOFT, DIM = 0xFFFF, 0xB619, 0x8CD4
ACCENT, ACCENT_FILL, IDLE_FILL = 0x3DFB, 0x0B70, 0x29C8
AMBER, GREEN, RED, RED_TEXT = 0xFDA8, 0x4ED0, 0xD186, 0xFBEF
WHITE = TEXT
TITLE_BG = 0xA804
HIGHLIGHT = WHITE
POPUP_BG = 0x31E8
POPUP_TEXT = 0xD6BA

# Layout.
TITLE_HEIGHT = 30
STATUS_Y = 355
SMALL_FONT, MENU_FONT, HEAD_FONT, BIG_FONT = FONT_6X12, FONT_8X16, FONT_10X20, FONT_12X24
UNIT_FONT, HUGE_FONT = FONT_16X32, FONT_28X56

# Icon IDs in the ICO library (Marlin common/dwin_set.h).
ICON_PRINT, ICON_PREPARE, ICON_CONTROL, ICON_LEVEL = 1, 3, 5, 7
ICON_HOTEND_TEMP, ICON_BED_TEMP = 9, 47
ICON_SPEED, ICON_FAN_SPEED, ICON_FLOW, ICON_Z_OFFSET = 11, 48, 74, 12
# Print screen buttons; each is followed by its lit icon.
ICON_TUNE, ICON_PAUSE, ICON_RESUME, ICON_STOP = 17, 19, 21, 23
# Menu rows and popups.
ICON_BACK, ICON_FILE, ICON_MORE, ICON_AXIS = 13, 14, 26, 27
ICON_CLOSE_MOTOR, ICON_HOMING, ICON_COOL = 28, 29, 33
ICON_MOVE_X, ICON_MOVE_Y, ICON_MOVE_Z, ICON_EXTRUDER = 35, 36, 37, 38
ICON_BLTOUCH, ICON_INFO = 78, 90
# The Control menus (ProUI: ICON_Temperature, ICON_Reboot, ICON_Contact, which
# its PID and MPC value rows use).
ICON_TEMPERATURE, ICON_REBOOT, ICON_CONTACT = 40, 44, 57
# Standard-set icons only: the custom ones (Marlin's ICON_AxisBL and the like)
# may not be on the screen's card.
ICON_LEVELING, ICON_STEP = 8, 54
# Advanced Settings and its rows (ProUI: ICON_AdvSet, ICON_RemainTime,
# ICON_Sound, ICON_Motion). ICON_Brightness is a custom icon, the exception
# to the above: ProUI has no standard one for it.
ICON_ADVANCED, ICON_SCREEN_TIMEOUT, ICON_SOUND, ICON_REVERSE = 34, 16, 94, 41
ICON_BRIGHTNESS = 205
# Control > Info (ProUI: ICON_Info; ICON_INFO above is its ICON_Info_0).
ICON_ABOUT = 45

# Lists: rows under the title bar. A row's fill stops short of the scroll bar.
ROW_Y, ROW_H, ROW_W = 32, 40, 268
ROW_ICON_X, ROW_CAPTION_X, ROW_MORE_X = 14, 44, 242
# A value ends at VALUE_END_X and is cut to VALUE_CELLS characters. While it is
# edited a box hugs it, VALUE_PAD pixels wider on each side.
VALUE_CELLS, VALUE_END_X, VALUE_PAD = 7, 260, 6
# A checkbox is drawn as a switch.
SWITCH_X, SWITCH_W = 226, 34
SCROLL_X, SCROLL_W = 269, 3

# Popup buttons (ProUI DWINUI::drawButton).
BUTTON_W, BUTTON_H = 100, 38


def centered(screen, font, color, x, w, y, text):
    """Text centered in the span x to x + w, from x if it is wider. Painted
    without a background: what it sits on is already drawn."""
    left = x + (w - len(text) * FONT_SIZE[font][0]) // 2
    screen.string(font, color, BACKGROUND, max(x, left), y, text)


def title_bar(screen, caption):
    """The page's title. The state word at its right changes, so it is drawn
    with the other changing fields."""
    screen.box(RECT_FILL, CARD, 0, 0, WIDTH, TITLE_HEIGHT)
    screen.string(HEAD_FONT, TEXT, CARD, 12, 5, caption)


def status_line(screen, text=None):
    """Blank the status line, then center text on it if there is any."""
    screen.box(RECT_FILL, BACKGROUND, 0, STATUS_Y, WIDTH, FONT_SIZE[MENU_FONT][1])
    if text:
        centered(screen, MENU_FONT, AMBER, 0, WIDTH, STATUS_Y, text)


def icon_button(screen, icon_id, x, y, w, caption, selected):
    """A tile of a base page: its icon (the lit one when selected), which is the
    whole tile, with the caption on it."""
    screen.icon(icon_id + selected, x, y, with_background=True)
    centered(screen, MENU_FONT, TEXT if selected else SOFT, x, w, y + 72, caption)


def button(screen, x, y, w, caption, selected, fill=ACCENT_FILL):
    """A text button, filled with `fill` when selected."""
    screen.box(RECT_FILL, fill if selected else IDLE_FILL, x, y, w, BUTTON_H)
    centered(screen, MENU_FONT, TEXT if selected else SOFT, x, w, y + 11, caption)


def row_y(row):
    """Top of list row `row`."""
    return ROW_Y + ROW_H * row


def _row_color(selected):
    return CARD if selected else BACKGROUND


def menu_split_line(screen, row):
    """The rule under row `row`, which redrawing the row leaves alone."""
    screen.box(RECT_FILL, LINE, ROW_ICON_X, row_y(row + 1) - 1, 246, 1)


def menu_row(screen, row, icon, caption, more, selected):
    """A row but for its value, over whatever the row showed before."""
    y = row_y(row)
    screen.box(RECT_FILL, _row_color(selected), 0, y, ROW_W, ROW_H - 1)
    if selected:
        screen.box(RECT_FILL, ACCENT, 0, y, 5, ROW_H - 1)
    # Marlin's one 24x24 icon among the 20x20 ones.
    inset = 2 if icon == ICON_SCREEN_TIMEOUT else 0
    screen.icon(icon, ROW_ICON_X - inset, y + 10 - inset)
    color = TEXT if selected else SOFT
    screen.string(MENU_FONT, color, BACKGROUND, ROW_CAPTION_X, y + 12, caption)
    if more:
        screen.icon(ICON_MORE, ROW_MORE_X, y + 10)


def menu_value(screen, row, value, editing, selected):
    """A row's value: a checkbox's switch, or a text, on the accent while it is
    edited. None draws nothing."""
    y = row_y(row)
    if isinstance(value, bool):
        screen.box(RECT_FILL, ACCENT if value else LINE, SWITCH_X, y + 11, SWITCH_W, 18)
        knob_x = SWITCH_X + (18 if value else 2)
        screen.box(RECT_FILL, BACKGROUND if value else DIM, knob_x, y + 13, 14, 14)
    elif value is not None:
        text = value[-VALUE_CELLS:]
        x = VALUE_END_X - len(text) * FONT_SIZE[MENU_FONT][0]
        if editing:
            screen.box(
                RECT_FILL, ACCENT, x - VALUE_PAD, y + 9, VALUE_END_X - x + 2 * VALUE_PAD, 22)
        screen.string(
            MENU_FONT, BACKGROUND if editing else TEXT, BACKGROUND, x, y + 12, text)


def menu_value_erase(screen, row, selected):
    """Clear a row's value, however long it was and edited or not."""
    width = VALUE_CELLS * FONT_SIZE[MENU_FONT][0] + 2 * VALUE_PAD
    screen.box(
        RECT_FILL, _row_color(selected), VALUE_END_X + VALUE_PAD - width, row_y(row) + 9,
        width, 22)


def scroll_bar(screen, top, count, rows):
    """Where the `rows` shown, from `top`, sit in a list of `count`."""
    height = ROW_H * rows
    thumb = round(height * rows / count)
    screen.box(RECT_FILL, LINE, SCROLL_X, ROW_Y, SCROLL_W, height)
    screen.box(
        RECT_FILL, DIM, SCROLL_X, ROW_Y + round((height - thumb) * top / (count - rows)),
        SCROLL_W, thumb)


def popup_button(screen, x, y, caption):
    screen.box(RECT_FILL, TITLE_BG, x, y, BUTTON_W, BUTTON_H)
    cx = x + (BUTTON_W - len(caption) * FONT_SIZE[MENU_FONT][0]) // 2
    cy = y + (BUTTON_H - FONT_SIZE[MENU_FONT][1]) // 2
    screen.string(MENU_FONT, WHITE, TITLE_BG, cx, cy, caption)


def select_highlight(screen, x, y, selected, background):
    """ProUI's drawSelectHighlight: two frames around a popup button, white
    when selected, else in the color it sits on."""
    color = HIGHLIGHT if selected else background
    screen.rectangle(RECT_FRAME, color, x - 1, y - 1, x + BUTTON_W, y + BUTTON_H)
    screen.rectangle(RECT_FRAME, color, x - 2, y - 2, x + BUTTON_W + 1, y + BUTTON_H + 1)
