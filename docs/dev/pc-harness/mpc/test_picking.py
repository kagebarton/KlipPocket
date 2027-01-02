"""`tune.py rank` on the two garage runs GATE 1 was read on. It needs the kit: run setup.sh first. The full run
uses every core and takes a few minutes on 16.

    .local/mpc/venv/bin/python -m pytest docs/dev/pc-harness/mpc/test_picking.py -q
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kalico_loop as kl  # noqa: E402

if not os.path.isdir(kl.KIT):
    pytest.skip("run setup.sh to fetch the kit", allow_module_level=True)

import picking  # noqa: E402
import rank  # noqa: E402
import refit  # noqa: E402
import replay_check  # noqa: E402
import robust  # noqa: E402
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


def test_a_run_that_started_over_room_replays_from_its_surroundings(tmp_path):
    """refit.start_temps fits a cold run with its surroundings at its own start temperature, not the room's.
    No heat at all: the recorded temperatures are the fitted model's, from 5 K over the room."""
    room, start = 12.3, 17.3
    plant = str(HERE / "fits" / "p7_L3.0.npy")
    delay, pp, _, _ = kl.load_fit(plant)
    t = np.arange(0.0, 400.0, 0.3)
    nothing = np.zeros(len(t))
    cold = refit.make_set("cold", t, np.full(len(t), start), nothing, nothing, room, smoothed=True)
    (e0, m0), = refit.start_temps(np.zeros(11), [cold])
    temps = refit.model(cold, delay, pp, e0, m0)
    grid = np.arange(len(temps)) * refit.common.DT
    rows = [f"{at:.2f},cool,{temp:.3f},0,0.0000" for at, temp in zip(grid[::4], temps[::4])]
    (tmp_path / "g3b.csv").write_text("\n".join(["t_s,phase,hotend_c,hotend_target,hotend_duty", *rows]))
    log = {"heater_power": 53.0, "runs": [
        {"file": "g3b.csv", "room": room, "t_end": 390.0, "schedule": [], "setting": SEED}
    ]}
    picking.check_replay(tmp_path, log, (plant,))  # raises over 0.5 K rms


def test_a_replay_takes_the_target_when_the_log_does_and_adds_no_noise(tmp_path):
    """The run's target went out 1 s before Klipper took it. Driven from the log's time, the plant that made the
    log gives it back exactly; the same log read 0.55 K higher is over the limit."""
    room = 12.3
    plant = str(HERE / "fits" / "p7_L3.0.npy")
    made = kl.simulate(kl.load_fit(plant), SEED, [(10.2, 240.0)], 120.0, noise=0.0, room=room)
    run = {"file": "g3b.csv", "room": room, "t_end": 119.0, "schedule": [[9.2, 240.0]], "setting": SEED}
    log = {"heater_power": 53.0, "runs": [run]}

    def record(offset: float) -> None:
        rows = [f"{t:.2f},heat,{temp + (offset if t else 0.0):.4f},{target:g},0.0000"
                for t, temp, target in zip(made["t_tick"], made["smoothed"], made["target"])]
        (tmp_path / "g3b.csv").write_text("\n".join(["t_s,phase,hotend_c,hotend_target,hotend_duty", *rows]))

    record(0.0)
    _, err = picking.replay_run(replay_check.load_run(str(tmp_path / "g3b.csv")), plant, run, 53.0)
    assert np.abs(err).max() < 0.01

    record(0.55)
    with pytest.raises(picking.PickError, match="over 0.5"):
        picking.check_replay(tmp_path, log, (plant,))


def test_rank_removes_the_old_picks_before_it_can_fail(tmp_path, monkeypatch):
    (tmp_path / "log.json").write_text(json.dumps(gate1_log()))
    (tmp_path / "picks.json").write_text("{}")

    def fail(*args):
        raise picking.PickError("no fit")

    monkeypatch.setattr(picking, "fit_plants", fail)
    with pytest.raises(picking.PickError):
        picking.rank_folder(tmp_path)
    assert not (tmp_path / "picks.json").exists()


def searched(monkeypatch, found_by_pass):
    """pick_settings with the simulator taken out: every setting is within the caps, and pass n finds
    found_by_pass[n] holding with its neighbours. Returns the picks and each pass's (D values, top M, top K)."""
    good = np.zeros(len(rank.NAMES))
    grids = []

    def evaluate_all(jobs, pool, scenario, A, cache):
        cache.update(dict.fromkeys(jobs, good))

    def first_robust(ranked, pool, scenario, A, cache, k_grid, count):
        found = found_by_pass[len(grids)]
        grids.append((sorted({c[3] for c in ranked}), max(c[1] for c in ranked), max(c[2] for c in ranked)))
        evaluate_all([(c, seed) for c in found for seed in robust.SEEDS], pool, scenario, A, cache)
        return found

    monkeypatch.setattr(robust, "evaluate_all", evaluate_all)
    monkeypatch.setattr(robust, "first_robust", first_robust)
    return picking.pick_settings(gate1_log(), ("plant",), None), grids


INSIDE = (19.5, 2, 0.07, 5.0, 0.16)
ON_AN_EDGE = (19.5, 3, 0.07, 5.0, 0.16)


def test_a_pass_that_finds_nothing_widens_every_way(monkeypatch):
    picks, grids = searched(monkeypatch, [[], [INSIDE]])
    assert [(pick["C"], pick["M"]) for pick in picks] == [(19.5, 2)]
    (Ds, M, K), (Ds2, M2, K2) = grids
    assert (Ds2, M2, K2) == ([Ds[0] - 1.0, Ds[0] - 0.5, *Ds, Ds[-1] + 0.5, Ds[-1] + 1.0], M + 2, 0.16)


def test_the_picks_of_the_last_pass_that_had_any_are_kept(monkeypatch):
    picks, grids = searched(monkeypatch, [[ON_AN_EDGE], [], []])
    assert [(pick["M"], pick["edges"]) for pick in picks] == [(3, ["M3"])]
    assert len(grids) == 3


def test_no_picks_on_any_pass_is_an_error_after_two_widenings(monkeypatch):
    with pytest.raises(picking.PickError, match="widened grid"):
        searched(monkeypatch, [[], [], []])
