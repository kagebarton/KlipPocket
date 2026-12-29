"""Tests for refit.py (mpc-autotune-plan.md step A2). They need the kit: run setup.sh first. The full fit uses
every core and takes about 90 s on 16.

    .local/mpc/venv/bin/python -m pytest docs/dev/pc-harness/mpc/test_refit.py -q
"""
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kalico_loop as kl  # noqa: E402

if not os.path.isdir(kl.KIT):
    pytest.skip("run setup.sh to fetch the kit", allow_module_level=True)

import refit  # noqa: E402
from test_kalico_loop import GATE1_RUNS, gate1_rms  # noqa: E402

MARLIN = ["cold1.log", "steps1.log", "real_start.log", "real_petg_k05.log"]
RUNS = [(os.path.join(refit.HERE, "..", "..", "test-data", name), room, t_end) for name, t_end, room, _ in GATE1_RUNS]


def test_garage_runs_keep_their_weight_without_marlin_logs():
    alone = refit.load_sets([], RUNS)
    assert [run["weight"].max() for run in alone] == [3.0, 3.0]
    both = refit.load_sets(MARLIN, RUNS)
    cost = {kalico: sum((r["weight"] ** 2).sum() for r in both if r["smoothed"] == kalico) for kalico in (False, True)}
    assert cost[True] == pytest.approx(cost[False])


def test_the_old_run_list_gives_the_p7_replay_figures(tmp_path):
    """mpc-lag-log.md, "T1 refit". A process of its own: refit.py limits BLAS threads before it loads numpy."""
    runs = ["%s:%s:%s" % run for run in RUNS]
    subprocess.run(
        [sys.executable, refit.__file__, "--out", str(tmp_path), "--marlin", *MARLIN, "--", *runs], check=True
    )
    expected = {"fit_L2.0.npy": (0.39, 0.54), "fit_L3.0.npy": (0.49, 0.55)}
    assert sorted(os.listdir(tmp_path)) == sorted(expected)
    for plant, figures in expected.items():
        got = [gate1_rms(str(tmp_path / plant), *run) for run in GATE1_RUNS]
        assert got == pytest.approx(figures, abs=0.02), plant
