#!/usr/bin/env python3
"""Where in each run `tune.py rank`'s fits miss it: the replay error by time window.

Usage: residuals.py <run folder>   (one that `rank` has written fit/ into; needs the harness venv)
"""

import json
import sys
from pathlib import Path

import refit  # noqa: F401  (first: it limits BLAS threads before numpy loads)
import numpy as np
import replay_check

# s: the PETG start's heat-up, soak, approach (M104 S240 at about 340) and wait
EDGES = (0, 35, 105, 250, 338, 365, 380, 445, 500)


def main() -> None:
    folder = Path(sys.argv[1]).resolve()
    log = json.loads((folder / "log.json").read_text())
    for run in log["runs"]:
        rows = replay_check.load_run(str(folder / run["file"]))
        for plant in sorted((folder / "fit").glob("*.npy")):
            t, err = replay_check.replay(
                rows, str(plant), run["setting"], run["schedule"], run["t_end"], room=run["room"],
                power=log["heater_power"], surroundings=float(rows[0, 2]))
            worst = np.abs(err).argmax()
            print(f"{run['file']} {plant.name}: rms {np.sqrt(np.mean(err**2)):.2f} K,"
                  f" worst {err[worst]:+.2f} K at {t[worst]:.0f} s")
            for low, high in zip(EDGES, EDGES[1:]):
                window = err[(t >= low) & (t < high)]
                if window.size:
                    print(f"   {low:3d}-{high:3d} s: rms {np.sqrt(np.mean(window**2)):.2f},"
                          f" mean {window.mean():+.2f}, share of the squared error"
                          f" {np.sum(window**2) / np.sum(err**2):.0%}")


if __name__ == "__main__":
    main()
