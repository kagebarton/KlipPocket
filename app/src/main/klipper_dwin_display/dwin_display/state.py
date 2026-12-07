# What the screen shows, read from the printer objects into one dict.
#
# Values are rounded the way they are drawn, so two snapshots differ in a key
# exactly when that field would look different on the screen.

PRINTING_STATES = ("printing", "paused")
# Remaining time is extrapolated from progress, which means nothing at first.
MIN_PROGRESS = 0.01
# On the status line after a klippy shutdown, which stops every reading.
SHUTDOWN_MESSAGE = "Shut down - FIRMWARE_RESTART"


def _rounded(value):
    # "+ 0.0" turns -0.0 into 0.0, which would otherwise draw as "-0.00".
    return round(value, 2) + 0.0


def _whole_degrees(t):
    # ProUI's wholeDegHotend: half a degree rounds up, not to even.
    return int(t + 0.5)


def read(printer, eventtime):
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
    # Klipper's z_offset is Marlin's probe offset with the opposite sign.
    probe_z = printer.lookup_object("probe").get_offsets()[2]

    shutdown = printer.is_shutdown()

    progress = min(1.0, max(0.0, display["progress"]))
    # Extrapolated from the time spent extruding, since heat-up makes no progress.
    remaining = None
    if progress > MIN_PROGRESS:
        remaining = int(stats["print_duration"] * (1 - progress) / progress // 60)

    snap = {
        # A shutdown leaves print_stats paused: no print screen with a Resume.
        "printing": stats["state"] in PRINTING_STATES and not shutdown,
        "paused": stats["state"] == "paused",
        "filename": stats["filename"] or "",
        "percent": int(progress * 100),
        # Heat-up included, like Marlin's Print Time. Unlike it, so is time
        # paused: print_stats does not report that separately.
        "elapsed_min": int(stats["total_duration"] // 60),
        "remaining_min": remaining,
        "message": SHUTDOWN_MESSAGE if shutdown else display["message"] or "",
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
    # An axis that is not homed has no position worth showing.
    for i, axis in enumerate("xyz"):
        snap[axis] = _rounded(position[i] - origin[i]) if axis in homed else None
    return snap
