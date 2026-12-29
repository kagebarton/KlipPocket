# Effects to G-code. The menu model (menu.Ui) returns an Effect; this turns it
# into a script and runs the scripts one at a time, off the encoder callback
# and the draw timer, so a long G28 blocks neither.
#
# Plan: docs/dev/dwin-ui-plan.md, "Menu model", section 4.
import collections
import logging

from . import mesh, state, tram, tune
from .menu import HALTED, MAIN, PRINT, VARIABLE_PREFIX, WIZARDS, Effect

# Manual feeds, mm/min: ProUI's MANUAL_FEEDRATE. Klipper caps Z at max_z_velocity.
FEEDS = {"x": 3600, "y": 3600, "z": 600, "e": 120}
# A tramming move's feeds, mm/min (ProUI tram()): Z slowly, so the nozzle
# meets the bed gently; XY quickly, at a height clear of it.
TRAM_Z_FEED, TRAM_XY_FEED, TRAM_CLEAR_Z = 300, 5000, 5
# The tramming effects, and all that need the axes homed first, as ProUI's
# "G28 O".
TRAM_EFFECTS = ("tram", "tram_move")
NEEDS_HOME = TRAM_EFFECTS + ("mesh",)
# Raise Z goes this far up (mm), or to this far short of the top of travel, so
# that rounding the target cannot put it past the limit.
RAISE_Z, RAISE_MARGIN = 20, 0.001
# The autotune effects; the kind (tune.BED or tune.MPC) is the rest of the name.
TUNE_PREFIX = "autotune_"

NAME_REFUSED = "File name not supported"
MESH_SAVED = "Mesh saved"
SCRIPT_FAILED = "Error, see klippy.log"
# A wizard's job, dropped because a print was on by its turn.
DROPPED = "Not run: a print started"
# SAVE_CONFIG writes everything pending, not just what a result page shows.
# The wizards' sections by the name their pages give them; any other goes by
# its own.
PENDING_NAMES = {"bed_mesh": "bed mesh", "heater_bed": "bed PID", "extruder": "hotend MPC"}
# Puts back the modes a move_* script saved.
RESTORE_MOVE = "RESTORE_GCODE_STATE NAME=dwin_move"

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
    # Leaving Bed Tramming or a failed mesh: the mesh they cleared comes back.
    "mesh_load": "BED_MESH_PROFILE LOAD=default",
    # The only restart that also clears a shutdown; Klipper's RESTART is host only.
    "restart": "FIRMWARE_RESTART",
    "save_config": "SAVE_CONFIG",
    # RESTART=0 is Kalico's: stock Klipper ignores it and restarts, which the
    # mesh's question says there (state.save_restarts).
    "save_mesh": "SAVE_CONFIG RESTART=0",
}


def printable(path):
    """Whether a file path can go into SDCARD_PRINT_FILE unchanged."""
    return not any(c in _UNSAFE_NAME or ord(c) < 0x20 for c in path)


def also_saves(pending, own):
    """The line naming what a result page's save would write beside the run's
    own section ("bed_mesh" or a heater's), or "" if nothing else is pending
    (configfile's save_config_pending_items)."""
    # By the section's first word: each mesh profile is "bed_mesh <name>".
    names = dict.fromkeys(
        PENDING_NAMES.get(section.split()[0], section)
        for section in pending if section.split()[0] != own)
    return "Also saves: " + ", ".join(names) if names else ""


def raise_z_script(z, gcode_z, top):
    """Raise Z. `z` is the toolhead's height, `gcode_z` the same in G-code
    terms and `top` the axis maximum. Absolute: a refused relative move would
    leave G91 behind."""
    rise = max(0.0, min(RAISE_Z, top - z - RAISE_MARGIN))
    return "\n".join((
        "SAVE_GCODE_STATE NAME=dwin_move",
        "G90",
        "G1 Z%.3f F%d" % (gcode_z + rise, FEEDS["z"]),
        RESTORE_MOVE,
    ))


def script(effect, homed=True, z=0.0, dock=False):
    """The G-code script for an effect. `homed`: all of X, Y and Z are, which
    the tramming and mesh effects check (their G28 is only if not), and `z` the
    toolhead's height (a tramming move rises to the clearance height only if
    below it). `dock`: the probe is Kalico's [dockable_probe]."""
    name, arg = effect
    if name in _FIXED:
        return _FIXED[name]
    if name.startswith(TUNE_PREFIX):
        return tune.script(name[len(TUNE_PREFIX):], arg)
    if name == "save_setting":
        key, value = arg
        return "SAVE_VARIABLE VARIABLE=%s%s VALUE=%s" % (VARIABLE_PREFIX, key, value)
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
    if name == "mesh":
        # BED_MESH_CALIBRATE clears the active mesh itself.
        return "\n".join(([] if homed else ["G28"]) + [mesh.MACRO])
    if name in TRAM_EFFECTS:
        # The active mesh would bend what the probe and the paper feel; the
        # saved profile is untouched (plan, step E ruling 10).
        lines = ["BED_MESH_CLEAR"] + ([] if homed else ["G28"])
        if name == "tram":
            return "\n".join(lines + ["SCREWS_TILT_CALCULATE"])
        # Kalico skips a dockable probe's detach when probing raised an error,
        # so it can still be on the carriage; it is a no-op if docked.
        # Unhomed, G28 has left the height unknown: rise as from the bed.
        rise = []
        if not homed or z < TRAM_CLEAR_Z:
            rise = ["G1 Z%d F%d" % (TRAM_CLEAR_Z, TRAM_Z_FEED)]
        return "\n".join(lines + (["DETACH_PROBE"] if dock else []) + [
            "SAVE_GCODE_STATE NAME=dwin_move",
            "G90",
        ] + rise + [
            "G1 X%.1f Y%.1f F%d" % (arg[0], arg[1], TRAM_XY_FEED),
            "G1 Z0 F%d" % TRAM_Z_FEED,
            RESTORE_MOVE,
        ])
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
            RESTORE_MOVE,
        ))
    raise ValueError("unknown effect %r" % (name,))


class Actions:
    """A queue of effects run in order, one at a time, from a reactor callback.

    `notify(text, effect)` puts `text` on the status line: why `effect` failed,
    or that the mesh is saved. A wizard's run reports to
    `on_report(kind, result, note, message)` instead: its WizardKind, then the
    result and the line under it, or the failure in `message`. `tolerance` is
    the tramming's (tram.evaluate). Each job takes the gcode mutex, so a Tune
    change during a print slots in between file lines.
    """

    def __init__(self, printer, notify, on_report, tolerance):
        self.printer = printer
        self.reactor = printer.get_reactor()
        self._notify = notify
        self._on_report = on_report
        self._tolerance = tolerance
        self._jobs = collections.deque()
        self._dispatching = False

    def run(self, effect, base=MAIN):
        """Queue an effect asked for on base page `base`; it is dropped if the
        printer is no longer on that page when its turn comes. A setting's save
        is not tied to a page: only a shutdown drops it."""
        if effect.name == "print" and not printable(effect.arg):
            self._notify(NAME_REFUSED, effect)
            return
        last = self._jobs[-1] if self._jobs else None
        if effect.name == "babystep" and last and last[0].name == "babystep":
            # Three fast detents become one move.
            self._jobs[-1] = Effect("babystep", last[0].arg + effect.arg), base
        else:
            self._jobs.append((effect, base))
        if not self._dispatching:
            self._dispatching = True
            self.reactor.register_callback(self._dispatch)

    def clear(self):
        """Drop the jobs that have not started, but for a setting's save, which
        a print starting or ending does not make wrong; the running one
        finishes."""
        self._jobs = collections.deque(
            job for job in self._jobs if job[0].name == "save_setting")

    def _dispatch(self, eventtime):
        try:
            while self._jobs:
                self._run_one(*self._jobs.popleft())
        finally:
            self._dispatching = False

    def _toolhead(self):
        """Whether X, Y and Z are all homed, and the commanded Z."""
        status = self.printer.lookup_object("toolhead").get_status(self.reactor.monotonic())
        return all(axis in status["homed_axes"] for axis in "xyz"), status["position"][2]

    def _heights(self):
        """Z as raise_z_script takes it: the commanded height, the same in
        G-code terms, and the top of travel."""
        now = self.reactor.monotonic()
        toolhead = self.printer.lookup_object("toolhead").get_status(now)
        gcode_move = self.printer.lookup_object("gcode_move").get_status(now)
        return (toolhead["position"][2], gcode_move["gcode_position"][2],
                toolhead["axis_maximum"][2])

    def _base(self):
        """The base page the printer is on now. An active virtual_sdcard counts
        as a print: print_stats only says so a moment after SDCARD_PRINT_FILE
        ends, and a job that waited for the gcode mutex runs in that moment."""
        if self.printer.is_shutdown():
            return HALTED
        now = self.reactor.monotonic()
        stats = self.printer.lookup_object("print_stats").get_status(now)
        printing = (stats["state"] in state.PRINTING_STATES
                    or self.printer.lookup_object("virtual_sdcard").is_active())
        return PRINT if printing else MAIN

    def _dropped(self, effect, base):
        """Whether the page `effect` was asked on has gone."""
        now_on = self._base()
        # A setting is as right to save on the print page as on the main one;
        # a shutdown refuses SAVE_VARIABLE.
        if effect.name == "save_setting":
            return now_on == HALTED
        return now_on != base

    def _result(self, name):
        """What the wizard's run of effect `name` left: its result and the line under
        it. Raises ValueError if it left none."""
        now = self.reactor.monotonic()
        if name == "tram":
            screws = self.printer.lookup_object("screws_tilt_adjust").get_status(now)
            return tram.evaluate(screws["results"], self._tolerance), ""
        config = self.printer.lookup_object("configfile").get_status(now)
        pending = config["save_config_pending_items"]
        if name == "mesh":
            matrix = self.printer.lookup_object("bed_mesh").get_status(now)["probed_matrix"]
            return mesh.results(matrix), also_saves(pending, "bed_mesh")
        kind = name[len(TUNE_PREFIX):]
        return tune.results(kind, pending), also_saves(pending, tune.KINDS[kind].heater)

    def _run_script(self, gcode, effect, text):
        try:
            gcode.run_script_from_command(text)
        except self.printer.command_error:
            if effect.name == "raise_z" or effect.name.startswith("move_"):
                # The script ended at the refused move, short of its restore.
                # Still under the mutex: no G-code runs in the mode it left.
                gcode.run_script_from_command(RESTORE_MOVE)
            raise

    def _run_one(self, effect, base):
        # Inside the try: this runs from a reactor callback, where any
        # exception would shut klippy down.
        text = effect
        result = failure = None
        note = ""
        dropped = False
        wizard = WIZARDS.get(effect.name)
        try:
            gcode = self.printer.lookup_object("gcode")
            # Looked at with the mutex held: a print started from the web UI
            # while this job waited for it must not get the job (a G28 or a
            # restart mid-print). The toolhead is read here for the same reason.
            with gcode.get_mutex():
                dropped = self._dropped(effect, base)
                if not dropped:
                    if effect.name in NEEDS_HOME:
                        dock = self.printer.lookup_object("dockable_probe", None) is not None
                        text = script(effect, *self._toolhead(), dock=dock)
                    elif effect.name == "raise_z":
                        text = raise_z_script(*self._heights())
                    else:
                        text = script(effect)
                    self._run_script(gcode, effect, text)
            if dropped:
                logging.info("dwin_display: %r dropped: not on the %s page any more",
                             effect, base)
                # A wizard's page waits for a report, and stays up if the print
                # ends before a tick sees it.
                failure = DROPPED
            elif wizard:
                try:
                    result, note = self._result(effect.name)
                except ValueError as e:
                    # The run ended but left no values.
                    failure = str(e)
        except self.printer.command_error as e:
            logging.info("dwin_display: %r failed: %s", text, e)
            lines = str(e).splitlines()
            failure = lines[0] if lines else SCRIPT_FAILED
        except Exception:
            logging.exception("dwin_display: %r raised", text)
            failure = SCRIPT_FAILED
        if wizard:
            self._on_report(wizard, result, note, failure)
        elif not dropped:
            # A dropped job says nothing: the page it was asked on has gone.
            if failure:
                self._notify(failure, effect)
            elif effect.name == "save_mesh":
                self._notify(MESH_SAVED, effect)
