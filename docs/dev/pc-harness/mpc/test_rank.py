"""Tests for rank.py and robust.py (mpc-autotune-plan.md step A3). They need the kit: run setup.sh first.

    .local/mpc/venv/bin/python -m pytest docs/dev/pc-harness/mpc/test_rank.py -q
"""
import dataclasses
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kalico_loop as kl  # noqa: E402
import rank  # noqa: E402
import robust  # noqa: E402

pytestmark = pytest.mark.skipif(not os.path.isdir(kl.KIT), reason="run setup.sh to fetch the kit")

SEED = (17, 1, 0.03, 6, 0.2673)  # C M K D R, on the Aquila since L3
G2 = rank.Scenario(room=12.3, soak=327.0, approach=45.4)


def test_the_seed_waits_as_it_did_in_g2():
    """Measured: 16.0 s at the wiper, 61.4 s from M104 to release (mpc-autotune-plan.md section 2)."""
    for noise in robust.SEEDS:
        v = rank.evaluate(rank.setting_of(*SEED), "kalico", dataclasses.replace(G2, seed=noise))
        wait, total = v[rank.NAMES.index("petg_wait")], v[rank.NAMES.index("petg_total")]
        assert 15.0 <= wait <= 19.0, noise
        assert total == pytest.approx(wait + G2.approach)


def test_kalico_ranks_by_the_time_from_m104_to_release():
    v = rank.evaluate(rank.setting_of(*SEED), "kalico", G2)
    assert rank.key(v, "kalico") == pytest.approx(v[7] + 0.2 * v[2])
    assert rank.key(v, "marlin") == pytest.approx(v[0] + 0.2 * v[2])


def test_near_grid_holds_the_seed_and_moves_with_the_centre():
    near = rank.grid("near", A=0.07)
    assert rank.setting_of(*SEED, A=0.07) in near
    moved = rank.grid("near", centre=(25.0, 0.2))
    assert sorted({s["C"] for s in moved}) == [23.0, 24.0, 25.0, 26.0, 27.0]
    assert sorted({s["R"] for s in moved}) == [0.2, 0.2619]


def test_neighbours_without_a_side_mass_leave_k_alone():
    assert {n[2] for n in robust.neighbours(17, 0, 0, 6, 0.2673)} == {0}
    assert {n[2] for n in robust.neighbours(*SEED)} == {0.03, 0.05}


def test_one_setting_outside_the_caps_makes_a_candidate_not_robust():
    good = rank.evaluate(rank.setting_of(*SEED), "kalico")
    over = good.copy()
    over[rank.NAMES.index("petg_peak")] = rank.PETG_CAP + 0.1
    table = {n: [good] * len(robust.SEEDS) for n in robust.neighbours(*SEED)}
    assert robust.is_robust(SEED, table)
    table[robust.neighbours(*SEED)[-1]][-1] = over
    assert not robust.is_robust(SEED, table)
