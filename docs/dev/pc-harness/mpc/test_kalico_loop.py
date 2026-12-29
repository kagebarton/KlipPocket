"""Tests for kalico_loop.py (mpc-lag-plan.md section 3.2). They need the kit: run setup.sh first.

    .local/mpc/venv/bin/python -m pytest docs/dev/pc-harness/mpc/test_kalico_loop.py -q
"""
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kalico_loop as kl  # noqa: E402
import mpc_stub  # noqa: E402
import replay_check  # noqa: E402

pytestmark = pytest.mark.skipif(not os.path.isdir(kl.KIT), reason="run setup.sh to fetch the kit")


@pytest.fixture(scope="module")
def kit():
    sys.path.insert(0, kl.KIT)
    import closedloop
    import plant

    return closedloop, plant


def test_plant_steps_like_the_kits(kit):
    """Heater duty 1, then 0.4, then 0, at the kit's 0.08 s: the sensor equals plant.simj, which records it one
    step later (after the step, where the closed loop records it before)."""
    _, plant = kit
    for name in ("p6_L3.0.npy", "p6_L2.0.npy"):
        delay, pp, _, _ = kl.load_fit(name)
        n = 3750
        t = np.arange(n) * 0.08
        u = np.where(t < 100, 1.0, np.where(t < 200, 0.4, 0.0))
        ref = plant.simj(delay, pp, u, 23.0, 23.0, 23.0, 23.0)
        state, ring, pos, out = np.full(5, 23.0), np.zeros(delay + 1), 0, np.empty(1)
        mine = np.empty(n)
        for i in range(n):
            pos = kl.advance(state, pp, ring, pos, u[i], 1, 0.08, delay, 23.0, out)
            mine[i] = out[0]
        assert np.abs(mine[1:] - ref[:-1]).max() < 1e-9


def test_marlin_mode_follows_the_kits_closed_loop(kit):
    """The real ControlMPC on Marlin's terms against the kit's closedloop.run (an exact port of Marlin's), on
    the PETG start with the Marlin values and no noise. The two controllers differ in small ways (Kalico's
    ambient estimator, no PWM rounding), so this is a tolerance, not equality."""
    closedloop, _ = kit
    delay, pp, e0, m0 = kl.load_fit("p6_L3.0.npy")
    sched = [(0.5, 120.0), (210.0, 240.0)]
    setting = dict(C=16.0, R=0.2673, A=0.0654, D=5.5, M=2.0, K=0.05)
    mine = kl.simulate((delay, pp, e0, m0), setting, sched, 330.0, "marlin", noise=0.0)
    t = np.arange(int(330 / 0.08)) * 0.08
    targets = np.array([kl.schedule_value(sched, x) for x in t])
    ctl = np.array([16.0, 0.2673, 0.0654, 5.5, 0.25, 1.0, 1.0])
    ref, _ = closedloop.run(pp, delay, ctl, targets, 23.0, 23.0, 1, 0.0, 23.0, 23.0, np.full(len(t), -1.0), 2.0, 0.05)
    n = min(len(ref), len(mine["sensor"]))
    diff = mine["sensor"][:n] - ref[:n]
    assert np.sqrt(np.mean(diff**2)) < 0.5
    assert np.abs(diff).max() < 2.0
    # and the headline the kit reads off it: the wait at the wiper and the peak
    assert kl.release_marlin(mine, 240.0, 240.0) - 240.0 == pytest.approx(26.6, abs=1.0)
    assert mine["sensor"][t >= 240].max() - 240.0 == pytest.approx(0.8, abs=0.4)


def test_pwm_lands_one_tick_later_and_small_changes_are_held():
    mc, heaters = kl.modules()
    h = kl.SimHeater(heaters, 23.0, pwm_delay=0.3, min_pwm_change=0.05)
    h.target_temp = 100.0
    h.set_pwm(1000.0, 0.5)
    assert h.mcu_pwm.calls == [(pytest.approx(1000.3), 0.5)]
    h.set_pwm(1000.3, 0.52)  # under 5% of full power, inside the cycle: held
    assert len(h.mcu_pwm.calls) == 1 and h.last_pwm_value == 0.5
    h.set_pwm(1000.6, 0.6)  # 10%: goes out
    assert h.mcu_pwm.calls[-1] == (pytest.approx(1000.9), 0.6)
    h.target_temp = 0.0  # target off forces 0
    h.set_pwm(1000.9, 0.6)
    assert h.mcu_pwm.calls[-1][1] == 0.0


def test_every_tick_is_simulated_when_the_run_ends_between_steps():
    """438.6 s is a tick time past the last 0.08 s plant step: it must not be left as an unwritten slot."""
    run = kl.simulate(kl.load_fit("p6_L2.0.npy"), dict(C=16.0, R=0.2673, A=0.0654), [(0.0, 150.0)], 438.6)
    assert run["t_tick"][-1] <= run["t_plant"][-1]
    assert np.all((run["smoothed"] > 0) & (run["smoothed"] < 300))


def test_release_rule_of_kalico_m109():
    tick = 0.3
    t = np.arange(0, 100, tick)
    # smoothed reading rises 2 K/s from 200 and sits at 240
    sm = np.minimum(200 + 2 * t, 240.0)
    run = dict(t_tick=t, smoothed=sm)
    # M109 sent at t=5 (210 C): the 1 s polls are at 5, 6, 7, ...; within 1 K of 240 from 199.5/2... t >= 19.5
    assert kl.release_kalico(run, 5.0, 240.0) == 20.0
    # a dip after the release doesn't matter, and a target never reached gives NaN
    assert np.isnan(kl.release_kalico(run, 5.0, 300.0))


def test_release_rule_of_marlin_m109():
    t = np.arange(0, 100, 0.08)
    y = np.minimum(200 + 2 * t, 240.0)
    run = dict(t_plant=t, sensor=y)
    # within 1 K (d < 1) from t = 19.5; residency 3 s -> release at about 22.5
    assert kl.release_marlin(run, 5.0, 240.0) == pytest.approx(22.5, abs=0.2)
    # leaving the 3 K hysteresis band restarts the timer
    y2 = y.copy()
    y2[(t > 21) & (t < 21.5)] = 230.0
    assert kl.release_marlin(dict(t_plant=t, sensor=y2), 5.0, 240.0) > 24.0


def test_no_lag_kalico_mode_is_stock_controller():
    """With D = M = 0 the real ControlMPC runs as stock: the duty it asks for is the same with the lag options
    absent and with them zero."""
    fit = kl.load_fit("p6_L3.0.npy")
    base = dict(C=16.0, R=0.2673, A=0.0654)
    a = kl.simulate(fit, base, [(1.0, 150.0)], 120.0, "kalico", noise=0.0)
    b = kl.simulate(fit, dict(base, D=0.0, M=0.0, K=0.0), [(1.0, 150.0)], 120.0, "kalico", noise=0.0)
    assert np.array_equal(a["sensor"], b["sensor"])


CHECK150_LOG = os.path.join(mpc_stub.REPO, "docs", "dev", "test-data", "2026-12-21-mpc-150.log")
# mpc-lag-log.md, "CHECK-150 analysis", replay by window: (rms, mean) for all, 0-65, 65-125, 125-365, 365-end.
# `start` is what the analysis used, on the log's scale: its Generic 3950 rows began the plant at 20.3 C.
CHECK150_TABLE = [
    ("p6_L3.0.npy", False, 20.3, [(0.71, -0.21), (0.80, -0.45), (1.69, -1.51), (0.21, 0.02), (0.49, 0.08)]),
    ("p6_L2.0.npy", False, 20.3, [(0.77, -0.25), (0.97, -0.64), (1.78, -1.60), (0.21, 0.00), (0.48, 0.08)]),
    ("p6_L3.0.npy", True, 20.049, [(1.02, -0.42), (1.67, -1.19), (2.31, -2.06), (0.23, -0.04), (0.29, -0.02)]),
    ("p6_L2.0.npy", True, 20.049, [(1.02, -0.43), (1.74, -1.34), (2.25, -2.13), (0.21, -0.01), (0.27, 0.00)]),
]


@pytest.mark.parametrize("plant, generic, start, expected", CHECK150_TABLE)
def test_replay_reproduces_the_check150_analysis(plant, generic, start, expected):
    """The committed log keeps every 4th sample of the run the table was made from, hence the tolerance."""
    rows = replay_check.load_run(CHECK150_LOG)
    assert rows[0, 0] == 0.0 and np.all(np.diff(rows[:, 0]) > 0)  # the first run only
    setting = dict(C=17.0, R=0.2673, A=0.0654, D=6.0, M=1.0, K=0.03)
    t, err = replay_check.replay(
        rows, plant, setting, [(0.0, 150.0), (365.3, 160.0)], 508.0, room=20.3, start=start, generic_3950=generic
    )
    got = [(rms, mean) for _, rms, mean in replay_check.windows(t, err)]
    assert np.array(got) == pytest.approx(np.array(expected), abs=0.03)


GATE1_RUNS = [  # test-data file, t_end, room, schedule (when the targets were sent)
    ("2026-12-26-mpc-g1-repeat.log", 399.2, 14.6, [(0.21, 240.0)]),
    ("2026-12-27-mpc-g2.log", 438.6, 12.3, [(0.63, 120.0), (327.34, 240.0)]),
]


@pytest.mark.parametrize("plant", ["p7_L2.0.npy", "p7_L3.0.npy"])
@pytest.mark.parametrize("name, t_end, room, schedule", GATE1_RUNS)
def test_refitted_plants_replay_gate1_within_t1s_limit(plant, name, t_end, room, schedule):
    """T1 (mpc-lag-plan.md section 4): GATE 1's garage logs, at the seed settings, at most 0.6 K rms."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fits", plant)
    assert gate1_rms(path, name, t_end, room, schedule) <= 0.6


def gate1_rms(plant, name, t_end, room, schedule):
    """Closed-loop rms of a plant file against one of GATE1_RUNS, at the seed settings."""
    rows = replay_check.load_run(os.path.join(mpc_stub.REPO, "docs", "dev", "test-data", name))
    setting = dict(C=17.0, R=0.2673, A=0.0654, D=6.0, M=1.0, K=0.03)
    _, err = replay_check.replay(rows, plant, setting, schedule, t_end, room=room)
    return np.sqrt(np.mean(err**2))


def test_generic_3950_reading_of_the_beta_3950_plant():
    read, unread = kl.generic_3950()
    assert read(25.0) == pytest.approx(25.0, abs=0.01)  # both curves are 100k at 25 C
    assert read(155.5) == pytest.approx(150.0, abs=0.1)
    assert read(264.5) == pytest.approx(240.0, abs=0.1)
    assert unread(read(200.0)) == pytest.approx(200.0, abs=1e-6)
