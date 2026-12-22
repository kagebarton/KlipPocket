"""Replay a recorded cold-start run through kalico_loop and print the rms against the logged temperature.

Usage: replay_check.py <run.csv> <t_end s> <setting C R A D M K> <target at time, ...>
  e.g. replay_check.py check150.csv 508 17 0.2673 0.0654 6 1 0.03 0:150 365.3:160
Set T_AMBIENT=<C> for another room temperature. The csv is check150.py's (t_s, target_c, temp_c, power). The simulation starts at room temperature (kalico_loop's
T_AMBIENT), like the recorded run did, so the run must start with a cold hotend. The logged temperature is
Kalico's smoothed reading, compared with the loop's smoothed reading at each tick.
"""
import csv
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kalico_loop as kl  # noqa: E402

kl.T_AMBIENT = float(os.environ.get("T_AMBIENT", kl.T_AMBIENT))  # the room, if it was not the kit's 23 C

PLANTS = ("p6_L3.0.npy", "p6_L2.0.npy")


def main() -> None:
    path, t_end = sys.argv[1], float(sys.argv[2])
    c, r, a, d, m, k = map(float, sys.argv[3:9])
    schedule = [tuple(map(float, item.split(":"))) for item in sys.argv[9:]]
    schedule = [(when, target) for when, target in schedule]
    rows = np.array([[float(x) for x in row] for row in list(csv.reader(open(path)))[1:]])
    rows = rows[rows[:, 0] <= t_end]
    for name in PLANTS:
        run = kl.simulate(kl.load_fit(name), dict(C=c, R=r, A=a, D=d, M=m, K=k), schedule, t_end, mode="kalico")
        sim = np.interp(rows[:, 0], run["t_tick"], run["smoothed"])
        err = sim - rows[:, 2]
        print(f"{name}: rms {np.sqrt(np.mean(err ** 2)):.2f} K, max |err| {np.abs(err).max():.2f} K at t={rows[np.abs(err).argmax(), 0]:.0f} s")
        for lo, hi in ((0, 65), (65, 365), (365, 410), (410, t_end)):
            sel = (rows[:, 0] >= lo) & (rows[:, 0] < hi)
            if sel.any():
                print(f"   {lo:>4}-{hi:<4.0f} s: rms {np.sqrt(np.mean(err[sel] ** 2)):.2f} K, mean {err[sel].mean():+.2f} K")


main()
