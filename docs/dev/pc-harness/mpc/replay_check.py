"""Replay a recorded cold-start run through kalico_loop and print the rms against the logged temperature.

Usage: replay_check.py <run> <t_end s> C R A D M K <time:target> ... [--room C] [--start C] [--generic-3950]
  e.g. CHECK-150:
    replay_check.py run1.csv 508 17 0.2673 0.0654 6 1 0.03 0:150 365.3:160 --room 20.3 --generic-3950
<run> is check150.py's csv (t_s, target_c, temp_c, power) or the test-data log trimmed from it (its first run is
read). The run must start with a cold hotend: the plant starts at one temperature throughout, by default the
first logged one, and the room is taken to be the same unless --room says otherwise. The logged temperature is
Kalico's smoothed reading, compared with the loop's smoothed reading at each tick.
--generic-3950: the run was recorded on `sensor_type: Generic 3950` (CHECK-150), while the plant fits are on
beta 3950. The plant is then read through the Generic 3950 curve, so the controller sees what it saw on the day;
targets and errors stay on the log's scale.
Each window prints rms / mean of simulation minus log, in K.
"""
import argparse
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kalico_loop as kl  # noqa: E402

PLANTS = ("p6_L3.0.npy", "p6_L2.0.npy")
SPLITS = (65.0, 125.0, 365.0)  # heat-up, the knee, the hold, then whatever follows (CHECK-150's 160 step)


def load_run(path: str) -> np.ndarray:
    """Rows of (t_s, target_c, temp_c, power): everything under the first header, up to a second one."""
    rows, headers = [], 0
    with open(path) as f:
        for line in f:
            if line.startswith("t_s,"):
                headers += 1
            elif headers == 1 and line[:1].isdigit():
                rows.append([float(x) for x in line.split(",")])
    return np.array(rows)


def replay(
    rows: np.ndarray, plant: str, setting: dict, schedule: list, t_end: float,
    room: float | None = None, start: float | None = None, generic_3950: bool = False,
) -> tuple[np.ndarray, np.ndarray]:
    """(times, simulation minus log) over the logged samples up to t_end. start is on the log's scale."""
    rows = rows[rows[:, 0] <= t_end]
    read, unread = kl.generic_3950() if generic_3950 else (None, None)
    start = rows[0, 2] if start is None else start
    if unread:
        start = unread(start)
    run = kl.simulate(
        kl.load_fit(plant), setting, schedule, t_end, mode="kalico",
        room=start if room is None else room, start=start, read=read,
    )
    return rows[:, 0], np.interp(rows[:, 0], run["t_tick"], run["smoothed"]) - rows[:, 2]


def windows(t: np.ndarray, err: np.ndarray) -> list[tuple[str, float, float]]:
    """(label, rms, mean) for the whole run and for each window that has samples."""
    edges = [0.0, *SPLITS, float("inf")]
    spans = [("all", err)]
    for lo, hi in zip(edges, edges[1:]):
        label = f"{lo:.0f}-{hi if hi < float('inf') else t[-1]:.0f}"
        spans.append((label, err[(t >= lo) & (t < hi)]))
    return [(label, float(np.sqrt(np.mean(e**2))), float(e.mean())) for label, e in spans if len(e)]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run")
    ap.add_argument("t_end", type=float)
    ap.add_argument("setting", type=float, nargs=6, metavar=("C", "R", "A", "D", "M", "K"))
    ap.add_argument("schedule", nargs="+", metavar="time:target")
    ap.add_argument("--room", type=float, help="default: the start temperature")
    ap.add_argument("--start", type=float, help="hotend at t = 0, on the log's scale; default: the first logged")
    ap.add_argument("--generic-3950", action="store_true", help="the run was recorded on Generic 3950")
    a = ap.parse_intermixed_args()
    setting = dict(zip("CRADMK", a.setting))
    schedule = [tuple(map(float, item.split(":"))) for item in a.schedule]
    rows = load_run(a.run)
    for plant in PLANTS:
        t, err = replay(rows, plant, setting, schedule, a.t_end, a.room, a.start, a.generic_3950)
        worst = np.abs(err).argmax()
        print(f"{plant}: max |err| {abs(err[worst]):.2f} K at t={t[worst]:.0f} s")
        for label, rms, mean in windows(t, err):
            print(f"   {label:>8} s: {rms:.2f} / {mean:+.2f}")


if __name__ == "__main__":
    main()
