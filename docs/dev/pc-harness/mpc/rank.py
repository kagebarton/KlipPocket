"""Rank MPC settings in kalico_loop (mpc-lag-plan.md section 3.2), on two fitted plants (by default p7_L3.0 and
p7_L2.0 in fits/, see refit.py), taking the worse of the two for each setting.

Scenarios (the kit's sweep.py, plus the PETG start):
  sweep: cold start to 240 at t=2 s, 240 -> 220 at 400 s, 220 -> 240 at 550 s
  petg:  soak at 120 C from t=0.5 s, M104 S240 at --soak (210 s), M109 S240 sent at the wiper --approach (30 s)
         later. The defaults are Marlin's start; G2 on Kalico was --soak 327 --approach 45.4 --room 12.3.
Metrics, in seconds and kelvin:
  cold_rel, cold_max   M109 release after the nozzle passes 200 C, and the peak over 240 until 380 s
  up_rel, up_max       the 220 -> 240 step: release from the M109 at 550 s, and the peak over 240 until 700 s
  down_under           the 240 -> 220 step: how far it dips under 220
  petg_wait, petg_peak at the wiper: M109 sent to its release, and the peak over 240 from M104 S240 to
                       release + 45 s (the Marlin run: wait 27.0 s, peak +1.5 K on the printer)
  petg_total           M104 S240 to that release: what the print waits for, whatever the approach takes
The release is Kalico's rule in --mode kalico (a poll every 1 s, smoothed reading within 1 K), and the kit's
(3 s residency, 1 K window, 3 K hysteresis) in --mode marlin.

Caps, the Marlin margins (decision 13): cold_max <= 1.5, up_max <= 1.0, down_under <= 1.0, and in kalico mode
petg_peak <= 1.0. The simulator reads overshoot 0.6-1.3 K low, so these leave room for the real 2 K cap.
Ranked by cold_rel + 0.2 * up_rel (the kit's key) in marlin mode, and petg_total + 0.2 * up_rel in kalico mode.

Usage:
  rank.py --mode marlin|kalico [--grid kit|near] [--top 30] [--jobs 10] [--out FILE.json]
  rank.py --mode kalico --one C M K D [R]
  Either with any of: --plants FIT FIT, --room C, --soak S, --approach S, --ambient A, --centre C R
"""
import argparse
import functools
import itertools
import json
import multiprocessing
import os
import sys
from dataclasses import dataclass

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kalico_loop as kl  # noqa: E402

FITS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fits")
PLANTS = ("p7_L3.0.npy", "p7_L2.0.npy")
SWEEP = [(2.0, 240.0), (400.0, 220.0), (550.0, 240.0)]
A_MEASURED = 0.0654  # the Marlin A (ambient transfer), unchanged by the lag
CENTRE = (16.0, 0.2673)  # C and R the near grid is built around: Marlin's
NEAR_R_UP = 0.35 / 0.2673  # the near grid's second R, over the centre's
NEAR_D = (4.0, 4.5, 5.0, 5.5, 6.0, 6.5)
NEAR_M = (1, 2, 3)
NEAR_K = (0.03, 0.05, 0.07, 0.1)
NAMES = ["cold_rel", "cold_max", "up_rel", "up_max", "down_under", "petg_wait", "petg_peak", "petg_total"]
CAPS = dict(cold_max=1.5, up_max=1.0, down_under=1.0)
PETG_CAP = 1.0


@dataclass(frozen=True)
class Scenario:
    """What a setting is judged in: the plants (files in fits/, or absolute paths), the room, the timing of the
    PETG start, the seed of the sensor noise and the heater's power."""

    plants: tuple[str, ...] = PLANTS
    room: float = kl.T_AMBIENT
    soak: float = 210.0  # s, when M104 S240 is sent: the hotend has been heading for 120 C until then
    approach: float = 30.0  # s, from M104 S240 to the head at the wiper, where M109 is sent
    seed: int = 1
    power: float = kl.P_HEATER  # W


@functools.cache
def load_plant(name):
    return kl.load_fit(os.path.join(FITS, name))


def metrics_one(fit, setting, mode, scenario):
    release = kl.release_marlin if mode == "marlin" else kl.release_kalico

    def simulate(schedule, tmax):
        return kl.simulate(
            fit, setting, schedule, tmax, mode, seed=scenario.seed, room=scenario.room, power=scenario.power
        )

    sw = simulate(SWEEP, 700.0)
    t, y = sw["t_plant"], sw["sensor"]
    c = t[np.argmax(y >= 200.0)]
    w = (t >= c) & (t < 380.0)
    up = (t >= 550.0) & (t < 700.0)
    dn = (t >= 400.0) & (t < 550.0)
    if mode == "marlin":
        cold_rel = release(sw, c, 240.0) - c
        up_rel = release(sw, 550.0, 240.0) - 550.0
    else:
        cold_rel = release(sw, 2.0, 240.0) - c
        up_rel = release(sw, 550.0, 240.0) - 550.0
    wiper = scenario.soak + scenario.approach
    tmax = wiper + 90.0
    pg = simulate([(0.5, 120.0), (scenario.soak, 240.0)], tmax)
    rel = release(pg, wiper, 240.0)
    tp, yp = pg["t_plant"], pg["sensor"]
    end = rel + 45.0 if rel == rel else tmax
    petg_peak = yp[(tp >= scenario.soak) & (tp < end)].max() - 240.0
    return np.array([
        cold_rel, y[w].max() - 240.0, up_rel, y[up].max() - 240.0, 220.0 - y[dn].min(),
        rel - wiper, petg_peak, rel - scenario.soak,
    ])


def evaluate(setting, mode, scenario=Scenario()):
    """Worst of the plants, per metric (a release that never comes is NaN and counts as the worst)."""
    ms = np.array([metrics_one(load_plant(name), setting, mode, scenario) for name in scenario.plants])
    worst = np.where(np.isnan(ms).any(axis=0), np.nan, ms.max(axis=0))
    return worst


def passes(v, mode):
    if np.isnan(v[[0, 2, 5]]).any():
        return False
    if v[1] > CAPS["cold_max"] or v[3] > CAPS["up_max"] or v[4] > CAPS["down_under"]:
        return False
    return mode == "marlin" or v[6] <= PETG_CAP


def key(v, mode):
    return v[0] + 0.2 * v[2] if mode == "marlin" else v[7] + 0.2 * v[2]


def setting_of(C, M, K, D, R, A=A_MEASURED):
    return dict(C=C, M=M, K=K, D=D, R=R, A=A)


def _work(args):
    setting, mode, scenario = args
    return setting, evaluate(setting, mode, scenario)


def grid(name, centre=CENTRE, A=A_MEASURED, Ds=NEAR_D, Ms=NEAR_M, Ks=NEAR_K):
    """The settings to try. centre (C, R) and the D, M and K values move the near grid only."""
    if name == "kit":  # the kit's sweep.py grid
        Cs, Ds, Rs = (13, 14, 15, 16, 17, 18, 19), (3, 3.5, 4, 4.5, 5, 5.5, 6, 7), (0.2673, 0.35, 0.45)
        mks = [(0.0, 0.0)] + [(M, K) for M in (1, 2, 3, 4) for K in (0.05, 0.1, 0.15, 0.2, 0.3)]
    else:  # around the centre
        C, R = centre
        Cs, Rs = [round(C + i, 4) for i in range(-2, 3)], (R, round(R * NEAR_R_UP, 4))
        mks = [(0.0, 0.0)] + [(M, K) for M in Ms for K in Ks]
    return [setting_of(C, M, K, D, R, A) for C, (M, K), D, R in itertools.product(Cs, mks, Ds, Rs)]


def fmt(setting):
    return "C%g M%g K%g D%g R%g" % (setting["C"], setting["M"], setting["K"], setting["D"], setting["R"])


def show(setting, v, mode, flag=""):
    cells = " ".join("%s %5.1f" % (n, x) for n, x in zip(NAMES, v) if mode == "kalico" or not n.startswith("petg"))
    print("%-30s %s %s" % (fmt(setting), cells, flag))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=("marlin", "kalico"), required=True)
    ap.add_argument("--grid", choices=("kit", "near"), default="near")
    ap.add_argument("--top", type=int, default=30)
    ap.add_argument("--jobs", type=int, default=os.cpu_count())
    ap.add_argument("--out")
    ap.add_argument("--one", nargs="+", type=float)
    ap.add_argument("--plants", nargs="+", default=PLANTS, help="fit files (refit.py); default: p7 in fits/")
    ap.add_argument("--room", type=float, default=Scenario.room)
    ap.add_argument("--soak", type=float, default=Scenario.soak, help="s, when M104 S240 is sent")
    ap.add_argument("--approach", type=float, default=Scenario.approach, help="s, M104 S240 to the wiper")
    ap.add_argument("--ambient", type=float, default=A_MEASURED, help="A, ambient transfer, of the settings")
    ap.add_argument("--centre", nargs=2, type=float, default=CENTRE, metavar=("C", "R"), help="of the near grid")
    a = ap.parse_args()
    plants = tuple(os.path.abspath(p) if os.path.exists(p) else p for p in a.plants)
    scenario = Scenario(plants, a.room, a.soak, a.approach)
    if a.one:
        C, M, K, D = a.one[:4]
        R = a.one[4] if len(a.one) > 4 else 0.2673
        s = setting_of(C, M, K, D, R, a.ambient)
        show(s, evaluate(s, a.mode, scenario), a.mode)
        sys.exit()

    ref = setting_of(16, 2, 0.05, 5.5, 0.2673, a.ambient)
    print("Marlin values:")
    show(ref, evaluate(ref, a.mode, scenario), a.mode)
    settings = grid(a.grid, a.centre, a.ambient)
    print("%d settings, %d jobs" % (len(settings), a.jobs), flush=True)
    with multiprocessing.Pool(a.jobs) as pool:
        results = pool.map(_work, [(s, a.mode, scenario) for s in settings], chunksize=4)
    ok = [(s, v) for s, v in results if passes(v, a.mode)]
    ok.sort(key=lambda sv: key(sv[1], a.mode))
    print("%d of %d within the caps" % (len(ok), len(results)))
    for s, v in ok[:a.top]:
        show(s, v, a.mode)
    if a.out:
        with open(a.out, "w") as f:
            json.dump([dict(setting=s, metrics=[None if x != x else float(x) for x in v]) for s, v in results], f)
        print("all results in", a.out)
