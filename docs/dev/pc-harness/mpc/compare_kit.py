"""Compare rank.py --mode marlin --grid kit (the real ControlMPC in Marlin tick mode) with the kit's own
sweep.py on the same grid: the L2 sanity check ("in Marlin tick mode the ranking lands near C16 D5.5 M2 K0.05").

The L2 check was run with rank.py on the kit's p6 fits. It now ranks on the refitted p7 plants, so to repeat the check
point rank.PLANTS back at the kit's p6 files.

Usage: compare_kit.py RANK_JSON
"""
import itertools
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mpc_stub  # noqa: E402

KIT = os.path.join(mpc_stub.REPO, ".local", "mpc", "mpc-tuning")
sys.path.insert(0, KIT)
import sweep as kit  # noqa: E402  (the kit's own scorer; its __main__ block doesn't run)


def kit_results():
    """The kit's sweep.py grid, with its own scorer: {(C, M, K, D, R): metrics}."""
    out = {}
    mks = [(0.0, 0.05)] + [(M, K) for M in (1, 2, 3, 4) for K in (0.05, 0.1, 0.15, 0.2, 0.3)]
    for C, (M, K), D, R in itertools.product((13, 14, 15, 16, 17, 18, 19), mks, (3, 3.5, 4, 4.5, 5, 5.5, 6, 7), (0.2673, 0.35, 0.45)):
        out[(float(C), float(M), 0.0 if M == 0 else float(K), float(D), float(R))] = kit.evalc(C, M, K, D, R)
    return out


def passes(v):
    return v[1] <= 1.5 and v[3] <= 1.0 and v[4] <= 1.0 and not np.isnan(v[0])


def rank_of(res):
    ok = [(k, v) for k, v in res.items() if passes(v)]
    ok.sort(key=lambda kv: kv[1][0] + 0.2 * kv[1][2])
    return [k for k, _ in ok]


if __name__ == "__main__":
    mine = {}
    for row in json.load(open(sys.argv[1])):
        s = row["setting"]
        m = [np.nan if x is None else x for x in row["metrics"]]
        # rank.py's columns: cold_rel cold_max up_rel up_max down_under (petg unused in marlin mode)
        mine[(float(s["C"]), float(s["M"]), 0.0 if s["M"] == 0 else float(s["K"]), float(s["D"]), float(s["R"]))] = np.array(m[:5])
    ref = kit_results()
    keys = [k for k in ref if k in mine]
    print("%d settings in common" % len(keys))
    for i, name in enumerate(["cold_rel", "cold_max", "up_rel", "up_max", "down_under"]):
        a = np.array([ref[k][i] for k in keys])
        b = np.array([mine[k][i] for k in keys])
        both = ~np.isnan(a) & ~np.isnan(b)
        print("  %-10s mean diff (mine - kit) %+6.2f   rms %5.2f   max abs %5.2f   (%d comparable)"
              % (name, np.mean(b[both] - a[both]), np.sqrt(np.mean((b[both] - a[both]) ** 2)), np.max(np.abs(b[both] - a[both])), both.sum()))
    rk, rm = rank_of(ref), rank_of(mine)
    print("within the caps: kit %d, mine %d, both %d" % (len(rk), len(rm), len(set(rk) & set(rm))))
    for n in (10, 30, 100):
        print("top %3d overlap: %d" % (n, len(set(rk[:n]) & set(rm[:n]))))
    both_keys = [k for k in rk if k in set(rm)]
    pos_k = {k: i for i, k in enumerate(both_keys)}
    pos_m = {k: i for i, k in enumerate([k for k in rm if k in pos_k])}
    d = np.array([pos_k[k] - pos_m[k] for k in both_keys])
    n = len(both_keys)
    print("Spearman rank correlation over the %d common passers: %.3f" % (n, 1 - 6 * np.sum(d ** 2) / (n * (n * n - 1))))
    marlin = (16.0, 2.0, 0.05, 5.5, 0.2673)
    print("Marlin values C16 M2 K0.05 D5.5: kit rank %s of %d, mine %s of %d"
          % (rk.index(marlin) + 1 if marlin in rk else "-", len(rk), rm.index(marlin) + 1 if marlin in rm else "-", len(rm)))
    print("top 10, mine: ", [tuple(k) for k in rm[:10]])
    print("top 10, kit:  ", [tuple(k) for k in rk[:10]])
    # where the two lists' bests sit, as ranges
    for name, lst in (("kit", rk[:30]), ("mine", rm[:30])):
        arr = np.array(lst)
        print("%-4s top 30: C %g-%g  M %g-%g  K %g-%g  D %g-%g  R %g-%g" % ((name,) + tuple(x for j in range(5) for x in (arr[:, j].min(), arr[:, j].max()))))
