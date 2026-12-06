# The screens. Step A has one: the main menu with its dashboard frame.
from . import ui
from .screen import FONT_SIZE, RECT_FILL, WIDTH, HEIGHT

MACHINE_NAME = "Aquila"

# The four main menu buttons: caption, first icon (the lit one follows it),
# position. ProUI's 110x100 cells in a 2x2 grid.
BUTTON_W, BUTTON_H = 110, 100
BUTTONS = (
    ("Print", ui.ICON_PRINT, 17, 110),
    ("Prepare", ui.ICON_PREPARE, 145, 110),
    ("Control", ui.ICON_CONTROL, 17, 226),
    ("Level", ui.ICON_LEVEL, 145, 226),
)


def _dashboard_frame(screen):
    """ProUI's dwinDrawDashboard without the values: icons, rules, units."""
    stat_w = FONT_SIZE[ui.STAT_FONT][0]
    screen.rectangle(RECT_FILL, ui.BACKGROUND, 0, ui.STATUS_Y + 21, WIDTH, HEIGHT - 1)
    screen.rectangle(RECT_FILL, ui.TITLE_BG, 0, 449, WIDTH, 450)
    screen.rectangle(RECT_FILL, ui.TITLE_BG, 0, 478, WIDTH, 479)
    for icon, x in ((ui.ICON_X, 10), (ui.ICON_Y, 95), (ui.ICON_Z, 180)):
        screen.icon(icon, x, 454)
    for icon, x, y in (
        (ui.ICON_HOTEND_TEMP, 10, 383),
        (ui.ICON_BED_TEMP, 10, 416),
        (ui.ICON_SPEED, 113, 383),
        (ui.ICON_FLOW, 113, 416),
        (ui.ICON_FAN_SPEED, 187, 383),
        (ui.ICON_Z_OFFSET, 187, 416),
    ):
        screen.icon(icon, x, y)
    # "actual / target" separators and the percent signs of speed and flow.
    for y in (384, 417):
        screen.string(ui.STAT_FONT, ui.WHITE, ui.BACKGROUND, 25 + 3 * stat_w + 5, y, "/")
        screen.string(ui.STAT_FONT, ui.WHITE, ui.BACKGROUND, 116 + 5 * stat_w + 2, y, "%")


def main_menu(screen, selected=0):
    """Draw the whole main menu screen; selected indexes BUTTONS."""
    screen.clear(ui.BACKGROUND)
    ui.title_bar(screen, MACHINE_NAME)
    screen.icon(ui.ICON_LOGO, 71, 52)
    for i, (caption, icon, x, y) in enumerate(BUTTONS):
        ui.icon_button(screen, icon, x, y, BUTTON_W, BUTTON_H, caption, i == selected)
    ui.status_line(screen)
    _dashboard_frame(screen)
    screen.update()
