# Effects to G-code. The menu model (menu.Ui) returns an Effect; this turns it
# into a script and runs the scripts one at a time, off the encoder callback
# and the draw timer, so a long G28 blocks neither.
#
# Plan: docs/dev/dwin-ui-plan.md, "Menu model", section 4.
import collections
import logging

from .menu import Effect

# Manual feeds, mm/min: ProUI's MANUAL_FEEDRATE. Klipper caps Z at max_z_velocity.
FEEDS = {"x": 3600, "y": 3600, "z": 600, "e": 120}

NAME_REFUSED = "File name not supported"
SCRIPT_FAILED = "Error, see klippy.log"

# Klipper strips ";" comments and parses parameters with shlex, so quotes,
# backslashes and "#" would change what a file name means, and a newline would
# start a second command.
_UNSAFE_NAME = frozenset('"\\;#*')

_FIXED = {
    "pause": "PAUSE",
    "resume": "RESUME",
    "cancel": "CANCEL_PRINT",
    "home": "G28",
    "motors_off": "M84",
    # Marlin's cooldown() turns off the heaters, not the fan.
    "cooldown": "TURN_OFF_HEATERS",
}


def printable(path):
    """Whether a file path can go into SDCARD_PRINT_FILE unchanged."""
    return not any(c in _UNSAFE_NAME or ord(c) < 0x20 for c in path)


def script(effect):
    """The G-code script for an effect."""
    name, arg = effect
    if name in _FIXED:
        return _FIXED[name]
    if name == "print":
        return 'SDCARD_PRINT_FILE FILENAME="%s"' % arg
    if name == "speed":
        return "M220 S%d" % arg
    if name == "flow":
        return "M221 S%d" % arg
    if name == "hotend":
        return "M104 S%d" % arg
    if name == "bed":
        return "M140 S%d" % arg
    if name == "fan":
        # The part fan is [fan], so M106, not SET_FAN_SPEED. Half rounds up.
        return "M106 S%d" % int(arg * 255 / 100 + 0.5) if arg else "M107"
    if name == "babystep":
        return "SET_GCODE_OFFSET Z_ADJUST=%.2f MOVE=1" % arg
    if name.startswith("move_"):
        axis = name[5:]
        # Inside a saved state, so a print file's G90/G91, M82/M83 and feed
        # rate come back as they were. RESTORE_GCODE_STATE does not move.
        # X, Y and Z go to the value shown; E, which has no position to show,
        # moves by the change (menu.Item's `relative`).
        return "\n".join((
            "SAVE_GCODE_STATE NAME=dwin_move",
            "G91" if axis == "e" else "G90",
            "G1 %s%.1f F%d" % (axis.upper(), arg, FEEDS[axis]),
            "RESTORE_GCODE_STATE NAME=dwin_move",
        ))
    raise ValueError("unknown effect %r" % (name,))


class Actions:
    """A queue of effects run in order, one at a time, from a reactor callback.

    `notify(text)` shows a failure on the status line. run_script takes the
    gcode mutex, so a Tune change during a print slots in between file lines.
    """

    def __init__(self, printer, notify):
        self.printer = printer
        self.reactor = printer.get_reactor()
        self._notify = notify
        self._jobs = collections.deque()
        self._dispatching = False

    def run(self, effect):
        if effect.name == "print" and not printable(effect.arg):
            self._notify(NAME_REFUSED)
            return
        last = self._jobs[-1] if self._jobs else None
        if effect.name == "babystep" and last and last.name == "babystep":
            # Three fast detents become one move.
            self._jobs[-1] = Effect("babystep", last.arg + effect.arg)
        else:
            self._jobs.append(effect)
        if not self._dispatching:
            self._dispatching = True
            self.reactor.register_callback(self._dispatch)

    def clear(self):
        """Drop the jobs that have not started; the running one finishes."""
        self._jobs.clear()

    def _dispatch(self, eventtime):
        try:
            while self._jobs:
                self._run_one(self._jobs.popleft())
        finally:
            self._dispatching = False

    def _run_one(self, effect):
        # Inside the try: this runs from a reactor callback, where any
        # exception would shut klippy down.
        text = effect
        try:
            text = script(effect)
            self.printer.lookup_object("gcode").run_script(text)
        except self.printer.command_error as e:
            logging.info("dwin_display: %r failed: %s", text, e)
            lines = str(e).splitlines()
            self._notify(lines[0] if lines else SCRIPT_FAILED)
        except Exception:
            logging.exception("dwin_display: %r raised", text)
            self._notify(SCRIPT_FAILED)
