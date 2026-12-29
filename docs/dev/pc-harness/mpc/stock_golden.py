"""Tick-by-tick record of what stock ControlMPC outputs on a fixed scenario.

`python stock_golden.py --write` captures it from whatever control_mpc.py is in the tree: run it ONLY on a
tree whose control_mpc.py is stock Kalico (before the lag hooks, or after a deliberate vendor merge where
upstream changed the model). test_mpc_lag.py compares the current controller, with D, M and K at 0, against
the file, bit for bit.
"""
import json
import os
import random
import sys

import mpc_stub

GOLDEN = os.path.join(mpc_stub.REPO, "docs", "dev", "test-data", "mpc-stock-golden.json")


def scenario(module, profile_over=None, n=1600):
    """Drive a ControlMPC with a toy plant (not the model's own parameters) on irregular ticks. Returns one
    row per tick: time, power, duty, block, sensor, ambient."""
    rng = random.Random(1234)
    control, heater = mpc_stub.make_control(module, **(profile_over or {}))
    # plant: heater block, a lagged sensor
    block, sensor = 25.0, 25.0
    t = 100.0
    rows = []
    for i in range(n):
        dt = 0.3 + 0.02 * (rng.random() - 0.5)
        if i == 500:
            dt = 1.7  # a gap longer than 1 s: temperature_update counts it as 0.1 s
        t += dt
        # plant over dt with the duty from the last tick
        p = heater.last_pwm_value * 53.0
        block += (p - 0.27 * (block - 25.0)) * dt / 15.0
        sensor += (block - sensor) * 0.06 * dt
        target = 0.0 if i < 20 else 150.0 if i < 800 else 170.0 if i < 1200 else 0.0
        heater.target = target
        control.temperature_update(t, sensor + 0.05 * (rng.random() - 0.5), target)
        rows.append(
            (t, control.last_power, heater.last_pwm_value, control.state_block_temp,
             control.state_sensor_temp, control.state_ambient_temp)
        )
    return rows


if __name__ == "__main__":
    if sys.argv[1:] != ["--write"]:
        sys.exit(__doc__)
    rows = scenario(mpc_stub.load_extras())
    with open(GOLDEN, "w") as f:
        json.dump(rows, f)
    print("wrote", len(rows), "ticks to", GOLDEN)
