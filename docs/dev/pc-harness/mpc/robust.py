"""Check Kalico-mode seed candidates for robustness (mpc-lag-plan.md L2): each candidate and its neighbours
(C, D, K one grid step either way, M and R fixed) are run with sensor noise seeds 1-5; a candidate is not on a
cliff edge if every neighbour passes the caps for every seed.

Usage: robust.py --cands "18 1 0.05 5.5 0.2673" "17 1 0.05 6 0.2673" ...
"""
import argparse
import dataclasses
import multiprocessing
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rank  # noqa: E402

C_STEP, D_STEP = 1.0, 0.5
K_GRID = (0.03, 0.05, 0.07, 0.1)  # the near grid's K values (K0 only with M0)
SEEDS = (1, 2, 3, 4, 5)


def neighbours(C, M, K, D, R):
    out = [(C, M, K, D, R)]
    for dc in (-C_STEP, C_STEP):
        out.append((C + dc, M, K, D, R))
    for dd in (-D_STEP, D_STEP):
        out.append((C, M, K, D + dd, R))
    if M:  # without a side mass there is no K to move
        i = K_GRID.index(K)
        for j in (i - 1, i + 1):
            if 0 <= j < len(K_GRID):
                out.append((C, M, K_GRID[j], D, R))
    return out


def _work(args):
    n, seed, scenario, A = args
    return n, seed, rank.evaluate(rank.setting_of(*n, A), "kalico", dataclasses.replace(scenario, seed=seed))


def over_seeds(cands, pool, scenario=rank.Scenario(), A=rank.A_MEASURED):
    """{(C, M, K, D, R): [metrics per noise seed]} for each candidate and its neighbours."""
    jobs = [(n, s, scenario, A) for n in {n for c in cands for n in neighbours(*c)} for s in SEEDS]
    table = {}
    for n, _, v in pool.map(_work, jobs, chunksize=2):  # map keeps the jobs' order, so seeds stay in SEEDS'
        table.setdefault(n, []).append(v)
    return table


def is_robust(cand, table):
    """True if the candidate and every neighbour are within the caps on every seed."""
    return all(rank.passes(v, "kalico") for n in neighbours(*cand) for v in table[n])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--cands", nargs="+", required=True, help='"C M K D R" each')
    ap.add_argument("--jobs", type=int, default=os.cpu_count())
    a = ap.parse_args()
    cands = [tuple(float(x) for x in c.split()) for c in a.cands]
    with multiprocessing.Pool(a.jobs) as pool:
        table = over_seeds(cands, pool)
    for c in cands:
        print("== candidate C%g M%g K%g D%g R%g" % c)
        for n in neighbours(*c):
            vs = np.array(table[n])
            ok = [rank.passes(v, "kalico") for v in vs]
            worst = np.where(np.isnan(vs).any(axis=0), np.nan, vs.max(axis=0))
            print("  %-26s pass %d/5  worst: %s  petg_wait %s" % (
                rank.fmt(rank.setting_of(*n)), sum(ok),
                " ".join("%s %.1f" % (nm, x) for nm, x in zip(rank.NAMES, worst)),
                "/".join("%.0f" % v[5] for v in vs)))
        print("  -> all neighbours x seeds pass: %s" % is_robust(c, table))
