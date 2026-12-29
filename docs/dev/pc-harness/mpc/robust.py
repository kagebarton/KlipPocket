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
SEEDS = (1, 2, 3, 4, 5)
BATCH = 40  # candidates checked together by first_robust


def candidate(setting):
    """A rank.py setting as (C, M, K, D, R)."""
    return setting["C"], setting["M"], setting["K"], setting["D"], setting["R"]


def neighbours(C, M, K, D, R, k_grid=rank.NEAR_K):
    """The candidate and one grid step either way in C, D and K. k_grid: the K values with a side mass."""
    out = [(C, M, K, D, R)]
    for dc in (-C_STEP, C_STEP):
        out.append((round(C + dc, 4), M, K, D, R))
    for dd in (-D_STEP, D_STEP):
        out.append((C, M, K, D + dd, R))
    if M:  # without a side mass there is no K to move
        i = k_grid.index(K)
        for j in (i - 1, i + 1):
            if 0 <= j < len(k_grid):
                out.append((C, M, k_grid[j], D, R))
    return out


def _work(args):
    n, seed, scenario, A = args
    return n, seed, rank.evaluate(rank.setting_of(*n, A), "kalico", dataclasses.replace(scenario, seed=seed))


def evaluate_all(jobs, pool, scenario, A, cache):
    """Put the metrics of each (candidate, noise seed) in jobs that cache doesn't have into it."""
    new = [job for job in dict.fromkeys(jobs) if job not in cache]
    for n, seed, v in pool.map(_work, [(n, seed, scenario, A) for n, seed in new], chunksize=4):
        cache[n, seed] = v


def over_seeds(cands, pool, scenario=rank.Scenario(), A=rank.A_MEASURED, cache=None, k_grid=rank.NEAR_K):
    """{(C, M, K, D, R): [metrics per noise seed]} for each candidate and its neighbours."""
    cache = {} if cache is None else cache
    near = dict.fromkeys(n for c in cands for n in neighbours(*c, k_grid=k_grid))
    evaluate_all([(n, seed) for n in near for seed in SEEDS], pool, scenario, A, cache)
    return {n: [cache[n, seed] for seed in SEEDS] for n in near}


def is_robust(cand, table, k_grid=rank.NEAR_K):
    """True if the candidate and every neighbour are within the caps on every seed."""
    return all(rank.passes(v, "kalico") for n in neighbours(*cand, k_grid=k_grid) for v in table[n])


def first_robust(ranked, pool, scenario, A, cache, k_grid, count=3):
    """The first `count` of ranked (best first) that are robust."""
    found = []
    for at in range(0, len(ranked), BATCH):
        batch = ranked[at:at + BATCH]
        # One seed drops most of them, at a fifth of the cost.
        near = {c: neighbours(*c, k_grid=k_grid) for c in batch}
        evaluate_all([(n, SEEDS[0]) for c in batch for n in near[c]], pool, scenario, A, cache)
        batch = [c for c in batch if all(rank.passes(cache[n, SEEDS[0]], "kalico") for n in near[c])]
        table = over_seeds(batch, pool, scenario, A, cache, k_grid)
        found += [c for c in batch if is_robust(c, table, k_grid)]
        if len(found) >= count:
            break
    return found[:count]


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
