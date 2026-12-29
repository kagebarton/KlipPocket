# What the screen shows, read from the printer objects into one dict.
#
# Values are rounded the way they are drawn, so two snapshots differ in a key
# exactly when that field would look different on the screen.

import sys

from . import mesh, tram, tune

PRINTING_STATES = ("printing", "paused")
# Remaining time is extrapolated from progress, which means nothing at first.
MIN_PROGRESS = 0.01
# On the status line after a klippy shutdown, which stops every reading.
SHUTDOWN_MESSAGE = "Shut down - FIRMWARE_RESTART"
# Marlin's MAX_ETEMP and MAX_BEDTEMP: a target at Klipper's max_temp (Marlin's
# MAXTEMP) shuts down on its first overshoot.
HOTEND_MARGIN, BED_MARGIN = 15, 10
# printer.cfg writes a PID gain times this (heaters.py PID_PARAM_BASE).
PID_PARAM_BASE = 255.0


def _rounded(value):
    # "+ 0.0" turns -0.0 into 0.0, which would otherwise draw as "-0.00".
    return round(value, 2) + 0.0


def _whole_degrees(t):
    # ProUI's wholeDegHotend: half a degree rounds up, not to even.
    return int(t + 0.5)


def _control_value(control, name, scale=1.0, digits=4):
    """A heater control's constant, rounded as the Control menu shows it, or
    None if this control has none (a PID heater has no MPC constants). A list
    (the fan's coefficients) gives its last, the full-fan one."""
    value = getattr(control, name, None)
    if isinstance(value, (list, tuple)):
        value = value[-1] if value else None
    return None if value is None else round(value * scale, digits) + 0.0


def _tuning(printer):
    """The values the heater menus show read-only: the bed's PID gains as
    printer.cfg writes them, and the extruder's MPC constants."""
    heaters = printer.lookup_object("heaters")
    bed = heaters.lookup_heater("heater_bed").control
    mpc = heaters.lookup_heater("extruder").control
    return {
        "bed_kp": _control_value(bed, "Kp", PID_PARAM_BASE, 3),
        "bed_ki": _control_value(bed, "Ki", PID_PARAM_BASE, 3),
        # Kd gets one decimal: with three, a value from 1000 up overflows its cells.
        "bed_kd": _control_value(bed, "Kd", PID_PARAM_BASE, 1),
        "mpc_power": _control_value(mpc, "const_heater_power"),
        "mpc_capacity": _control_value(mpc, "const_block_heat_capacity"),
        "mpc_response": _control_value(mpc, "const_sensor_responsiveness"),
        "mpc_ambient": _control_value(mpc, "const_ambient_transfer"),
        "mpc_fan": _control_value(mpc, "const_fan_ambient_transfer"),
    }


class LastM73:
    """The running print's progress by its last M73. Kalico forgets that 5 s
    after the printer goes idle, as on a pause, and reports the file position
    until the next M73: points away, which moves "Left" a long way early on."""

    _value = None

    def progress(self, display_status, reported, printing):
        """`reported` by display_status, or the held value while it has no M73."""
        if not printing:
            self._value = None
        elif display_status.progress is not None:
            self._value = reported
        return reported if self._value is None else self._value


def read(printer, eventtime, last_m73):
    def status(name):
        return printer.lookup_object(name).get_status(eventtime)

    stats = status("print_stats")
    display = status("display_status")
    extruder = status("extruder")
    bed = status("heater_bed")
    gcode = status("gcode_move")
    toolhead = status("toolhead")
    homed = toolhead["homed_axes"]
    # Marlin's SHOW_REAL_POS is the stepper position, which its babystep
    # leaves alone: the babystep shows in the Z offset field instead. The
    # toolhead's live position holds Klipper's babystep (the gcode offset,
    # homing_origin), so it is taken out; mesh compensation stays, as in Marlin.
    position = status("motion_report")["live_position"]
    # The first reading after a move follows a long idle is (0, 0, 0): the
    # move has not started and the old ones are gone from motion_report's
    # history. The commanded position stands in for that reading.
    if tuple(position[:3]) == (0.0, 0.0, 0.0):
        position = toolhead["position"]
    origin = gcode["homing_origin"]
    # Klipper's z_offset is Marlin's probe offset with the opposite sign. With
    # no probe there is only the babystep to show.
    probe = printer.lookup_object("probe", None)
    probe_z = 0.0 if probe is None else probe.get_offsets()[2]

    shutdown = printer.is_shutdown()

    # A shutdown leaves print_stats paused: no print screen with a Resume.
    printing = stats["state"] in PRINTING_STATES and not shutdown
    progress = last_m73.progress(
        printer.lookup_object("display_status"), display["progress"], printing)
    progress = min(1.0, max(0.0, progress))
    # Extrapolated from the time spent extruding, since heat-up makes no progress.
    remaining = None
    if progress > MIN_PROGRESS:
        remaining = int(stats["print_duration"] * (1 - progress) / progress // 60)

    snap = {
        "printing": printing,
        "halted": shutdown,
        # Klipper's reason, for the halted page: its first line.
        "halt_reason": (printer.get_state_message()[0].strip().split("\n")[0]
                        if shutdown else ""),
        "paused": stats["state"] == "paused",
        "filename": stats["filename"] or "",
        "percent": int(progress * 100),
        # Heat-up included, like Marlin's Print Time. Unlike it, so is time
        # paused: print_stats does not report that separately.
        "elapsed_min": int(stats["total_duration"] // 60),
        "remaining_min": remaining,
        "message": SHUTDOWN_MESSAGE if shutdown else display["message"] or "",
        # Not drawn: the Move menu's extruder guard.
        "can_extrude": extruder["can_extrude"],
        "hotend": _whole_degrees(extruder["temperature"]),
        "hotend_target": _whole_degrees(extruder["target"]),
        "bed": _whole_degrees(bed["temperature"]),
        "bed_target": _whole_degrees(bed["target"]),
        "speed": round(gcode["speed_factor"] * 100),
        "flow": round(gcode["extrude_factor"] * 100),
        # Percent, where ProUI draws 0-255: kept by choice.
        "fan": round(status("fan")["speed"] * 100),
        # Marlin's "Z offset": the probe offset, moved by the babystep, which
        # Klipper keeps as the gcode Z offset (the Z homing origin).
        "z_offset": _rounded(origin[2] - probe_z),
    }
    snap.update(_tuning(printer))
    # An axis that is not homed has no position worth showing.
    for i, axis in enumerate("xyz"):
        snap[axis] = _rounded(position[i] - origin[i]) if axis in homed else None
    return snap


def save_restarts():
    """Whether SAVE_CONFIG restarts even when told RESTART=0, as stock Klipper's
    does. Kalico runs as the package `klippy`, which names itself."""
    return getattr(sys.modules.get("klippy"), "APP_NAME", None) != "Kalico"


def limits(printer, eventtime):
    """What the menus clamp to, read once: temperature tops, each axis's
    (minimum, maximum), the longest single extruder move and, if there is a
    probe and [screws_tilt_adjust] has the four screws, the nozzle positions of
    the tramming moves (tram.nozzle_positions), else None, and whether the
    engine has MPC (`mpc`), the config the macro that autotunes it
    (`mpc_tune`), and a probe, a [bed_mesh] and the macro that probes it
    (`mesh`)."""
    heaters = printer.lookup_object("heaters")
    toolhead = printer.lookup_object("toolhead").get_status(eventtime)
    found = {
        "hotend": int(heaters.lookup_heater("extruder").max_temp - HOTEND_MARGIN),
        "bed": int(heaters.lookup_heater("heater_bed").max_temp - BED_MARGIN),
        "max_e": printer.lookup_object("extruder").max_e_dist,
    }
    for i, axis in enumerate("xyz"):
        found[axis] = (toolhead["axis_minimum"][i], toolhead["axis_maximum"][i])
    screws = printer.lookup_object("screws_tilt_adjust", None)
    # Kalico registers MPC_CALIBRATE for an MPC heater; stock Klipper has none.
    gcode = printer.lookup_object("gcode")
    found["mpc"] = "MPC_CALIBRATE" in gcode.ready_gcode_handlers
    found["mpc_tune"] = printer.lookup_object("gcode_macro " + tune.MPC_MACRO, None) is not None
    # Without a probe a mesh is measured by hand, which the screen cannot do.
    probe = printer.lookup_object("probe", None)
    found["mesh"] = (probe is not None
                     and printer.lookup_object("bed_mesh", None) is not None
                     and printer.lookup_object("gcode_macro " + mesh.MACRO, None) is not None)
    found["tram"] = None
    if probe is not None and screws is not None and len(screws.screws) == len(tram.CORNERS):
        found["tram"] = tram.nozzle_positions(screws.screws, probe.get_offsets())
    return found
