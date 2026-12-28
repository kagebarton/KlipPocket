# An autotune: the script that starts it, and the new values Klipper leaves
# pending in the config afterwards.
#
# Plan: docs/dev/dwin-ui-plan.md, "Autotune flow".
import collections

BED, MPC = "bed", "mpc"

Kind = collections.namedtuple("Kind", "heater title rows")

# Each result row: caption, and the config option it is read from. The MPC
# options are the ones Kalico's MPC_CALIBRATE writes; stock Klipper has no MPC.
KINDS = {
    BED: Kind("heater_bed", "Bed PID autotune", (
        ("Kp", "pid_kp"), ("Ki", "pid_ki"), ("Kd", "pid_kd"),
    )),
    MPC: Kind("extruder", "MPC autotune", (
        ("Heat Capacity", "block_heat_capacity"),
        ("Sensor Resp.", "sensor_responsiveness"),
        ("Ambient Coeff.", "ambient_transfer"),
        ("Fan coeff.", "fan_ambient_transfer"),
    )),
}

# The MPC autotune is this macro (mpc-lag-plan.md): the menu offers it only
# when the config defines it.
MPC_MACRO = "MPC_TUNE_HOTEND"
NO_VALUES = "No new values"


def script(kind, target=None):
    """The G-code that runs the autotune; `target` is the bed's temperature."""
    if kind == BED:
        return "PID_CALIBRATE HEATER=heater_bed TARGET=%d" % target
    return MPC_MACRO


def results(kind, pending):
    """The (caption, text) rows of the values the run left in `pending`
    (configfile's save_config_pending_items). Raises ValueError if it left none.

    Options are compared in lower case: stock Klipper writes pid_Kp. A list
    (the fan's coefficients) shows its last, the full-fan one, as the menu does:
    the whole list does not fit beside its caption.
    """
    spec = KINDS[kind]
    found = {
        option.lower(): value
        for option, value in (pending.get(spec.heater) or {}).items()
    }
    rows = tuple(
        (caption, str(found[option]).split(",")[-1].strip())
        for caption, option in spec.rows if option in found
    )
    if not rows:
        raise ValueError(NO_VALUES)
    return rows
