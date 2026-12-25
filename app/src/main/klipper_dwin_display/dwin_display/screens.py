# The screens. A page is drawn whole when it comes up; after that only the
# fields that changed since the last view are redrawn. A view is the snapshot
# (state.read) plus what the menu model (menu.Ui) puts on screen.
import os
import textwrap

from . import menu, tram, tune, ui
from .menu import (
    ADV, BEDPID, CONFIRM_BEDPID, CONFIRM_MPC, CONFIRM_PRINT, CONFIRM_RESTART, CONFIRM_STOP,
    CONFIRM_TRAM, CONTROL, FILES, HALTED, INFO_PAGE, MAIN, MOVE, MPC, PAUSE_BUTTON, PREPARE,
    PRINT, RESTART_QUESTION, TEMP, TRAM_FAILED, TRAM_PROBING, TRAM_RESULT, TRAMMING, TUNE,
    TUNE_FAILED, TUNE_RESULT, TUNE_RUNNING,
)
from .screen import FONT_SIZE, RECT_FILL, RECT_FRAME, WIDTH

MACHINE_NAME = "Aquila"

# Pages: the base pages, then one per menu and popup (their names in menu.py).
# POPUPS are the pages with a pair of buttons to highlight.
POPUPS = (
    CONFIRM_STOP, CONFIRM_PRINT, CONFIRM_TRAM, CONFIRM_RESTART, CONFIRM_BEDPID, CONFIRM_MPC,
    TRAM_RESULT, TUNE_RESULT,
)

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

# Popup geometry (ProUI dwinPopupConfirmCancel, Preview::drawFromSD).
STOP_WINDOW = (14, 60, 258, 330)
CONFIRM_X, CANCEL_X = 26, 146
PRINT_NAME_Y = 240
# The confirm pages in the stop popup's style: title and icon.
WINDOW_POPUPS = {
    CONFIRM_STOP: ("Printing...", ui.ICON_BLTOUCH),
    CONFIRM_TRAM: ("Bed Tramming", ui.ICON_LEVELING),
    CONFIRM_RESTART: ("Restart Printer", ui.ICON_BLTOUCH),
    CONFIRM_BEDPID: ("Bed PID", ui.ICON_BLTOUCH),
    CONFIRM_MPC: ("MPC", ui.ICON_BLTOUCH),
}
# Each page's pair of buttons: their top and the color around them.
BUTTON_ROWS = {
    CONFIRM_STOP: (280, ui.POPUP_BG),
    CONFIRM_TRAM: (280, ui.POPUP_BG),
    CONFIRM_RESTART: (280, ui.POPUP_BG),
    CONFIRM_BEDPID: (280, ui.POPUP_BG),
    CONFIRM_MPC: (280, ui.POPUP_BG),
    CONFIRM_PRINT: (290, ui.BACKGROUND),
    TRAM_RESULT: (300, ui.BACKGROUND),
    TUNE_RESULT: (300, ui.BACKGROUND),
}

# The tramming result: a block per screw where it sits on the bed (column,
# row; the back row is the top one), then the verdict below.
TRAM_TITLE = "Bed Tramming"
TRAM_SLOTS = ((0, 1), (1, 1), (1, 0), (0, 0))
TRAM_BLOCK_X, TRAM_BLOCK_W = (12, 140), 120
TRAM_BLOCK_Y = (44, 128)
TRAM_VERDICT_Y, TRAM_VERDICT_STEP = 222, 20
# A single centered button, as ProUI's Continue.
TRAM_BACK_X, TRAM_BACK_Y = 86, 300
# A wrapped message from Klipper or Kalico: the line's width and step, and, on a
# failure page, its top and how many lines fit.
MESSAGE_CHARS, MESSAGE_STEP = 32, 20
FAILED_MESSAGE_Y, FAILED_MESSAGE_LINES = 130, 6
# The halted page: the reason, then what to do, a button where the knob works.
HALT_REASON_Y, HALT_REASON_LINES = 122, 5
HALT_BUTTON_X, HALT_BUTTON_Y, HALT_BUTTON_W = 56, 240, 160

# An autotune's pages. The running page's temperature line; the result's value
# rows (caption at the left, text ending at the right) and its question.
TUNE_TEMP_Y = 180
TUNE_ROW_Y, TUNE_ROW_STEP = 50, 28
TUNE_ROW_X, TUNE_ROW_END_X = 20, 252
TUNE_QUESTION_Y = 240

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
    if name == PREPARE:
        items = [
            back(),
            action("Auto Home", ui.ICON_HOMING, "home"),
            menu.Item(menu.SUBMENU, "Move Axis", ui.ICON_AXIS, target=MOVE),
            action("Disable Steppers", ui.ICON_CLOSE_MOTOR, "motors_off"),
        ]
        if limits["tram"]:
            items.append(menu.Item(menu.SUBMENU, "Bed Tramming", ui.ICON_STEP, target=TRAMMING))
        return menu.Menu(name, "Prepare", items + [
            babystep(),
            action("Cooldown", ui.ICON_COOL, "cooldown"),
        ])
    if name == TRAMMING:
        # Each corner's item is a paper-test move to its screw.
        return menu.Menu(name, TRAM_TITLE, [
            back(),
            menu.Item(menu.ACTION, "Tramming Wizard", ui.ICON_STEP, effect="tram",
                      confirm=CONFIRM_TRAM, arg="Start Tramming Wizard?"),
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
            value("Extrude", ui.ICON_EXTRUDER, "e", "move_e", decimals=1,
                  span=limits["max_e"], accel=True, relative=True, guard="extrude"),
        ])
    if name == TUNE:
        return menu.Menu(name, "Tune", [
            back(),
            value("Speed", ui.ICON_SPEED, "speed", "speed", lo=10, hi=999, accel=True),
            value("Flow", ui.ICON_FLOW, "flow", "flow", lo=10, hi=999, accel=True),
            hotend_temp(),
            bed_temp(),
            fan_speed(),
            babystep(),
        ])
    if name == CONTROL:
        return menu.Menu(name, "Control", [
            back(),
            submenu("Temperature", ui.ICON_TEMPERATURE, TEMP),
            confirmed("Restart Printer", ui.ICON_REBOOT, "restart", CONFIRM_RESTART,
                      RESTART_QUESTION),
            submenu("Advanced Settings", ui.ICON_ADVANCED, ADV),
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
                      "Start bed PID autotune?"),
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
    `popup_yes` and `popup_text`; the tramming wizard's `corners`
    (its failure message is the `popup_text`); an
    autotune's `tune_rows` (the new values), `tune_temp` and `tune_target` (the
    heater it runs, live; its failure message is the `popup_text`); the Info
    page's `info_lines`, (caption, value) pairs; `can_restart`, whether the knob works after a shutdown;
    and `message`, the status line, which may be a notice.
    Every key is always present, so two views of any pages compare key by key.
    """
    shown = dict(snap)
    top = model.top
    shown.update(
        message=model.status(snap["message"]),
        button=model.button if page in (MAIN, PRINT) else None,
        title=None, rows=(), cursor=None, scroll=None, popup_yes=None, popup_text=None, corners=(),
        tune_rows=(), tune_temp=None, tune_target=None, info_lines=info_lines,
        can_restart=can_restart,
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
        shown["corners"] = top.corners
        shown["popup_text"] = top.message
        if top.name == TRAM_RESULT:
            shown["popup_yes"] = top.again
    elif isinstance(top, menu.Autotune):
        shown["title"] = tune.KINDS[top.kind].title
        shown["tune_rows"] = top.rows
        shown["popup_text"] = top.message
        if top.name == TUNE_RESULT:
            shown["popup_yes"] = top.yes
        elif top.name == TUNE_RUNNING:
            key = "bed" if top.kind == tune.BED else "hotend"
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
    elif page in WINDOW_POPUPS:
        _window_popup_frame(screen, page, view)
    elif page == CONFIRM_PRINT:
        _confirm_print_frame(screen)
    elif page == TRAM_PROBING:
        ui.title_bar(screen, TRAM_TITLE)
        ui.centered(screen, ui.HEAD_FONT, ui.TEXT, 0, WIDTH, 150, "Probing...")
    elif page == TRAM_RESULT:
        _tram_result_frame(screen, view)
    elif page == TRAM_FAILED:
        _failed_frame(screen, TRAM_TITLE, "Tramming failed", view["popup_text"])
    elif page == TUNE_RUNNING:
        ui.title_bar(screen, view["title"])
        ui.centered(screen, ui.HEAD_FONT, ui.TEXT, 0, WIDTH, 120, "Tuning...")
    elif page == TUNE_RESULT:
        _tune_result_frame(screen, view)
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
    elif page in POPUPS:
        _popup_changes(screen, page, view, prev)
    elif page == TUNE_RUNNING:
        _tune_running_changes(screen, view, prev)
    elif page not in (HALTED, TRAM_PROBING, TRAM_FAILED, TUNE_FAILED):
        # Those are drawn whole and have nothing that changes.
        _menu_changes(screen, view, prev)


def _differs(snap, prev, *keys):
    return prev is None or any(snap[k] != prev[k] for k in keys)


def _main_frame(screen, view):
    ui.title_bar(screen, MACHINE_NAME)
    for i in range(len(BUTTONS)):
        _main_button(screen, i, i == view["button"])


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


def _window_popup_frame(screen, page, view):
    title, icon = WINDOW_POPUPS[page]
    ui.title_bar(screen, title)
    screen.rectangle(RECT_FILL, ui.POPUP_BG, *STOP_WINDOW)
    screen.rectangle(RECT_FRAME, ui.WHITE, *STOP_WINDOW)
    screen.icon(icon, 100, 107)
    for text, y in (("Please confirm", 210), (view["popup_text"], 240)):
        ui.centered(screen, ui.MENU_FONT, ui.POPUP_TEXT, 0, WIDTH, y, text)
    _confirm_buttons(screen, BUTTON_ROWS[page][0], "Confirm")


def _confirm_buttons(screen, y, confirm, cancel="Cancel"):
    ui.popup_button(screen, CONFIRM_X, y, confirm)
    ui.popup_button(screen, CANCEL_X, y, cancel)


def _tram_result_frame(screen, view):
    ui.title_bar(screen, TRAM_TITLE)
    corners = view["corners"]
    for corner, (col, row) in zip(corners, TRAM_SLOTS):
        _tram_block(screen, corner, TRAM_BLOCK_X[col], TRAM_BLOCK_Y[row])
    lines = (
        ("Corners leveled", "Tolerance achieved!", "Re-run bed mesh")
        if tram.leveled(corners) else ()
    )
    for i, text in enumerate(lines):
        ui.centered(
            screen, ui.MENU_FONT, ui.TEXT, 0, WIDTH, TRAM_VERDICT_Y + i * TRAM_VERDICT_STEP, text)
    _confirm_buttons(screen, BUTTON_ROWS[TRAM_RESULT][0], "Again", "Done")


def _tram_block(screen, corner, x, y):
    """A corner's name, then what to do to its screw."""
    verdict = corner.verdict
    word, color = {
        tram.BASE: ("base", ui.TEXT), tram.OK: ("OK", ui.GREEN),
        tram.RAISE: ("Raise", ui.RED), tram.LOWER: ("Lower", ui.RED),
    }[verdict]
    ui.centered(screen, ui.MENU_FONT, ui.TEXT, x, TRAM_BLOCK_W, y, corner.name)
    ui.centered(screen, ui.HEAD_FONT, color, x, TRAM_BLOCK_W, y + 22, word)
    if verdict in (tram.RAISE, tram.LOWER):
        ui.centered(screen, ui.HEAD_FONT, color, x, TRAM_BLOCK_W, y + 46, corner.turn)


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
    ui.popup_button(screen, TRAM_BACK_X, TRAM_BACK_Y, "Back")
    ui.select_highlight(screen, TRAM_BACK_X, TRAM_BACK_Y, True, ui.BACKGROUND)


def _tune_result_frame(screen, view):
    ui.title_bar(screen, view["title"])
    for i, (caption, text) in enumerate(view["tune_rows"]):
        y = TUNE_ROW_Y + TUNE_ROW_STEP * i
        screen.string(ui.MENU_FONT, ui.TEXT, ui.BACKGROUND, TUNE_ROW_X, y, caption)
        x = TUNE_ROW_END_X - len(text) * FONT_SIZE[ui.MENU_FONT][0]
        screen.string(ui.MENU_FONT, ui.TEXT, ui.BACKGROUND, x, y, text)
    ui.centered(screen, ui.HEAD_FONT, ui.TEXT, 0, WIDTH, TUNE_QUESTION_Y, "Save and restart?")
    _confirm_buttons(screen, BUTTON_ROWS[TUNE_RESULT][0], "Confirm")


def _tune_running_changes(screen, view, prev):
    if _differs(view, prev, "tune_temp", "tune_target"):
        # Fixed width, so the new one erases the old.
        text = "%3d / %3d" % (view["tune_temp"], view["tune_target"])
        x = (WIDTH - len(text) * FONT_SIZE[ui.HEAD_FONT][0]) // 2
        screen.string(
            ui.HEAD_FONT, ui.TEXT, ui.BACKGROUND, x, TUNE_TEMP_Y, text, show_bg=True)


def _confirm_print_frame(screen):
    screen.icon(ui.ICON_INFO, 81, 115)
    _confirm_buttons(screen, BUTTON_ROWS[CONFIRM_PRINT][0], "Print")


def _popup_changes(screen, page, view, prev):
    if page == CONFIRM_PRINT and _differs(view, prev, "popup_text"):
        # The path is not part of the frame: another file's confirm can take
        # this one's place between two draws.
        name = view["popup_text"]
        if prev is not None:
            screen.rectangle(
                RECT_FILL, ui.BACKGROUND, 0, PRINT_NAME_Y, WIDTH, PRINT_NAME_Y + 16
            )
        ui.centered(screen, ui.MENU_FONT, ui.TEXT, 0, WIDTH, PRINT_NAME_Y, name)
    if _differs(view, prev, "popup_yes"):
        y, background = BUTTON_ROWS[page]
        ui.select_highlight(screen, CONFIRM_X, y, view["popup_yes"], background)
        ui.select_highlight(screen, CANCEL_X, y, not view["popup_yes"], background)
