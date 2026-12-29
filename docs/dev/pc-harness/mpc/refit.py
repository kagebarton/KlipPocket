"""Fit the kit's "p6" plant (mpc-tuning/plant.py) to logged runs (mpc-lag-plan.md decision 15), and write
<out>/fit_L<L>.npy in the kit's format [d, Ch, Cb, khb, A, tau, Cm, kbm, beta, gam, Ce, ke, e0, m0]. e0 and m0
are the environment and side-mass start temperatures of the Marlin steps1 log: the kit's validate.py reads them,
kalico_loop doesn't, and they are NaN without that log. The fit's parameters sit partly on their bounds, so they
describe the runs, not the hotend's parts. The file names keep it off the committed p7 plants.

The runs are Kalico's (heat.py's csv, or a test-data log trimmed from it), each with its room temperature and the
time to stop at (heaters off), and optionally Marlin logs from the kit (room 23). fits/p7_* came from:
  --marlin cold1.log steps1.log real_start.log real_petg_k05.log
  ../../test-data/2026-12-26-mpc-g1-repeat.log:14.6:399.2  ../../test-data/2026-12-27-mpc-g2.log:12.3:438.6
The kit's fit_plant.py never saw a soak at 120 C, and its plants miss a PETG start on both printers' logs.
The fit is open loop, on the logged power. A Kalico log's reading is Kalico's smoothed one, and its power lands
one tick after it is logged, so the model is treated the same way. Samples weigh 3 times as much for 90 s after
a target goes up. With both kinds of log, the two count equally: the garage logs are the shorter set and the
hotend as it is now, and at the same weight per sample both replays miss T1's 0.6 K. A run that starts warm gets
its own environment and side-mass start temperatures. The fit has local minima, so each delay is fitted from
several starting points and the lowest cost kept.

Usage: refit.py --out DIR [--delays 2 3] [--marlin LOG ...] RUN:ROOM:T_END ...     (needs the kit: setup.sh)
"""
import argparse
import multiprocessing
import os
import sys

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")  # one fit per process; BLAS threads only get in the way

import numpy as np  # noqa: E402
from scipy.optimize import least_squares  # noqa: E402
from scipy.signal import lfilter  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kalico_loop as kl  # noqa: E402
import replay_check  # noqa: E402

sys.path.insert(0, kl.KIT)
import common  # noqa: E402
from plant import simj  # noqa: E402

MARLIN_ROOM = 23.0
PWM_DELAY = kl.MODES["kalico"]["pwm_delay"]
WARM = 10.0  # K over the room: the run didn't start cold
# Ch, Cb, khb, A, tau, Cm, kbm, beta, gam, Ce, ke: fit_plant.py's bounds and starting points
LOW = [0.2, 1, 0.05, 0.03, 0.3, 0.2, 0.0, -0.5, -0.5, 1, 0.01]
HIGH = [25, 30, 20, 0.5, 15, 40, 5, 0.8, 1.5, 2000, 5]
STARTS = (
    [3, 12, 1, 0.1, 4, 5, 0.3, 0, 0, 100, 0.2],
    [2.5, 1, 0.1, 0.1, 2.5, 8, 0.11, -0.04, -0.2, 300, 0.1],
    [0.5, 14, 5, 0.1, 4, 2, 0.03, 0, 0, 50, 0.3],
    [6, 2, 0.4, 0.08, 3, 3, 0.04, 0, 0, 500, 0.1],
)
START_E0_M0 = (40.0, 60.0)
RANDOM_STARTS = 8  # beside STARTS, drawn around the first with a fixed seed


def make_set(name, t, temp, target, duty, room, delay=0.0, smoothed=False):
    """One run on the plant grid. duty lands `delay` s after its logged time."""
    grid = np.arange(0.0, t[-1], common.DT)

    def held(values, at):
        return values[np.clip(np.searchsorted(t, at, side="right") - 1, 0, None)]

    u = np.where(grid - delay >= t[0], held(duty, grid - delay), 0.0)
    aim = held(target, grid)
    weight = np.where(grid > 3.0, 1.0, 0.0)
    for i in np.nonzero(np.diff(aim, prepend=0.0) > 0)[0]:
        weight[i:i + int(90 / common.DT)] = 3.0
    return dict(
        name=name, u=u, temp=np.interp(grid, t, temp), weight=weight, room=room, start=temp[0],
        warm=temp[0] > room + WARM, smoothed=smoothed,
    )


def load_sets(marlin: list[str], runs: list[tuple[str, float, float]], power: float = common.P) -> list[dict]:
    """The Marlin logs and then the Kalico runs (path, room, stop time). With both kinds, the Kalico runs' weights
    are scaled so that both printers' logs add the same to the cost. power: the heater_power the Kalico runs were
    recorded with, W; the kit's plant has 53 W built in, so their duty is scaled to it."""
    sets = []
    for name in marlin:
        a = common.load(name)
        sets.append(make_set(name, a[:, 0], a[:, 1], a[:, 2], a[:, 3] / 127.0, MARLIN_ROOM))
    for path, room, t_end in runs:
        rows = replay_check.load_run(path)
        rows = rows[rows[:, 0] <= t_end]
        name = os.path.basename(path)
        duty = rows[:, 3] * power / common.P
        sets.append(make_set(name, rows[:, 0], rows[:, 2], rows[:, 1], duty, room, PWM_DELAY, smoothed=True))
    if not (marlin and runs):
        return sets

    def power(kalico):
        return sum((run["weight"] ** 2).sum() for run in sets if run["smoothed"] == kalico)

    scale = np.sqrt(power(False) / power(True))
    for run in sets:
        if run["smoothed"]:
            run["weight"] = run["weight"] * scale
    return sets


def model(run, d, pp, e0, m0):
    y = simj(d, pp, run["u"], run["start"], run["room"], e0, m0)
    if run["smoothed"]:
        a = common.DT  # Heater's smoothing over 1 s, per step
        y = lfilter([a], [1.0, a - 1.0], y, zi=[(1.0 - a) * run["start"]])[0]
    return y


def start_temps(x, sets) -> list[tuple[float, float]]:
    """(e0, m0) for each run: fitted for a warm one, its start temperature for a cold one."""
    extra = iter(x[11:])
    return [(next(extra), next(extra)) if run["warm"] else (run["start"], run["start"]) for run in sets]


def residuals(x, d, sets):
    pp = x[:11]
    out = []
    for run, (e0, m0) in zip(sets, start_temps(x, sets)):
        out.append(run["weight"] * (model(run, d, pp, e0, m0) - run["temp"]))
    return np.concatenate(out)


def starting_points(n_warm: int, low: np.ndarray, high: np.ndarray) -> list[np.ndarray]:
    extra = list(START_E0_M0) * n_warm
    points = [np.array(p + extra, float) for p in STARTS]
    rng = np.random.default_rng(0)
    for _ in range(RANDOM_STARTS):
        x = points[0] * np.exp(rng.uniform(-1.2, 1.2, len(points[0])))
        x[7:9] = rng.uniform(-0.2, 0.4, 2)  # beta and gam can be negative: not scaled
        points.append(np.clip(x, low + 1e-6, high - 1e-6))
    return points


def solve(job):
    d, x0, low, high, sets = job
    r = least_squares(residuals, x0, bounds=(low, high), args=(d, sets), x_scale="jac")
    return r.cost, r.x


def fit(delay_s, sets, pool):
    d = int(round(delay_s / common.DT))
    n_warm = sum(run["warm"] for run in sets)
    low = np.array(LOW + [10.0, 10.0] * n_warm, float)
    high = np.array(HIGH + [150.0, 250.0] * n_warm, float)
    jobs = [(d, x0, low, high, sets) for x0 in starting_points(n_warm, low, high)]
    _, x = min(pool.map(solve, jobs, chunksize=1), key=lambda r: r[0])
    return d, x


def save(path, d: int, x: np.ndarray, sets: list[dict]) -> None:
    """A fit as the kit's file; see the module docstring for the layout."""
    steps1 = next((t for run, t in zip(sets, start_temps(x, sets)) if run["name"] == "steps1.log"), (np.nan, np.nan))
    np.save(path, np.concatenate([[d], x[:11], steps1]))


def parse_run(text: str) -> tuple[str, float, float]:
    path, room, t_end = text.rsplit(":", 2)
    return path, float(room), float(t_end)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("runs", nargs="+", type=parse_run, metavar="RUN:ROOM:T_END")
    ap.add_argument("--out", required=True, help="folder for the fit_L<L>.npy files")
    ap.add_argument("--marlin", nargs="+", default=[], metavar="LOG", help="logs in the kit to fit as well")
    ap.add_argument("--delays", nargs="+", type=float, default=[2.0, 3.0], help="pure heater delays to fit, s")
    a = ap.parse_intermixed_args()
    sets = load_sets(a.marlin, a.runs)
    os.makedirs(a.out, exist_ok=True)
    with multiprocessing.Pool() as pool:
        for delay_s in a.delays:
            d, x = fit(delay_s, sets, pool)
            err = residuals(x, d, sets)
            print(f"L {delay_s:.1f} wrms {np.sqrt(np.mean(err**2)):.3f}", " ".join(f"{v:.4g}" for v in x[:11]))
            at = 0
            for run in sets:
                part = err[at:at + len(run["u"])] / np.where(run["weight"] > 0, run["weight"], 1.0)
                at += len(run["u"])
                print(f"   {run['name']}: open loop rms {np.sqrt(np.mean(part**2)):.2f} mean {part.mean():+.2f}")
            save(os.path.join(a.out, f"fit_L{delay_s:.1f}.npy"), d, x, sets)


if __name__ == "__main__":
    main()
