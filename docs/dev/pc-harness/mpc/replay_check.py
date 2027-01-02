"""Replay a recorded cold-start run through kalico_loop and print the rms against the logged temperature.

Usage: replay_check.py <run> <t_end s> C R A D M K <time:target> ... [--room C] [--start C] [--generic-3950]
  e.g. CHECK-150:
    replay_check.py run1.csv 508 17 0.2673 0.0654 6 1 0.03 0:150 365.3:160 --room 20.3 --generic-3950
  G2 (T1; the times are when M104 S120 and M104 S240 were sent):
    replay_check.py 2026-12-27-mpc-g2.log 438.6 17 0.2673 0.0654 6 1 0.03 0.63:120 327.34:240 --room 12.3
--plants: fit files to run on instead of the kit's two, by path (refit.py's).
<run> is check150.py's csv (t_s, target_c, temp_c, power), heat.py's (t_s, phase, hotend_c, hotend_target,
hotend_duty, ...) or a test-data log trimmed from either (its first run is read). The run must start with a cold
hotend: the plant starts at one temperature throughout, by default the first logged one, and the room is taken to
be the same unless --room says otherwise. The logged temperature is Kalico's smoothed reading, compared with the
loop's smoothed reading at each tick.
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
    rows, columns = [], None
    with open(path) as f:
        for line in f:
            if line.startswith("t_s,"):
                if columns:
                    break
                names = line.strip().split(",")
                heat = "hotend_c" in names
                wanted = ("t_s", "hotend_target", "hotend_c", "hotend_duty") if heat else (
                    "t_s", "target_c", "temp_c", "power")
                columns = [names.index(name) for name in wanted]
            elif columns and line[:1].isdigit():
                cells = line.split(",")
                rows.append([float(cells[i]) for i in columns])
    return np.array(rows)


def replay(
    rows: np.ndarray, plant: str, setting: dict, schedule: list, t_end: float,
    room: float | None = None, start: float | None = None, generic_3950: bool = False, power: float = kl.P_HEATER,
    surroundings: float | None = None, noise: float = 0.2,
) -> tuple[np.ndarray, np.ndarray]:
    """(times, simulation minus log) over the logged samples up to t_end. start is on the log's scale;
    surroundings and noise are kalico_loop.simulate's."""
    rows = rows[rows[:, 0] <= t_end]
    read, unread = kl.generic_3950() if generic_3950 else (None, None)
    start = rows[0, 2] if start is None else start
    if unread:
        start = unread(start)
    run = kl.simulate(
        kl.load_fit(plant), setting, schedule, t_end, mode="kalico",
        room=start if room is None else room, start=start, read=read, power=power, surroundings=surroundings,
        noise=noise,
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
    ap.add_argument("--plants", nargs="+", default=PLANTS)
    a = ap.parse_intermixed_args()
    setting = dict(zip("CRADMK", a.setting))
    schedule = [tuple(map(float, item.split(":"))) for item in a.schedule]
    rows = load_run(a.run)
    for plant in a.plants:
        plant = os.path.abspath(plant) if os.path.exists(plant) else plant
        t, err = replay(rows, plant, setting, schedule, a.t_end, a.room, a.start, a.generic_3950)
        worst = np.abs(err).argmax()
        print(f"{plant}: max |err| {abs(err[worst]):.2f} K at t={t[worst]:.0f} s")
        for label, rms, mean in windows(t, err):
            print(f"   {label:>8} s: {rms:.2f} / {mean:+.2f}")


if __name__ == "__main__":
    main()
