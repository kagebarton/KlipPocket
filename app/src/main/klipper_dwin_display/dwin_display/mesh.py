# Auto Bed Mesh: the macro that probes, and what its result page shows.
#
# Plan: docs/dev/dwin-redesign-plan.md, "Phase 4: menus and the knob".

# The config's Marlin-style alias for BED_MESH_CALIBRATE: the menu offers the
# mesh only where it is defined.
MACRO = "G29"
NO_MESH = "No mesh from Kalico"
# SAVE_CONFIG writes everything pending, not just the mesh. An autotune's
# sections by the name the result page gives them; any other goes by its own.
PENDING_NAMES = {"heater_bed": "bed PID", "extruder": "hotend MPC"}


def results(matrix):
    """The (caption, text) rows for `matrix` (bed_mesh's probed_matrix): its
    lowest and highest point and the distance between them. Raises ValueError
    if it has no point."""
    points = [z for row in matrix for z in row]
    if not points:
        raise ValueError(NO_MESH)
    low, high = min(points), max(points)
    # "+ 0.0" turns -0.0 into 0.0, which would otherwise draw as "-0.000".
    return tuple(
        (caption, "%.3f mm" % (round(value, 3) + 0.0))
        for caption, value in (("Lowest", low), ("Highest", high), ("Range", high - low))
    )


def also_saves(pending):
    """The line naming what saving the mesh would save with it, or "" if the
    mesh is all that is pending (configfile's save_config_pending_items)."""
    names = [PENDING_NAMES.get(section, section)
             for section in pending if not section.startswith("bed_mesh")]
    return "Also saves: " + ", ".join(names) if names else ""
