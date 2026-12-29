"""Closed loop: Kalico's real ControlMPC and MpcLag against the kit's fitted plant (mpc-lag-plan.md section 3.2).

The controller side is the real code from app/src/main/kalico/klippy/extras/ with a stub heater and printer
(mpc_stub.py), plus the real Heater.set_pwm. The plant is the kit's "p6" model (mpc-tuning/plant.py) and its
fits, stepped here in numba at the kit's 0.08 s: the fits only hold at that step (the L3.0 heater node is
0.05 s, and Euler at 0.06 s gives a different plant, 78 K off after a few hundred seconds). Controller ticks
that don't fall on the plant grid read the sensor interpolated to the tick time, and a PWM change lands on the
first plant step at or after its landing time (0.04 s late on average). What Kalico adds over the kit's
closedloop.py (an exact port of Marlin's loop):

  - Ticks every 0.3 s (the sensor report time), regular here, irregular in real life.
  - A PWM that lands one tick later: Heater.set_pwm schedules it at read_time + pwm_delay.
  - Heater.set_pwm itself, which holds back changes under 5% of full power.
  - ControlMPC's own numbers: steady_state_rate 0.5, smoothing 0.83 per second, the one-tick-old power in its model.
  - The M109 release rule: heater.check_busy polled every 1 s, which releases when the smoothed reading is within
    1 K of the target (the smoothing is Heater.temperature_callback's, over 1 s).

mode="marlin" runs the same real ControlMPC on Marlin's terms instead (0.16 s ticks, the PWM lands at once,
steady_state_rate 1.0, the kit's plant step), to check the harness against the kit before trusting it.

Usage: kalico_loop.py            a PETG start with a few settings, both modes
"""
import importlib
import os
import sys

import numba
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mpc_stub  # noqa: E402

KIT = os.path.join(mpc_stub.REPO, ".local", "mpc", "mpc-tuning")
KIT_DT = 0.08  # s, the plant step the kit's fits were made at
P_HEATER = 53.0  # W
T_AMBIENT = 23.0  # the room in the kit's scenarios
T_BASE = 1000.0  # simulated read_time of t = 0 (ControlMPC treats 0.0 as "no update yet")

MODES = {
    # tick (s), pwm_delay (s), min pwm change (fraction of full power), steady_state_rate
    "kalico": dict(tick=0.3, pwm_delay=0.3, min_pwm_change=0.05, steady=0.5),
    "marlin": dict(tick=0.16, pwm_delay=0.0, min_pwm_change=0.0, steady=1.0),
}


def load_fit(name):
    """(heater delay in plant steps at KIT_DT, plant parameters, e0, m0) from a kit fit file such as p6_L3.0.npy."""
    pb = np.load(os.path.join(KIT, "fits", name))
    return int(pb[0]), pb[1:12].copy(), float(pb[12]), float(pb[13])


@numba.njit(cache=True)
def advance(state, pp, ring, pos, duty, n, dt, delay, ta, out):
    """n plant steps at `dt` with heater fraction `duty`; the heater acts `delay` steps late. out[i] is the
    sensor temperature at the start of step i (the kit's convention). Returns the new ring position."""
    Ch, Cb, khb, A_, tau, Cm, kbm, beta, gam, Ce, ke = pp
    h, b, m, s, e = state[0], state[1], state[2], state[3], state[4]
    size = len(ring)
    for i in range(n):
        out[i] = s
        ring[pos] = duty
        u = ring[(pos - delay) % size]
        cf = 1.0 + beta * (b - 150.0) / 100.0
        qhb = khb * (h - b)
        qbm = kbm * (b - m)
        loss = A_ * (b - e) * (1.0 + gam * (b - 200.0) / 100.0)
        h += dt * (P_HEATER * u - qhb) / (Ch * cf)
        b += dt * (qhb - qbm - loss) / (Cb * cf)
        m += dt * qbm / (Cm * cf)
        e += dt * (loss - ke * (e - ta)) / Ce
        s += dt * (b - s) / tau
        pos = (pos + 1) % size
    state[0], state[1], state[2], state[3], state[4] = h, b, m, s, e
    return pos


class _McuPwm:
    def __init__(self):
        self.calls = []

    def set_pwm(self, pwm_time, value):
        self.calls.append((pwm_time, value))


class SimHeater(mpc_stub.StubHeater):
    """The stub heater with the real Heater.set_pwm bolted on, so the 5% suppression and the pwm_delay are
    Kalico's own code. get_temp returns the smoothed reading, as Heater.get_temp does."""

    def __init__(self, heaters_mod, temp, pwm_delay, min_pwm_change):
        super().__init__(temp=temp)
        self.target_temp = 0.0
        self.verify_mainthread_time = float("inf")
        self.next_pwm_time = 0.0
        self.min_pwm_change = min_pwm_change
        self.pwm_delay = pwm_delay
        self.lost_update_tolerance = 3.0  # Heater's default (2 + 1)
        self.mcu_pwm = _McuPwm()
        self.smoothed_temp = temp
        self.last_temp_time = 0.0
        self._set_pwm = heaters_mod.Heater.set_pwm

    def set_pwm(self, read_time, value):
        self._set_pwm(self, read_time, value)

    def get_temp(self, eventtime):
        return self.smoothed_temp, self.target_temp

    def update_smoothed(self, read_time, temp):
        """Heater.temperature_callback's smoothing, with smooth_time 1 s."""
        time_diff = read_time - self.last_temp_time
        self.last_temp_time = read_time
        self.smoothed_temp += (temp - self.smoothed_temp) * min(time_diff, 1.0)


_modules = {}


def modules():
    if not _modules:
        _modules["mpc"] = mpc_stub.load_extras()
        _modules["heaters"] = mpc_stub.load_heaters()
    return _modules["mpc"], _modules["heaters"]


def schedule_value(schedule, t):
    """Target at time t from [(time, target), ...] sorted by time."""
    value = 0.0
    for when, target in schedule:
        if when <= t:
            value = target
    return value


def generic_3950():
    """(read, unread) for a run recorded on `sensor_type: Generic 3950`, from Kalico's own thermistor code. The
    plant fits are on the beta 3950 (Marlin) scale: read(plant temperature) is what that run's controller saw at
    the same ADC value, unread is the way back."""
    modules()
    thermistor = importlib.import_module("kx.thermistor")
    generic = thermistor.Thermistor(4700.0, 0.0)  # Kalico's default pull-up
    generic.setup_coefficients(25, 100000, 150, 1770, 250, 230)  # extras/temperature_sensors.cfg
    beta = thermistor.Thermistor(4700.0, 0.0)
    beta.setup_coefficients_beta(25, 100000, 3950)  # the Aquila config's [thermistor]
    return (lambda t: generic.calc_temp(beta.calc_adc(t))), (lambda t: beta.calc_temp(generic.calc_adc(t)))


def simulate(
    fit, setting, schedule, tmax, mode="kalico", seed=1, noise=0.2, room=T_AMBIENT, start=None, read=None,
    power=P_HEATER, surroundings=None,
):
    """Run the closed loop for tmax seconds.

    fit: from load_fit. setting: dict with C, R, A (block heat capacity, sensor responsiveness, ambient transfer)
    and D, M, K (dead time, side mass, side transfer; default 0). schedule: [(time, target)].
    room: the room's temperature. start: the hotend's at t = 0 (default: the room's); heater, block, side mass and
    sensor all start there. surroundings: what the block loses its heat to, at t = 0; it relaxes to the room
    (default: the room's). read: what the controller reads for a plant temperature (default: the same), as from
    generic_3950(); targets and `smoothed` are then on the reading's scale, `sensor` stays on the plant's.
    power: the heater's, W, both the controller's heater_power and what the plant gets at full duty (the plant
    must have been fitted with the same, refit.load_sets).
    Returns a dict of arrays: t_plant and sensor (the plant's sensor at every plant step, no noise), t_tick,
    smoothed (the heater's smoothed reading at each tick), duty (what the heater holds after each tick), target.
    """
    mc, heaters = modules()
    cfg = MODES[mode]
    tick = cfg["tick"]
    dt = KIT_DT
    delay, pp, _, _ = fit
    start = room if start is None else start
    read = read or (lambda t: t)
    heater = SimHeater(heaters, read(start), cfg["pwm_delay"], cfg["min_pwm_change"])
    profile = mpc_stub.make_profile(
        block_heat_capacity=setting["C"],
        sensor_responsiveness=setting["R"],
        ambient_transfer=setting["A"],
        heater_power=power,
        steady_state_rate=cfg["steady"],
        dead_time=setting.get("D", 0.0),
        side_heat_capacity=setting.get("M", 0.0),
        side_transfer=setting.get("K", 0.0),
    )
    control = mc.ControlMPC(profile, heater, load_clean=False, register=False)

    n_steps = int(round(tmax / dt))
    n_ticks = int((n_steps - 1) * dt / tick + 1e-9) + 1  # only the ticks the plant steps reach
    surroundings = room if surroundings is None else surroundings
    state = np.array([start, start, start, start, surroundings], float)  # heater, block, side mass, sensor, environment
    ring = np.zeros(delay + 1)
    pos = 0
    rng = np.random.default_rng(seed)
    out = np.empty(1)
    sensor = np.empty(n_steps)
    smoothed, duty_chosen, targets = np.empty(n_ticks), np.empty(n_ticks), np.empty(n_ticks)
    applied = 0.0  # the duty on the plant
    pending = []  # (time, duty) from set_pwm, waiting to land
    k = 0
    prev_s = state[3]
    for i in range(n_steps):
        tau = i * dt
        while k < n_ticks and k * tick <= tau + 1e-9:
            t = k * tick
            # the sensor at the tick time, between the previous plant step and this one
            frac = 1.0 - min(max((tau - t) / dt, 0.0), 1.0) if i else 1.0
            sensor_now = prev_s + (state[3] - prev_s) * frac
            target = schedule_value(schedule, t)
            heater.target_temp = heater.target = target
            read_time = T_BASE + t
            reading = read(sensor_now) + noise * rng.standard_normal()
            n_before = len(heater.mcu_pwm.calls)
            control.temperature_update(read_time, reading, target)
            heater.update_smoothed(read_time, reading)
            pending += heater.mcu_pwm.calls[n_before:]
            smoothed[k], duty_chosen[k], targets[k] = heater.smoothed_temp, heater.last_pwm_value, target
            k += 1
        while pending and T_BASE + tau + 1e-9 >= pending[0][0]:
            applied = pending.pop(0)[1]
        prev_s = state[3]
        # advance's plant is in P_HEATER units, as the kit's is.
        pos = advance(state, pp, ring, pos, applied * power / P_HEATER, 1, dt, delay, room, out)
        sensor[i] = out[0]
    return dict(
        t_plant=np.arange(n_steps) * dt, sensor=sensor, t_tick=np.arange(n_ticks) * tick,
        smoothed=smoothed, duty=duty_chosen, target=targets, dt=dt, tick=tick,
    )


def release_kalico(run, t_m109, target, limit=300.0):
    """When Kalico's M109 returns: polled every 1 s from t_m109 (wait_while), released as soon as the smoothed
    reading is within 1 K of the target (ControlMPC.check_busy). NaN if it doesn't within `limit` seconds."""
    tt, sm = run["t_tick"], run["smoothed"]
    for n in range(int(limit) + 1):
        poll = t_m109 + n
        i = np.searchsorted(tt, poll + 1e-9, side="right") - 1
        if i < 0:
            continue
        if abs(target - sm[i]) <= 1.0:
            return poll
    return float("nan")


def release_marlin(run, t_m109, target, residency=3.0, window=1.0, hyst=3.0, limit=300.0):
    """The kit's rule for Marlin's M109 (common.m109), on the plant-step series from t_m109."""
    t, y = run["t_plant"], run["sensor"]
    sel = (t >= t_m109) & (t < t_m109 + limit)
    r = None
    for tv, v in zip(t[sel], y[sel]):
        d = abs(target - v)
        if r is None:
            if d < window:
                r = tv
        elif d > hyst:
            r = tv
        if r is not None and tv - r >= residency:
            return tv
    return float("nan")


if __name__ == "__main__":
    fit = load_fit("p6_L3.0.npy")
    marlin_values = dict(C=16.0, R=0.2673, A=0.0654, D=5.5, M=2.0, K=0.05)
    stock_lumped = dict(C=16.95, R=0.2673, A=0.0654)
    # PETG start: soak at 120, then M104 S240 at t=210 and M109 S240 sent at the wiper 30 s later
    sched = [(0.5, 120.0), (210.0, 240.0)]
    for mode in ("marlin", "kalico"):
        for name, setting in (("D5.5 M2 K0.05", marlin_values), ("no lag", stock_lumped)):
            run = simulate(fit, setting, sched, 320.0, mode)
            rel = (release_marlin if mode == "marlin" else release_kalico)(run, 240.0, 240.0)
            after = run["t_plant"] >= 240.0
            print("%-6s %-14s wait at wiper %5.1f s  peak %+5.2f K"
                  % (mode, name, rel - 240.0, run["sensor"][after].max() - 240.0))
