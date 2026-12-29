"""Rank MPC settings in kalico_loop (mpc-lag-plan.md section 3.2), on the two refitted plants in fits/ (p7_L3.0,
p7_L2.0, see refit.py), taking the worse of the two for each setting.

Scenarios (the kit's sweep.py, plus the PETG start):
  sweep: cold start to 240 at t=2 s, 240 -> 220 at 400 s, 220 -> 240 at 550 s
  petg:  soak at 120 C from t=0.5 s, M104 S240 at 210 s, M109 S240 sent at the wiper 30 s later (240 s)
Metrics, in seconds and kelvin:
  cold_rel, cold_max   M109 release after the nozzle passes 200 C, and the peak over 240 until 380 s
  up_rel, up_max       the 220 -> 240 step: release from the M109 at 550 s, and the peak over 240 until 700 s
  down_under           the 240 -> 220 step: how far it dips under 220
  petg_wait, petg_peak at the wiper: M109 sent at 240 s to its release, and the peak over 240 from 210 s to
                       release + 45 s (the Marlin run: wait 27.0 s, peak +1.5 K on the printer)
The release is Kalico's rule in --mode kalico (a poll every 1 s, smoothed reading within 1 K), and the kit's
(3 s residency, 1 K window, 3 K hysteresis) in --mode marlin.

Caps, the Marlin margins (decision 13): cold_max <= 1.5, up_max <= 1.0, down_under <= 1.0, and in kalico mode
petg_peak <= 1.0. The simulator reads overshoot 0.6-1.3 K low, so these leave room for the real 2 K cap.
Ranked by cold_rel + 0.2 * up_rel (the kit's key) in marlin mode, and petg_wait + 0.2 * up_rel in kalico mode.

Usage:
  rank.py --mode marlin|kalico [--grid kit|near] [--top 30] [--jobs 10] [--out FILE.json]
  rank.py --mode kalico --one C M K D [R]
"""
import argparse
import itertools
import json
import multiprocessing
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kalico_loop as kl  # noqa: E402

FITS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fits")
PLANTS = ("p7_L3.0.npy", "p7_L2.0.npy")
SWEEP = [(2.0, 240.0), (400.0, 220.0), (550.0, 240.0)]
PETG = [(0.5, 120.0), (210.0, 240.0)]
A_MEASURED = 0.0654  # the Marlin A (ambient transfer), unchanged by the lag
NAMES = ["cold_rel", "cold_max", "up_rel", "up_max", "down_under", "petg_wait", "petg_peak"]
CAPS = dict(cold_max=1.5, up_max=1.0, down_under=1.0)
PETG_CAP = 1.0

_fits = {}


def fits():
    if not _fits:
        for name in PLANTS:
            _fits[name] = kl.load_fit(os.path.join(FITS, name))
    return [_fits[n] for n in PLANTS]


def metrics_one(fit, setting, mode):
    release = kl.release_marlin if mode == "marlin" else kl.release_kalico
    sw = kl.simulate(fit, setting, SWEEP, 700.0, mode)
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
    pg = kl.simulate(fit, setting, PETG, 330.0, mode)
    rel = release(pg, 240.0, 240.0)
    tp, yp = pg["t_plant"], pg["sensor"]
    end = rel + 45.0 if rel == rel else 330.0
    petg_peak = yp[(tp >= 210.0) & (tp < end)].max() - 240.0
    return np.array([
        cold_rel, y[w].max() - 240.0, up_rel, y[up].max() - 240.0, 220.0 - y[dn].min(),
        rel - 240.0, petg_peak,
    ])


def evaluate(setting, mode):
    """Worst of the plants, per metric (a release that never comes is NaN and counts as the worst)."""
    ms = np.array([metrics_one(f, setting, mode) for f in fits()])
    worst = np.where(np.isnan(ms).any(axis=0), np.nan, ms.max(axis=0))
    return worst


def passes(v, mode):
    if np.isnan(v[[0, 2, 5]]).any():
        return False
    if v[1] > CAPS["cold_max"] or v[3] > CAPS["up_max"] or v[4] > CAPS["down_under"]:
        return False
    return mode == "marlin" or v[6] <= PETG_CAP


def key(v, mode):
    return v[0] + 0.2 * v[2] if mode == "marlin" else v[5] + 0.2 * v[2]


def setting_of(C, M, K, D, R):
    return dict(C=C, M=M, K=K, D=D, R=R, A=A_MEASURED)


def _work(args):
    setting, mode = args
    return setting, evaluate(setting, mode)


def grid(name):
    if name == "kit":  # the kit's sweep.py grid
        Cs, MKs, Ds, Rs = (13, 14, 15, 16, 17, 18, 19), None, (3, 3.5, 4, 4.5, 5, 5.5, 6, 7), (0.2673, 0.35, 0.45)
        mks = [(0.0, 0.0)] + [(M, K) for M in (1, 2, 3, 4) for K in (0.05, 0.1, 0.15, 0.2, 0.3)]
    else:  # around the Marlin values
        Cs, Ds, Rs = (14, 15, 16, 17, 18), (4.0, 4.5, 5.0, 5.5, 6.0, 6.5), (0.2673, 0.35)
        mks = [(0.0, 0.0)] + [(M, K) for M in (1, 2, 3) for K in (0.03, 0.05, 0.07, 0.1)]
    return [setting_of(C, M, K, D, R) for C, (M, K), D, R in itertools.product(Cs, mks, Ds, Rs)]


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
    a = ap.parse_args()
    if a.one:
        C, M, K, D = a.one[:4]
        R = a.one[4] if len(a.one) > 4 else 0.2673
        s = setting_of(C, M, K, D, R)
        show(s, evaluate(s, a.mode), a.mode)
        sys.exit()

    ref = setting_of(16, 2, 0.05, 5.5, 0.2673)
    print("Marlin values:")
    show(ref, evaluate(ref, a.mode), a.mode)
    settings = grid(a.grid)
    print("%d settings, %d jobs" % (len(settings), a.jobs), flush=True)
    with multiprocessing.Pool(a.jobs) as pool:
        results = pool.map(_work, [(s, a.mode) for s in settings], chunksize=4)
    ok = [(s, v) for s, v in results if passes(v, a.mode)]
    ok.sort(key=lambda sv: key(sv[1], a.mode))
    print("%d of %d within the caps" % (len(ok), len(results)))
    for s, v in ok[:a.top]:
        show(s, v, a.mode)
    if a.out:
        with open(a.out, "w") as f:
            json.dump([dict(setting=s, metrics=[None if x != x else float(x) for x in v]) for s, v in results], f)
        print("all results in", a.out)
