# ProUI look: colors, geometry and the drawing helpers the screens are built from.
#
# Values are those of the Aquila's Marlin build (kagebarton/Marlin KT-Oct-2026,
# Marlin/src/lcd/dwin/proui/: dwin_defines.h, dwinui.h, dwin.cpp). Written
# fresh in Python, not ported from dwin.cpp.
from .screen import FONT_10X20, FONT_8X16, FONT_SIZE, RECT_FILL, RECT_FRAME, WIDTH

# Colors, RGB565 (Voxelab theme).
BACKGROUND = 0x0841
TEXT = WHITE = 0xFFFF
TITLE_BG = 0xA804
BAR_FILL = 0x10E4
BUTTON_FRAME = WHITE
STATUS_TEXT = 0xFF0F

# Layout.
TITLE_HEIGHT = 30
STATUS_Y = 354
MENU_FONT = FONT_8X16
HEAD_FONT = STAT_FONT = FONT_10X20

# Icon IDs in the ICO library (Marlin common/dwin_set.h).
ICON_LOGO = 0
ICON_PRINT, ICON_PREPARE, ICON_CONTROL, ICON_LEVEL = 1, 3, 5, 7
ICON_HOTEND_TEMP, ICON_BED_TEMP = 9, 47
ICON_SPEED, ICON_FAN_SPEED, ICON_FLOW, ICON_Z_OFFSET = 11, 48, 74, 12
ICON_X, ICON_Y, ICON_Z = 59, 60, 61
ICON_PRINT_TIME, ICON_REMAIN_TIME, ICON_BAR = 15, 16, 25
# Print screen buttons; each is followed by its lit icon.
ICON_TUNE, ICON_PAUSE, ICON_RESUME, ICON_STOP = 17, 19, 21, 23


def centered_x(text, font):
    """Left edge that centers text; 0 if it is wider than the screen."""
    return max(0, (WIDTH - len(text) * FONT_SIZE[font][0]) // 2 - 1)


def title_bar(screen, caption):
    """ProUI's drawTitle: red bar, caption at the left in the head font."""
    screen.rectangle(RECT_FILL, TITLE_BG, 0, 0, WIDTH - 1, TITLE_HEIGHT - 1)
    y = (TITLE_HEIGHT - FONT_SIZE[HEAD_FONT][1]) // 2 - 1
    screen.string(HEAD_FONT, WHITE, TITLE_BG, 14, y, caption)


def status_line(screen, text=None):
    """Blank the status line, then center text on it if there is any."""
    screen.rectangle(RECT_FILL, BACKGROUND, 0, STATUS_Y, WIDTH, STATUS_Y + 20)
    if text:
        screen.string(
            MENU_FONT, STATUS_TEXT, BACKGROUND,
            centered_x(text, MENU_FONT), STATUS_Y + 2, text,
        )


def icon_button(screen, icon_id, x, y, w, h, caption, selected):
    """One main menu button: icon (the lit one when selected), frame, caption."""
    screen.icon(icon_id + selected, x, y, with_background=True)
    if selected:
        screen.box(RECT_FRAME, BUTTON_FRAME, x, y, w, h)
    cx = max(0, x + (w - len(caption) * FONT_SIZE[MENU_FONT][0]) // 2)
    cy = y + h - 20 - FONT_SIZE[MENU_FONT][1] // 2
    screen.string(MENU_FONT, TEXT, BACKGROUND, cx, cy, caption)
