# What the screen shows, read from the printer objects into one dict.
#
# Values are rounded the way they are drawn, so two snapshots differ in a key
# exactly when that field would look different on the screen.

PRINTING_STATES = ("printing", "paused")
# Remaining time is extrapolated from progress, which means nothing at first.
MIN_PROGRESS = 0.01


def _rounded(value):
    # "+ 0.0" turns -0.0 into 0.0, which would otherwise draw as "-0.00".
    return round(value, 2) + 0.0


def read(printer, eventtime):
    def status(name):
        return printer.lookup_object(name).get_status(eventtime)

    stats = status("print_stats")
    display = status("display_status")
    extruder = status("extruder")
    bed = status("heater_bed")
    gcode = status("gcode_move")
    homed = status("toolhead")["homed_axes"]
    # Where the toolhead is, not where the gcode thinks it is: Marlin's
    # SHOW_REAL_POS. Differs from gcode_move's position by any gcode offset.
    position = status("motion_report")["live_position"]
    # Klipper's z_offset is Marlin's probe offset with the opposite sign.
    probe_z = printer.lookup_object("probe").get_offsets()[2]

    progress = min(1.0, max(0.0, display["progress"]))
    elapsed = stats["print_duration"]
    remaining = None
    if progress > MIN_PROGRESS:
        remaining = int(elapsed * (1 - progress) / progress // 60)

    snap = {
        "printing": stats["state"] in PRINTING_STATES,
        "paused": stats["state"] == "paused",
        "filename": stats["filename"] or "",
        "percent": int(progress * 100),
        "elapsed_min": int(elapsed // 60),
        "remaining_min": remaining,
        "message": display["message"] or "",
        "hotend": round(extruder["temperature"]),
        "hotend_target": round(extruder["target"]),
        "bed": round(bed["temperature"]),
        "bed_target": round(bed["target"]),
        "speed": round(gcode["speed_factor"] * 100),
        "flow": round(gcode["extrude_factor"] * 100),
        "fan": round(status("fan")["speed"] * 100),
        # Marlin's "Z offset": the probe offset, moved by the babystep, which
        # Klipper keeps as the gcode Z offset (the Z homing origin).
        "z_offset": _rounded(gcode["homing_origin"][2] - probe_z),
    }
    # An axis that is not homed has no position worth showing.
    for i, axis in enumerate("xyz"):
        snap[axis] = _rounded(position[i]) if axis in homed else None
    return snap
