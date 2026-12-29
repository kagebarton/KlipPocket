"""`tune.py log` drives its recorded runs with what MPC_CALIBRATE found, R lowered by tune.SLOWED_R. This puts
Kalico's own calibration maths on a simulated 200 C heat-up of the p7 plants, then replays both kinds of run
on the result. They need the kit: run setup.sh first.

    .local/mpc/venv/bin/python -m pytest docs/dev/pc-harness/mpc/test_slowed_values.py -q -s
"""
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kalico_loop as kl  # noqa: E402
import rank  # noqa: E402
import tune  # noqa: E402

pytestmark = pytest.mark.skipif(not os.path.isdir(kl.KIT), reason="run setup.sh to fetch the kit")

ROOM = 12.3  # the garage
TICK = 0.3  # s, the sensor report time
LIMIT_K = 3.0  # over either target; the run aborts at 5


def heat_up(fit, noise, seed):
    """(time, reading) as MPC_CALIBRATE logs it: full power from cold until the smoothed reading reaches 200."""
    delay, pp, _, _ = fit
    state, ring, pos, out = np.full(5, ROOM), np.zeros(delay + 1), 0, np.empty(1)
    rng = np.random.default_rng(seed)
    samples, smoothed, ticks, step = [], ROOM, 0, 0
    while smoothed < 200.0:
        t = step * kl.KIT_DT
        if ticks * TICK <= t + 1e-9:
            reading = state[3] + noise * rng.standard_normal()
            smoothed += (reading - smoothed) * TICK
            samples.append((kl.T_BASE + t, reading))
            ticks += 1
        pos = kl.advance(state, pp, ring, pos, 1.0 if t >= TICK else 0.0, 1, kl.KIT_DT, delay, ROOM, out)
        step += 1
    return samples


def hold_loss(fit):
    """A, as the calibration's second pass measures it: the power that holds 215."""
    setting = rank.setting_of(17, 1, 0.03, 6, 0.2673)
    run = kl.simulate(fit, setting, [(0.0, 215.0)], 300.0, room=ROOM)
    return kl.P_HEATER * run["duty"][run["t_tick"] > 240.0].mean() / (215.0 - ROOM)


def calibrate(fit, noise, seed):
    mpc, _ = kl.modules()
    first = mpc.MpcCalibrate.__new__(mpc.MpcCalibrate).process_first_pass(
        heat_up(fit, noise, seed), kl.P_HEATER, ROOM, 100.0, False
    )
    return first["block_heat_capacity"], first["sensor_responsiveness"]


def overshoots(fit, setting, seed):
    """(over 240 in a cold start, over 120 in the soak, over 240 in the PETG start), K."""
    cold = kl.simulate(fit, setting, [(0.0, 240.0)], 250.0, seed=seed, room=ROOM)
    petg = kl.simulate(fit, setting, [(0.5, 120.0), (327.0, 240.0)], 460.0, seed=seed, room=ROOM)
    soak = petg["sensor"][petg["t_plant"] < 327.0]
    return cold["sensor"].max() - 240.0, soak.max() - 120.0, petg["sensor"].max() - 240.0


@pytest.mark.parametrize("plant", rank.PLANTS)
def test_the_slowed_calibration_values_stay_under_the_limit(plant):
    fit = rank.load_plant(plant)
    A = hold_loss(fit)
    worst = np.zeros(3)
    for noise in (0.0, 0.05, 0.1, 0.2):
        for seed in (1, 2, 3):
            C, R = calibrate(fit, noise, seed)
            over = overshoots(fit, dict(C=C, R=R * tune.SLOWED_R, A=A), seed)
            worst = np.maximum(worst, over)
    print(f"\n{plant}: A {A:.4f}; worst over 240 cold {worst[0]:+.2f} K, over 120 {worst[1]:+.2f} K,"
          f" over 240 PETG {worst[2]:+.2f} K")
    assert worst.max() < LIMIT_K
