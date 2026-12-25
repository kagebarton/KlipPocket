"""Load Kalico's real ControlMPC (and MpcLag) with no klippy around it.

The stub heater and printer give just enough surface for ControlMPC.temperature_update: no port, no
reactor, no toolhead motion. Used by test_mpc_lag.py and, from L2, kalico_loop.py.
"""
import importlib.util
import os
import sys
import types

REPO = os.path.realpath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
EXTRAS = os.path.join(REPO, "app", "src", "main", "kalico", "klippy", "extras")
ASSET_EXTRAS = os.path.join(REPO, "app", "src", "main", "assets", "kalico", "klippy", "extras")


def load_extras(extras_dir=EXTRAS, pkg="kx"):
    """Import control_mpc (and mpc_lag, if it exists) from extras_dir as submodules of a fake package, so
    control_mpc's `from .mpc_lag import ...` works. Returns the control_mpc module."""
    for name in [n for n in sys.modules if n == pkg or n.startswith(pkg + ".")]:
        del sys.modules[name]
    package = types.ModuleType(pkg)
    package.__path__ = [extras_dir]
    sys.modules[pkg] = package
    spec = importlib.util.spec_from_file_location(
        pkg + ".control_mpc", os.path.join(extras_dir, "control_mpc.py")
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[pkg + ".control_mpc"] = module
    spec.loader.exec_module(module)
    return module


def load_heaters(pkg="kx"):
    """heaters.py as kx.heaters, next to the kx.control_mpc that load_extras made. For its real Heater.set_pwm."""
    extras_dir = sys.modules[pkg].__path__[0]
    spec = importlib.util.spec_from_file_location(pkg + ".heaters", os.path.join(extras_dir, "heaters.py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[pkg + ".heaters"] = module
    spec.loader.exec_module(module)
    return module


class StubToolhead:
    """No extruder, so no filament loss."""

    def get_extruder(self):
        return object()


class StubReactor:
    def monotonic(self):
        return 0.0


class StubConfigfile:
    def __init__(self):
        self.sets = []

    def set(self, section, option, value):
        self.sets.append((section, option, value))


class StubPrinter:
    command_error = RuntimeError

    def __init__(self):
        self.configfile = StubConfigfile()

    def lookup_object(self, name, default=None):
        if name == "toolhead":
            return StubToolhead()
        if name == "configfile":
            return self.configfile
        return default


class StubHeater:
    def __init__(self, temp=25.0, max_power=1.0, name="extruder"):
        self.temp = temp
        self.target = 0.0
        self.max_power = max_power
        self.name = name
        self.last_pwm_value = 0.0
        self.pwm_calls = []
        self.controls_set = []
        self.printer = StubPrinter()
        self.reactor = StubReactor()

    def get_max_power(self):
        return self.max_power

    def get_name(self):
        return self.name

    def get_temp(self, eventtime):
        return self.temp, self.target

    def set_pwm(self, read_time, value):
        self.last_pwm_value = value
        self.pwm_calls.append((read_time, value))

    def set_control(self, control, keep_target=True):
        old, self.control = getattr(self, "control", None), control
        self.controls_set.append(control)
        return old

    def alter_target(self, target):
        self.target = target


def make_profile(**over):
    """A [extruder] MPC profile like heaters.py builds one (without the lag options, which default to 0)."""
    p = {
        "block_heat_capacity": 16.0,
        "ambient_transfer": 0.2673,
        "target_reach_time": 2.0,
        "smoothing": 0.83,
        "heater_power": 53.0,
        "sensor_responsiveness": 0.0654,
        "min_ambient_change": 1.0,
        "steady_state_rate": 0.5,
        "filament_diameter": 1.75,
        "filament_density": 1.2,
        "filament_heat_capacity": 1.8,
        "maximum_retract": 2.0,
        "filament_temp_src": ("ambient",),
        "ambient_temp_sensor": None,
        "cooling_fan": None,
        "fan_ambient_transfer": [],
    }
    p.update(over)
    return p


def make_control(module, heater=None, **profile_over):
    heater = heater or StubHeater()
    return module.ControlMPC(
        make_profile(**profile_over), heater, load_clean=False, register=False
    ), heater
