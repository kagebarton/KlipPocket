"""Check Kalico-mode seed candidates for robustness (mpc-lag-plan.md L2): each candidate and its neighbours
(C, D, K one grid step either way, M and R fixed) are run with sensor noise seeds 1-5; a candidate is not on a
cliff edge if every neighbour passes the caps for every seed.

Usage: robust.py C M K D [R] [C M K D [R] ...]   (groups of 4 or 5 numbers are not mixed: give R every time)
       robust.py --cands "18 1 0.05 5.5 0.2673" "17 1 0.05 6 0.2673" ...
"""
import argparse
import functools
import multiprocessing
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kalico_loop as kl  # noqa: E402
import rank  # noqa: E402

C_STEP, D_STEP = 1.0, 0.5
K_GRID = (0.03, 0.05, 0.07, 0.1)  # the near grid's K values (K0 only with M0)
SEEDS = (1, 2, 3, 4, 5)


def evaluate_seed(setting, seed):
    orig = kl.simulate
    kl.simulate = functools.partial(orig, seed=seed)
    try:
        return rank.evaluate(setting, "kalico")
    finally:
        kl.simulate = orig


def neighbours(C, M, K, D, R):
    out = [(C, M, K, D, R)]
    for dc in (-C_STEP, C_STEP):
        out.append((C + dc, M, K, D, R))
    for dd in (-D_STEP, D_STEP):
        out.append((C, M, K, D + dd, R))
    i = K_GRID.index(K)
    for j in (i - 1, i + 1):
        if 0 <= j < len(K_GRID):
            out.append((C, M, K_GRID[j], D, R))
    return out


def _work(args):
    (C, M, K, D, R), seed = args
    return (C, M, K, D, R), seed, rank.evaluate(rank.setting_of(C, M, K, D, R), "kalico") if seed == 1 else evaluate_seed(rank.setting_of(C, M, K, D, R), seed)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--cands", nargs="+", required=True, help='"C M K D R" each')
    ap.add_argument("--jobs", type=int, default=os.cpu_count())
    a = ap.parse_args()
    cands = [tuple(float(x) for x in c.split()) for c in a.cands]
    jobs = [(n, s) for c in cands for n in neighbours(*c) for s in SEEDS]
    with multiprocessing.Pool(a.jobs) as pool:
        res = pool.map(_work, jobs, chunksize=2)
    table = {}
    for n, s, v in res:
        table.setdefault(n, {})[s] = v
    for c in cands:
        print("== candidate C%g M%g K%g D%g R%g" % c)
        allpass = True
        for n in neighbours(*c):
            vs = np.array([table[n][s] for s in SEEDS])
            ok = [rank.passes(v, "kalico") for v in vs]
            allpass &= all(ok)
            worst = np.where(np.isnan(vs).any(axis=0), np.nan, vs.max(axis=0))
            print("  %-26s pass %d/5  worst: %s  petg_wait %s" % (
                rank.fmt(rank.setting_of(*n)), sum(ok),
                " ".join("%s %.1f" % (nm, x) for nm, x in zip(rank.NAMES, worst)),
                "/".join("%.0f" % v[5] for v in vs)))
        print("  -> all neighbours x seeds pass: %s" % allpass)
