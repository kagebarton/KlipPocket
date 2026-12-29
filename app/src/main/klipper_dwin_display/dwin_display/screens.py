# The screens. A page is drawn whole when it comes up; after that only the
# fields that changed since the last view are redrawn. A view is the snapshot
# (state.read) plus what the menu model (menu.Ui) puts on screen.
import os
import textwrap

from . import menu, tram, tune, ui
from .menu import (
    ADV, BEDPID, CONFIRM_BEDPID, CONFIRM_MESH, CONFIRM_MPC, CONFIRM_PRINT, CONFIRM_RESTART,
    CONFIRM_STOP, CONFIRM_TRAM, CONTROL, FILES, HALTED, INFO_PAGE, LEVEL, MAIN, MESH_FAILED,
    MESH_PROBING, MESH_RESULT, MOVE, MPC, PAUSE_BUTTON, PREPARE, PRINT, QUICK, RESTART_QUESTION,
    TEMP, TRAM_FAILED, TRAM_PROBING, TRAM_RESULT, TRAMMING, TUNE, TUNE_FAILED, TUNE_RESULT,
    TUNE_RUNNING,
)
from .screen import FONT_SIZE, RECT_FILL, WIDTH

MACHINE_NAME = "Aquila"

# Pages: the base pages, then one per menu and popup (their names in menu.py).
# The four main menu buttons: caption, first icon (the lit one follows it),
# position. The icons are 110x100 tiles.
BUTTON_W = 110
BUTTONS = (
    ("Print", ui.ICON_PRINT, 20, 50),
    ("Prepare", ui.ICON_PREPARE, 142, 50),
    ("Control", ui.ICON_CONTROL, 20, 162),
    ("Level", ui.ICON_LEVEL, 142, 162),
)

# The print screen's buttons: caption, first icon, x. The middle one turns
# into Resume while paused.
PRINT_BUTTONS = (
    ("Tune", ui.ICON_TUNE, 8),
    ("Pause", ui.ICON_PAUSE, 96),
    ("Stop", ui.ICON_STOP, 184),
)
PRINT_BUTTON_Y, PRINT_BUTTON_W = 214, 80

# Under home's buttons, what else the knob does.
HINT_RULE_X, HINT_RULE_Y, HINT_RULE_W, HINT_Y = 20, 288, 232, 304

# A heater this many degrees below its target is still heating.
HEATING_MARGIN = 2
# The dashboard: a card per heater (snapshot key, icon, x), a column per value
# (caption, key, format, width) and per axis. A field's width fits its longest text.
TEMP_CARDS = (("hotend", ui.ICON_HOTEND_TEMP, 8), ("bed", ui.ICON_BED_TEMP, 140))
TEMP_CARD_Y, TEMP_CARD_W, TEMP_CARD_H = 378, 124, 34
STATS = (
    ("Speed", "speed", "%d%%", 4), ("Flow", "flow", "%d%%", 4), ("Fan", "fan", "%d%%", 4),
    ("Z off", "z_offset", "%.2f", 6),
)
STAT_X, STAT_STEP, STAT_LABEL_Y, STAT_VALUE_Y = 10, 66, 418, 431
AXES = ("x", "y", "z")
AXIS_X, AXIS_STEP, AXIS_Y, AXIS_CHARS = 10, 88, 458, 7
NOT_HOMED = "--"

# The print page: the file's name, the percentage beside the two times (each
# padded to TIME_CHARS from TIME_X), the progress bar.
HEADER_Y = 44
HEADER_CHARS = 30
PERCENT_X, PERCENT_Y, PERCENT_W = 16, 70, 113
TIME_CAPTION_X, TIME_X, TIME_CHARS = 130, 188, 6
TIMES = (("Elapsed", "elapsed_min", 72), ("Left", "remaining_min", 100))
BAR_X, BAR_Y, BAR_W, BAR_H = 12, 148, 248, 12


# A file name in the list is cut here (ProUI MENU_CHAR_LIMIT).
FILE_CHARS = 24
NO_VALUE = "---"

# A question: a card with the question, a line under it where the page has one,
# and its pair of buttons. A file's name is cut to NAME_CHARS.
CARD_X, CARD_Y, CARD_W, CARD_H = 14, 84, 244, 200
QUESTION_Y, DETAIL_Y, NAME_CHARS = 124, 168, 28
# A longer question takes the smaller font.
BIG_QUESTION_CHARS = 18
QUESTIONS = (
    CONFIRM_STOP, CONFIRM_PRINT, CONFIRM_TRAM, CONFIRM_MESH, CONFIRM_RESTART, CONFIRM_BEDPID,
    CONFIRM_MPC,
)
# The pages with a pair of buttons: their top and the two captions. The left
# one is "yes".
YES_X, NO_X = 26, 146
BUTTON_PAIRS = {
    **dict.fromkeys(QUESTIONS, (226, "Confirm", "Cancel")),
    CONFIRM_STOP: (226, "Stop", "Cancel"),
    CONFIRM_PRINT: (226, "Print", "Cancel"),
    TRAM_RESULT: (302, "Again", "Done"),
    MESH_RESULT: (268, "Save", "Cancel"),
    TUNE_RESULT: (268, "Confirm", "Cancel"),
}

# The tramming result: a card per screw where it sits on the bed (column,
# row; the back row is the top one), then what to do next, a line or two
# around TRAM_VERDICT_Y.
TRAM_TITLE = "Bed Tramming"
TRAM_SLOTS = ((0, 1), (1, 1), (1, 0), (0, 0))
TRAM_BLOCK_X, TRAM_BLOCK_W = (12, 140), 120
TRAM_BLOCK_Y, TRAM_BLOCK_H = (44, 156), 104
TRAM_VERDICT_Y, TRAM_VERDICT_STEP = 274, 16
MESH_TITLE = "Auto Bed Mesh"
# A failure page's single button.
BACK_X, BACK_Y = 86, 300
# A wrapped message from Klipper or Kalico: the line's width and step, and, on a
# failure page, its top and how many lines fit.
MESSAGE_CHARS, MESSAGE_STEP = 32, 20
FAILED_MESSAGE_Y, FAILED_MESSAGE_LINES = 130, 6
# The halted page: the reason, then what to do, a button where the knob works.
HALT_REASON_Y, HALT_REASON_LINES = 122, 5
HALT_BUTTON_X, HALT_BUTTON_Y, HALT_BUTTON_W = 56, 240, 160

# A running autotune's temperature line. A result of values, an autotune's or
# the mesh's: rows (caption at the left, text ending at the right, a rule under
# each), a note where there is one, and the question.
TUNE_TEMP_Y = 180
RESULT_ROW_Y, RESULT_ROW_STEP = 54, 34
RESULT_ROW_X, RESULT_ROW_END_X = 20, 252
RESULT_NOTE_Y, RESULT_QUESTION_Y = 186, 218
TUNE_RESULT_TITLES = {tune.BED: "Bed PID", tune.MPC: "MPC"}

# The Info page's lines, under its Back row: a caption at the left of each and
# its value ending where a row's does, cut to what the caption leaves of
# INFO_CHARS.
INFO_X, INFO_Y, INFO_STEP, INFO_CHARS = 14, 84, 26, 30


def base_page(snap):
    if snap["halted"]:
        return HALTED
    return PRINT if snap["printing"] else MAIN


def page_for(model):
    """The page the UI shows: the open menu or popup, else the base page."""
    top = model.top
    return model.base if top is None else top.name


def build_menu(name, limits, list_files):
    """The Menu named `name`. `list_files()` gives (path, size) pairs, read
    when the file list opens."""
    def value(caption, icon, key, effect, **fields):
        return menu.Item(menu.VALUE, caption, icon, key=key, effect=effect, **fields)

    def back():
        return menu.Item(menu.BACK, "Back", ui.ICON_BACK)

    def action(caption, icon, effect):
        return menu.Item(menu.ACTION, caption, icon, effect=effect)

    def info(caption, key, decimals):
        return menu.Item(menu.INFO, caption, ui.ICON_CONTACT, key=key, decimals=decimals)

    def submenu(caption, icon, target):
        return menu.Item(menu.SUBMENU, caption, icon, target=target)

    def confirmed(caption, icon, effect, popup, question):
        return menu.Item(menu.ACTION, caption, icon, effect=effect, confirm=popup, arg=question)

    def setting(caption, icon, key, **fields):
        spec = menu.SETTINGS[key]
        return value(caption, icon, key, "save_setting", lo=spec.lo, hi=spec.hi,
                     accel=True, **fields)

    def toggle(caption, icon, key):
        return menu.Item(menu.TOGGLE, caption, icon, key=key, effect="save_setting")

    def hotend_temp():
        return value("Hotend Temp", ui.ICON_HOTEND_TEMP, "hotend_target", "hotend",
                     lo=0, hi=limits["hotend"], accel=True)

    def bed_temp():
        return value("Bed Temp", ui.ICON_BED_TEMP, "bed_target", "bed",
                     lo=0, hi=limits["bed"], accel=True)

    def fan_speed():
        return value("Fan Speed", ui.ICON_FAN_SPEED, "fan", "fan", lo=0, hi=100, accel=True)

    def extrude():
        return value("Extrude", ui.ICON_EXTRUDER, "e", "move_e", decimals=1,
                     span=limits["max_e"], accel=True, relative=True, guard="extrude")

    def cooldown():
        return action("Cooldown", ui.ICON_COOL, "cooldown")

    def restart():
        return confirmed("Restart Printer", ui.ICON_REBOOT, "restart", CONFIRM_RESTART,
                         RESTART_QUESTION)

    def babystep():
        # Live, and one mm either side of where it opened.
        return value("Babystep Z", ui.ICON_Z_OFFSET, "z_offset", "babystep",
                     decimals=2, span=1.0, live=True, guard="homed:z")

    def move(caption, icon, axis):
        # To the number shown, not by the change: the edit opens on a live
        # position that may be mid-move or outside lo..hi.
        lo, hi = limits[axis]
        return value(caption, icon, axis, "move_" + axis, decimals=1, lo=lo, hi=hi,
                     accel=True, guard="homed:" + axis)

    if name == FILES:
        items = [back()] + [
            menu.Item(menu.ACTION, os.path.splitext(path)[0][:FILE_CHARS], ui.ICON_FILE,
                      effect="print", arg=path, confirm=CONFIRM_PRINT)
            for path, _ in list_files()
        ]
        return menu.Menu(name, "Print a file", items)
    if name == QUICK:
        # Opens on Auto Home, under Back.
        return menu.Menu(name, "Quick menu", [
            back(),
            action("Auto Home", ui.ICON_HOMING, "home"),
            cooldown(),
            menu.Item(menu.ACTION, "Raise Z 20 mm", ui.ICON_RAISE_Z, effect="raise_z",
                      guard="homed:z"),
            hotend_temp(),
            extrude(),
            restart(),
        ], selected=1)
    if name == PREPARE:
        return menu.Menu(name, "Prepare", [
            back(),
            action("Auto Home", ui.ICON_HOMING, "home"),
            submenu("Move Axis", ui.ICON_AXIS, MOVE),
            action("Disable Steppers", ui.ICON_CLOSE_MOTOR, "motors_off"),
            cooldown(),
        ])
    if name == LEVEL:
        items = [back()]
        if limits["tram"]:
            items.append(submenu("Bed Tramming", ui.ICON_STEP, TRAMMING))
        if limits["mesh"]:
            items.append(confirmed("Auto Bed Mesh", ui.ICON_MESH, "mesh", CONFIRM_MESH,
                                   "Start bed mesh?"))
        return menu.Menu(name, "Level", items + [babystep()])
    if name == TRAMMING:
        # Each corner's item is a paper-test move to its screw.
        return menu.Menu(name, TRAM_TITLE, [
            back(),
            menu.Item(menu.ACTION, "Tramming Wizard", ui.ICON_STEP, effect="tram",
                      confirm=CONFIRM_TRAM, arg="Start tramming?"),
        ] + [
            menu.Item(menu.ACTION, caption, ui.ICON_AXIS, effect="tram_move", arg=point)
            for caption, point in zip(tram.CORNERS + (tram.CENTER,), limits["tram"])
        ])
    if name == MOVE:
        return menu.Menu(name, "Move Axis", [
            back(),
            move("Move X", ui.ICON_MOVE_X, "x"),
            move("Move Y", ui.ICON_MOVE_Y, "y"),
            move("Move Z", ui.ICON_MOVE_Z, "z"),
            extrude(),
        ])
    if name == TUNE:
        # Opens on Babystep Z, under Back: the first layer is what it is opened for.
        return menu.Menu(name, "Tune", [
            back(),
            babystep(),
            value("Speed", ui.ICON_SPEED, "speed", "speed", lo=10, hi=999, accel=True),
            value("Flow", ui.ICON_FLOW, "flow", "flow", lo=10, hi=999, accel=True),
            hotend_temp(),
            bed_temp(),
            fan_speed(),
        ], selected=1)
    if name == CONTROL:
        return menu.Menu(name, "Control", [
            back(),
            submenu("Temperature", ui.ICON_TEMPERATURE, TEMP),
            submenu("Advanced Settings", ui.ICON_ADVANCED, ADV),
            restart(),
            submenu("Info", ui.ICON_ABOUT, INFO_PAGE),
        ])
    if name == INFO_PAGE:
        # Back is all the knob has here; view() carries the lines under it.
        return menu.Menu(name, "Info", [back()])
    if name == ADV:
        return menu.Menu(name, "Advanced Settings", [
            back(),
            setting("Screen Timeout", ui.ICON_SCREEN_TIMEOUT, "screen_timeout"),
            setting("Brightness", ui.ICON_BRIGHTNESS, "brightness", live=True),
            toggle("Enable Sound", ui.ICON_SOUND, "sound"),
            toggle("Reverse Encoder", ui.ICON_REVERSE, "reverse_encoder"),
        ])
    if name == TEMP:
        items = [back(), hotend_temp(), bed_temp(), fan_speed()]
        if limits["mpc"]:
            items.append(submenu("MPC Settings", ui.ICON_HOTEND_TEMP, MPC))
        return menu.Menu(name, "Temperature", items + [
            submenu("Bed PID Settings", ui.ICON_BED_TEMP, BEDPID),
        ])
    if name == MPC:
        items = [back()]
        if limits["mpc_tune"]:
            items.append(confirmed("MPC Autotune", ui.ICON_TEMPERATURE, "autotune_mpc",
                                   CONFIRM_MPC, "Start MPC autotune?"))
        return menu.Menu(name, "MPC Settings", items + [
            info("Heater Power W", "mpc_power", 2),
            info("Heat Capacity J/K", "mpc_capacity", 2),
            info("Sensor Resp.", "mpc_response", 4),
            info("Ambient W/K", "mpc_ambient", 4),
            info("Fan Coeff. W/K", "mpc_fan", 4),
        ])
    if name == BEDPID:
        return menu.Menu(name, "Bed PID Settings", [
            back(),
            confirmed("Bed PID Autotune", ui.ICON_BED_TEMP, "autotune_bed", CONFIRM_BEDPID,
                      "Start bed PID tune?"),
            value("Temperature", ui.ICON_TEMPERATURE, menu.BED_PID_KEY, None,
                  lo=40, hi=limits["bed"], accel=True),
            info("Kp", "bed_kp", 3),
            info("Ki", "bed_ki", 3),
            info("Kd", "bed_kd", 1),
        ])
    raise KeyError(name)


def view(page, snap, model, info_lines=(), can_restart=False):
    """What the screen shows: the snapshot plus the UI's part of it.

    `button` is the selected button of a base page; `rows`, one tuple per
    visible menu row (icon, caption, has submenu, value, editing; the value is
    its text, a checkbox's bool or None), `cursor`, the visible row selected,
    and `scroll`, (first row, rows in all) of a list longer than the screen;
    `popup_yes` and `popup_text`; a wizard's result, the tramming's `corners` or
    the `result_rows` (mesh and autotune values) with a `note` under them (its
    failure message is the `popup_text`); a running autotune's `tune_temp` and
    `tune_target` (the heater it runs, live); the Info
    page's `info_lines`, (caption, value) pairs; `can_restart`, whether the knob
    works after a shutdown; and `message`, the status line, which may be a notice.
    Every key is always present, so two views of any pages compare key by key.
    """
    shown = dict(snap)
    top = model.top
    shown.update(
        message=model.status(snap["message"]),
        button=model.button if page in (MAIN, PRINT) else None,
        title=None, rows=(), cursor=None, scroll=None, popup_yes=None, popup_text=None, corners=(),
        result_rows=(), note="", tune_temp=None, tune_target=None, info_lines=info_lines,
        can_restart=can_restart, save_restarts=model.save_restarts,
    )
    if isinstance(top, menu.Menu):
        shown["title"] = top.title
        shown["rows"] = tuple(
            (item.icon, item.caption, item.kind == menu.SUBMENU,
             _row_value(item, snap, model), model.editing is not None
             and model.editing.item is item)
            for item in top.items[top.top:top.top + menu.ROWS]
        )
        shown["cursor"] = top.selected - top.top
        if len(top.items) > menu.ROWS:
            shown["scroll"] = top.top, len(top.items)
    elif isinstance(top, menu.Popup):
        shown["popup_yes"], shown["popup_text"] = top.yes, top.text
    elif isinstance(top, menu.Wizard):
        shown["popup_text"] = top.message
        if top.name == top.kind.result:
            shown["popup_yes"], shown["note"] = top.yes, top.note
            shown["corners" if top.kind is menu.TRAM else "result_rows"] = top.result
        if top.kind.tune:
            shown["title"] = tune.KINDS[top.kind.tune].title
            if top.name == TUNE_RESULT:
                shown["title"] = TUNE_RESULT_TITLES[top.kind.tune]
            elif top.name == TUNE_RUNNING:
                key = "bed" if top.kind.tune == tune.BED else "hotend"
                shown["tune_temp"], shown["tune_target"] = snap[key], snap[key + "_target"]
    return shown


def _row_value(item, snap, model):
    if item.kind == menu.TOGGLE:
        return model.value_of(item.key, snap)
    if item.kind not in (menu.VALUE, menu.INFO):
        return None
    edit = model.editing
    if edit is not None and edit.item is item:
        value = edit.value
    else:
        value = model.value_of(item.key, snap)
    return NO_VALUE if value is None else "%.*f" % (item.decimals, value)


def draw_page(screen, page, view):
    """Draw a whole page with all its values, ending with the update frame."""
    screen.clear(ui.BACKGROUND)
    if page == MAIN:
        _main_frame(screen, view)
    elif page == PRINT:
        _print_frame(screen, view)
    elif page == HALTED:
        _halted_frame(screen, view)
    elif page in QUESTIONS:
        _question_frame(screen, page, view)
    elif page in (TRAM_PROBING, MESH_PROBING):
        ui.title_bar(screen, TRAM_TITLE if page == TRAM_PROBING else MESH_TITLE)
        ui.centered(screen, ui.HEAD_FONT, ui.TEXT, 0, WIDTH, 150, "Probing...")
    elif page == TRAM_RESULT:
        _tram_result_frame(screen, view)
    elif page == TRAM_FAILED:
        _failed_frame(screen, TRAM_TITLE, "Tramming failed", view["popup_text"])
    elif page == MESH_RESULT:
        _values_frame(screen, MESH_TITLE, view,
                      "Save and restart?" if view["save_restarts"] else "Save mesh?")
    elif page == MESH_FAILED:
        _failed_frame(screen, MESH_TITLE, "Mesh failed", view["popup_text"])
    elif page == TUNE_RUNNING:
        ui.title_bar(screen, view["title"])
        ui.centered(screen, ui.HEAD_FONT, ui.TEXT, 0, WIDTH, 120, "Tuning...")
    elif page == TUNE_RESULT:
        _values_frame(screen, view["title"], view, "Save and restart?")
    elif page == TUNE_FAILED:
        _failed_frame(screen, view["title"], "Autotune failed", view["popup_text"])
    else:
        _menu_frame(screen, view)
    _dashboard_frame(screen)
    changes(screen, page, view, None)
    screen.update()


def changes(screen, page, view, prev):
    """Draw the fields of page that differ between prev and view.

    prev None draws every field. Draws nothing if nothing changed, and does
    not send the update frame.
    """
    if _differs(view, prev, "message"):
        ui.status_line(screen, view["message"])
    fields = _fields(view)
    old_fields = [None] * len(fields) if prev is None else _fields(prev)
    for field, old in zip(fields, old_fields):
        if field != old:
            screen.string(*field, show_bg=True)
    if page in (MAIN, PRINT):
        if page == PRINT:
            _print_values(screen, view, prev)
        _button_changes(screen, page, view, prev)
    elif page in BUTTON_PAIRS:
        _popup_changes(screen, page, view, prev)
    elif page == TUNE_RUNNING:
        _tune_running_changes(screen, view, prev)
    elif page not in (HALTED, TRAM_PROBING, TRAM_FAILED, MESH_PROBING, MESH_FAILED, TUNE_FAILED):
        # Those are drawn whole and have nothing that changes.
        _menu_changes(screen, view, prev)


def _differs(snap, prev, *keys):
    return prev is None or any(snap[k] != prev[k] for k in keys)


def _main_frame(screen, view):
    ui.title_bar(screen, MACHINE_NAME)
    for i in range(len(BUTTONS)):
        _main_button(screen, i, i == view["button"])
    screen.box(RECT_FILL, ui.LINE, HINT_RULE_X, HINT_RULE_Y, HINT_RULE_W, 1)
    ui.centered(screen, ui.MENU_FONT, ui.DIM, 0, WIDTH, HINT_Y, "Hold knob: quick menu")


def _main_button(screen, i, selected):
    caption, icon, x, y = BUTTONS[i]
    ui.icon_button(screen, icon, x, y, BUTTON_W, caption, selected)


def _print_frame(screen, view):
    ui.title_bar(screen, MACHINE_NAME)
    for caption, _, y in TIMES:
        screen.string(ui.MENU_FONT, ui.DIM, ui.BACKGROUND, TIME_CAPTION_X, y + 4, caption)
    for i in range(len(PRINT_BUTTONS)):
        _print_button(screen, i, view, i == view["button"])


def _print_button(screen, i, snap, selected):
    caption, icon, x = PRINT_BUTTONS[i]
    if i == PAUSE_BUTTON and snap["paused"]:
        caption, icon = "Resume", ui.ICON_RESUME
    ui.icon_button(screen, icon, x, PRINT_BUTTON_Y, PRINT_BUTTON_W, caption, selected)


def _heating(view, heater):
    target = view[heater + "_target"]
    return bool(target) and view[heater] < target - HEATING_MARGIN


def _state(view):
    """The title bar's state word and its color: the first that applies."""
    if view["halted"]:
        return "Halted", ui.RED_TEXT
    if view["paused"]:
        return "Paused", ui.AMBER
    if _heating(view, "hotend") or _heating(view, "bed"):
        return "Heating", ui.AMBER
    if view["printing"]:
        return "Printing", ui.ACCENT
    return "Ready", ui.GREEN


def _dashboard_frame(screen):
    """The dashboard without its values: cards, icons, captions, the rule."""
    for _, icon, x in TEMP_CARDS:
        screen.box(RECT_FILL, ui.CARD, x, TEMP_CARD_Y, TEMP_CARD_W, TEMP_CARD_H)
        screen.icon(icon, x + 7, TEMP_CARD_Y + 7)
    for i, (caption, _, _, _) in enumerate(STATS):
        screen.string(
            ui.SMALL_FONT, ui.DIM, ui.BACKGROUND, STAT_X + STAT_STEP * i, STAT_LABEL_Y, caption)
    screen.rectangle(RECT_FILL, ui.LINE, 8, 452, 263, 452)
    for i, axis in enumerate(AXES):
        screen.string(
            ui.MENU_FONT, ui.DIM, ui.BACKGROUND, AXIS_X + AXIS_STEP * i, AXIS_Y, axis.upper())


def _fields(view):
    """The texts that change in place: the state word, the dashboard's values
    and the Info page's, each (font, color, background, x, y, text). A text is
    padded to a fixed width and painted with its background, so a shorter one
    erases the longer one before it."""
    word, color = _state(view)
    fields = [(ui.MENU_FONT, color, ui.CARD, 198, 7, word.rjust(8))]
    for heater, _, x in TEMP_CARDS:
        target = view[heater + "_target"]
        if view["halted"] or not target:
            color = ui.SOFT
        else:
            color = ui.AMBER if _heating(view, heater) else ui.TEXT
        fields.append((ui.BIG_FONT, color, ui.CARD, x + 32, 383, "%3d" % view[heater]))
        fields.append((ui.MENU_FONT, ui.DIM, ui.CARD, x + 72, 389, ("/%d" % target).ljust(4)))
    for i, (_, key, form, width) in enumerate(STATS):
        fields.append((
            ui.MENU_FONT, ui.TEXT, ui.BACKGROUND, STAT_X + STAT_STEP * i, STAT_VALUE_Y,
            (form % view[key]).ljust(width),
        ))
    for i, axis in enumerate(AXES):
        text = NOT_HOMED if view[axis] is None else "%.2f" % view[axis]
        fields.append((
            ui.MENU_FONT, ui.TEXT, ui.BACKGROUND, AXIS_X + AXIS_STEP * i + 14, AXIS_Y,
            text.ljust(AXIS_CHARS),
        ))
    for i, (caption, value) in enumerate(view["info_lines"]):
        cells = INFO_CHARS - len(caption) - 1
        fields.append((
            ui.MENU_FONT, ui.TEXT, ui.BACKGROUND,
            ui.VALUE_END_X - cells * FONT_SIZE[ui.MENU_FONT][0], INFO_Y + INFO_STEP * i,
            value[:cells].rjust(cells),
        ))
    return fields


def _print_values(screen, snap, prev):
    if _differs(snap, prev, "filename"):
        name = snap["filename"][:HEADER_CHARS]
        screen.box(RECT_FILL, ui.BACKGROUND, 0, HEADER_Y, WIDTH, FONT_SIZE[ui.MENU_FONT][1])
        ui.centered(screen, ui.MENU_FONT, ui.SOFT, 0, WIDTH, HEADER_Y, name)
    if _differs(snap, prev, "percent"):
        # The sign follows the number, so both go when the number changes.
        text = "%d" % snap["percent"]
        width, height = FONT_SIZE[ui.HUGE_FONT]
        screen.box(RECT_FILL, ui.BACKGROUND, PERCENT_X, PERCENT_Y, PERCENT_W, height)
        screen.string(ui.HUGE_FONT, ui.TEXT, ui.BACKGROUND, PERCENT_X, PERCENT_Y, text)
        screen.string(
            ui.UNIT_FONT, ui.DIM, ui.BACKGROUND, PERCENT_X + 4 + len(text) * width,
            PERCENT_Y + 20, "%",
        )
    if _differs(snap, prev, "percent", "paused"):
        screen.box(RECT_FILL, ui.LINE, BAR_X, BAR_Y, BAR_W, BAR_H)
        done = round(BAR_W * snap["percent"] / 100)
        if done:
            color = ui.AMBER if snap["paused"] else ui.ACCENT
            screen.box(RECT_FILL, color, BAR_X, BAR_Y, done, BAR_H)
    for _, key, y in TIMES:
        if _differs(snap, prev, key):
            minutes = snap[key]
            text = "--:--" if minutes is None else "%02d:%02d" % divmod(minutes, 60)
            screen.string(
                ui.BIG_FONT, ui.TEXT, ui.BACKGROUND, TIME_X, y, text.rjust(TIME_CHARS),
                show_bg=True,
            )


def _button_changes(screen, page, view, prev):
    """Redraw the buttons whose look changed: the old and new selection, and
    the print page's Pause button when it turns into Resume or back."""
    if prev is None:
        return
    redraw = set()
    if view["button"] != prev["button"]:
        redraw |= {view["button"], prev["button"]}
    if page == PRINT and view["paused"] != prev["paused"]:
        redraw.add(PAUSE_BUTTON)
    for i in sorted(redraw):
        if page == MAIN:
            _main_button(screen, i, i == view["button"])
        else:
            _print_button(screen, i, view, i == view["button"])


def _menu_frame(screen, view):
    ui.title_bar(screen, view["title"])
    for row in range(len(view["rows"])):
        ui.menu_split_line(screen, row)
    for i, (caption, _) in enumerate(view["info_lines"]):
        screen.string(
            ui.MENU_FONT, ui.DIM, ui.BACKGROUND, INFO_X, INFO_Y + INFO_STEP * i, caption)


def _menu_changes(screen, view, prev):
    prev_rows = () if prev is None else prev["rows"]
    for row, shown in enumerate(view["rows"]):
        selected = row == view["cursor"]
        old = prev_rows[row] if row < len(prev_rows) else None
        if old is None or shown[:3] != old[:3] or selected != (row == prev["cursor"]):
            ui.menu_row(screen, row, *shown[:3], selected)
            ui.menu_value(screen, row, *shown[3:], selected)
        elif shown[3:] != old[3:]:
            ui.menu_value_erase(screen, row, selected)
            ui.menu_value(screen, row, *shown[3:], selected)
    if view["scroll"] and _differs(view, prev, "scroll"):
        ui.scroll_bar(screen, *view["scroll"], menu.ROWS)


def _question_frame(screen, page, view):
    """The card with its question; Stop print's has a red top."""
    ui.title_bar(screen, MACHINE_NAME)
    screen.box(RECT_FILL, ui.CARD, CARD_X, CARD_Y, CARD_W, CARD_H)
    color = ui.RED if page == CONFIRM_STOP else ui.ACCENT
    screen.box(RECT_FILL, color, CARD_X, CARD_Y, CARD_W, 3)
    # The print question's popup text is the file, shown under it.
    question = "Print this file?" if page == CONFIRM_PRINT else view["popup_text"]
    font = ui.BIG_FONT if len(question) <= BIG_QUESTION_CHARS else ui.HEAD_FONT
    ui.centered(screen, font, ui.TEXT, CARD_X, CARD_W, QUESTION_Y, question)


def _detail(page, view):
    """The line under a question, or "" where there is none."""
    if page == CONFIRM_PRINT:
        return os.path.splitext(view["popup_text"])[0][:NAME_CHARS]
    if page == CONFIRM_STOP:
        return "%d%% done" % view["percent"]
    if page == CONFIRM_TRAM:
        return "Homes, then probes 4 corners"
    if page == CONFIRM_MESH:
        return "Bed is %d C now" % view["bed"]
    return ""


def _tram_result_frame(screen, view):
    ui.title_bar(screen, TRAM_TITLE)
    corners = view["corners"]
    for corner, (col, row) in zip(corners, TRAM_SLOTS):
        _tram_block(screen, corner, TRAM_BLOCK_X[col], TRAM_BLOCK_Y[row])
    lines = (
        ("Corners leveled", "Now run Auto Bed Mesh") if tram.leveled(corners)
        else ("Turn the screws, then Again",)
    )
    top = TRAM_VERDICT_Y - (len(lines) - 1) * TRAM_VERDICT_STEP // 2
    for i, text in enumerate(lines):
        ui.centered(screen, ui.MENU_FONT, ui.SOFT, 0, WIDTH, top + i * TRAM_VERDICT_STEP, text)


def _tram_block(screen, corner, x, y):
    """A corner's name, then what to do to its screw."""
    verdict = corner.verdict
    word, color = {
        tram.BASE: ("Base", ui.TEXT), tram.OK: ("OK", ui.GREEN),
        tram.RAISE: ("Raise", ui.AMBER), tram.LOWER: ("Lower", ui.AMBER),
    }[verdict]
    screen.box(RECT_FILL, ui.CARD, x, y, TRAM_BLOCK_W, TRAM_BLOCK_H)
    ui.centered(screen, ui.MENU_FONT, ui.DIM, x, TRAM_BLOCK_W, y + 10, corner.name)
    ui.centered(screen, ui.BIG_FONT, color, x, TRAM_BLOCK_W, y + 36, word)
    if verdict in (tram.RAISE, tram.LOWER):
        ui.centered(
            screen, ui.MENU_FONT, ui.TEXT, x, TRAM_BLOCK_W, y + 72, tram.fraction(corner.turn))


def _wrapped(screen, message, y, max_lines):
    """`message` in centered lines from y down, cut to max_lines."""
    lines = textwrap.wrap(message, MESSAGE_CHARS)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][:MESSAGE_CHARS - 3] + "..."
    for i, text in enumerate(lines):
        ui.centered(screen, ui.MENU_FONT, ui.SOFT, 0, WIDTH, y + MESSAGE_STEP * i, text)


def _halted_frame(screen, view):
    ui.title_bar(screen, MACHINE_NAME)
    ui.centered(screen, ui.BIG_FONT, ui.RED_TEXT, 0, WIDTH, 70, "Printer halted")
    _wrapped(screen, view["halt_reason"], HALT_REASON_Y, HALT_REASON_LINES)
    if view["can_restart"]:
        ui.button(
            screen, HALT_BUTTON_X, HALT_BUTTON_Y, HALT_BUTTON_W, "Click to restart", True)
    else:
        ui.centered(
            screen, ui.MENU_FONT, ui.SOFT, 0, WIDTH, HALT_BUTTON_Y + 11,
            "FIRMWARE_RESTART from Mainsail")


def _failed_frame(screen, title, heading, message):
    """A wizard's failure: the Kalico or Klipper message, cut to fit, and Back."""
    ui.title_bar(screen, title)
    ui.centered(screen, ui.HEAD_FONT, ui.RED_TEXT, 0, WIDTH, 90, heading)
    _wrapped(screen, message, FAILED_MESSAGE_Y, FAILED_MESSAGE_LINES)
    ui.button(screen, BACK_X, BACK_Y, ui.BUTTON_W, "Back", True)


def _values_frame(screen, title, view, question):
    """A result of values, and the question about saving them."""
    ui.title_bar(screen, title)
    for i, (caption, text) in enumerate(view["result_rows"]):
        y = RESULT_ROW_Y + RESULT_ROW_STEP * i
        screen.string(ui.MENU_FONT, ui.DIM, ui.BACKGROUND, RESULT_ROW_X, y + 2, caption)
        x = RESULT_ROW_END_X - len(text) * FONT_SIZE[ui.HEAD_FONT][0]
        screen.string(ui.HEAD_FONT, ui.TEXT, ui.BACKGROUND, x, y, text)
        screen.box(
            RECT_FILL, ui.LINE, RESULT_ROW_X, y + 28, RESULT_ROW_END_X - RESULT_ROW_X, 1)
    if view["note"]:
        ui.centered(screen, ui.MENU_FONT, ui.SOFT, 0, WIDTH, RESULT_NOTE_Y, view["note"])
    ui.centered(screen, ui.HEAD_FONT, ui.TEXT, 0, WIDTH, RESULT_QUESTION_Y, question)


def _tune_running_changes(screen, view, prev):
    if _differs(view, prev, "tune_temp", "tune_target"):
        # Fixed width, so the new one erases the old.
        text = "%3d / %3d" % (view["tune_temp"], view["tune_target"])
        x = (WIDTH - len(text) * FONT_SIZE[ui.HEAD_FONT][0]) // 2
        screen.string(
            ui.HEAD_FONT, ui.TEXT, ui.BACKGROUND, x, TUNE_TEMP_Y, text, show_bg=True)


def _popup_changes(screen, page, view, prev):
    if page in QUESTIONS:
        # The line under the question can change while it is up: the print's
        # progress, or another file's confirm taking this one's place.
        detail = _detail(page, view)
        old = None if prev is None else _detail(page, prev)
        if detail != old:
            if old:
                screen.box(
                    RECT_FILL, ui.CARD, CARD_X, DETAIL_Y, CARD_W, FONT_SIZE[ui.MENU_FONT][1])
            if detail:
                ui.centered(screen, ui.MENU_FONT, ui.SOFT, CARD_X, CARD_W, DETAIL_Y, detail)
    if _differs(view, prev, "popup_yes"):
        y, yes_caption, no_caption = BUTTON_PAIRS[page]
        yes_color = ui.RED if page == CONFIRM_STOP else ui.ACCENT_FILL
        ui.button(screen, YES_X, y, ui.BUTTON_W, yes_caption, view["popup_yes"], yes_color)
        ui.button(screen, NO_X, y, ui.BUTTON_W, no_caption, not view["popup_yes"])
