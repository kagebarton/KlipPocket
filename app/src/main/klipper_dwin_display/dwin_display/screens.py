# The screens. A page is drawn whole when it comes up; after that only the
# fields that changed since the last snapshot (state.read) are redrawn.
from . import ui
from .screen import FONT_SIZE, RECT_FILL, WIDTH, HEIGHT

MACHINE_NAME = "Aquila"

MAIN, PRINT = "main", "print"

# The four main menu buttons: caption, first icon (the lit one follows it),
# position. ProUI's 110x100 cells in a 2x2 grid.
BUTTON_W, BUTTON_H = 110, 100
BUTTONS = (
    ("Print", ui.ICON_PRINT, 17, 110),
    ("Prepare", ui.ICON_PREPARE, 145, 110),
    ("Control", ui.ICON_CONTROL, 17, 226),
    ("Level", ui.ICON_LEVEL, 145, 226),
)

# The print screen's buttons: caption, first icon, x. The middle one turns
# into Resume while paused.
PRINT_BUTTONS = (
    ("Tune", ui.ICON_TUNE, 8),
    ("Pause", ui.ICON_PAUSE, 96),
    ("Stop", ui.ICON_STOP, 184),
)
PAUSE_BUTTON = 1
PRINT_BUTTON_Y, PRINT_BUTTON_W, PRINT_BUTTON_H = 232, 80, 100

STAT_W = FONT_SIZE[ui.STAT_FONT][0]
# Dashboard numbers: snapshot key, x, y. Each is three characters wide.
STAT_FIELDS = (
    ("hotend", 28, 384),
    ("hotend_target", 25 + 4 * STAT_W + 6, 384),
    ("bed", 28, 417),
    ("bed_target", 25 + 4 * STAT_W + 6, 417),
    ("speed", 116 + 2 * STAT_W, 384),
    ("flow", 116 + 2 * STAT_W, 417),
    ("fan", 195 + 2 * STAT_W, 384),
)
Z_OFFSET_XY = (204, 417)
AXIS_X = (("x", 27), ("y", 112), ("z", 197))
AXIS_Y = 457
NOT_HOMED = "  - ? -"

HEADER_Y = 60
HEADER_CHARS = 30
BAR_X, BAR_Y, BAR_W, BAR_H = 15, 93, 240, 20


def page_for(snap):
    return PRINT if snap["printing"] else MAIN


def draw_page(screen, page, snap, selected=0):
    """Draw a whole page with all its values, ending with the update frame.

    selected indexes the page's buttons.
    """
    screen.clear(ui.BACKGROUND)
    (_main_frame if page == MAIN else _print_frame)(screen, snap, selected)
    _dashboard_frame(screen)
    changes(screen, page, snap, None)
    screen.update()


def changes(screen, page, snap, prev):
    """Draw the fields of page that differ between prev and snap.

    prev None draws every field. Draws nothing if nothing changed, and does
    not send the update frame.
    """
    if _differs(snap, prev, "message"):
        ui.status_line(screen, snap["message"])
    _dashboard_values(screen, snap, prev)
    if page == PRINT:
        _print_values(screen, snap, prev)


def _differs(snap, prev, *keys):
    return prev is None or any(snap[k] != prev[k] for k in keys)


def _main_frame(screen, snap, selected):
    ui.title_bar(screen, MACHINE_NAME)
    screen.icon(ui.ICON_LOGO, 71, 52)
    for i, (caption, icon, x, y) in enumerate(BUTTONS):
        ui.icon_button(screen, icon, x, y, BUTTON_W, BUTTON_H, caption, i == selected)


def _print_frame(screen, snap, selected):
    ui.title_bar(screen, "Printing...")
    screen.icon(ui.ICON_PRINT_TIME, 15, 173)
    screen.icon(ui.ICON_REMAIN_TIME, 150, 171)
    screen.string(ui.MENU_FONT, ui.TEXT, ui.BACKGROUND, 46, 173, "Print Time")
    screen.string(ui.MENU_FONT, ui.TEXT, ui.BACKGROUND, 181, 173, "Remaining")
    screen.string(ui.MENU_FONT, ui.TEXT, ui.BACKGROUND, 142, 133, "%")
    for i in range(len(PRINT_BUTTONS)):
        _print_button(screen, i, snap, i == selected)


def _print_button(screen, i, snap, selected):
    caption, icon, x = PRINT_BUTTONS[i]
    if i == PAUSE_BUTTON and snap["paused"]:
        caption, icon = "Resume", ui.ICON_RESUME
    ui.icon_button(
        screen, icon, x, PRINT_BUTTON_Y, PRINT_BUTTON_W, PRINT_BUTTON_H, caption, selected
    )


def _dashboard_frame(screen):
    """ProUI's dwinDrawDashboard without the values: icons, rules, units."""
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
        screen.string(ui.STAT_FONT, ui.WHITE, ui.BACKGROUND, 25 + 3 * STAT_W + 5, y, "/")
        screen.string(ui.STAT_FONT, ui.WHITE, ui.BACKGROUND, 116 + 5 * STAT_W + 2, y, "%")


def _dashboard_values(screen, snap, prev):
    for key, x, y in STAT_FIELDS:
        if _differs(snap, prev, key):
            screen.string(
                ui.STAT_FONT, ui.WHITE, ui.BACKGROUND, x, y, "%3d" % snap[key], show_bg=True
            )
    if _differs(snap, prev, "z_offset"):
        x, y = Z_OFFSET_XY
        screen.string(
            ui.STAT_FONT, ui.WHITE, ui.BACKGROUND, x, y, "%6.2f" % snap["z_offset"],
            show_bg=True,
        )
    for axis, x in AXIS_X:
        if _differs(snap, prev, axis):
            text = NOT_HOMED if snap[axis] is None else "%7.2f" % snap[axis]
            screen.string(ui.MENU_FONT, ui.WHITE, ui.BACKGROUND, x, AXIS_Y, text, show_bg=True)


def _hhmm(minutes):
    return "%02d:%02d " % (minutes // 60, minutes % 60)


def _print_values(screen, snap, prev):
    if _differs(snap, prev, "filename"):
        name = snap["filename"][:HEADER_CHARS]
        screen.rectangle(RECT_FILL, ui.BACKGROUND, 0, HEADER_Y, WIDTH, HEADER_Y + 16)
        screen.string(
            ui.MENU_FONT, ui.TEXT, ui.BACKGROUND, ui.centered_x(name, ui.MENU_FONT), HEADER_Y, name
        )
    if _differs(snap, prev, "percent"):
        # The bar icon is the full bar; the unfinished part is painted over it.
        percent = snap["percent"]
        screen.icon(ui.ICON_BAR, BAR_X, BAR_Y, with_background=True)
        screen.rectangle(
            RECT_FILL, ui.BAR_FILL, BAR_X + 1 + percent * BAR_W // 100, BAR_Y,
            BAR_X + BAR_W + 1, BAR_Y + BAR_H,
        )
        screen.string(
            ui.MENU_FONT, ui.TEXT, ui.BACKGROUND, 117, 133, "%3d" % percent, show_bg=True
        )
    if _differs(snap, prev, "elapsed_min"):
        screen.string(
            ui.MENU_FONT, ui.TEXT, ui.BACKGROUND, 47, 192, _hhmm(snap["elapsed_min"]),
            show_bg=True,
        )
    if _differs(snap, prev, "remaining_min"):
        left = snap["remaining_min"]
        screen.string(
            ui.MENU_FONT, ui.TEXT, ui.BACKGROUND, 181, 192,
            " " * 6 if left is None else _hhmm(left), show_bg=True,
        )
    # A whole-page draw has drawn the buttons already. Redrawn unselected:
    # the knob, and so a selection that moves, arrives with step C.
    if prev is not None and snap["paused"] != prev["paused"]:
        _print_button(screen, PAUSE_BUTTON, snap, False)
