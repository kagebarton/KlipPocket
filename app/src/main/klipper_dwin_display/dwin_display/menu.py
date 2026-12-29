# The menu model: what the knob does to the screen's UI state. Pure logic, no
# printer, no screen, no reactor: Ui.turn and Ui.click return at most one
# Effect, which actions.py turns into G-code.
#
# Plan: docs/dev/dwin-ui-plan.md, "Menu model". ProUI references are to
# Marlin/src/lcd/dwin/proui/ (menus.cpp, dwin.cpp) and common/encoder.cpp.
import collections

from . import tram, tune

# The base pages, under any open menu or popup.
MAIN, PRINT = "main", "print"
# The base page after a shutdown.
HALTED = "halted"
# The menus and popups, by name; screens.py draws each as a page of that name.
FILES, PREPARE, MOVE, TUNE = "files", "prepare", "move", "tune"
# Opened by holding the knob, over home or whatever menu is up.
QUICK = "quick"
LEVEL, TRAMMING = "level", "tramming"
CONTROL, TEMP, MPC, BEDPID, ADV = "control", "temp", "mpc", "bedpid", "adv"
# The page, not the row kind INFO.
INFO_PAGE = "info"
CONFIRM_STOP, CONFIRM_PRINT, CONFIRM_TRAM = "confirm_stop", "confirm_print", "confirm_tram"
CONFIRM_MESH = "confirm_mesh"
CONFIRM_RESTART, CONFIRM_MPC, CONFIRM_BEDPID = "confirm_restart", "confirm_mpc", "confirm_bedpid"
# The tramming wizard's pages, in the order it passes through them.
TRAM_PROBING, TRAM_RESULT, TRAM_FAILED = "tram_probing", "tram_result", "tram_failed"
# Auto Bed Mesh's pages, likewise.
MESH_PROBING, MESH_RESULT, MESH_FAILED = "mesh_probing", "mesh_result", "mesh_failed"
# An autotune's pages: running, then its result or its failure.
TUNE_RUNNING, TUNE_RESULT, TUNE_FAILED = "tune_running", "tune_result", "tune_failed"

# A wizard is a question, a page that ignores the knob while its job runs, then
# a result or a failure. `start` is the effect that runs the job, and `running`,
# `result` and `failed` its pages. `confirm` is the effect of the result's left
# button, which with `again` runs the job once more on the same page;
# `opens_yes(result)` says whether that button is selected first. `tune` is the
# autotune's kind (tune.BED or tune.MPC).
WizardKind = collections.namedtuple(
    "WizardKind", "start running result failed confirm again opens_yes tune",
    defaults=(False, lambda result: False, None))
# Done is the likely click once the corners are level.
TRAM = WizardKind("tram", TRAM_PROBING, TRAM_RESULT, TRAM_FAILED, "tram", again=True,
                  opens_yes=lambda corners: not tram.leveled(corners))
# Saving costs nothing, so the mesh's question opens on Save, except where it
# restarts (Ui.save_restarts).
MESH = WizardKind("mesh", MESH_PROBING, MESH_RESULT, MESH_FAILED, "save_mesh",
                  opens_yes=lambda rows: True)
BED_TUNE = WizardKind("autotune_bed", TUNE_RUNNING, TUNE_RESULT, TUNE_FAILED, "save_config",
                      tune=tune.BED)
MPC_TUNE = WizardKind("autotune_mpc", TUNE_RUNNING, TUNE_RESULT, TUNE_FAILED, "save_config",
                      tune=tune.MPC)
# By the effect that starts each, and by the question before it.
WIZARDS = {kind.start: kind for kind in (TRAM, MESH, BED_TUNE, MPC_TUNE)}
WIZARD_QUESTIONS = {
    CONFIRM_TRAM: TRAM, CONFIRM_MESH: MESH, CONFIRM_BEDPID: BED_TUNE, CONFIRM_MPC: MPC_TUNE,
}
# Buttons per base page, in ProUI's order: Print, Prepare, Control, Level, and
# Tune, Pause/Resume, Stop. The halted page is one button: a click offers the
# restart.
BUTTON_COUNT = {MAIN: 4, PRINT: 3, HALTED: 1}
# The menu each of the main page's buttons opens, in their order.
MAIN_MENUS = (FILES, PREPARE, CONTROL, LEVEL)
TUNE_BUTTON, PAUSE_BUTTON, STOP_BUTTON = 0, 1, 2

# Visible rows of a menu, Back included.
ROWS = 8

BACK, SUBMENU, ACTION, VALUE, INFO, TOGGLE = (
    "back", "submenu", "action", "value", "info", "toggle")

RESTART_QUESTION = "Restart printer?"

NOT_HOMED = "Home axes first"
TOO_COLD = "Hotend too cold"
NOT_WHILE_PRINTING = "Not while printing"
NOT_SAVED = "Not saved: add [save_variables]"

# The screen settings, by their [dwin_display] option: default, lowest, highest
# (no bounds: a checkbox). SAVE_VARIABLE keeps each as VARIABLE_PREFIX + name.
Setting = collections.namedtuple("Setting", "default lo hi", defaults=(None, None))
SETTINGS = {
    # ProUI's LCD_BACKLIGHT_TIMEOUT_MINS; 0 minutes never darkens the screen.
    "screen_timeout": Setting(10, 0, 99),
    # ProUI's LCD_BRIGHTNESS_DEFAULT and its _MIN/_MAX.
    "brightness": Setting(127, 1, 250),
    "sound": Setting(True),
    "reverse_encoder": Setting(False),
}
VARIABLE_PREFIX = "dwin_"

# The bed PID autotune's target (ProUI's PREHEAT_1_TEMP_BED), kept by Ui and
# edited as the Bed PID menu's Temperature row, whose snapshot key is this.
BED_PID_KEY, BED_PID_TEMP = "bed_pid_temp", 60

# Detents in the last RATE_WINDOW seconds, in one direction, and the
# multiplier they earn. Starts lower than ProUI (x5 from about 20 detents a
# second, not 40) so middle-speed spins move, and climbs past its x100: on
# Move X (0.1 mm a unit) a hard spin should cross the bed.
RATE_WINDOW = 0.15
RATE_STEPS = ((12, 1000), (9, 200), (6, 50), (4, 10), (3, 5))

Effect = collections.namedtuple("Effect", "name arg", defaults=(None,))


class Item:
    """One menu row.

    BACK pops the menu. SUBMENU opens menu `target`. ACTION returns `effect`
    with `arg`, or, with `confirm`, first opens that popup on `arg`. VALUE
    opens an edit of snapshot field `key`, in steps of 10**-decimals, within
    `lo`..`hi` or the start value +- `span`:

    - `live`: each detent returns its effect at once, the click returns none;
    - `relative`: the effect carries the change, not the new value;
    - `accel`: a fast spin multiplies the step (see Rate);
    - `guard`: "homed:<axis>" or "extrude", checked before the edit opens.

    A VALUE with no `effect` only holds its number (the bed PID target). A VALUE
    whose key is a screen setting changes Ui.settings (`live`: at each detent),
    and its click returns `effect` with (key, value) to save it. TOGGLE is a
    setting's checkbox: a click flips it and returns the same. INFO shows
    snapshot field `key` (to `decimals` places); a click does nothing.
    An ACTION's `guard` is checked at its click.
    """

    def __init__(self, kind, caption, icon, *, target=None, effect=None, arg=None,
                 confirm=None, key=None, decimals=0, lo=None, hi=None, span=None,
                 accel=False, live=False, relative=False, guard=None):
        self.kind = kind
        self.caption = caption
        self.icon = icon
        self.target = target
        self.effect = effect
        self.arg = arg
        self.confirm = confirm
        self.key = key
        self.decimals = decimals
        self.lo = lo
        self.hi = hi
        self.span = span
        self.accel = accel
        self.live = live
        self.relative = relative
        self.guard = guard


class Menu:
    """A titled list of items with a cursor and the first visible row."""

    def __init__(self, name, title, items, selected=0):
        """`selected` is the row the cursor opens on, on the first screenful."""
        self.name = name
        self.title = title
        self.items = items
        self.selected = selected
        self.top = 0

    def move(self, n):
        """Move the selection by n rows, stopping at both ends (no wrap)."""
        self.selected = min(max(self.selected + n, 0), len(self.items) - 1)
        if self.selected < self.top:
            self.top = self.selected
        elif self.selected >= self.top + ROWS:
            self.top = self.selected - ROWS + 1


class Popup:
    """A confirm popup. `yes` is the confirm button; it opens on Cancel."""

    def __init__(self, name, text):
        self.name = name
        self.text = text
        self.yes = False


class Wizard:
    """A wizard's page, of `kind`. `name` is the page it is on: running (the
    knob does nothing), the result (`result`, with `note` under it and its left
    button selected by `yes`) or the failure (`message`)."""

    def __init__(self, kind):
        self.kind = kind
        self.name = kind.running
        self.result = ()
        self.note = ""
        self.message = ""
        self.yes = False


class Rate:
    """Encoder rate: the multiplier a run of detents has earned.

    Counts detents instead of measuring the gap between two: detents batched
    into one message share a receive time, and a USB stall bunches them.
    """

    def __init__(self):
        self._direction = 0
        self._times = collections.deque()

    def multiplier(self, direction, eventtime):
        if direction != self._direction:
            self._direction = direction
            self._times.clear()
        self._times.append(eventtime)
        while self._times[0] < eventtime - RATE_WINDOW:
            self._times.popleft()
        for count, multiplier in RATE_STEPS:
            if len(self._times) >= count:
                return multiplier
        return 1


class Edit:
    """An open value edit. Held as whole units of 10**-decimals, so 0.1
    steps never drift."""

    def __init__(self, item, start, lo, hi):
        self.item = item
        self.scale = 10 ** item.decimals
        start = round(start * self.scale)
        if item.span is None:
            self.lo, self.hi = round(lo * self.scale), round(hi * self.scale)
        else:
            span = round(item.span * self.scale)
            self.lo, self.hi = start - span, start + span
        self.units = self.opened = min(max(start, self.lo), self.hi)
        self.rate = Rate()

    @property
    def value(self):
        return self.units / self.scale if self.item.decimals else self.units

    def change_from(self, units):
        """The distance from `units` to the current value, in display units."""
        return (self.units - units) / self.scale


class Ui:
    """All UI state: the base page and its selected button, the stack of open
    menus and popups, the open edit, the status-line notice, the Move menu's
    E counter and the screen settings. `build(name)` returns the Menu of that
    name. `save_restarts`: SAVE_CONFIG cannot save without restarting."""

    def __init__(self, build, save_restarts=False):
        self._build = build
        self.save_restarts = save_restarts
        # The E value of the Extrude rows: 0 each time Move or the quick menu
        # opens, then the sum of the E moves sent since, less those refused. No
        # G-code: Klipper moves E relative here.
        self.e = 0.0
        self._e_moves = []
        self.bed_pid_temp = BED_PID_TEMP
        # DwinDisplay replaces these with the config's and the saved values.
        self.settings = {key: setting.default for key, setting in SETTINGS.items()}
        self.reset(MAIN)

    def reset(self, base):
        """Back to base page `base` with button 0: a print started or ended."""
        self.base = base
        self.button = 0
        self._stack = []
        self._edit = None
        self._notice = None
        self._tramming = False

    @property
    def top(self):
        """The open Menu, Popup or Wizard, or None on the base page."""
        return self._stack[-1] if self._stack else None

    @property
    def on_info(self):
        """Whether a click now lands on a read-only row, which gives no beep."""
        top = self.top
        return (isinstance(top, Menu) and self._edit is None
                and top.items[top.selected].kind == INFO)

    @property
    def editing(self):
        """The open Edit, or None."""
        return self._edit

    def set_notice(self, text, under):
        """Show text on the status line until input, or until the snapshot's
        message stops being `under`."""
        self._notice = (text, under)

    def status(self, message):
        """The status-line text: the notice if it still applies, else message."""
        if self._notice and self._notice[1] == message:
            return self._notice[0]
        return message

    def turn(self, direction, eventtime):
        """One detent, +1 clockwise or -1. Returns an Effect or None."""
        self._notice = None
        if self.settings["reverse_encoder"]:
            direction = -direction
        top = self.top
        if top is None:
            self.button = min(max(self.button + direction, 0), BUTTON_COUNT[self.base] - 1)
        elif isinstance(top, Popup):
            # ProUI hmiPopup: clockwise is Cancel, the other way is Confirm.
            top.yes = direction < 0
        elif isinstance(top, Wizard):
            if top.name == top.kind.result:
                # Its left button, as a popup's Confirm.
                top.yes = direction < 0
        elif self._edit:
            return self._turn_edit(direction, eventtime)
        else:
            top.move(direction)
        return None

    def hold(self):
        """The knob held: open the quick menu over home or a menu, with no edit
        open. Returns whether it opened."""
        top = self.top
        in_menu = isinstance(top, Menu) and top.name != QUICK and self._edit is None
        if self.base != MAIN or not (top is None or in_menu):
            return False
        self._notice = None
        self._push(self._build(QUICK))
        return True

    def click(self, snap):
        """The knob's click, on a snapshot read for it. Returns an Effect or None."""
        self._notice = None
        top = self.top
        if top is None:
            return self._click_base(snap)
        if isinstance(top, Popup):
            return self._click_popup(top, snap)
        if isinstance(top, Wizard):
            return self._click_wizard(top)
        if self._edit:
            return self._close_edit(snap)
        return self._click_item(top.items[top.selected], snap)

    def notify(self, text, snap):
        """Show text on the status line until input, or until the printer's
        message changes from the one in snap."""
        self.set_notice(text, snap["message"])

    def wizard_done(self, kind, result, note=""):
        """The job of a `kind` wizard ended with `result`. Ignored if its page
        is gone (a print started) or not running."""
        page = self._running(kind)
        if page:
            page.name, page.result, page.note = kind.result, result, note
            page.yes = kind.opens_yes(result) and not (kind is MESH and self.save_restarts)

    def wizard_failed(self, kind, message):
        """The wizard's job failed with `message`; see wizard_done."""
        page = self._running(kind)
        if page:
            page.name, page.message = kind.failed, message

    def _running(self, kind):
        """The open page of a `kind` wizard whose job is running, or None."""
        page = self.top
        if isinstance(page, Wizard) and page.kind is kind and page.name == kind.running:
            return page
        return None

    def refused(self, effect):
        """`effect` could not be run: E must not count it. Ignored for a move
        from before E was last zeroed, which E no longer holds."""
        if any(effect is move for move in self._e_moves):
            self.e = self._e_sum(-effect.arg)

    def _e_sum(self, change):
        # Rounded so E never shows "-0.0" from a float's leftover.
        return round(self.e + change, 1) + 0.0

    def value_of(self, key, snap):
        """What a row shows: a value Ui holds, else the snapshot's."""
        if key in self.settings:
            return self.settings[key]
        if key == "e":
            return self.e
        if key == BED_PID_KEY:
            return self.bed_pid_temp
        return snap[key]

    def _push(self, page):
        if isinstance(page, Menu) and page.name in (MOVE, QUICK):
            self.e = 0.0
            self._e_moves = []
        self._stack.append(page)

    def _click_base(self, snap):
        if self.base == HALTED:
            self._push(Popup(CONFIRM_RESTART, RESTART_QUESTION))
        elif self.base == MAIN:
            self._push(self._build(MAIN_MENUS[self.button]))
        elif self.button == TUNE_BUTTON:
            self._push(self._build(TUNE))
        elif self.button == PAUSE_BUTTON:
            return Effect("resume" if snap["paused"] else "pause")
        else:
            self._push(Popup(CONFIRM_STOP, "Stop print?"))
        return None

    def _click_popup(self, popup, snap):
        if popup.name == CONFIRM_PRINT and popup.yes:
            self._stack.clear()
            return Effect("print", popup.text)
        self._stack.pop()
        if not popup.yes:
            return None
        if popup.name == CONFIRM_STOP:
            return Effect("cancel")
        if popup.name == CONFIRM_RESTART:
            return Effect("restart")
        kind = WIZARD_QUESTIONS[popup.name]
        if snap["printing"]:
            self.notify(NOT_WHILE_PRINTING, snap)
            return None
        self._stack.append(Wizard(kind))
        # Tramming clears the active mesh; leaving its menu brings it back.
        self._tramming = self._tramming or kind is TRAM
        return Effect(kind.start, self.bed_pid_temp if kind is BED_TUNE else None)

    def _click_wizard(self, wizard):
        if wizard.name == wizard.kind.running:
            return None
        if wizard.kind is MESH and wizard.name == wizard.kind.failed:
            # The calibration cleared the active mesh and left none.
            self._stack.pop()
            return Effect("mesh_load")
        confirmed = wizard.name == wizard.kind.result and wizard.yes
        if confirmed and wizard.kind.again:
            wizard.name, wizard.result = wizard.kind.running, ()
        else:
            self._stack.pop()
        return Effect(wizard.kind.confirm) if confirmed else None

    def _click_item(self, item, snap):
        if item.kind == BACK:
            menu = self._stack.pop()
            if menu.name == TRAMMING and self._tramming:
                # Tramming and the paper-test moves cleared the active mesh.
                self._tramming = False
                return Effect("mesh_load")
        elif item.kind == SUBMENU:
            self._push(self._build(item.target))
        elif item.kind == INFO:
            pass
        elif item.kind == TOGGLE:
            value = self.settings[item.key] = not self.settings[item.key]
            return Effect(item.effect, (item.key, value))
        elif item.kind == ACTION:
            refusal = self._refusal(item, snap)
            if refusal:
                self.notify(refusal, snap)
            elif item.confirm:
                self._push(Popup(item.confirm, item.arg))
            else:
                self._tramming = self._tramming or item.effect == "tram_move"
                return Effect(item.effect, item.arg)
        else:
            self._open_edit(item, snap)
        return None

    @staticmethod
    def _refusal(item, snap):
        """The notice for an item its guard does not allow now, or None."""
        guard = item.guard
        if guard == "extrude" and not snap["can_extrude"]:
            return TOO_COLD
        if guard and guard.startswith("homed:") and snap[guard[6:]] is None:
            return NOT_HOMED
        return None

    def _open_edit(self, item, snap):
        refusal = self._refusal(item, snap)
        if refusal:
            self.notify(refusal, snap)
        else:
            self._edit = Edit(item, self.value_of(item.key, snap), item.lo, item.hi)

    def _turn_edit(self, direction, eventtime):
        edit = self._edit
        item = edit.item
        step = edit.rate.multiplier(direction, eventtime) if item.accel else 1
        before = edit.units
        edit.units = min(max(before + direction * step, edit.lo), edit.hi)
        if item.live and edit.units != before:
            if item.key in self.settings:
                # Drawn from here: nothing to run until the click saves it.
                self.settings[item.key] = edit.value
            else:
                return Effect(item.effect, edit.change_from(before))
        return None

    def _close_edit(self, snap):
        edit, self._edit = self._edit, None
        item = edit.item
        setting = item.key in self.settings
        # A live babystep has been sent; a live setting is still to be saved.
        if (item.live and not setting) or edit.units == edit.opened:
            return None
        # Again: the hotend may have cooled, or the motors gone off, while the
        # edit was open, and E must not count a move that will be refused.
        refusal = self._refusal(item, snap)
        if refusal:
            self.notify(refusal, snap)
            return None
        if item.key == "e":
            # By the change, not edit.value: an earlier move may have been
            # refused while this edit was open.
            self.e = self._e_sum(edit.change_from(edit.opened))
        elif item.key == BED_PID_KEY:
            self.bed_pid_temp = edit.value
        elif setting:
            self.settings[item.key] = edit.value
            return Effect(item.effect, (item.key, edit.value))
        if item.effect is None:
            return None
        arg = edit.change_from(edit.opened) if item.relative else edit.value
        effect = Effect(item.effect, arg)
        if item.key == "e":
            self._e_moves.append(effect)
        return effect
