"""Tests for the MPC dead time and side mass (mpc-lag-plan.md section 3.2).

Run at every Kalico vendor merge; it is not in the Gradle suite:
    .local/mpc/venv/bin/python -m pytest docs/dev/pc-harness/mpc/test_mpc_lag.py -q

  - with D, M, K = 0 the output is identical to stock, tick by tick, bit for bit (a record captured
    from stock Kalico: stock_golden.py)
  - with values set, it matches a reference written from Marlin's equations
  - out-of-range values are rejected at config load and by MPC_SET
  - both klippy copies (kalico/ and assets/kalico/) carry the same files
"""
import configparser
import json
import math
import os
import sys
import types

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mpc_stub  # noqa: E402
import stock_golden  # noqa: E402

KLIPPY = os.path.join(mpc_stub.REPO, "app", "src", "main", "kalico", "klippy")


@pytest.fixture(scope="module")
def mpc():
    return mpc_stub.load_extras()


@pytest.fixture(scope="module")
def lagmod(mpc):
    return sys.modules["kx.mpc_lag"]


# ---- zero lag is stock ----


def test_zero_lag_is_stock_bit_for_bit(mpc):
    rows = stock_golden.scenario(mpc)
    with open(stock_golden.GOLDEN) as f:
        golden = json.load(f)
    assert len(rows) == len(golden)
    for i, (got, want) in enumerate(zip(rows, golden)):
        assert list(got) == want, "tick %d differs from stock" % i


def test_zero_lag_with_explicit_zero_options_is_stock(mpc):
    rows = stock_golden.scenario(
        mpc, dict(dead_time=0.0, side_heat_capacity=0.0, side_transfer=0.0)
    )
    with open(stock_golden.GOLDEN) as f:
        assert [list(r) for r in rows] == json.load(f)


def test_side_transfer_without_side_mass_is_stock(mpc):
    # M = 0 turns the side mass off whatever K says
    rows = stock_golden.scenario(mpc, dict(side_transfer=0.05))
    with open(stock_golden.GOLDEN) as f:
        assert [list(r) for r in rows] == json.load(f)


# ---- a reference from Marlin's equations ----


class MarlinRef:
    """Stock MPC's equations plus Marlin's lag terms (get_pid_output_hotend(), mpc-tuning/closedloop.py), at
    a fixed tick. Written separately from ControlMPC and MpcLag: whole ticks of history, as Marlin has."""

    def __init__(self, p, dead_time, side_m, side_k, tick, temp0, max_power=1.0):
        self.p, self.D, self.M, self.K, self.tick = p, dead_time, side_m, side_k, tick
        self.block = self.sensor = self.side = temp0
        self.ambient = 25.0
        self.power_hist = []  # the power chosen at each tick so far
        self.max_power = max_power * p["heater_power"]
        self.first = True

    def update(self, temp, target):
        p = self.p
        C, A, R = p["block_heat_capacity"], p["ambient_transfer"], p["sensor_responsiveness"]
        dt = 0.1 if self.first else self.tick  # stock counts the first step as 0.1 s
        self.first = False
        k = len(self.power_hist)
        n = round(self.D / self.tick)

        def hist(j):  # power at tick j; before the first tick the heater was off (0 W)
            return self.power_hist[j] if 0 <= j < k else 0.0

        last = hist(k - 1)
        model_power = hist(k - 1 - n)  # n = 0 is the last power: stock
        in_flight = sum(hist(j) for j in range(k - n, k)) * self.tick

        side_flow = (self.block - self.side) * self.K if self.M > 0 else 0.0
        e_dT = (model_power - (self.block - self.ambient) * A - side_flow) * dt / C
        self.block += e_dT
        self.side = self.side + side_flow * dt / self.M if self.M > 0 else self.block
        self.sensor += (self.block - self.sensor) * R * dt
        adj = (temp - self.sensor) * (1 - (1 - p["smoothing"]) ** dt)
        self.block += adj
        self.sensor += adj
        if (0 < last < 1.0) or abs(e_dT + adj) < p["steady_state_rate"] * dt:
            if adj > 0:
                self.ambient += max(adj, p["min_ambient_change"] * dt)
            else:
                self.ambient += min(adj, -p["min_ambient_change"] * dt)

        pb = self.block
        if self.D > 0:
            pb = self.block + (in_flight - ((self.block - self.ambient) * A + side_flow) * self.D) / C
        power = 0.0
        if target != 0.0:
            power = (target - pb) * C / p["target_reach_time"] + (pb - self.ambient) * A
            if self.M > 0:
                power += (pb - self.side) * self.K
            power = max(0.0, min(self.max_power, power))
        self.power_hist.append(power)
        return power


def toy_plant_run(mpc, dead_time, side_m, side_k, tick=0.25, n=900, heater_delay=0.0):
    """ControlMPC and MarlinRef on the same sensor readings, from a toy plant with a delayed heater."""
    control, heater = mpc_stub.make_control(
        mpc, dead_time=dead_time, side_heat_capacity=side_m, side_transfer=side_k
    )
    ref = MarlinRef(control.profile, dead_time, side_m, side_k, tick, heater.temp)
    delay_n = round(heater_delay / tick)
    sent = []  # duty at each tick, for the plant's delay
    block = sensor = 25.0
    t = 100.0
    out = []
    for i in range(n):
        t += tick
        sent.append(heater.last_pwm_value)
        duty = sent[-1 - delay_n] if len(sent) > delay_n else 0.0
        block += (duty * 53.0 - 0.27 * (block - 25.0)) * tick / 15.0
        sensor += (block - sensor) * 0.06 * tick
        target = 0.0 if i < 8 else 150.0 if i < 500 else 170.0
        control.temperature_update(t, sensor, target)
        out.append((control.last_power, ref.update(sensor, target), sensor))
    return out


@pytest.mark.parametrize(
    "dead_time,side_m,side_k",
    [
        (0.0, 0.0, 0.0),  # the reference is stock
        (5.5, 0.0, 0.0),  # dead time only
        (0.0, 2.0, 0.05),  # side mass only
        (5.5, 2.0, 0.05),  # the Marlin values (D5.5 M2 K0.05)
        (3.0, 8.0, 0.4),
    ],
)
def test_matches_marlin_reference(mpc, dead_time, side_m, side_k):
    run = toy_plant_run(mpc, dead_time, side_m, side_k, heater_delay=dead_time)
    modulated = sum(0.0 < got < 53.0 for got, _, _ in run)
    assert modulated > 100, "the scenario must reach the controller's linear range"
    for i, (got, want, _) in enumerate(run):
        assert got == pytest.approx(want, rel=1e-6, abs=1e-6), "tick %d" % i


def test_lag_changes_the_output(mpc):
    stock = toy_plant_run(mpc, 0.0, 0.0, 0.0, heater_delay=5.5)
    lag = toy_plant_run(mpc, 5.5, 2.0, 0.05, heater_delay=5.5)
    assert max(abs(a[0] - b[0]) for a, b in zip(stock, lag)) > 5.0


def test_dead_time_reduces_overshoot_on_a_delayed_heater(mpc):
    """A heater that acts 5.5 s late: on the 150 -> 170 step the model that knows it overshoots less than stock
    (toy plant: 1.25 K stock, 0.03 K with D5.5)."""

    def peak(dead_time):
        run = toy_plant_run(mpc, dead_time, 0.0, 0.0, n=1100, heater_delay=5.5)
        return max(s for _, _, s in run[500:]) - 170.0

    assert peak(0.0) > 0.8
    assert peak(5.5) < peak(0.0) - 0.8


# ---- the history ----


def test_delayed_power_is_the_mean_over_the_window(lagmod):
    lag = lagmod.MpcLag(dead_time=2.0)
    lag.seed(7.0, 25.0)
    for t, w in [(10.0, 10.0), (10.3, 20.0), (10.6, 30.0), (11.0, 40.0)]:
        lag.record(t, w)
    # window [10.3 - 0.6 - 2, 10.3 - 2] is before the first record: the seed
    assert lag.delayed_power(10.3, 0.6, 99.0) == pytest.approx(7.0)
    # window [11.0 - 0.4 - 0.0...]: D=2 -> [8.6, 9.0] still the seed; slide to t=12.5 -> [10.1, 10.5]
    # = 0.2 s of 10 W (10.1-10.3) and 0.2 s of 20 W (10.3-10.5)
    assert lag.delayed_power(12.5, 0.4, 99.0) == pytest.approx((0.2 * 10.0 + 0.2 * 20.0) / 0.4)
    # no dead time: the stock value
    lag.dead_time = 0.0
    assert lag.delayed_power(12.5, 0.4, 99.0) == 99.0


def test_in_flight_energy(lagmod):
    lag = lagmod.MpcLag(dead_time=1.0)
    lag.seed(0.0, 25.0)
    lag.record(0.0, 10.0)
    lag.record(0.5, 30.0)
    # at t=1.2 the window is [0.2, 1.2]: 0.3 s of 10 W, then 0.7 s of 30 W (the last one reaches `now`)
    assert lag.in_flight_energy(1.2) == pytest.approx(0.3 * 10.0 + 0.7 * 30.0)
    lag.dead_time = 0.0
    assert lag.in_flight_energy(1.2) == 0.0


def test_planned_block_is_block_with_no_dead_time(lagmod):
    lag = lagmod.MpcLag(dead_time=0.0)
    lag.seed(50.0, 25.0)
    assert lag.planned_block(1.0, 123.0, 10.0, 1.0, 16.0) == 123.0


def test_planned_block_formula(lagmod):
    lag = lagmod.MpcLag(dead_time=2.0)
    lag.seed(40.0, 25.0)  # 40 W all along
    # in flight: 2 s * 40 W = 80 J; losses 2 s * (6 + 1) W = 14 J; C = 16 -> +66/16
    assert lag.planned_block(5.0, 100.0, 6.0, 1.0, 16.0) == pytest.approx(100.0 + 66.0 / 16.0)


def test_history_is_pruned_but_keeps_the_entry_in_effect(lagmod):
    lag = lagmod.MpcLag(dead_time=8.0)
    lag.seed(5.0, 25.0)
    for i in range(1, 400):
        lag.record(i * 0.3, float(i))
    assert len(lag.history) < 50
    now = 399 * 0.3
    # the window [now - 8, now] must still be fully covered
    assert lag.in_flight_energy(now) == pytest.approx(
        sum(
            (min((i + 1) * 0.3, now) - max(i * 0.3, now - 8.0)) * i
            for i in range(1, 400)
            if (i + 1) * 0.3 > now - 8.0 and i * 0.3 < now
        )
    )


def test_a_clock_that_goes_backwards_restarts_the_history(lagmod):
    lag = lagmod.MpcLag(dead_time=1.0)
    lag.seed(1.0, 25.0)
    lag.record(100.0, 10.0)
    lag.record(99.0, 20.0)
    assert lag.history == [(99.0, 20.0)]


def test_seed_is_the_power_before_the_first_update(mpc):
    """A control swap in the middle of a print: the heater already has full power on its way."""
    heater = mpc_stub.StubHeater(temp=100.0)
    heater.last_pwm_value = 1.0
    control, _ = mpc_stub.make_control(mpc, heater, dead_time=5.0)
    control.temperature_update(50.0, 100.0, 110.0)
    assert control.lag.history[0][1] == pytest.approx(53.0)
    # By hand: 5 s of 53 W in flight is 265 J, 5 s of ambient loss about 100 J, so the plan starts from about
    # 100.2 + 165/16 = 110.5 C, above the 110 C target: (110 - 110.5) * 8 + 85.5 * 0.2673 = 19 W. Stock plans from
    # 100.2 C and asks for more than the heater has.
    stock, _ = mpc_stub.make_control(mpc, mpc_stub.StubHeater(temp=100.0))
    stock.temperature_update(50.0, 100.0, 110.0)
    assert control.last_power == pytest.approx(19.0, abs=0.5)
    assert stock.last_power == pytest.approx(53.0)


def test_side_follows_the_block_with_no_side_mass(mpc):
    control, heater = mpc_stub.make_control(mpc)
    t = 100.0
    for i in range(50):
        t += 0.3
        control.temperature_update(t, 25.0 + i, 200.0)
    assert control.get_status(t)["temp_side"] == pytest.approx(control.state_block_temp)


def test_side_mass_lags_the_block(mpc):
    control, heater = mpc_stub.make_control(mpc, side_heat_capacity=2.0, side_transfer=0.05)
    t = 100.0
    for i in range(50):
        t += 0.3
        control.temperature_update(t, 25.0 + 2 * i, 200.0)
    st = control.get_status(t)
    assert st["temp_side"] < st["temp_block"] - 5.0
    assert st["temp_side"] > 25.0


# ---- ranges ----


def test_check_params(lagmod):
    ok = lagmod.check_params
    assert ok(0.0, 0.0, 0.0, 16.0) is None
    assert ok(5.5, 2.0, 0.05, 16.0) is None
    assert ok(8.0, 2.0, 0.05, None) is None  # not calibrated yet: no K check
    assert "dead_time" in ok(-0.1, 0.0, 0.0, 16.0)
    assert "dead_time" in ok(8.1, 0.0, 0.0, 16.0)
    assert "dead_time" in ok(float("nan"), 0.0, 0.0, 16.0)
    assert "side_heat_capacity" in ok(0.0, -1.0, 0.05, 16.0)
    assert "side_transfer" in ok(0.0, 2.0, -0.05, 16.0)
    # K * 1 s * (1/16 + 1/2) must stay under 1: K < 1.7778
    assert ok(0.0, 2.0, 1.7, 16.0) is None
    assert "under 1.7778" in ok(0.0, 2.0, 1.8, 16.0)
    # with no side mass K is unused
    assert ok(0.0, 0.0, 50.0, 16.0) is None
    # a C that isn't positive is stock's business: no division by zero here (1/-10 + 1/10 = 0)
    assert ok(0.0, 10.0, 0.05, -10.0) is None
    assert ok(0.0, 10.0, 0.05, 0.0) is None


class FakeGcmd:
    error = RuntimeError

    def __init__(self, line, **params):
        self._commandline = line
        self.params = {k.upper(): v for k, v in params.items()}

    def get_float(self, name, default=None, **kw):
        return float(self.params[name]) if name in self.params else default

    def get(self, name, default=None):
        return self.params.get(name, default)


def test_mpc_set_applies_and_rejects(mpc):
    control, _ = mpc_stub.make_control(mpc)
    control.cmd_MPC_SET(FakeGcmd("MPC_SET", dead_time=5.5, side_heat_capacity=2, side_transfer=0.05))
    lag = control.lag
    assert (lag.dead_time, lag.side_heat_capacity, lag.side_transfer) == (5.5, 2.0, 0.05)
    for bad in (
        dict(dead_time=9),
        dict(dead_time=-1),
        dict(side_heat_capacity=-2),
        dict(side_transfer=-0.01),
        dict(side_transfer=5),  # beyond the model step for C16 M2
    ):
        with pytest.raises(RuntimeError):
            control.cmd_MPC_SET(FakeGcmd("MPC_SET", **bad))
        assert (lag.dead_time, lag.side_heat_capacity, lag.side_transfer) == (5.5, 2.0, 0.05)
    # C is checked with the value the same command sets
    with pytest.raises(RuntimeError):
        control.cmd_MPC_SET(FakeGcmd("MPC_SET", block_heat_capacity=0.1, side_transfer=0.2))
    assert control.const_block_heat_capacity == 16.0
    # leaving the lag options out leaves them alone
    control.cmd_MPC_SET(FakeGcmd("MPC_SET", ambient_transfer=0.3))
    assert (lag.dead_time, lag.side_heat_capacity, lag.side_transfer) == (5.5, 2.0, 0.05)
    assert control.const_ambient_transfer == 0.3


def test_mpc_set_applies_nothing_when_a_later_option_fails(mpc):
    control, _ = mpc_stub.make_control(mpc)
    with pytest.raises(RuntimeError):
        control.cmd_MPC_SET(FakeGcmd("MPC_SET", dead_time=3, filament_temp="abc"))
    assert control.lag.dead_time == 0.0
    control.cmd_MPC_SET(FakeGcmd("MPC_SET", block_heat_capacity=-10, side_heat_capacity=10, side_transfer=0.05))
    assert control.lag.side_heat_capacity == 10.0  # no ZeroDivisionError


def test_reset_seeds_again_from_the_sensor(mpc):
    control, heater = mpc_stub.make_control(mpc, side_heat_capacity=2.0, side_transfer=0.05)
    t = 100.0
    for i in range(50):
        t += 0.3
        control.temperature_update(t, 200.0, 200.0)
    control.lag.temp_side = 200.0  # it sat at 200 C while the control was set aside
    control.lag.reset()
    assert not control.lag.seeded and control.lag.history == []
    heater.last_pwm_value = 0.0
    control.temperature_update(t + 0.3, 30.0, 0.0)
    # the side mass starts at the sensor's 30 C, not the stale 200 C. (The model block is as stale as stock leaves it
    # for one tick, so a little flow, about 1.3 K, goes into the side mass before the sensor correction.)
    assert control.lag.temp_side == pytest.approx(30.0, abs=3.0)
    assert control.lag.history[0] == (-math.inf, 0.0)


# ---- MPC_CALIBRATE stays stock ----


class CalibGcmd(FakeGcmd):
    def __init__(self):
        super().__init__("MPC_CALIBRATE HEATER=extruder TARGET=240")
        self.info = []

    def get_float(self, name, default=None, **kw):
        return default

    def get_int(self, name, default=None, **kw):
        return default

    def get_command(self):
        return "MPC_CALIBRATE"

    def respond_info(self, msg):
        self.info.append(msg)


def run_calibrate(mpc, **profile_over):
    control, heater = mpc_stub.make_control(mpc, **profile_over)
    heater.control = control
    cal = mpc.MpcCalibrate(heater.printer, heater, control)
    first = dict(block_heat_capacity=20.0, ambient_transfer=0.08, sensor_responsiveness=0.14,
                 post_block_temp=240.0, post_sensor_temp=239.0)
    second = dict(block_heat_capacity=20.0, sensor_responsiveness=0.14, ambient_transfer=0.08,
                  fan_ambient_transfer=[0.08, 0.11])
    cal.await_ambient = lambda gcmd, control, threshold: 25.0
    cal.heatup_test = lambda gcmd, target, control: []
    cal.process_first_pass = lambda *a: first
    cal.transfer_test = lambda *a: {}
    cal.process_second_pass = lambda *a: second
    gcmd = CalibGcmd()
    cal.run(gcmd)
    return control, heater, gcmd


def test_stock_calibrate_without_lag_saves_the_same_five_options(mpc):
    control, heater, gcmd = run_calibrate(mpc)
    keys = [k for _, k, _ in heater.printer.configfile.sets]
    assert keys == ["control", "block_heat_capacity", "sensor_responsiveness", "ambient_transfer",
                    "fan_ambient_transfer"]
    assert len(gcmd.info) == 1  # only the "Finished" message


def test_calibrate_with_lag_set_runs_lumped_and_saves_zero_lag(mpc):
    control, heater, gcmd = run_calibrate(mpc, dead_time=5.5, side_heat_capacity=2.0, side_transfer=0.05)
    # tuning control, then the calibration's own model, then the original again
    assert len(heater.controls_set) == 3 and heater.controls_set[-1] is control
    internal = heater.controls_set[1]
    assert (internal.lag.dead_time, internal.lag.side_heat_capacity, internal.lag.side_transfer) == (0, 0, 0)
    saved = {k: v for _, k, v in heater.printer.configfile.sets}
    assert (saved["dead_time"], saved["side_heat_capacity"], saved["side_transfer"]) == ("0", "0", "0")
    assert "saved config" in gcmd.info[-1]
    # the original is put back with a fresh lag state, and its tuned values are still in force
    assert not control.lag.seeded
    assert (control.lag.dead_time, control.lag.side_heat_capacity) == (5.5, 2.0)


# ---- config load: Kalico's own ConfigWrapper and heaters.py ----


@pytest.fixture(scope="module")
def heaters():
    pytest.importorskip("jinja2")
    pkg = types.ModuleType("kp")  # skip klippy/__init__.py (it pulls in the whole app)
    pkg.__path__ = [KLIPPY]
    sys.modules["kp"] = pkg
    import kp.configfile as configfile
    import kp.extras.heaters as heaters_mod

    return configfile, heaters_mod


def load_profile(heaters, extra):
    configfile, heaters_mod = heaters
    text = "[extruder]\ncontrol: mpc\nheater_power: 53\nblock_heat_capacity: 16\nambient_transfer: 0.2673\n"
    text += "sensor_responsiveness: 0.0654\n" + extra
    parser = configparser.RawConfigParser()
    parser.read_string(text)
    section = configfile.ConfigWrapper(None, parser, {}, "extruder")
    pm = object.__new__(heaters_mod.Heater.ProfileManager)
    pm.outer_instance = types.SimpleNamespace(short_name="extruder", printer=None, gcode=None)
    pm.profiles, pm.incompatible_profiles = {}, []
    return pm._init_profile(section, "default")


def test_config_defaults_to_no_lag(heaters):
    p = load_profile(heaters, "")
    assert (p["dead_time"], p["side_heat_capacity"], p["side_transfer"]) == (0.0, 0.0, 0.0)


def test_config_reads_the_options(heaters):
    p = load_profile(heaters, "dead_time: 5.5\nside_heat_capacity: 2\nside_transfer: 0.05\n")
    assert (p["dead_time"], p["side_heat_capacity"], p["side_transfer"]) == (5.5, 2.0, 0.05)


@pytest.mark.parametrize(
    "extra",
    [
        "dead_time: 8.5\n",
        "dead_time: -1\n",
        "side_heat_capacity: -2\n",
        "side_transfer: -0.05\n",
        "side_heat_capacity: 2\nside_transfer: 2\n",  # K too large for C16 M2
        "dead_time: nan\n",
    ],
)
def test_config_rejects_out_of_range(heaters, extra):
    configfile, _ = heaters
    with pytest.raises(configfile.ConfigWrapper.error):
        load_profile(heaters, extra)


# ---- the two klippy copies ----


@pytest.mark.parametrize("name", ["control_mpc.py", "heaters.py", "mpc_lag.py"])
def test_both_klippy_copies_match(name):
    with open(os.path.join(mpc_stub.EXTRAS, name), "rb") as a, open(
        os.path.join(mpc_stub.ASSET_EXTRAS, name), "rb"
    ) as b:
        assert a.read() == b.read()


def test_mpc_lag_has_no_klipper_imports():
    with open(os.path.join(mpc_stub.EXTRAS, "mpc_lag.py")) as f:
        imports = [ln.strip() for ln in f if ln.startswith(("import ", "from "))]
    assert imports == ["import math"]
