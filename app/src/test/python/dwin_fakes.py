"""A fake printer, MCU and pins for the dwin_display extra, shared by its unit
tests and the virtual screen (docs/dev/pc-harness/dwin-screen/).

Importing this loads the package, once, as `dwin_display`: a second load would
give the two users separate copies of its modules.
"""
import importlib.util
import os
import sys
import types
from unittest import mock

PACKAGE = os.path.join(
    os.path.dirname(__file__), '..', '..', 'main', 'klipper_dwin_display', 'dwin_display')


def load_package():
    spec = importlib.util.spec_from_file_location(
        'dwin_display', os.path.join(PACKAGE, '__init__.py'),
        submodule_search_locations=[PACKAGE])
    module = importlib.util.module_from_spec(spec)
    sys.modules['dwin_display'] = module
    spec.loader.exec_module(module)
    return module


dwin_display = load_package()
from dwin_display import link  # noqa: E402


class CommandError(Exception):
    pass


class WouldBlock(Exception):
    """Raised where the real mutex would make the caller wait."""


class FakeMutex:
    """Records whether it is held, so a test can see who draws under it."""

    def __init__(self):
        self.held = False

    def __enter__(self):
        if self.held:
            raise WouldBlock
        self.held = True

    def __exit__(self, *exc):
        self.held = False


class FakeReactor:
    NOW = 0.0
    NEVER = float('inf')

    def __init__(self):
        self.now = 0.0
        self.on_pause = None
        self.timers = []
        self.callbacks = []
        self.draw_mutex = FakeMutex()

    def mutex(self):
        return self.draw_mutex

    def register_callback(self, callback, waketime=0.0):
        self.callbacks.append(callback)

    def run_callbacks(self):
        """Run what was registered, as the reactor would between events."""
        while self.callbacks:
            self.callbacks.pop(0)(self.now)

    def monotonic(self):
        return self.now

    def pause(self, waketime):
        self.now = max(self.now, waketime)
        if self.on_pause:
            self.on_pause()

    def register_timer(self, callback, waketime):
        self.timers.append((callback, waketime))
        return len(self.timers) - 1

    def update_timer(self, handle, waketime):
        self.timers[handle] = self.timers[handle][0], waketime


class FakePrinter:
    command_error = CommandError

    def __init__(self):
        self.reactor = FakeReactor()
        self.handlers = {}
        self.objects = {}
        self.shutdown = False
        self.state_message = 'Shutdown due to M112 command'

    def load_object(self, config, name):
        return self.objects[name]

    def get_reactor(self):
        return self.reactor

    def register_event_handler(self, event, callback):
        self.handlers[event] = callback

    def lookup_object(self, name, *default):
        if default and name not in self.objects:
            return default[0]
        return self.objects[name]

    def is_shutdown(self):
        return self.shutdown

    def get_state_message(self):
        return self.state_message, 'shutdown'

    def get_start_args(self):
        return {'software_version': 'v2026.01.00-12-g1a2b3c4d'}


class FakeProbe:
    def __init__(self, z_offset):
        self.z_offset = z_offset

    def get_offsets(self):
        return 4.5, 26.5, self.z_offset


class FakeScrews:
    """[screws_tilt_adjust] as step E set it for the Aquila: probe positions,
    the probe offset away from where the nozzle sits over each screw centre."""

    def __init__(self, results=None):
        self.screws = [((28.0, 5.5), 'screw at 28,5.5'), ((199.0, 5.5), 'b'),
                       ((199.0, 176.5), 'c'), ((28.0, 176.5), 'd')]
        self.results = results or {}

    def get_status(self, eventtime):
        return {'error': False, 'max_deviation': None, 'results': self.results}


class FakeObject:
    """A printer object with a status that tests can change."""

    def __init__(self, **status):
        self.status = status

    def get_status(self, eventtime):
        return self.status


class FakeExtruder(FakeObject):
    max_e_dist = 100.0


class FakeDisplayStatus(FakeObject):
    # The last M73's value; None once Kalico has forgotten it.
    progress = None


class FakeHeaters:
    """lookup_heater with the max_temp and control of the Aquila's config: MPC
    on the hotend, and a PID bed that printer.cfg writes as 22.865 and so on."""

    MAX_TEMP = {'extruder': 300.0, 'heater_bed': 120.0}

    def __init__(self):
        self.controls = {
            'extruder': types.SimpleNamespace(
                const_heater_power=40.0, const_block_heat_capacity=12.3456,
                const_sensor_responsiveness=0.18274, const_ambient_transfer=0.10183,
                const_fan_ambient_transfer=[0.10183, 0.2]),
            'heater_bed': types.SimpleNamespace(
                Kp=22.8654 / 255, Ki=1.0 / 255, Kd=0.5 / 255),
        }

    def lookup_heater(self, name):
        return mock.Mock(max_temp=self.MAX_TEMP[name], control=self.controls[name])


class FakeSdcard:
    def __init__(self, paths=('benchy.gcode', 'dir/cube.gcode')):
        self.paths = paths
        self.active = False

    def is_active(self):
        return self.active

    def get_file_list(self, check_subdirs=False):
        assert check_subdirs
        return [(path, 1000) for path in self.paths]


def idle_objects():
    return {
        'print_stats': FakeObject(
            state='standby', filename='', print_duration=0.0, total_duration=0.0),
        'display_status': FakeDisplayStatus(progress=0.0, message=None),
        'extruder': FakeExtruder(temperature=24.6, target=0.0, can_extrude=False),
        'heater_bed': FakeObject(temperature=23.2, target=0.0),
        'fan': FakeObject(speed=0.0),
        'gcode_move': FakeObject(
            speed_factor=1.0, extrude_factor=1.0,
            homing_origin=(0.0, 0.0, 0.0, 0.0), gcode_position=(0.0, 0.0, 0.0, 0.0)),
        'toolhead': FakeObject(
            homed_axes='', position=(0.0, 0.0, 0.0, 0.0),
            axis_minimum=(0.0, 0.0, -2.0, 0.0), axis_maximum=(220.0, 220.0, 250.0, 0.0)),
        'motion_report': FakeObject(live_position=(0.0, 0.0, 0.0, 0.0)),
        'probe': FakeProbe(2.85),
        'heaters': FakeHeaters(),
        'virtual_sdcard': FakeSdcard(),
        'screws_tilt_adjust': FakeScrews(),
        'bed_mesh': FakeObject(probed_matrix=[[]]),
        'gcode_macro G29': object(),
        'gcode': FakeGcode(),
    }


class FakeCommand:
    def __init__(self, handler):
        self.handler = handler
        self.reqclocks = []

    def send(self, params, reqclock=0):
        self.reqclocks.append(reqclock)
        return self.handler(params)


class FakeMcu:
    """The MCU side of the passthrough: a ring that drains while time passes."""

    CAPACITY = 511
    DRAIN_PER_SEC = 11500

    def __init__(self, reactor):
        self.reactor = reactor
        self.config_cmds = []
        self.responses = {}
        self.config_callbacks = []
        self.used = 0.0
        self.stamp = 0.0
        self.overflow = False
        self.writes = []        # (time, bytes) accepted by the ring
        self.dropped = []
        self.queries = 0
        self.screen_bytes = b''
        self.held_at_write = []     # whether the draw mutex was held, per write
        self.knob_firmware = True   # whether it has dwin_knob_query
        self.knob_counts = [0, 0]   # steps and clicks since it booted
        self.status = {
            'mcu_version': 'v2026.01.00-12-g1a2b3c4d',
            'last_stats': {'srtt': 0.002, 'bytes_retransmit': 9, 'bytes_invalid': 0},
        }

    def get_status(self, eventtime):
        return self.status

    def create_oid(self):
        return 0

    def add_config_cmd(self, cmd):
        self.config_cmds.append(cmd)

    def register_response(self, callback, name, oid):
        self.responses[name] = callback

    def register_config_callback(self, callback):
        self.config_callbacks.append(callback)

    def alloc_command_queue(self):
        return object()

    def lookup_command(self, fmt, cq):
        return FakeCommand(self._write)

    def lookup_query_command(self, fmt, resp_fmt, oid, cq):
        return FakeCommand(self._knob_query if fmt.startswith('dwin_knob') else self._query)

    def try_lookup_command(self, fmt):
        return FakeCommand(None) if self.knob_firmware else None

    def _knob_query(self, params):
        # As the wire has them: a signed 16-bit count and an 8-bit one.
        steps, clicks = self.knob_counts
        return {'steps': (steps + 0x8000 & 0xFFFF) - 0x8000, 'clicks': clicks & 0xFF}

    def estimated_print_time(self, eventtime):
        return eventtime

    def configure(self):
        for callback in self.config_callbacks:
            callback()

    def _drain(self):
        elapsed = self.reactor.now - self.stamp
        self.stamp = self.reactor.now
        self.used = max(0.0, self.used - elapsed * self.DRAIN_PER_SEC)

    def free(self):
        self._drain()
        return int(self.CAPACITY - self.used)

    def _write(self, params):
        data = params[1]
        assert len(data) <= link.CHUNK
        if len(data) > self.free():
            self.overflow = True
            self.dropped.append(data)
            return
        self.used += len(data)
        self.held_at_write.append(self.reactor.draw_mutex.held)
        self.writes.append((self.reactor.now, data))
        self.screen_bytes += data

    def _query(self, params):
        self.queries += 1
        state = {'free': self.free(), 'overflow': int(self.overflow)}
        self.overflow = False
        return state

    def receive(self, data):
        self.responses['dwin_received']({'data': data})


def load_klippy(engine, *path):
    """A module of an engine's klippy folder: buttons.py for its real encoder
    state machine, pins.py for its real pin parser."""
    spec = importlib.util.spec_from_file_location(
        os.path.splitext(path[-1])[0] + '_' + engine,
        os.path.join(os.path.dirname(__file__), '..', '..', 'main', engine, 'klippy', *path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeButtons:
    """klippy's `buttons` object, with its real FullStepRotaryEncoder."""

    def __init__(self, engine='kalico'):
        self.module = load_klippy(engine, 'extras', 'buttons.py')
        self.encoders = []      # (pin1, pin2, steps, encoder_callback)
        self.clicks = []        # (pin, callback)

    def register_rotary_encoder(self, pin1, pin2, cw_callback, ccw_callback, steps_per_detent):
        encoder = self.module.FullStepRotaryEncoder(cw_callback, ccw_callback)
        self.encoders.append((pin1, pin2, steps_per_detent, encoder.encoder_callback))

    def register_buttons(self, pins, callback):
        pin, = pins
        self.clicks.append((pin, callback))


class FakePin:
    def __init__(self):
        self.calls = []

    def set_digital(self, print_time, value):
        self.calls.append((print_time, value))


class FakePins:
    def __init__(self, mcu=None):
        self.pin = FakePin()
        self.requested = []
        parser = load_klippy('kalico', 'pins.py').PrinterPins()
        parser.register_chip('mcu', mcu)
        self.parse_pin = parser.parse_pin

    def setup_pin(self, kind, name):
        self.requested.append((kind, name))
        return self.pin


class FakeGcode:
    def __init__(self):
        # Kalico registers MPC_CALIBRATE for an MPC heater.
        self.ready_gcode_handlers = {'MPC_CALIBRATE': None}
        self.scripts = []
        self.on_run = None
        self.fail = {}
        self.mutex = FakeMutex()
        # Run while a job waits for the mutex: what other G-code did meanwhile.
        self.on_wait = None

    def get_mutex(self):
        if self.on_wait:
            self.on_wait()
        return self.mutex

    def run_script_from_command(self, text):
        assert self.mutex.held, 'a script without the gcode mutex'
        self.scripts.append(text)
        if self.on_run:
            self.on_run(text)
        if text in self.fail:
            raise self.fail[text]


class ConfigError(Exception):
    pass


class FakeConfig:
    """The [dwin_display] section: `options` over the defaults."""

    error = ConfigError

    def __init__(self, printer, options=None):
        self.printer = printer
        self.options = options or {}

    def get_printer(self):
        return self.printer

    def get(self, name, default):
        return self.options.get(name, default)

    def getboolean(self, name, default):
        return self.options.get(name, default)

    def getfloat(self, name, default, above=None):
        value = self.options.get(name, default)
        if above is not None and value <= above:
            raise ConfigError(name)
        return value

    def getint(self, name, default, minval=None, maxval=None):
        value = self.options.get(name, default)
        if minval is not None and value < minval or maxval is not None and value > maxval:
            raise ConfigError(name)
        return value


KNOB = dict(encoder_pins='^PB12, ^PB15', click_pin='^!PB14', beeper_pin='PB13')


# One detent clockwise: EN1 (pin2) falls first, then EN2; both pins at rest
# read 1, so bit 0 is EN2 (pin1) and bit 1 is EN1 (pin2).
CLOCKWISE = (1, 0, 2, 3)
COUNTER_CLOCKWISE = (2, 0, 1, 3)


def screw_results(zs, adjusts=('00:00', '00:15', '00:30', '00:45')):
    """screws_tilt_adjust's status results for four heights, screw1 the base."""
    return {'screw%d' % (i + 1): {'z': z, 'sign': 'CW', 'adjust': adjust, 'is_base': i == 0}
            for i, (z, adjust) in enumerate(zip(zs, adjusts))}


class FakeSocket:
    """socket.socket for the address lookup: getsockname gives `address`, or
    connect raises it if it is an error."""

    def __init__(self, address):
        self.address = address
        self.connected = []

    def __call__(self, family, kind):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def connect(self, target):
        if isinstance(self.address, OSError):
            raise self.address
        self.connected.append(target)

    def getsockname(self):
        return (self.address, 40000)
