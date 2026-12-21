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

## L1. Model MPC dead time and side mass (2026-12-21)

Code: `mpc_lag.py` (new, no Klipper imports), hooks in `control_mpc.py` (`temperature_update`, `cmd_MPC_SET`,
`get_status`, `_load_profile`, `MpcCalibrate.run`), options in `heaters.py`. Both klippy copies
(`app/src/main/kalico/` and `app/src/main/assets/kalico/`) carry the same three files. New options in
`[extruder]`: `dead_time` (0-8 s), `side_heat_capacity` (M, J/K), `side_transfer` (K, W/K), all default 0.
`MPC_SET`: `DEAD_TIME=`, `SIDE_HEAT_CAPACITY=`, `SIDE_TRANSFER=`. Status: `temp_side`.

Tests (`.local/mpc/venv/bin/python -m pytest docs/dev/pc-harness/mpc/test_mpc_lag.py`): 33 passed in 0.5 s.
- D, M, K = 0: all 1600 ticks of `stock_golden.scenario` (0.3 s ticks with jitter, a 1.7 s gap, 931 ticks in
  the linear range) equal the record captured from the unmodified `control_mpc.py`
  (`docs/dev/test-data/mpc-stock-golden.json`), bit for bit.
- Against a reference written from Marlin's equations (whole 0.25 s ticks, toy plant with a heater delay),
  `rel 1e-6`: (D0 M0), (D5.5), (M2 K0.05), (D5.5 M2 K0.05) and (D3 M8 K0.4) all match tick by tick.
- Toy plant, heater acting 5.5 s late, step 150 to 170 C: overshoot 1.25 K stock, 0.03 K with D5.5.
- Mutations of `mpc_lag.py` all fail the suite: loss sign flipped (6 tests fail), no side term in the plan (4),
  seed overwritten by the first record (3), `delayed_power` returns `last_power` (7), side mass never advanced (5).
- Config load, through Kalico's real `ConfigWrapper` and `heaters.py`: defaults 0; `dead_time` 8.5, -1, nan,
  `side_heat_capacity` -2, `side_transfer` -0.05 and a K above the step limit are rejected.
- Real klippy (`docs/dev/pc-harness/setup.sh` kit, no MCU attached) on `voxelab-aquila-kalico.cfg`: loads as it is,
  and with `dead_time: 5.5 / side_heat_capacity: 2 / side_transfer: 0.05` (stops at the missing serial port,
  after the config). `dead_time: 9` gives `Option 'dead_time' in section 'extruder' must have maximum of 8.0`.
  `side_transfer: 5` with M2 gives `side_transfer must be under 1.8260 for block_heat_capacity=20.99 and
  side_heat_capacity=2`.
- `python3 -m unittest discover -s app/src/test/python`: 535 tests, OK, 8 skipped (137 s).
- **Gradle unit suite: not run.** This machine has no Android SDK and no `~/.gradle`. The Kotlin tests that read
  klippy sources (`BundleRulesTest`) check other files and strings.

**Guessed:**
- `PID_PROFILE SAVE` isn't hooked. §3.1 lists it, but this Kalico refuses to save MPC profiles ("Saving [mpc]
  profiles with PID_PROFILE SAVE is not supported"), so there is nothing to extend. Only the profile parsing
  has the new options.
- `delayed_power(now, dt, last_power)` averages the history over the model step's window `[now-D-dt, now-D]`
  instead of sampling one instant, because Kalico's ticks are irregular. It equals Marlin's sample when D is a
  whole number of ticks (the reference test relies on that). With D = 0 it returns `last_power` untouched.
- The first record of a swapped-in control seeds the history at minus infinity: the heater's `last_pwm_value`
  times `heater_power` acts for all time before the first update. (A first version seeded at the first tick
  and the first `record` overwrote it; found while writing the reference test.)
- The plan's losses use `planned_block` for the filament loss as well as the ambient loss. The in-flight heat
  leaves out the filament loss, as Marlin does (open question 4).
- `side_transfer` stability limit is `K * dt * (1/C + 1/M) < 1` at dt = 1 s, the longest step
  `temperature_update` allows, because Kalico's ticks vary. Marlin checks at its fixed 0.16 s, so this is
  stricter (K < 1.83 at C20.99 M2; Marlin's would be 6.2). Checked at config load (skipped if
  `block_heat_capacity` isn't set yet) and in `MPC_SET`, which checks against the C the same command sets.
  It rejects, never clamps, as `9df7e90b3` does.
- Stock `MPC_CALIBRATE` zeroes the lag in its own internal model and, if the config has dead time or side
  mass, prints a note that the saved C and R are lumped values and the three options should go back to 0.
  Not in the plan. Without it, a stock calibration with D/M/K set would mix the lumped fit with the lag terms.
- `temp_side` in the status equals the block when M = 0.
- A new golden file, `mpc-stock-golden.json`, so "identical to stock" is checked against what stock produced
  rather than against a reimplementation. After a vendor merge that changes the model on purpose, regenerate
  it with `stock_golden.py --write` on a tree whose `control_mpc.py` is stock.
- `docs/dev/pc-harness/setup.sh` (the existing kit) got the same `python3 -m venv` fallback as the new
  `mpc/setup.sh`, and its serial directory was patched in a scratch copy only, for the klippy config loads above.

## L1 review: `/code-review high` on 39f6d91 (2026-12-21)

Six findings; five fixed in the follow-up commit, one declined.

Fixed (tests `test_mpc_lag.py`, now 37 passed in 0.5 s):
- **Stale lag state after `MPC_CALIBRATE`** (reviewer: important). The original control sat out the calibration
  with its side mass and power history from before it. `MpcCalibrate.run` now calls `lag.reset()` on it when it
  restores it, and the lag seeds the side mass from the sensor reading at the first update (as Marlin does),
  not from the model block. The model block itself is as stale as stock leaves it for one tick: in the test the
  side mass takes about 1.3 K of phantom flow in that tick, against 170 K of staleness without the reset.
- **Stock calibrate left D, M and K in the saved config**, so `SAVE_CONFIG` plus a restart counted the lag twice.
  It now also saves `dead_time`, `side_heat_capacity` and `side_transfer` as 0 when any lag was set, and says
  so. Its own C and R overwrite the tuned lumped model anyway. Without lag set it saves the same five options
  as stock and prints only the "Finished" message (tested).
- **`MPC_SET` half-applied** when a later option failed to parse: the lag values are now read and checked first
  (`parse_gcmd`) and applied at the end (`configure`). Stock's own constants are still assigned one by one, as
  upstream does.
- **`check_params` divided by zero** for a negative `BLOCK_HEAT_CAPACITY` that cancels M (1/-10 + 1/10).
  The K check now needs a positive C. `MPC_SET` still doesn't validate C itself: that is stock's.
- `seed(now, ...)` had an unused argument. It is `seed(power, sensor_temp)` now.

Declined:
- **The history records the power asked for, not the power `Heater.set_pwm` delivers** (it drops changes under 5%
  inside its cycle time, and zeroes the output at the main-thread timeout). Stock's `last_power` makes the same
  assumption, a target of 0 is recorded as 0 W on the next tick, and the main-thread cut-off is a fault state.

Mutations of the new code, all caught: `reset()` doing nothing (16 tests fail), calibrate not zeroing its
internal lag (2), calibrate not resetting the original control (1).

**Guessed:**
- The decision to save 0 for the three options rather than only warn. Ken may prefer the warning alone, or
  refusing a stock calibration while lag is set; the plan says only that a run without `LAG=1` behaves as stock.
