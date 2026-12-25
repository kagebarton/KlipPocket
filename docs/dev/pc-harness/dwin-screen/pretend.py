"""A pretend Aquila for the virtual screen: the unit tests' fake printer, with
time passing and with G-code that changes what the screen reads.

A World is one klippy run: the real DwinDisplay, its printer, and the knob.
FIRMWARE_RESTART and SAVE_CONFIG end it (Restart), and the caller starts
another on the same panel.
"""
import ast
import logging
import os
import shlex
import sys
import types
from unittest import mock

TESTS = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "..", "app", "src", "test",
    "python")
sys.path.insert(0, os.path.normpath(TESTS))
import dwin_fakes as fakes  # noqa: E402
from dwin_display import info, tune  # noqa: E402

FILES = (
    "benchy_PLA_0.2mm.gcode", "calibration_cube.gcode",
    "parts/bracket_v3_PETG_strong_0.2mm.gcode", "spool_holder.gcode", "cable_clip_x8.gcode",
    "lid.gcode", "vase_mode_test.gcode", "temp_tower.gcode",
)
STEP = 0.25
AMBIENT = 23.0
# Heater rates, degrees a second.
HOTEND_RATE, BED_RATE = 5.0, 1.5
MIN_EXTRUDE = 170.0
PRINT_HOTEND, PRINT_BED = 215.0, 60.0
# A print from start to end, and the slow commands, in seconds.
PRINT_SECONDS = 600.0
HOME_SECONDS, TRAM_SECONDS, TUNE_SECONDS, MESH_SECONDS = 3.0, 6.0, 8.0, 10.0
# The heights a mesh finds, a row of the bed each.
MESH = [[-0.112, -0.031, 0.048], [-0.044, 0.0, 0.093], [-0.008, 0.061, 0.137]]
PROBE_FAILURE = "No trigger on probe after full movement"
HALT_REASON = "Shutdown due to M112 command"
# The screws' heights before the first turn; screw 1 is the base. Each run of
# the wizard finds them half as far off, as after turning the knobs.
SCREW_HEIGHTS = (1.0, 1.2, 0.84, 1.0)
# M4 screws: mm of height a turn.
SCREW_PITCH = 0.7
# What the autotunes leave for SAVE_CONFIG.
PENDING = {
    "PID_CALIBRATE": {"heater_bed": {
        "control": "pid", "pid_kp": "23.118", "pid_ki": "1.042", "pid_kd": "0.611"}},
    "MPC_TUNE_HOTEND": {"extruder": {
        "block_heat_capacity": "13.4218", "sensor_responsiveness": "0.190417",
        "ambient_transfer": "0.104962", "fan_ambient_transfer": "0.104962, 0.141, 0.205"}},
}
HANDSHAKE_REPLY = bytes.fromhex("aa004f4bcc33c33c")


class Restart(BaseException):
    """klippy restarting. Not an Exception: it has to pass through every
    handler in the module, as the process ending does. `scene` is what to set
    up once it is back."""

    def __init__(self, scene=None):
        super().__init__(scene)
        self.scene = scene


def info_patches():
    """The Info page's address and version, held still. Patchers to start."""
    socket = types.SimpleNamespace(
        socket=fakes.FakeSocket("192.168.1.20"), AF_INET=None, SOCK_DGRAM=None)
    return (mock.patch.object(info, "socket", socket),
            mock.patch.object(info, "_installed_addons", lambda: "40"))


class Reactor(fakes.FakeReactor):
    """Timers and callbacks run in order of a clock that only wait() moves."""

    def pause(self, waketime):
        if self.draw_mutex.held:
            # The screen's own flush or handshake: nothing else runs, since
            # whatever draws would block on the mutex.
            super().pause(waketime)
        else:
            self.run_until(waketime)

    def run_until(self, end):
        while True:
            self.run_callbacks()
            due, handle = min((waketime, i) for i, (_, waketime) in enumerate(self.timers))
            if due <= min(self.now, end):
                callback = self.timers[handle][0]
                self.update_timer(handle, self.NEVER)
                self.update_timer(handle, callback(self.now))
            elif self.now < end:
                self.wait(min(due, end))
            else:
                break

    def wait(self, until):
        """Let time pass, to `until` at most; the server overrides it to wait in
        real time, and to return early for an input."""
        self.now = max(self.now, until)


class Printer(fakes.FakePrinter):
    """The objects the module reads, and the G-code it sends acting on them."""

    def __init__(self, saved_variables, reactor):
        super().__init__()
        self.reactor = reactor
        self.objects.update(fakes.idle_objects())
        mcu = fakes.FakeMcu(self.reactor)
        gcode = self.objects["gcode"]
        gcode.on_run = self.run_script
        self.objects.update({
            "mcu": mcu,
            "buttons": fakes.FakeButtons(),
            "pins": fakes.FakePins(mcu),
            "virtual_sdcard": fakes.FakeSdcard(FILES),
            "configfile": fakes.FakeObject(save_config_pending_items={}),
            "gcode_macro " + tune.MPC_MACRO: object(),
            "save_variables": types.SimpleNamespace(allVariables=saved_variables),
        })
        # G90 or G91, and the mode SAVE_GCODE_STATE kept.
        self.relative = self.saved_relative = False
        self.probe_fails = False
        self.screw_heights = SCREW_HEIGHTS

    def status(self, name):
        return self.objects[name].status

    # What happens to the printer, from G-code or from a scene button.

    def start_print(self, filename, progress=0.0, seconds=0.0):
        self.status("print_stats").update(
            state="printing", filename=filename, print_duration=seconds,
            total_duration=seconds)
        self.status("display_status")["progress"] = progress
        self.objects["virtual_sdcard"].active = True
        self.status("extruder")["target"] = PRINT_HOTEND
        self.status("heater_bed")["target"] = PRINT_BED
        self.status("fan")["speed"] = 1.0
        self.home()

    def end_print(self, state):
        self.status("print_stats")["state"] = state
        self.objects["virtual_sdcard"].active = False
        self.heaters_off()
        self.status("fan")["speed"] = 0.0

    def heaters_off(self):
        self.status("extruder")["target"] = self.status("heater_bed")["target"] = 0.0

    def heat_to_target(self):
        """Skip the warm-up."""
        for name in ("extruder", "heater_bed"):
            self.status(name)["temperature"] = self.status(name)["target"]
        self.status("extruder")["can_extrude"] = self.status("extruder")["target"] >= MIN_EXTRUDE

    def halt(self, reason=HALT_REASON):
        self.shutdown, self.state_message = True, reason
        self.heaters_off()
        self.handlers["klippy:shutdown"]()

    def home(self):
        x, y = (self.status("toolhead")["axis_maximum"][i] / 2 for i in (0, 1))
        self.status("toolhead")["homed_axes"] = "xyz"
        self._go(x, y, 10.0 + self.status("gcode_move")["homing_origin"][2])

    def _go(self, x, y, z):
        gcode = self.status("gcode_move")
        gcode["gcode_position"] = tuple(
            at - origin for at, origin in zip((x, y, z, 0.0), gcode["homing_origin"]))
        self.status("toolhead")["position"] = (x, y, z, 0.0)
        self.status("motion_report")["live_position"] = (x, y, z, 0.0)

    def step(self, eventtime):
        """A timer: heaters move toward their targets and a print advances."""
        for name, rate in (("extruder", HOTEND_RATE), ("heater_bed", BED_RATE)):
            heater = self.status(name)
            away = (heater["target"] or AMBIENT) - heater["temperature"]
            heater["temperature"] += max(-rate * STEP, min(rate * STEP, away))
        self.status("extruder")["can_extrude"] = (
            self.status("extruder")["temperature"] >= MIN_EXTRUDE)
        stats = self.status("print_stats")
        if stats["state"] in ("printing", "paused"):
            stats["total_duration"] += STEP
        if stats["state"] == "printing":
            stats["print_duration"] += STEP
            display = self.status("display_status")
            display["progress"] += STEP / PRINT_SECONDS
            if display["progress"] >= 1.0:
                self.end_print("complete")
        return eventtime + STEP

    # G-code.

    def run_script(self, text):
        for line in text.split("\n"):
            logging.info("pretend: %s", line)
            name, *words = shlex.split(line)
            if self.shutdown and name != "FIRMWARE_RESTART":
                raise self.command_error("Printer is shut down")
            params = dict(
                word.split("=", 1) if "=" in word else (word[0], word[1:]) for word in words)
            command = getattr(self, "cmd_" + name, None)
            if command is None:
                raise ValueError("the pretend printer has no %s" % name)
            command(params)

    def _take(self, seconds):
        """A command that lasts: ticks and knob input go on meanwhile."""
        end = self.reactor.monotonic() + seconds
        while self.reactor.monotonic() < end and not self.shutdown:
            self.reactor.pause(min(end, self.reactor.monotonic() + STEP))
        if self.shutdown:
            raise self.command_error("Printer is shut down")

    def _probe(self):
        if self.probe_fails:
            self.probe_fails = False
            raise self.command_error(PROBE_FAILURE)

    def cmd_G28(self, params):
        self._take(HOME_SECONDS)
        self._probe()
        self.home()

    def cmd_G90(self, params):
        self.relative = False

    def cmd_G91(self, params):
        self.relative = True

    def cmd_SAVE_GCODE_STATE(self, params):
        self.saved_relative = self.relative

    def cmd_RESTORE_GCODE_STATE(self, params):
        self.relative = self.saved_relative

    def cmd_G1(self, params):
        at = list(self.status("toolhead")["position"][:3])
        origin = self.status("gcode_move")["homing_origin"]
        for i, axis in enumerate("XYZ"):
            if axis in params:
                value = float(params[axis])
                at[i] = at[i] + value if self.relative else value + origin[i]
        self._go(*at)

    def cmd_M84(self, params):
        self.status("toolhead")["homed_axes"] = ""

    def cmd_M104(self, params):
        self.status("extruder")["target"] = float(params["S"])

    def cmd_M140(self, params):
        self.status("heater_bed")["target"] = float(params["S"])

    def cmd_M106(self, params):
        self.status("fan")["speed"] = float(params["S"]) / 255

    def cmd_M107(self, params):
        self.status("fan")["speed"] = 0.0

    def cmd_M220(self, params):
        self.status("gcode_move")["speed_factor"] = float(params["S"]) / 100

    def cmd_M221(self, params):
        self.status("gcode_move")["extrude_factor"] = float(params["S"]) / 100

    def cmd_TURN_OFF_HEATERS(self, params):
        self.heaters_off()

    def cmd_SDCARD_PRINT_FILE(self, params):
        self.start_print(params["FILENAME"])

    def cmd_PAUSE(self, params):
        self.status("print_stats")["state"] = "paused"

    def cmd_RESUME(self, params):
        self.status("print_stats")["state"] = "printing"

    def cmd_CANCEL_PRINT(self, params):
        self.end_print("cancelled")

    def cmd_SET_GCODE_OFFSET(self, params):
        adjust = float(params["Z_ADJUST"])
        gcode = self.status("gcode_move")
        x, y, z, e = gcode["homing_origin"]
        gcode["homing_origin"] = (x, y, z + adjust, e)
        x, y, z = self.status("toolhead")["position"][:3]
        self._go(x, y, z + adjust)

    # The mesh and the probe's dock are nothing the screen reads.
    def cmd_BED_MESH_CLEAR(self, params):
        pass

    def cmd_BED_MESH_PROFILE(self, params):
        pass

    def cmd_DETACH_PROBE(self, params):
        pass

    def cmd_SCREWS_TILT_CALCULATE(self, params):
        self._take(TRAM_SECONDS)
        self._probe()
        base = self.screw_heights[0]
        adjusts = tuple(
            "%02d:%02d" % divmod(round(abs(z - base) / SCREW_PITCH * 60), 60)
            for z in self.screw_heights)
        self.objects["screws_tilt_adjust"].results = fakes.screw_results(
            self.screw_heights, adjusts)
        self.screw_heights = tuple(round((z + base) / 2, 3) for z in self.screw_heights)

    def _leave_pending(self, sections):
        """Add to what SAVE_CONFIG would write, as Klipper's configfile does."""
        config = self.status("configfile")
        config["save_config_pending_items"] = dict(
            config["save_config_pending_items"], **sections)

    def cmd_G29(self, params):
        self._take(MESH_SECONDS)
        self._probe()
        self.status("bed_mesh")["probed_matrix"] = MESH
        self._leave_pending({"bed_mesh default": {"version": "1"}})

    def cmd_PID_CALIBRATE(self, params):
        bed = self.status("heater_bed")
        bed["target"] = float(params["TARGET"])
        self._take(TUNE_SECONDS)
        bed["target"] = 0.0
        self._leave_pending(PENDING["PID_CALIBRATE"])

    def cmd_MPC_TUNE_HOTEND(self, params):
        # The macro homes and parks first.
        self.cmd_G28(params)
        hotend = self.status("extruder")
        hotend["target"] = PRINT_HOTEND
        self._take(TUNE_SECONDS)
        hotend["target"] = 0.0
        self._leave_pending(PENDING["MPC_TUNE_HOTEND"])

    def cmd_SAVE_VARIABLE(self, params):
        self.objects["save_variables"].allVariables[params["VARIABLE"]] = (
            ast.literal_eval(params["VALUE"]))

    def cmd_SAVE_CONFIG(self, params):
        if params.get("RESTART") != "0":
            raise Restart()

    def cmd_FIRMWARE_RESTART(self, params):
        raise Restart()


class World:
    """One klippy run with the screen on it. `saved_variables` outlives it, so
    hand the same dict to the next one."""

    def __init__(self, panel, saved_variables=None, knob_firmware=True, reactor=None):
        self.panel = panel
        self.reactor = reactor or Reactor()
        self.printer = Printer(
            {} if saved_variables is None else saved_variables, self.reactor)
        self.mcu = self.printer.objects["mcu"]
        self.mcu.knob_firmware = knob_firmware
        self.reactor.on_pause = lambda: self.mcu.receive(HANDSHAKE_REPLY)
        self.display = fakes.dwin_display.load_config(
            fakes.FakeConfig(self.printer, fakes.KNOB))
        self.mcu.configure()
        self.printer.handlers["klippy:ready"]()
        self.reactor.register_timer(self.printer.step, self.reactor.now)
        self._painted = 0

    def run(self, seconds):
        self.reactor.run_until(self.reactor.now + seconds)

    def paint(self):
        """Paint what was sent since the last call; whether anything was. Not
        done as the bytes arrive: the module's catch-all would log the
        painter's error and carry on."""
        data = self.mcu.screen_bytes[self._painted:]
        self._painted = len(self.mcu.screen_bytes)
        self.panel.feed(data)
        return bool(data)

    # The knob. After a shutdown the firmware counts it and the module polls.

    def turn(self, direction):
        """One detent, +1 clockwise or -1."""
        if self.printer.is_shutdown():
            self.mcu.knob_counts[0] += direction * self.display._detent_steps
            return
        report = self.printer.objects["buttons"].encoders[0][3]
        for pins in fakes.CLOCKWISE if direction > 0 else fakes.COUNTER_CLOCKWISE:
            report(self.reactor.now, pins)

    def press(self):
        if self.printer.is_shutdown():
            self.mcu.knob_counts[1] += 1
        else:
            self._knob_button(1)

    def release(self):
        # After a shutdown the firmware counts presses, not releases.
        if not self.printer.is_shutdown():
            self._knob_button(0)

    def count_release(self):
        """Let a release count now, running nothing it queues, so the next
        picture is of the page the click opened. run() would also do it, and
        then whatever job the click started."""
        handle = self.display._release_timer
        callback, waketime = self.reactor.timers[handle]
        if waketime < self.reactor.NEVER:
            self.reactor.update_timer(handle, callback(self.reactor.now))

    def _knob_button(self, down):
        self.printer.objects["buttons"].clicks[0][1](self.reactor.now, down)

    def scene(self, name):
        """Put the printer in a state, as if from Mainsail or a fault."""
        printer = self.printer
        if name == "probe-fails":
            printer.probe_fails = True
        elif name == "halted":
            printer.halt()
        elif name not in ("idle", "printing", "paused"):
            raise ValueError("unknown scene %r" % name)
        elif printer.is_shutdown():
            # Only a restart leaves a shutdown.
            raise Restart(name)
        elif name == "idle":
            printer.end_print("standby")
            printer.status("display_status")["progress"] = 0.0
        else:
            printer.start_print(FILES[0], progress=0.68, seconds=83 * 60.0)
            printer.heat_to_target()
            if name == "paused":
                printer.cmd_PAUSE({})
