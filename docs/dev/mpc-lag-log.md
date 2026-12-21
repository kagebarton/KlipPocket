# Results log: MPC dead time and side mass

Append-only. Spec: `mpc-lag-plan.md`. Each entry: step, date, commit, raw numbers, provenance, and a
**Guessed** line. No verdicts.

## L0. Harness baseline (2026-12-21)

Harness: `docs/dev/pc-harness/mpc/setup.sh` (this commit). Kit: `mpc-tuning/` from
`kagebarton/MriscocProUI` branch `KT-Sep-2026-MPC-side`, pinned to `0fa1a6e69b3e0dc9989f9478e83d73e7308c54c3`
(the branch tip is `b8660be6d`; `mpc-tuning/` was last changed at `0fa1a6e69`). Fetched over SSH into
`.local/mpc/` (git-ignored). Venv: Python 3.11.15 (conda `pik`, no `uv` on this machine), numpy 2.4.6,
scipy 1.17.1, numba 0.68.1, pytest 9.2.0.

Command: `.local/mpc/venv/bin/python .local/mpc/mpc-tuning/validate.py <fit>.npy`, 1-3 s per fit. Closed-loop rms of
the D-only firmware logs replayed through `closedloop.py` (kit README: 0.45 K and 0.54 K):

| Fit | `cold1.log` | `steps1.log` |
|---|---|---|
| `p6_L3.0.npy` | 0.45 K | 0.54 K |
| `p6_L2.0.npy` | 0.53 K | 0.56 K |

The L3.0 numbers equal the README's. The per-step overshoots printed (real vs sim) are the same as the kit's
own output; for example the 376 s step to 240 on `cold1.log`: real +2.0 K, sim +0.6 K (L3.0).

**Guessed:**
- The kit is pinned to `0fa1a6e69`, not the branch tip, so the baseline can't drift. The plan says "the branch".
- numba is installed because `closedloop.py` imports it; §3.2 lists only numpy, scipy and pytest.
- `validate.py` takes the bare fit name (`p6_L3.0.npy`). The README's `fits/p6_L3.0.npy` fails from outside
  `mpc-tuning/` because the kit's `fit_path` only searches `fits/` for bare names.
- The kit runs without `python -I` (it imports its own `common.py` from its directory). It is Ken's own code,
  not downloaded data.
