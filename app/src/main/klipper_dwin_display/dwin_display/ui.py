# The look: colors, geometry and the drawing helpers the screens are built from.
# Plan: docs/dev/dwin-redesign-plan.md; positions are its mockup's (sim.js).
from .screen import (
    FONT_10X20, FONT_12X24, FONT_6X12, FONT_8X16, FONT_SIZE, RECT_FILL, RECT_FRAME, WIDTH,
)

# Colors, RGB565.
BACKGROUND, CARD, LINE = 0x0841, 0x1905, 0x2166
TEXT, SOFT, DIM = 0xFFFF, 0xB619, 0x8CD4
ACCENT = 0x3DFB
AMBER, GREEN, RED, RED_TEXT = 0xFDA8, 0x4ED0, 0xD186, 0xFBEF
WHITE = TEXT
TITLE_BG = 0xA804
BAR_FILL = 0x10E4
BUTTON_FRAME = WHITE
CURSOR = SPLIT_LINE = HIGHLIGHT = WHITE
SELECTED = 0x8430
POPUP_BG = 0x31E8
POPUP_TEXT = 0xD6BA

# Layout.
TITLE_HEIGHT = 30
STATUS_Y = 355
SMALL_FONT, MENU_FONT, HEAD_FONT, BIG_FONT = FONT_6X12, FONT_8X16, FONT_10X20, FONT_12X24

# Icon IDs in the ICO library (Marlin common/dwin_set.h).
ICON_LOGO = 0
ICON_PRINT, ICON_PREPARE, ICON_CONTROL, ICON_LEVEL = 1, 3, 5, 7
ICON_HOTEND_TEMP, ICON_BED_TEMP = 9, 47
ICON_SPEED, ICON_FAN_SPEED, ICON_FLOW, ICON_Z_OFFSET = 11, 48, 74, 12
ICON_PRINT_TIME, ICON_REMAIN_TIME, ICON_BAR = 15, 16, 25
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
ICON_ADVANCED, ICON_SCREEN_TIMEOUT, ICON_SOUND, ICON_REVERSE = 34, 16, 33, 41
ICON_BRIGHTNESS = 205
# Control > Info (ProUI: ICON_Info; ICON_INFO above is its ICON_Info_0).
ICON_ABOUT = 45

# Menu geometry (ProUI dwinui.h): row L's top is MYPOS(L).
MLINE = 53
ROW_ICON_X, ROW_CAPTION_X, ROW_MORE_X = 26, 55, 226
# Values are right-aligned in this many cells, ending at VALUE_END_X.
VALUE_CELLS, VALUE_END_X = 7, 250
# ProUI's VALX + 3 cells.
CHECKBOX_X = 234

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


def icon_button(screen, icon_id, x, y, w, h, caption, selected):
    """One main menu button: icon (the lit one when selected), frame, caption."""
    screen.icon(icon_id + selected, x, y, with_background=True)
    if selected:
        screen.box(RECT_FRAME, BUTTON_FRAME, x, y, w, h)
    cx = max(0, x + (w - len(caption) * FONT_SIZE[MENU_FONT][0]) // 2)
    cy = y + h - 20 - FONT_SIZE[MENU_FONT][1] // 2
    screen.string(MENU_FONT, TEXT, BACKGROUND, cx, cy, caption)


def row_y(row):
    """Top of menu row `row` (ProUI MYPOS)."""
    return TITLE_HEIGHT + MLINE * row


def menu_cursor(screen, row, color):
    screen.box(RECT_FILL, color, 0, row_y(row), 16, MLINE - 1)


def menu_split_line(screen, row):
    """The rule under row `row`."""
    y = row_y(row + 1)
    screen.rectangle(RECT_FILL, SPLIT_LINE, 16, y, WIDTH - 17, y)


def menu_row_erase(screen, row):
    """Clear a row but keep the cursor column and both rules."""
    screen.box(RECT_FILL, BACKGROUND, 16, row_y(row) + 1, WIDTH - 16, MLINE - 2)


def menu_row(screen, row, icon, caption, more):
    top = row_y(row)
    screen.icon(icon, ROW_ICON_X, top + 15)
    screen.string(MENU_FONT, TEXT, BACKGROUND, ROW_CAPTION_X, top + 17, caption)
    if more:
        screen.icon(ICON_MORE, ROW_MORE_X, top + 15)


def menu_value(screen, row, text, editing):
    """A row's value cells; grey while it is being edited."""
    x = VALUE_END_X - VALUE_CELLS * FONT_SIZE[MENU_FONT][0]
    screen.string(
        MENU_FONT, TEXT, SELECTED if editing else BACKGROUND, x, row_y(row) + 17,
        text.rjust(VALUE_CELLS)[-VALUE_CELLS:], show_bg=True,
    )


def menu_checkbox(screen, row, checked):
    """ProUI's drawCheckbox: a frame, its middle filled when checked. The middle
    is painted either way, so a click redraws over the old state."""
    x, y = CHECKBOX_X, row_y(row) + 17
    screen.rectangle(RECT_FRAME, TEXT, x + 2, y + 2, x + 17, y + 17)
    screen.rectangle(
        RECT_FILL, TEXT if checked else BACKGROUND, x + 6, y + 6, x + 13, y + 13)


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
