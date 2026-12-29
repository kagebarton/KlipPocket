"""`tune.py rank` on the two garage runs GATE 1 was read on. It needs the kit: run setup.sh first. The full run
uses every core and takes a few minutes on 16.

    .local/mpc/venv/bin/python -m pytest docs/dev/pc-harness/mpc/test_picking.py -q
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kalico_loop as kl  # noqa: E402

if not os.path.isdir(kl.KIT):
    pytest.skip("run setup.sh to fetch the kit", allow_module_level=True)

import picking  # noqa: E402
from test_kalico_loop import GATE1_RUNS  # noqa: E402

SEED = dict(C=17.0, R=0.2673, A=0.0654, D=6.0, M=1.0, K=0.03)  # what both runs were recorded on
# "GATE 1 read": the picks from a grid centred on C 19.5, R 0.16, as (C, M, K, D, R).
FIRST_PICKS = ["C21.5 M3 K0.1 D5 R0.16", "C19.5 M3 K0.1 D4.5 R0.16", "C20.5 M3 K0.07 D4.5 R0.16"]


def gate1_log() -> dict:
    """The two runs as `tune.py log` would describe them, with GATE 1's A, soak and approach."""
    runs = [
        {"file": str(HERE.parents[1] / "test-data" / name), "room": room, "t_end": t_end, "schedule": schedule,
         "setting": SEED}
        for name, t_end, room, schedule in GATE1_RUNS
    ]
    return {
        "room": 12.3, "heater_power": 53.0, "sensor_type": "Marlin beta 3950",
        "calibrated": {"C": 19.5, "R": 0.16, "A": 0.0654}, "fan_losses": [0.0622, 0.0887, 0.1018],
        "soak": 327.0, "approach": 45.4, "runs": runs,
    }


def test_rank_picks_as_gate1_did_and_then_widens(tmp_path):
    (tmp_path / "log.json").write_text(json.dumps(gate1_log()))
    # A process of its own: refit.py limits BLAS threads before it loads numpy.
    done = subprocess.run(
        [sys.executable, str(HERE / "tune.py"), "rank", str(tmp_path)], capture_output=True, text=True
    )
    print(done.stdout)
    assert done.returncode == 0, done.stdout + done.stderr
    first, *later = done.stdout.split("pass ")[1:]
    picked = [line.split(": ", 1)[1].split("  ")[0] for line in first.splitlines() if line.startswith("  pick ")]
    assert picked == FIRST_PICKS
    assert "[on the grid's edge: M3, K0.1]" in first
    assert later and "M up to 5, K up to 0.16" in later[0]

    result = json.loads((tmp_path / "picks.json").read_text())
    assert result["fan"] == [0.0622, 0.0887, 0.1018]
    assert 1 <= len(result["picks"]) <= 3
    assert all(pick["petg_peak"] <= 1.0 and pick["A"] == 0.0622 for pick in result["picks"])


def test_edges_are_the_last_values_tried():
    Ds, Ms, Ks = (4.0, 5.0, 6.5), (1, 2, 3), (0.03, 0.1)
    assert picking.edges((17, 2, 0.03, 5.0, 0.2), Ds, Ms, Ks) == []
    assert picking.edges((17, 3, 0.1, 4.0, 0.2), Ds, Ms, Ks) == ["M3", "K0.1", "D4"]
    assert picking.edges((17, 0, 0.0, 6.5, 0.2), Ds, Ms, Ks) == ["D6.5"]  # no side mass, no M or K


def test_the_grid_widens_past_the_edges_picks_are_on():
    Ds, Ms, Ks = (4.0, 4.5, 6.0, 6.5), (1, 2, 3), (0.07, 0.1)
    inside = [(17, 2, 0.07, 4.5, 0.2)]
    assert picking.widened(inside, Ds, Ms, Ks) == (Ds, Ms, Ks)
    Ds2, Ms2, Ks2 = picking.widened([(17, 3, 0.1, 4.0, 0.2)], Ds, Ms, Ks)
    assert (Ds2, Ms2, Ks2) == ((3.0, 3.5, *Ds), (1, 2, 3, 4, 5), (0.07, 0.1, 0.13, 0.16))
    assert picking.widened([(17, 2, 0.07, 6.5, 0.2)], Ds, Ms, Ks) == ((*Ds, 7.0, 7.5), Ms, Ks)
    # D stops at Kalico's limit, 8 s.
    assert picking.widened([(17, 2, 0.07, 7.5, 0.2)], (7.0, 7.5), Ms, Ks)[0] == (7.0, 7.5, 8.0)
