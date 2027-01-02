"""`tune.py rank` (mpc-autotune-plan.md section 3): fit two plants to what `tune.py log` recorded, check that
they replay it, and pick the settings to try. PC only; needs the harness venv and kit (setup.sh).

Reads <folder>/log.json, writes <folder>/fit/ and <folder>/picks.json, and removes the try.json of earlier picks.
The earlier picks.json goes when it starts: a rank that fails leaves nothing to try.
"""
import importlib
import json
import multiprocessing
from pathlib import Path

import refit  # first: it limits BLAS threads before numpy loads
import numpy as np
import kalico_loop as kl
import rank
import replay_check
import robust

DELAYS = (3.0, 2.0)  # s, the two plants' heater delays, as p7's
REPLAY_LIMIT_K = 0.5  # rms
PICKS = 3
MAX_WIDENINGS = 2
M_STEP, K_STEP = 1, 0.03  # the near grid's last steps, to widen by


class PickError(Exception):
    pass


def fit_plants(folder: Path, log: dict, pool) -> tuple[str, ...]:
    """The plant files fitted to the folder's runs, one per delay."""
    runs = [(str(folder / run["file"]), run["room"], run["t_end"]) for run in log["runs"]]
    sets = refit.load_sets([], runs, log["heater_power"])
    out = folder / "fit"
    out.mkdir(exist_ok=True)
    paths = []
    for delay in DELAYS:
        path = out / f"fit_L{delay:.1f}.npy"
        refit.save(path, *refit.fit(delay, sets, pool), sets)
        paths.append(str(path.resolve()))
    return tuple(paths)


def replay_run(rows: np.ndarray, plant: str, run: dict, power: float) -> tuple[np.ndarray, np.ndarray]:
    """(times, simulation minus log) of one of the folder's runs, as loaded by replay_check.load_run."""
    # Klipper takes a new target a moment after it is sent, and at full power that moment is most of a kelvin.
    schedule = [(float(rows[(rows[:, 0] >= sent) & (rows[:, 1] == target), 0][0]), target)
                for sent, target in run["schedule"]]
    return replay_check.replay(
        rows, plant, run["setting"], schedule, run["t_end"], room=run["room"], power=power,
        surroundings=float(rows[0, 2]),  # as refit.start_temps fitted a cold run
        noise=0.0,  # made-up noise would count against the plant; ranking keeps it
    )


def check_replay(folder: Path, log: dict, plants: tuple[str, ...]) -> None:
    """Each plant, driven as the run was, has to give the run's temperatures."""
    for run in log["runs"]:
        rows = replay_check.load_run(str(folder / run["file"]))
        for plant in plants:
            _, err = replay_run(rows, plant, run, log["heater_power"])
            rms = float(np.sqrt(np.mean(err**2)))
            text = f"{Path(plant).name} replays {Path(run['file']).name} within {rms:.2f} K rms"
            print(text)
            if rms > REPLAY_LIMIT_K:
                raise PickError(f"{text}, over {REPLAY_LIMIT_K}: the fit is not good enough to rank on")


def edges(cand: tuple, Ds: tuple, Ms: tuple, Ks: tuple) -> list[str]:
    """Which of the candidate's values are the last that were tried."""
    _, M, K, D, _ = cand
    found = []
    if M and M == max(Ms):
        found.append(f"M{M:g}")
    if M and K == max(Ks):
        found.append(f"K{K:g}")
    if D in (min(Ds), max(Ds)):
        found.append(f"D{D:g}")
    return found


def widened(picks: list, Ds: tuple, Ms: tuple, Ks: tuple) -> tuple[tuple, tuple, tuple]:
    """D, M and K with two more steps past each edge a pick is on; with no picks, D both ways and M and K up.
    D stays within what Kalico accepts."""
    kl.modules()
    dead_time_max = importlib.import_module("kx.mpc_lag").DEAD_TIME_MAX
    low, high, step = min(Ds), max(Ds), robust.D_STEP
    if not picks or any(M and M == max(Ms) for _, M, _, _, _ in picks):
        Ms += (max(Ms) + M_STEP, max(Ms) + 2 * M_STEP)
    if not picks or any(M and K == max(Ks) for _, M, K, _, _ in picks):
        Ks += (round(max(Ks) + K_STEP, 4), round(max(Ks) + 2 * K_STEP, 4))
    if not picks or any(D == low for _, _, _, D, _ in picks):
        Ds = tuple(d for d in (low - 2 * step, low - step) if d >= 0) + Ds
    if not picks or any(D == high for _, _, _, D, _ in picks):
        Ds += tuple(d for d in (high + step, high + 2 * step) if d <= dead_time_max)
    return Ds, Ms, Ks


def predicted(cand: tuple, cache: dict) -> dict:
    """Over the noise seeds: the mean total, and the worst wait and peaks."""
    v = np.array([cache[cand, seed] for seed in robust.SEEDS])
    worst = {name: float(v[:, rank.NAMES.index(name)].max())
             for name in ("petg_wait", "petg_peak", "cold_max", "up_max", "down_under")}
    return {"total": float(v[:, rank.NAMES.index("petg_total")].mean()), **worst}


def describe(number: int, pick: dict) -> str:
    line = (
        f"  pick {number}: {rank.fmt(pick)}  M104 to release {pick['total']:.1f} s, wait up to"
        f" {pick['petg_wait']:.1f} s; peaks K: PETG {pick['petg_peak']:+.2f}, cold {pick['cold_max']:+.2f},"
        f" 220 to 240 {pick['up_max']:+.2f}, dip {pick['down_under']:.2f}"
    )
    if pick["edges"]:
        line += f"  [on the grid's edge: {', '.join(pick['edges'])}]"
    return line


def pick_settings(log: dict, plants: tuple[str, ...], pool, widenings: int = MAX_WIDENINGS) -> list[dict]:
    """The best PICKS settings whose neighbours hold too, on a grid around the calibration's C and R. From the
    last pass that had any: a wider grid can lose them."""
    centre = (round(log["calibrated"]["C"], 1), round(log["calibrated"]["R"], 4))
    A = round(log["fan_losses"][0], 4)
    scenario = rank.Scenario(plants, log["room"], log["soak"], log["approach"], power=log["heater_power"])
    Ds, Ms, Ks = rank.NEAR_D, rank.NEAR_M, rank.NEAR_K
    cache: dict = {}
    picks: list[dict] = []
    for widening in range(widenings + 1):
        grid = [robust.candidate(s) for s in rank.grid("near", centre, A, Ds, Ms, Ks)]
        robust.evaluate_all([(c, scenario.seed) for c in grid], pool, scenario, A, cache)
        within = [c for c in grid if rank.passes(cache[c, scenario.seed], "kalico")]
        within.sort(key=lambda c: rank.key(cache[c, scenario.seed], "kalico"))
        found = robust.first_robust(within, pool, scenario, A, cache, Ks, PICKS)
        print(f"pass {widening + 1}: C {centre[0]:g}, R {centre[1]:g}, D {min(Ds):g}-{max(Ds):g},"
              f" M up to {max(Ms):g}, K up to {max(Ks):g}; {len(within)} of {len(grid)} within the caps")
        if found:
            picks = [
                {**rank.setting_of(*c, A), **predicted(c, cache), "edges": edges(c, Ds, Ms, Ks)} for c in found
            ]
            for number, pick in enumerate(picks, 1):
                print(describe(number, pick))
        else:
            kept = ": keeping the picks above" if picks else ""
            print(f"  none of them holds with its neighbours{kept}")
        grown = widened(found, Ds, Ms, Ks)
        if grown == (Ds, Ms, Ks) or widening == widenings:
            break
        Ds, Ms, Ks = grown
    if not picks:
        raise PickError("no setting within the caps holds with its neighbours, on the widened grid either")
    return picks


def rank_folder(folder: Path) -> None:
    (folder / "picks.json").unlink(missing_ok=True)
    log = json.loads((folder / "log.json").read_text())
    with multiprocessing.Pool() as pool:
        plants = fit_plants(folder, log, pool)
        check_replay(folder, log, plants)
        picks = pick_settings(log, plants, pool)
    _, half, full = (round(v, 4) for v in log["fan_losses"])
    result = {
        "heater_power": log["heater_power"],
        "sensor_type": log["sensor_type"],
        "fan": [picks[0]["A"], half, full],
        "picks": picks,
    }
    (folder / "try.json").unlink(missing_ok=True)  # its pick numbers were the old picks'
    (folder / "picks.json").write_text(json.dumps(result, indent=2) + "\n")
