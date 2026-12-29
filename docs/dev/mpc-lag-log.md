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

## L2. Re-rank on the PC: harness built, Kalico ranking NOT finished (2026-12-21)

Code: `docs/dev/pc-harness/mpc/` `kalico_loop.py` (real `ControlMPC`, `MpcLag` and `Heater.set_pwm` against the kit's
plant fits), `rank.py`, `compare_kit.py`, `test_kalico_loop.py`. Tests: `test_kalico_loop.py` 6 passed,
`test_mpc_lag.py` 37 passed (43 together, 2 s).

Harness checks:
- Plant: at the kit's 0.08 s step my numba plant equals the kit's `plant.simj` to 1e-9 (both fits). **At 0.06 s the
  L3.0 fit is a different plant (up to 78 K off)**: its 0.05 s heater node only works with the kit's Euler step. So the
  plant stays at 0.08 s and Kalico's 0.3 s ticks are interleaved with it (sensor interpolated to the tick time, a
  PWM change lands on the first plant step at or after its time, 0.04 s late on average).
- Marlin mode (real ControlMPC, 0.16 s ticks, PWM lands at once, steady_state_rate 1.0) vs the kit's `closedloop.run`,
  PETG start, Marlin values, no noise: sensor rms difference under 0.5 K, wait at the wiper 26.6 s (printer: 27.0 s),
  peak +0.8 K (printer +1.5 K; the kit says the simulator reads 0.6-1.3 K low).
- Marlin mode on the kit's whole `sweep.py` grid (3528 settings, `rank.py --mode marlin --grid kit`, `compare_kit.py`):
  per setting, median |difference| to the kit's scorer: cold release 0.16 s, cold max 0.04 K, up release 0.08 s,
  up max 0.06 K, down under 0.05 K (cold release 99th percentile 14.8 s: threshold flips). Within the caps: kit 578,
  mine 543, both 537. Top 10 overlap 6, top 30 overlap 18, top 100 overlap 75, Spearman 0.849 over the 537.
  Both top-30 lists span C 13-19, M 1-3, K 0.05-0.15, D 4-6. The Marlin values C16 M2 K0.05 D5.5 rank 63 of 543 (mine)
  and 78 of 578 (kit); my #1 is C19 M2 K0.05 D5.5, the kit's #1 is C18 M3 K0.05 D5.5. This is the plan's "lands near
  C16 D5.5 M2 K0.05" check.
- Informational, not a gate: `M104 S80` from cold on the old lumped values (C20.99 R0.1397 A0.0821) in Kalico mode
  peaks +4.4 to +4.8 K on the two fits; the printer peaked +7.4 K (from a 40 C start, 80 C is outside the 150-240 C the
  fits cover).

First Kalico-mode numbers (worse of L3.0 and L2.0, `rank.py --mode kalico --one 16 2 0.05 5.5`): cold release 19.8 s,
cold max +1.0 K, 220-to-240 release 21.0 s, up max +0.8 K, down under 0.7 K, **PETG wait at the wiper 24.0 s, peak
+1.4 K**. The same values in Marlin mode peak +0.8 K, so Kalico's one-tick PWM delay and 5% hold cost about 0.6 K, and
the Marlin values break the 1.0 K margin (decision 13) in Kalico mode.

**Not done:** the Kalico-mode ranking (`--mode kalico --grid kit`, then `--grid near`), picking the seeds, and their
predicted releases. A run of `--grid kit --mode kalico` was started in the background writing
`.local/mpc/out/rank-kalico-kit.{txt,json}` (git-ignored); if the session was cleared it may or may not have finished
(about 12 min on 10 cores). Re-run it if the files are missing. Then: `--grid near`, check the top choices for noise
seeds 1-5 and for neighbours that also pass (not a cliff edge), log the seed with predicted wait, peaks and
the Marlin values as fallback. Then L3 needs A0 first (Ken's push).

**Guessed:**
- Caps in Kalico mode: cold max 1.5, step max 1.0, down under 1.0 as the kit, plus PETG-start peak 1.0 K (a 120 to 240
  step, so the step cap), ranked by PETG wait + 0.2 x up-step release. Decision 13 names only 1.0/1.5.
- Kalico's M109 release is a 1 s poll of `check_busy` (smoothed reading within 1 K, 1 s smoothing), first poll at the
  M109 send. The PETG scenario soaks from cold at 120 C from t=0.5 s, M104 S240 at 210.5 s and M109 30 s later, as in
  `real_petg_k05.log` (wiper 29-30 s after M104).
- No fan, no filament, sensor noise 0.2 K (the kit's), seed 1. A and R are the Marlin A 0.0654 and R in {0.2673, 0.35...}.
- The 5% PWM hold uses the real `Heater.set_pwm` with `min_pwm_change` 0.05 and `lost_update_tolerance` 3; Marlin mode
  has neither and does not round the PWM to 1/127.

## L2 (finish). Kalico-mode ranking and seed values (2026-12-21)

Code: `docs/dev/pc-harness/mpc/robust.py` (new: a candidate and its neighbours, noise seeds 1-5). Commands:
`rank.py --mode kalico --grid kit` (3528 settings, 126 within the caps), `--grid near` (780 settings, 73 within the
caps), `robust.py --cands ...`. Raw output in `.local/mpc/out/rank-kalico-{kit,near}.{txt,json}` (git-ignored).
Caps as before: cold max 1.5 K, step max 1.0 K, down under 1.0 K, PETG-start peak 1.0 K. Worse of the two plant fits
(L3.0, L2.0). The ranking key is PETG wait + 0.2 x 220-to-240 release.

**Seed (L3): `C17 M1 K0.03 D6`, R 0.2673, A 0.0654** (`dead_time: 6`, `side_heat_capacity: 1`, `side_transfer: 0.03`;
C and R only matter if `block_heat_capacity` and `sensor_responsiveness` are not already tuned to them).
Predicted, Kalico mode, worst of both fits and noise seeds 1-5:

| | Seed `C17 M1 K0.03 D6` | Marlin values `C16 M2 K0.05 D5.5` (fallback) |
|---|---|---|
| PETG wait at the wiper | 26-27 s (seeds 1-5: 26 26 26 27 26) | 24 s |
| PETG peak over 240 | +0.8 K (0.40-0.81) | **+1.6 K** (1.25-1.56) |
| Cold start: release after 200 C | 28.8 s | 20.8 s |
| Cold start: peak | +0.6 K | +1.0 K |
| 220 to 240: release / peak | 22 s / +0.7 K | 21 s / +1.1 K |
| 240 to 220: dip under 220 | 0.7 K | 1.0 K |
| Within the caps | 5 of 5 seeds | 0 of 5 (PETG peak, up max 1.1, down 1.0 at the cap) |

Seed 1 alone, Marlin values: wait 24.0 s, peak +1.4 K (as the entry above). The Marlin values stay the fallback
(plan: GATE 1 failing means Marlin values, then a re-rank), but in Kalico mode they exceed the 1.0 K margin and the
2 K cap is 0.4 K away on the worst seed, after allowing for the simulator reading overshoot 0.6-1.3 K low.

Robustness: the seed and all six neighbours (C +-1, D +-0.5, K one grid step: C16/C18, D5.5/D6.5, K0.05, M and R
fixed) pass the caps on all five seeds (C16 M1 K0.03 and C16 M1 K0.05 at D6 do too; 35 of 35 runs each). Only 5 of the
780 near-grid settings with M above 0 have all neighbours passing (seed 1); these three were checked on 5 seeds.
**D is the cliff.** At D5.5 the C18, C19 and C17 K0.05-0.07 settings fail their own D-0.5 neighbour: `C18 M1 K0.05 D5.5`
is the top of both rankings (wait 23 s, peak 1.0 K) but at D5 it peaks 2.0 K, and at C19 1.7 K. An underestimate of D
is the failure, an overestimate only costs time (D6.5 of the seed: wait up to 30 s, cold release 38.6 s). So the
seed takes D6, not the first-ranked D5.5.

Other observations:
- **M1, not the Marlin M2**, wins in Kalico mode: M2 settings that pass the caps rank behind M1 ones (`C15 M2 K0.03 D5.5`
  wait 26 s, peak 1.0). The M0 (no side mass) settings pass too, but their cold release is 46-54 s (the 1 K release
  window against slow ringing), against 20-30 s with M1.
- The cold-start release (28.8 s on the seed) is not in the ranking key and jumps in steps of about 25 s with the
  K and D (e.g. `C17 M1 K0.07 D6`: 42.6 s, `C17 M1 K0.1 D6`: 51.6 s), so K0.03 was also picked to stay low there.
- **The margin on the goal is thin.** Decision 1 asks for no worse than Marlin's 27.0 s at the wiper. The seed
  predicts 26-27 s; my Marlin-mode check read 26.6 s against the printer's 27.0 s (0.4 s low), so it may come out
  at 27 or just over. The faster neighbours (`C18 M1 K0.05 D6`: 24 s, peak 0.8 K, passes 5 of 5 seeds; `C18 M1 K0.05
  D5.5`: 23 s) have a failing D-0.5 neighbour or sit on the cap, which is why they are not the seed. GATE 1 decides.
- Not run: Gradle (no Android SDK on this machine). Python: 43 passed (`pytest docs/dev/pc-harness/mpc`).

**Guessed:**
- "Not a cliff edge" means: C +-1, D +-0.5 and K one grid step (0.03/0.05/0.07/0.1) all pass the caps on seeds 1-5,
  M and R held. The plan does not define it.
- Only the sensor noise seed varies (1-5); there is no variation of the plant, the fits, fan or filament.
- The seed R 0.2673 and A 0.0654 are the Marlin values the grids were built on, not re-measured.
- Preferring D6 over the first-ranked D5.5 for a 3 s slower predicted PETG wait is my judgement of the trade-off.

## L2 correction (2026-12-21)

The "Seed" paragraph of "L2 (finish)" says C and R "only matter if `block_heat_capacity` and `sensor_responsiveness` are
not already tuned to them". That is wrong. The ranking ran on the Marlin D-fitted lumped values C 17 (the grid value;
Marlin's stock-equivalent is 16.95), R 0.2673, A 0.0654 (`rank.py` `A_MEASURED`, `kalico_loop.simulate` passes C, R, A to
`block_heat_capacity`, `sensor_responsiveness`, `ambient_transfer`). The config held the older values from before dead
time and side mass existed: C 20.99, R 0.1397, A 0.0821. The seed's predictions hold only with all of C, R and A set,
together with D, M and K, so L3 sets all six. The same goes for A in the "Guessed" list there, which said the values
were "not re-measured": they are the Marlin values, and the config must be changed to them.

## L3. Seed the Aquila config (2026-12-21)

Commit: the one that adds this entry (hash in the push report). Pushed to `feat/mpc-lag` over SSH.

**A0 skipped (Ken, 2026-12-21).** No catch-up merge of `aquila` before L3. Reason: the other dev computer has only pushed
`feat/webrtc-camera` (origin tip 027bd29), which changes only the Android app and its tests; a trial merge of it into
`feat/mpc-lag` had no conflicts; `aquila` is unchanged at 591b538 (`git ls-remote` over SSH at the start of L3: aquila
591b538, `feat/mpc-lag` 449ebfa, `feat/webrtc-camera` 027bd29). The merge is still needed before GATE 1 (the APK is built
from `feat/mpc-lag` with `aquila` merged in), and `feat/webrtc-camera` is not merged into this branch.

Changed `firmware/printer-configs/voxelab-aquila-kalico.cfg`, `[extruder]`:

| option | before | now |
|---|---|---|
| `block_heat_capacity` | 20.99 | 17 |
| `sensor_responsiveness` | 0.1397 | 0.2673 |
| `ambient_transfer` | 0.0821 | 0.0654 |
| `dead_time` | (none) | 6 |
| `side_heat_capacity` | (none) | 1 |
| `side_transfer` | (none) | 0.03 |
| `fan_ambient_transfer` | 0.0821, 0.1106 | 0.0654, 0.1018 |

- **Mapping checked** in code: `rank.py`/`kalico_loop.py` C, R, A = Kalico `block_heat_capacity`,
  `sensor_responsiveness`, `ambient_transfer` (`kalico_loop.simulate`, `mpc_stub.make_profile`), D, M, K = `dead_time`,
  `side_heat_capacity`, `side_transfer`. The kit's klippy parses all six (below).
- **Fan: found, not scaled.** The Marlin tuned line (plan, `dc0002bc5`) is `... A0.0654 F0.1018 ...`. In the Marlin port
  (`kagebarton/Marlin` KT-Oct-2026, `M306.cpp` / `temperature.h`) `F` is the full-fan coefficient: `applyFanAdjustment(cf)`
  stores `cf - A`, and `A` is applied before `F`, so F 0.1018 is absolute, as Kalico's second breakpoint is. Kalico, with a
  `cooling_fan` and two or more breakpoints, uses the interpolated list instead of `ambient_transfer`
  (`control_mpc.py` around line 222), so the first entry must equal `ambient_transfer`: 0.0654. Old pair 0.0821/0.1106 went
  with the old A and is gone. The ranking had no fan, so the fan value is not simulated.
- Header (lines 19-23) and the comment above `control: mpc` rewritten: dead time and side mass now carry over, the seed is
  from a PC simulation and not yet confirmed (GATE 1), the Marlin fallback `C16 M2 K0.05 D5.5` (with R, A, fan unchanged)
  and the old lumped values C 20.99, R 0.1397, A 0.0821, fan 0.1106 are in the comment.

Tests (raw):
- `step-c-kit.sh <scratch>/kit` builds the kit from this worktree and writes `printer.cfg` from the firmware config.
  klippy on that `printer.cfg`: the log's config dump shows `block_heat_capacity = 17`, `sensor_responsiveness = 0.2673`,
  `ambient_transfer = 0.0654`, `dead_time = 6`, `side_heat_capacity = 1`, `side_transfer = 0.03`,
  `fan_ambient_transfer = 0.0654, 0.1018`; no `Config error`; it reached the MCU connect step and then looped on
  `Unable to open serial port` (no printer on this machine; no heater can run). To get past the MCU constructor the
  kit copy of `mcu.py` (in the scratch dir, not the repo) listed an empty directory holding a symlink to `/dev/null`.
- Negative control: the same `printer.cfg` with `dead_time: 99` stops with `Config error` ...
  `Option 'dead_time' in section 'extruder' must have maximum of 8.0`.
- `.local/mpc/venv/bin/python -m pytest docs/dev/pc-harness/mpc -q`: 43 passed (1.3 s).
- `rank.py --mode kalico --one 17 1 0.03 6` (seed 1): cold release 24.8 s, cold max +0.5 K, 220-to-240 release 21.0 s,
  up max +0.5 K, down under 0.5 K, **PETG wait 26.0 s, peak +0.8 K**. This agrees with "L2 (finish)" (26-27 s, +0.8 K).
- Gradle: not run (no Android SDK on this machine). Not run: anything on the printer.

**Guessed:**
- The fan value 0.1018 with A 0.0654 is Marlin's tuned pair, but I did not check that it suits Kalico's fan model; it only
  matters with the part fan on. Part fan on is not in the ranking.
- A first-breakpoint 0.0654 equal to `ambient_transfer` is my reading of the Kalico code (the list replaces the scalar
  once a fan is set); not tested with a fan running.
- "C 17" is the grid value the ranking used; Marlin's lumped value is 16.95. I did not re-rank at 16.95.
- The kit test proves the config parses and the options are validated, not that the heater behaves: that is CHECK-150.

**For Ken (not done, not in the plan):**
- Stock `MPC_CALIBRATE` now saves 0 for `dead_time`, `side_heat_capacity` and `side_transfer` when any lag was set. You may
  prefer a warning only.
- `PID_PROFILE SAVE` is not hooked, because Kalico refuses to save MPC profiles.
- The predicted PETG wait for this seed is 26-27 s against the 27.0 s goal. The margin is thin.

## A0. Catch up with `aquila` (2026-12-21)

Commit: `1900040` (merge of `origin/aquila` at `edd5738` into `feat/mpc-lag`). Pushed over HTTPS.

- Clean merge, no conflicts. `aquila` had moved 24 commits past the branch base `591b538`: the one-branch-per-feature
  process, the fork CI workflow, and the archived plans. The merge deletes `docs/dev/aquila-plan.md`,
  `dwin-ui-plan.md` and `webrtc-camera-plan.md` here (now tags `archive/aquila-plan`, `archive/dwin-ui-plan`; the camera
  plan lives on `feat/webrtc-camera`). `feat/webrtc-camera` is still not merged into this branch.
- CI on the push (run 50926198558): green, `tests=588 failed=0 skipped=4`.
- `test_mpc_lag.py` and the rest of `docs/dev/pc-harness/mpc`: **not run.** `setup.sh` could not clone the tuning kit on
  this computer: `Host key verification failed` (github.com is not in `known_hosts` here; the script clones over SSH). The
  host-key check was not bypassed. The merge touches no file the harness tests read, so the 43 passed in L3 should still hold,
  but that is not shown.
- The plan's P0 note said the DWIN "Later" note goes into `dwin-ui-plan.md` at the merge. That file is now an archive tag
  and `feat/dwin-control` keeps its own copy, so the note needs a new home (Ken's call).
- The **Open branches** line for this branch on `aquila` still says "24 commits behind"; it is on `aquila`, not edited here.

**Guessed:** none; the spec was silent on the `dwin-ui-plan.md` deletion, and I left it as `aquila` has it.

**A0 follow-up (2026-12-21).** The harness tests now run on this computer. `setup.sh` was run with
`KIT_REMOTE=https://github.com/kagebarton/MriscocProUI.git` (this computer has no GitHub SSH key; `gh` is logged in over
HTTPS). Kit at `0fa1a6e69`. `.local/mpc/venv/bin/python -m pytest docs/dev/pc-harness/mpc -q` on `1900040`: 43 passed
(3.2 s). This replaces the "not run" line above.

## CHECK-150 (2026-12-21)

Run on this PC, on `977baff`, with Ken present. Kit `.local/check150-kit` (`docs/dev/pc-harness/setup.sh` plus
`firmware/printer-configs/voxelab-aquila-kalico.cfg` with only the serial path changed; klippy's config dump shows C 17,
R 0.2673, A 0.0654, D 6, M 1, K 0.03, fan 0.0654/0.1018). Driver `docs/dev/pc-harness/mpc/check150.py` (hotend only, heater
off on any exit, abort at target + 5 K). Data: `docs/dev/test-data/2026-12-21-mpc-150.log` (every 2 s).

- **Run 1, cold start** (hotend 20.3 C, bed 21.8 C, bed never touched): `M104 S150` at t=0; reading within 1 K of 150 at
  65.1 s; 300 s hold; `M104 S160` at 365.3 s; within 1 K of 160 at 388.3 s; 120 s hold. Peak 150.84 C at 114.9 s (+0.84 K);
  after the first 60 s of the hold the reading stayed in 149.95 to 150.61. The 160 C step peaked at 160.20 C (+0.20 K).
- The driver then stopped itself at 508.8 s on `M104 S150`: its +5 K check compared the 160 C reading with the new 150 C
  target. That is a driver bug (fixed, the check now applies only once the reading has been within 1 K of the target), not a
  printer fault; it sent heater off. The 160 to 150 step was therefore not in run 1.
- **Run 2, hot start** (hotend 124 C, heater off): `M104 S160`, within 1 K at 35.1 s, 120 s hold, peak 160.38 C (+0.38 K);
  `M104 S150`, within 1 K at 195.1 s (cooling by itself, 39.6 s), 120 s hold, reading 149.8 to 151.0 over the hold; `M104 S0` at the end. No `Timer too close`, no shutdown, no error in klippy.log;
  klippy stopped by SIGINT afterwards.
- **Pass criterion (no error, peak within 2 K): met.** Worst peak over target: +0.84 K cold start, +0.38 K up-step, +1.0 K at the
  entry of the down-step's band.
- **Replay** (`docs/dev/pc-harness/mpc/replay_check.py`, `kalico_loop.py` mode kalico, seed settings, run 1 to 508 s, same
  target schedule, the loop's smoothed reading against the logged `extruder.temperature`, sensor noise 0.2 K seed 1):
  - room 23 C (kalico_loop's constant): L3.0 plant rms **1.07 K** (max 3.62 K at 49 s), L2.0 plant 0.99 K. Heat-up 0 to 65 s
    rms 2.3 K, the simulation ahead by 1.9 K on average; hold 65 to 365 s 0.82 K; 160 step 0.81 K; 160 hold 0.20 K.
  - room 20.3 C (the measured start): L3.0 **0.71 K** (max 2.68 K at 73 s), L2.0 0.77 K. Heat-up 0.80 K; hold 0.78 K.
  - The T1 gate is at most 0.6 K rms; neither number meets it. The error is largest at the heat-up knee (t about 49 to 73 s),
    where the real reading reached 150 later than the simulation. Run 2 is not replayed: it starts hot, and `kalico_loop`
    starts every run at room temperature.
- Not done: GATE 1; any run above 160 C.

**Guessed:**
- Hold times for the 160 and return-to-150 steps (120 s each): the plan gave none.
- A step counts as reached within 1 K of its target (the plan did not define it).
- Run 2 stood in for the missing down-step of run 1, from a hot start, so the down-step began at 160 C after a 124 C start,
  not after a continuous 150, 160, 150 sequence.
- The replay uses the smoothed reading (what the status reports) against the loop's smoothed reading; the plan did not say.

## CHECK-150 analysis: replay gap, plant versus loop (Opus, 2026-12-21)

Analysis only, no Kalico or config change. Data: `docs/dev/test-data/2026-12-21-mpc-150.log` (run 1 at 0.5 s from the
kit's `run1.csv`), the kit's Marlin logs and fits (`.local/mpc/mpc-tuning`, `0fa1a6e69`). Scripts (not committed, kept in
`.local/mpc/analysis-2026-12-21/` on this computer; `sim2.py` is `kalico_loop.simulate` with a start state, a heater-power
scale and a reading conversion): `openloop.py`, `hold.py`, `knee.py`, `heatup.py`, `steady.py`, `replay2.py`, `envtest.py`,
`rankmod.py`. Seed setting throughout (C17 R0.2673 A0.0654 D6 M1 K0.03), Kalico mode, sensor noise 0.2 K seed 1.

**Correction to "CHECK-150".** "The real reading reached 150 later than the simulation" holds only for the room-23 C replay,
which starts the simulated hotend at 23 C against the logged 20.27 C, 2.7 K ahead for the whole heat-up. At room 20.3 C the
real reading reaches 150 first; the simulation is behind by up to 2.7 K (at 73 s) and creeps up 147 to 150 C over 65 to 120 s.

**Thermistor curves.** Kalico `Generic 3950` (3-point fit 25/100k, 150/1770, 250/230) against Kalico's own beta 3950
(25 C, 100k), 4.7k pull-up, same ADC value; beta 3950 matches Marlin `thermistor_11.h` (Marlin `TEMP_SENSOR_0 11`) within
0.95 K at every table point 20-300 C.

| Kalico `Generic 3950` reads | Marlin table 11 reads | | Marlin reads | Kalico reads |
|---|---|---|---|---|
| 100 | 100.5 | | 100 | 99.5 |
| 120 | 122.1 | | 120 | 118.1 |
| 150 | 155.5 | | 150 | 145.1 |
| 160 | 167.0 | | 160 | 153.9 |
| 200 | 214.5 | | 200 | 188.0 |
| 240 | 264.5 | | 240 | 220.7 |

The config comment above `sensor_type: Generic 3950` says it is Marlin's sensor. Kalico has not heated this hotend above
160 C (archive/aquila-plan: `MPC_CALIBRATE` and heated prints deferred to the garage).

**Heater power and first tick.** Full power from cold, time from heater on to each reading (Kalico run 1 starts at 20.3 C;
cold1 at 22.3, side_cold1 at 27.4):

| reading | 40 | 60 | 80 | 100 | 120 |
|---|---|---|---|---|---|
| Kalico run 1 | 15.0 s | 22.0 | 28.5 | 36.0 | 43.1 |
| Marlin cold1.log | 14.0 | 21.0 | 27.0 | 34.0 | 42.0 |
| Marlin side_cold1.log | 13.0 | 20.0 | 27.0 | 33.0 | 40.0 |

Closed-loop replay (room 20.3, L3.0) against the log: within 1.3 K up to 45 s; full power until 43 s in both.

**Power at the knee and the hold** (log 0.5 s samples; simulation room 20.3, L3.0; mean duty):

| t (s) | 44-65 | 65-95 | 95-125 | 125-155 | 185-215 | 245-275 | 335-365 | 390-508 (160 C) |
|---|---|---|---|---|---|---|---|---|
| log | 0.301 | 0.166 | 0.130 | 0.120 | 0.112 | 0.108 | 0.107 | 0.120 |
| simulation | 0.308 | 0.238 | 0.187 | 0.178 | 0.171 | 0.166 | 0.167 | 0.179 |

klippy Stats agree (extruder pwm 0.107-0.113 at 150 C). Run 2 holds: 160 C 0.115-0.116, 150 C 0.097-0.103.
Plant steady-state duty (both fits, room 20.3/23): 150 C 0.161-0.166, 160 C 0.172-0.178, 220 C 0.236-0.239, 240 C
0.255-0.259. Marlin logs, settled holds: 220 C 0.231-0.235, 240 C 0.256-0.262 (cold1, steps1, side_cold1); 120 C soak
after cooling from 167-207 C (real_petg_k05, real_start), 20 s bins from settling: 0.094, 0.108, 0.110, 0.115, 0.114 and
0.095, 0.108, 0.107 (still rising).

Open loop (plant driven by the logged power, room 20.3/23, power x1/0.95/0.9): within 2.3 K over 0-65 s at 53 W, then
20-37 K low over the hold. 53 W fits the heat-up best of the three.

**Replay by window** (rms / mean of simulation minus log, K; run 1, room 20.3):

| plant | reading | all 0-508 | 0-65 | 65-125 | 125-365 | 365-508 |
|---|---|---|---|---|---|---|
| L3.0 | as is | 0.71 / -0.21 | 0.80 / -0.45 | 1.69 / -1.51 | 0.21 / +0.02 | 0.49 / +0.08 |
| L3.0 | Marlin to Kalico | 1.02 / -0.42 | 1.67 / -1.19 | 2.31 / -2.06 | 0.23 / -0.04 | 0.29 / -0.02 |
| L2.0 | as is | 0.77 / -0.25 | 0.97 / -0.64 | 1.78 / -1.60 | 0.21 / -0.00 | 0.48 / +0.08 |
| L2.0 | Marlin to Kalico | 1.02 / -0.43 | 1.74 / -1.34 | 2.25 / -2.13 | 0.21 / -0.01 | 0.27 / +0.00 |

65-508 as one window: L3.0 0.70, L2.0 0.73. "Marlin to Kalico" passes the plant's sensor through the table above before
the controller and the comparison.
Plant loss A x0.65 (all temperatures): L3.0 all 0.95 (as is) / 0.58 (converted), L2.0 0.86 / 0.49; 0-65 s mean +1.46 /
+0.68 K (overshoots the real heat-up). Environment leak ke x0.4/0.3/0.24 instead: hold duty 0.134-0.150 (log 0.107), 65-125
s still -1.4 to -2.1 K, all 0.74-1.04.

**Ranking under a lower-loss plant** (`rankmod.py`, `rank.py` caps and key, near grid 780 settings, worst of both fits,
seed 1; plant A x0.65 in both fits):

| controller A | seed C17 M1 K0.03 D6 | Marlin C16 M2 K0.05 D5.5 | within caps | seed rank |
|---|---|---|---|---|
| 0.0654, current plants | wait 26.0 s, peak +0.8, cold max +0.5 | 24.0 s, +1.4, +1.0 | (L2 finish: 73) | 1st pick |
| 0.0654, loss x0.65 | 20.0 s, +2.5, +2.8 | 18.0 s, +3.5, +4.5 | 0 | none |
| 0.0425, loss x0.65 | 23.0 s, +0.7, +0.3 | 21.0 s, +1.5, +1.2 | 101 | 31 |
| 0.0480, loss x0.65 | 21.0 s, +1.1, +0.7 | 20.0 s, +2.2, +2.0 | 33 | outside caps |

Top under A 0.0425: C18 M1 K0.03 D5.5 (wait 20 s, peak +1.0), C18 M1 K0.1 D6 (20 s, +0.5); several M0 settings pass with
cold releases of 50 s. Measured indoor A at 150 C: 53 x 0.107 / (150 - 20.3) = 0.044.

- Not done: run 2 replay (side-mass and surroundings temperatures at its 124 C start unknown); a refit; anything on the
  printer.

**Guessed:**
- The plant loss change modelled as a flat scale on A (or on ke); neither reproduces both the heat-up and the hold.
- Room 20.3 C taken from the hotend's reading at the start (bed read 21.8 C).
- The A check's 5% band (decision 16) is from the A 0.048 row (about 10% off fails the 1.0 K margin), not a finer sweep.

## L4. Hotend thermistor on beta 3950 (2026-12-21)

Commit: the one that adds this entry.

Changed `firmware/printer-configs/voxelab-aquila-kalico.cfg`: new section `[thermistor Marlin beta 3950]`
(`temperature1: 25`, `resistance1: 100000`, `beta: 3950`), `[extruder]` `sensor_type` set to it (was `Generic 3950`), and
the comment that called `Generic 3950` Marlin's table replaced. Bed sensor and every MPC value unchanged.

Test (raw): kit from `docs/dev/pc-harness/setup.sh` in a scratch directory, `printer.cfg` = the firmware config as it is.
- klippy's config dump shows `[thermistor Marlin beta 3950]` with `beta = 3950`, `resistance1 = 100000`,
  `temperature1 = 25`, and `sensor_type = Marlin beta 3950` in `[extruder]`; no `Config error`; it reached the MCU
  connect step (`Unable to open serial port`).
- Negative control, `sensor_type: Marlin beta 395O`: `Config error`, `Unknown temperature sensor 'Marlin beta 395O'`.
- The app's `mcu.py` replaces any `/dev/` `serial:` with the one device in the TTY directory, which the kit's `setup.sh`
  sets to `/dev/serial/by-id`; the printer's adapter was plugged in and another session's klippy had it open. The
  scratch copy of `mcu.py` therefore listed a directory holding only a symlink to `/dev/null`. No real port was opened.
- Not run: anything on the printer (the phone takes this with the GATE 1 build).

**Guessed:**
- The section name `Marlin beta 3950` (the plan gave none).
- The "within 1 K from 20 to 300 C" and the 5.5 K / 24.5 K figures in the comment are copied from "CHECK-150 analysis",
  not recomputed here.

## H1. Harness replay: start, room and Generic 3950 (2026-12-21)

Commit: the one that adds this entry. No Kalico change.

- `kalico_loop.simulate` takes `room` (default 23 C, so `rank.py` is unchanged), `start` (hotend at t=0, default the
  room) and `read` (what the controller reads for a plant temperature). `kalico_loop.generic_3950()` builds the
  `Generic 3950` reading of the beta 3950 plant from Kalico's `thermistor.py`.
- `replay_check.py`: `--room`, `--start` (default: the first logged reading), `--generic-3950`; reads check150.py's csv
  or the first run of the test-data log; prints the analysis entry's windows. The `T_AMBIENT` environment variable is gone.

CHECK-150 command: `replay_check.py <run> 508 17 0.2673 0.0654 6 1 0.03 0:150 365.3:160 --room 20.3 [--generic-3950]`.

Table reproduction on `.local/check150-kit/run1.csv` (0.5 s):
- "as is" rows: all 20 rms/mean figures equal the analysis table, with `--start 20.3`.
- "Marlin to Kalico" rows: all 20 equal, with `--start 20.049`.

**Correction to "CHECK-150 analysis".** Its "Marlin to Kalico" rows started the plant at 20.3 C on the beta 3950 scale,
which reads 20.05 on `Generic 3950`; the log starts at 20.27, which is 20.51 C on beta 3950. With the start taken from
the log (the default), `--generic-3950 --room 20.3`:

| plant | all 0-508 | 0-65 | 65-125 | 125-365 | 365-508 |
|---|---|---|---|---|---|
| L3.0 | 0.98 / -0.37 | 1.55 / -1.00 | 2.27 / -2.12 | 0.21 / +0.03 | 0.29 / -0.01 |
| L2.0 | 0.98 / -0.41 | 1.65 / -1.17 | 2.18 / -2.01 | 0.25 / -0.06 | 0.27 / +0.01 |

For comparison, one-off (not in the tool): the log's readings and targets rewritten to beta 3950 (targets 155.5, 167.0),
controller reading beta, room 20.3, errors in beta-scale K: L3.0 all 0.87 / -0.27, L2.0 0.94 / -0.36.

`pytest docs/dev/pc-harness/mpc`: 48 passed (the four table rows on the committed log within 0.03 K, plus the two curves).
`rank.py --mode kalico --one 17 1 0.03 6`: PETG wait 26.0 s, peak +0.8 K, as in L3.

**Guessed:**
- `--generic-3950` reads the plant through the `Generic 3950` curve and leaves the log as recorded. The plan says
  "convert a log ... to the beta 3950 scale"; rewriting the log neither reproduces the table nor gives the controller
  the readings it saw.
- With `--start` and `--room` apart, heater, block, side mass and sensor start at `--start`, the surroundings node at the
  room. The plan does not say.
- `--room` defaults to the start temperature (a cold hotend has sat in the room).

## The seed at 150 C on the printer (2026-12-26, Claude Sonnet 5.6)

Step 11 of the combined printer session: `heat.py check150` over Moonraker, on build 2 (`test/printer-session` at
`ecfd93b`), indoors, fan off. Data: `test-data/2026-12-26-mpc-check150-seed.log`. The phone's Kalico loaded the seed
(C 17, R 0.2673, A 0.0654, D 6, M 1, K 0.03) on the beta 3950 curve.

**Pass: no error, heaters off and confirmed.** 149 C at 60 s, peak 150.8 C at 99 s, 150.0 to 150.6 C over the last
180 s. Bed 22.0 to 22.3 C, never driven. This checks the sensor curve and the script, not the MPC tuning.

Mean duty over the last 180 s was 0.102, so A = 53 x duty / (150.1 - 22.7) = 0.043 W/K (room taken as the cold
hotend's reading, no thermometer). CHECK-150 gave 0.041 on 2026-12-21, also indoors. Nothing changes: ruling 16 judges
A at 240 C in the garage (G1).

## G1: heat loss at 240 C in the garage (2026-12-26, Claude Sonnet 5.6)

`heat.py g1 --room 16` over Moonraker, run by Ken on build 4 (`test/printer-session` at `de8e28d`), after G0. Hotend
only, empty, part fan off. Data: `test-data/2026-12-26-mpc-g1.log`. The phone's Kalico loaded the seed (C 17,
R 0.2673, A 0.0654, D 6, M 1, K 0.03) on the beta 3950 curve.

Room: the thermometer read 16 C inside the enclosure (front panel on, as Ken prints) before the run; the garage was
about 13 C. The cold hotend read 16.9 C and the bed 16.3 C. No reading was noted at the end.

Script output:

    cold start: M109 returned after 94.1 s, peak +1.9 K
    reading 240.29 C, duty 0.1833, room 16.0 C: loss 0.0433 W/K
    -33.8% from the configured 0.0654: set ambient_transfer and the first fan_ambient_transfer value to 0.0433,
    and recheck on the PC (rank.py --one) before G2
    heaters off, confirmed

**The A check misses (ruling 16's band is about 5%): measured A 0.0433 W/K.** Nothing was changed: A is not yet set,
and `rank.py --one` and G2 have not run.

From the CSV:

- The hold had settled. Mean duty in the last three 60 s windows was 0.184, 0.183 and 0.183.
- The room does not decide it: 13 C gives 0.0427, 17 C gives 0.0435.
- It agrees with the indoor runs at 150 C: 0.041 (2026-12-21) and 0.043 (2026-12-26). The garage did not bring the loss
  up to the Marlin figure.
- Cold start: full power until 81 s, 240 C first read at 96 s, peak 241.9 C at 158 s, lowest 239.5 C after it. A is
  51% above the measured loss here, about the case ruling 16 says fails the seed.
- For T1: `replay_check.py`'s loader wants `check150.py`'s columns, so it does not read `heat.py`'s CSV as it is.

## G1 read: new A, fan value, plant fits (2026-12-26, Claude Opus 5.6)

Analysis only: `printer.cfg` unchanged, G2 not run, nothing sent to the printer. Data: `test-data/2026-12-26-mpc-g1.log`
and, new, `test-data/2026-12-26-mpc-g1-cooldown.log` (heater off, 240 to 116 C). Scripts and the refitted plants are in
`.local/mpc/analysis-2026-12-26/` on this computer, not committed.

**The lower loss is real, not a duty error.** Cooling with the heater off, rate / (reading - room), 12 s windows, from
20 s after the heater went off (Marlin room taken as 23 C):

| reading | Marlin (cold1, real_start, real_petg_k05) | G1 | ratio |
|---|---|---|---|
| 222 / 221 C | 0.0046 /s | 0.0027 /s | 0.58 |
| 202 C | 0.0041 | 0.0025 | 0.60 |
| 186 C | 0.0040-0.0041 | 0.0026 | 0.63 |
| 163-165 C | 0.0036-0.0038 | 0.0022 | 0.59 |

The duty at 240 C gave 0.66 (0.0433 / 0.0654). Cause not known.

**Plant fits on G1.** Closed loop, seed as run, room 16; rms / mean of simulation minus log, K. "A" scales the block's
loss, "ke" the leak from the air around the block to the room, "Ce" that air's heat capacity, "C" the hotend's heat
capacities. Each was fitted open loop to G1's heat-up, hold and cool-down together:

| plant | scales L3.0 ; L2.0 | L3.0 all | L2.0 all | L3.0 0-80 s | 80-130 | 130-394 | peak | duty |
|---|---|---|---|---|---|---|---|---|
| as fitted | - | 1.38 | 1.40 | 1.68 / -0.50 | 2.26 / -2.22 | 1.01 / -0.65 | +0.7 ; +0.5 | 0.266 ; 0.265 |
| A | 0.67 ; 0.71 | 2.73 | 2.28 | 4.80 / +3.90 | 4.56 / +2.64 | 0.37 / +0.04 | +2.1 ; +2.0 | 0.187 ; 0.197 |
| A, ke, Ce | 0.95 0.26 0.38 ; 0.94 0.27 0.42 | 0.82 | 0.78 | 1.09 / +0.86 | 1.33 / +0.06 | 0.54 / +0.29 | +1.8 ; +1.7 | 0.179 ; 0.178 |
| A, ke, C | 0.80 0.23 0.99 ; 0.76 0.32 1.03 | 1.91 | 0.62 | 3.31 / +2.85 | 3.11 / +1.25 | 0.52 / +0.12 | +1.5 ; +1.7 | 0.181 ; 0.179 |
| **printer** | | | | | | | **+1.9** | **0.183** |

- Open loop on the logged power, the plants as fitted are 37 K low over the hold and 55 K low in the cool-down. With A, ke,
  Ce fitted: 0.72 (L3.0) and 0.81 (L2.0) over the whole run.
- The 150 C run of 2026-12-26 (room 22.7), not used in the fit, closed loop, plants with A, ke, Ce: 0-50 s 0.46-0.62,
  50-100 s 1.45-1.55, 100-300 s 0.55-0.57. Open loop they miss it by 7 K, so the fit is not good for all conditions.
- T1's limit is 0.6 K: the kit's fits miss it, and so does every refit here.

**Ranking.** Repo tool, unchanged (`rank.py --mode kalico --one 17 1 0.03 6`, A 0.0654, old plants): wait 26.0 s, peak
+0.8, as before. It has A and the plants fixed in the file, so this says nothing about G1. With `A_MEASURED` and `PLANTS`
replaced (room 16, noise seeds 1-5, worst of the two fits; caps of decision 13; range over the seeds):

| plants | setting | A | PETG wait | PETG peak | cold max | cold release | caps |
|---|---|---|---|---|---|---|---|
| A, ke, Ce | seed C17 M1 K0.03 D6 | 0.0433 | 27-30 s | +0.1 to +0.4 | +0.7 | 59-70 s | 5/5 |
| A, ke, Ce | seed | 0.0455 | 26-27 | +0.3 to +0.7 | +0.8 | 55-66 | 5/5 |
| A, ke, Ce | seed | 0.0480 | 25-26 | +0.5 to +1.0 | +0.9 | 50-54 | 5/5 |
| A, ke, Ce | Marlin C16 M2 K0.05 D5.5 | 0.0433 | 23-24 | +0.3 to +0.5 | +0.4 | 26-54 | 5/5 |
| A, ke, C | seed | 0.0433 | 26-29 | +0.2 to +0.6 | +0.7 | 63-75 | 5/5 |
| A, ke, C | seed | 0.0455 | 25-27 | +0.4 to +0.7 | +0.7 | 57-68 | 5/5 |
| A, ke, C | Marlin | 0.0433 | 24 | +0.6 to +0.8 | +0.5 | 22 | 4/5 |

- Seed at the configured A 0.0654 (noise seeds 1-3, both refits): cold max +1.8 to +2.0, PETG peak +2.0 to +2.1, wait
  22-23 s.
- Check: those plants give G1's own cold start (A 0.0654) +1.8 to +2.0 K and release 19-21 s after 200 C. The printer did
  +1.9 K and 18.8 s.
- New A on the old plants (A 0.0433): the PETG wait never ends within the run, peak -0.9.
- `rank.py` assumes 30 s from `M104` to the wiper. `heat.py g2` starts its clock when the head arrives; how long Kalico's
  `G28` and approach take is not measured. Longer shortens the wait.

**Verdict (for Ken, nothing applied):**

1. `ambient_transfer` and the first `fan_ambient_transfer` value: **0.0433** (ruling 16).
2. Second value: leave 0.1018 for now, **unverified**. G1 and G2 run with the part fan off, so only the first value is used.
   Scaled like A it would be 0.067; with Marlin's step above A (0.0364) kept, 0.080. Measure it at 240 C with the fan on
   before the first print (G6).
3. The plant fits do not hold for this loss. Ruling 15's refit (Marlin plus garage logs) is due before T1. G2 does not wait.
4. If G2 fails on the wait: the Marlin D, M, K, C with A 0.0433 (plan's fallback, new A).

**Guessed:**
- Room 16 C for the whole cool-down (no end reading). 13-17 C moves A by about 1.5%.
- Which plant parameters may move (A, ke, Ce, C). That the surroundings changed and not the block is what fits best, not
  something seen on the printer.
- `kalico_loop.simulate` leaves its last tick unset when the run length is a multiple of 0.3 s; `rank.py`'s 330 s PETG run
  is one. It only matters if `M109` has not released by then. Not fixed.

## Correction: G1 ran without the hotend's own fan (2026-12-26, Claude Opus 5.6)

Ken, after "G1 read": the hotend (heatsink) fan had been disconnected for the indoor tests and was not reconnected before
G1. It is connected now. This is the likely cause of the low loss, to be confirmed by a repeat of G1.

- **The verdict of "G1 read" is withdrawn.** 0.0433 W/K is the loss with that fan off, not a value to set. `ambient_transfer`
  0.0654 and `fan_ambient_transfer` 0.0654, 0.1018 stay. `printer.cfg` was never changed.
- **G1 is void as ruling 16's A check** and is repeated from cold before G2. Its log and cool-down stay as a record of the
  fan-off case; they are not to be used for ruling 15's refit or for T1.
- "The plant fits do not hold" is withdrawn too: G1 did not test them on the hotend as it prints. The repeat does.
- The 150 C run of 2026-12-26 was indoors, so also fan off. CHECK-150 (2026-12-21) gave the same low loss (0.041-0.044),
  which suggests the same, not confirmed. If so, its replay gap has this cause as well.

## G1 repeat: the hotend fan was the cause, A holds (2026-12-26, Claude Opus 5.6)

`heat.py g1 --room 14.6`, run by Ken at 21:34 on build 4 (`de8e28d`), hotend fan connected, otherwise as the void G1: garage,
enclosed, empty, part fan off, seed settings (C 17, R 0.2673, A 0.0654, D 6, M 1, K 0.03). Data:
`test-data/2026-12-26-mpc-g1-repeat.log` and `test-data/2026-12-26-mpc-g1-repeat-cooldown.log` (240 to 107 C, heater off).
`printer.cfg` unchanged, G2 not run. Scripts: `.local/mpc/analysis-2026-12-26-repeat/` on this computer, not committed.

**Every earlier Kalico run was fan-off.** Ken confirms the hotend fan was unplugged for all indoor runs of this build, so
CHECK-150 (2026-12-21) and the 150 C run of 2026-12-26 as well as the void G1. Their losses (0.041-0.044 W/K) and
CHECK-150's replay gap are of a hotend that never prints. None of the three is used for a refit or for T1. This replaces
"suggests the same, not confirmed" in "Correction". The two 150 C runs still pass what they checked (no error, peak within
2 K, the sensor curve).

**A = 0.0622 W/K, 4.9% under 0.0654** (last 180 s: 239.96 C, duty 0.2646). Inside ruling 16's band, at its edge.

| | value |
|---|---|
| last three 60 s windows | 0.0626, 0.0620, 0.0620 |
| room 13 / 14 / 14.6 / 15.5 / 17 C | 0.0618, 0.0621, 0.0622, 0.0625, 0.0629 (-5.5, -5.1, -4.9, -4.5, -3.8%) |
| standard error of the duty (20 s blocks) | 0.0016, or 0.6% of A |
| bed (never driven) over the run | 14.6 to 15.4 C |

Cold start (hotend at 17.6 C, not quite cold): `M109` returned after 99.1 s, 240 C first read at 103 s, peak 240.6 C at
221 s, lowest after it 239.3 C. The void run: 94.1 s and +1.9 K.

**Heater-off cooling**, rate / (reading - room), /s, method of "G1 read" (Marlin room taken as 23 C):

| reading | Marlin (cold1, real_start, real_petg_k05) | repeat | void G1 |
|---|---|---|---|
| 215-228 C | 0.0046 | 0.0043 | 0.0027 |
| 195-210 | 0.0041-0.0045 | 0.0039 | 0.0026 |
| 180-193 | 0.0040 | 0.0039 | 0.0025 |
| 157-172 | 0.0038 | 0.0036 | 0.0021 |
| 140-157 | 0.0035-0.0036 | 0.0035 | 0.0021 |
| 120-140 | 0.0036-0.0037 | 0.0035 | 0.0021 |

The repeat is 1 to 14% under Marlin, mostly about 5%, the same direction and size as A.

**Replay (T1's measure), plants as fitted, no scaling.** `replay_check.py <run> 398.9 17 0.2673 0.0654 6 1 0.03 0:240 --room 14.6`,
the csv rewritten to its columns with t=0 at `M109` (0.21 s); rms / mean of simulation minus log, K:

| plant | all | 0-65 s | 65-125 | 125-365 | 365-398 | worst | duty (log 0.265) | release (log 99.1 s) |
|---|---|---|---|---|---|---|---|---|
| L3.0 | **0.57** / +0.13 | 0.65 / +0.17 | 1.11 / +0.36 | 0.31 / +0.03 | 0.45 / +0.36 | 2.65 at 86 s | 0.269 | 111 s |
| L2.0 | **0.59** / +0.07 | 0.55 / 0.00 | 1.20 / +0.38 | 0.31 / -0.02 | 0.45 / +0.37 | 2.95 at 86 s | 0.268 | 107 s |

- Both are inside 0.6 K, with little margin. Noise seeds 1-5: 0.55-0.59 (L3.0), 0.56-0.62 (L2.0). Room 15.5 instead: 0.62, 0.63.
- Clock: the heater came on 0 to 0.26 s after the t=0 used, which moves the simulation later; 0.1 to 0.3 s of that gives
  0.50-0.60 over all seeds. The other way, +0.2 s gives 0.69-0.75.
- Simulated release over the seeds is 102 to 119 s: the reading creeps through 239 C, so noise decides it.
- Open loop on the logged power, which is not T1's measure: 0-80 s 0.6-0.7 K, hold 0.6-0.9 K, then the plants cool too
  fast: 2.7 K rms over the first 100 s of the cool-down, 4.5-5.4 K after that.
- Ended at 398.9 s because of `simulate`'s unset last tick (see "G1 read", Guessed), which at 399 s gives a false 192 K.

**The seed in `rank.py`'s scenarios** (A 0.0654 kept, worst of both fits, noise seeds 1-3; limits: wait 27.0 s and +2 K on
the printer, +1.0 K in the simulator):

| plant loss | room | PETG wait | PETG peak | cold max |
|---|---|---|---|---|
| as fitted | 14.6 C | 26-27 s | +0.6 to +0.8 | +0.5 |
| x0.95 | 14.6 C | 25-26 s | +0.7 to +1.0 | +0.6 |
| as fitted | 23 C | 26 s | +0.6 to +0.8 | +0.6 |
| x0.95 | 23 C | 25 s | +0.8 to +1.0 | +0.8 |

One of the 12 runs (x0.95, 14.6 C, seed 1) is just over the simulator's 1.0 K cap. The wait is the tighter limit for G2.

**Verdict:**

1. A holds: `ambient_transfer` 0.0654 and `fan_ambient_transfer` 0.0654, 0.1018 stay. G2 is next, on build 4.
2. No refit (ruling 15). G1's part of T1 passes; G2's log still has to be replayed before T1 is called passed.
3. The part-fan value 0.1018 is Marlin's and has not been measured on Kalico. G2 runs with that fan off. Measure it after G2
   and before the first print that uses the fan (session plan, G6): hold 240 C with the part fan at full, nozzle low over
   the bed as in a print, A from the settled duty as here.

**Guessed:**
- Room 14.6 C for the whole run and cool-down (one reading). The enclosure warmed about 1 K, by the bed sensor.
- Marlin's room of 23 C in the cooling table was never measured; colder logs would put their rates lower, closer to these.
- Which logs count for T1: read as both of GATE 1's runs, since the plan says "logs".

## G2 read: the PETG start passes, the replay (T1) misses (2026-12-27, Claude Opus 5.6)

`heat.py g2`, run by Ken at 10:29 on build 4 (`de8e28d`), garage, enclosed, empty, part fan off, seed settings (C 17, R 0.2673,
A 0.0654, D 6, M 1, K 0.03), cold start at 12.3 C. Data: `test-data/2026-12-27-mpc-g2.log` and
`test-data/2026-12-27-mpc-g2-cooldown.log`. `printer.cfg` unchanged. Scripts: `.local/mpc/analysis-2026-12-27-g2/` on this
computer, not committed.

**Against decision 1:**

| | G2 (Kalico) | Marlin, `real_petg_k05.log` | limit |
|---|---|---|---|
| wait at the wiper | **16.0 s** | 27.0 s | 27.0 s |
| peak over 240, to 50 s after release | **+0.0 K** | +1.5 K | +2 K |
| lowest after release | 238.7 C, 17 s after | not compared | - |
| `M104` to the wiper | 45.4 s | 29.8 s | information only |
| `M104` to release | 61.4 s | 56.8 s | information only |

- The wait is short because the approach is long: Kalico's `G28` took 37.4 s, Marlin's about 22 s, and the hotend heats meanwhile.
  With Marlin's approach time the same heat-up would have waited about 32 s. Decision 1 leaves this out on purpose.
- The heat-up itself is slower than Marlin's. From `M104` S240 at 120 C, seconds to reach 150 / 200 / 230 / 239 C: 20.2 / 39.0 /
  50.8 / 60.9 against 18.9 / 36.8 / 47.8 / 53.8. About 1 s of each gap is Kalico's 1 s smoothing of the reading. Full power lasted
  about 44 s in both, so up to 215 C the controller is not the cause. The last 3 K are the controller's: it creeps in from below.
- Last 30 s: 239.75 C, duty 0.278.

**Replay (T1's measure)**, plants as fitted, from 0.63 s (`M104 S120`) to 438.6 s, targets 0:120 and 326.7:240; rms / mean of
simulation minus log, K, room 12.3 C, noise seed 1:

| plant | all | 0-60 s | 60-236 | soak 236-327 | approach 327-372 | wait 372-388 | after 388 | worst | wait | peak |
|---|---|---|---|---|---|---|---|---|---|---|
| L3.0 | **1.55** / +0.27 | 1.49 / +0.05 | 1.03 / -0.49 | 0.19 / +0.05 | 3.04 / +2.33 | 4.19 / +3.84 | 0.67 / +0.61 | 6.2 at 375 s | 11 s | +0.6 |
| L2.0 | **1.49** / +0.25 | 1.32 / -0.11 | 0.98 / -0.49 | 0.16 / +0.02 | 3.01 / +2.36 | 3.99 / +3.66 | 0.70 / +0.66 | 6.1 at 373 s | 12 s | +0.8 |

- **Not within 0.6 K under any assumption tried.** Seeds 1-5: 1.40-1.57. Room 16 / 20 / 25 C: 1.5-1.65 / 1.65-1.75 / 1.8-1.9.
  Clock moved by 0.5 s the favourable way: 1.24-1.28.
- Error window times count from 0.63 s. Nearly all of it is the 120 to 240 ramp, where the plants heat too fast.
- Simulated duty in the soak 0.141-0.143, logged 0.122: the plants lose too much at 120 C with the bed at 75. A 25 C room gives
  0.124-0.126 but a worse ramp.

Open loop on the logged power, the error added after `M104 S240`, K at +10, 20, 30, 40, 50, 60 s:

| run | L3.0 | L2.0 | soak at 120, L3.0 ; L2.0 |
|---|---|---|---|
| G2, room 12.3 | 0.0 +1.1 +2.9 +4.7 +5.8 +5.9 | +0.1 +1.0 +2.7 +4.5 +5.5 +5.5 | -11.0 ; -12.0 |
| Marlin PETG start, room 23 | +0.2 +0.8 +3.0 +2.8 +3.4 +2.2 | +0.4 +0.6 +2.8 +2.6 +2.8 +1.8 | -8.9 ; -10.2 |

- **Part of the miss is the fits', not the printer's.** They miss Marlin's own PETG start the same way. They were made from a
  cold start and 220/240 steps with no 120 C soak (`fit_plant.py`). That Marlin run began at 171 C, so its soak figure is rough.
- The rest, about 2-3.5 K more at the end of the ramp, is new in G2. Cause not known.

**Unexplained: about 70 s after the heaters went off, the hotend began to cool as if its fan were off.** Until then it cooled as
with the fan on, so the fan ran during G2. Cooling rate at the same reading, K/s:

| reading | G2 (time after heater off) | G1 repeat, fan on | void G1, fan off |
|---|---|---|---|
| 228 C | 0.95 (21 s) | 0.93 | 0.65 |
| 200 | 0.73 (55 s) | 0.76 | 0.49 |
| 192 | 0.63 (67 s) | 0.69 | 0.44 |
| 188 | 0.49 (74 s) | 0.65 | 0.36 |
| 164 | 0.33 (130 s) | 0.53 | 0.31 |
| 120 | 0.21 (289 s) | 0.35 | 0.21 |

Rate / (reading - room) goes from 0.0039 /s to 0.0024 /s between about 60 and 95 s and stays there; the G1 repeat stays at 0.0035
or above. Klipper logged nothing at that moment, and the mains stayed on: the motors were still enabled, and Kalico's one-second
check of their drivers (`tmc.py`) would have shut it down. Ken: the hotend fan was running all morning. So it is not known what changed: a
short stop or slowdown nobody saw would fit the numbers, but nothing shows it. Only the first 60 s of the cool-down are used as
fan-on data. G3b's holds and cool-down, with someone watching the fan, are the check.

**Verdict:**

1. **G2 passes, and with G1 so does GATE 1.** The seed stays; G3 (the Marlin values) is not needed.
2. **T1 fails.** Ruling 15's refit is due: Marlin logs, this time with the two PETG starts in it, plus the G1 repeat and G2. It comes
   before any Phase 2 ranking (T2) and holds up nothing else. Until T1 passes, decision 13's Marlin margins stay.
3. The simulator read the wait 3-5 s short here. Do not use it to choose between settings for the PETG start.
4. Next is the part-fan value (session plan, G3b).

**Guessed:**
- Room 12.3 C is the cold hotend's reading. Ken, same day: ambient was 12 C and the printer had been off overnight, so the
  start was fully cold and the room figure holds. The colder room (Marlin's taken as 23 C) costs about 0.7 W, under 2% of the net
  heating power, or under 1 s of the slower heat-up. The replay already includes it, so it does not explain the miss.
- The heaters' start is the middle of the send and answer times of `M104` (0.5-0.76 s and 327.20-327.48 s).

## G3b read: full fan holds at 0.1018, half fan needs its own value (2026-12-27, Claude Opus 5.6)

`heat.py g3b --room 16.0`, run by Ken at 11:41 on build 4 (`de8e28d`), garage, enclosed, empty, bed off, nozzle at bed centre, Z1,
seed settings (C 17, R 0.2673, A 0.0654, D 6, M 1, K 0.03). Ken watched the hotend fan: it ran the whole time, so the run counts.
Data: `test-data/2026-12-27-mpc-g3b.log`. `printer.cfg` not changed yet: that waits for Ken's OK.

**Loss, last 180 s of each 5 min hold:**

| part fan | reading | duty | loss, W/K | configured now | off |
|---|---|---|---|---|---|
| off | 239.84 C | 0.2709 | 0.0641 | 0.0654 | -2.0% |
| half (128) | 239.37 C | 0.3738 | **0.0887** | 0.0837 (straight line) | **+6.0%** |
| full (255) | 239.86 C | 0.4098 | 0.0970 | 0.1018 | -4.7% |

- The holds had settled: the last three 60 s windows are within 0.0636-0.0649, 0.0884-0.0890 and 0.0964-0.0979. Standard error of
  the duty (20 s blocks) is 0.3 to 0.5%.
- **Room.** Full fan stays within 5% for a room of 15.5 C or more (-5.1% at 15, -4.3% at 17). 16.0 C agrees with the cold sensors
  (hotend 15.7, bed 16.1), and any warming of the enclosure moves full fan further inside. Half fan is over 5% from 14 C up.
- **The curve really bends:** half fan is 10.0% above a line through the two *measured* ends, at any room temperature. Most of the
  fan's cooling is there by half speed.
- Fan off with the bed 1 mm under the nozzle is 0.0641, against 0.0622 for the G1 repeat (head not parked): the bed adds about 3%.
- After each fan change (information only): to half, lowest 238.2 C after 36 s; to full, highest 241.2 C after 20 s, back at 240 C
  by about 80 s. With the line too low at half fan, the reading then stayed 0.6 K under target for the last 3 min.

**Cool-down: G2's slowdown did not come back.** Rate / (reading - room), /s, between the two readings:

| reading | G3b | G1 repeat, fan on | G2 | void G1, fan off |
|---|---|---|---|---|
| 230-210 C | 0.0049 | 0.0042 | 0.0041 | 0.0028 |
| 210-190 | 0.0042 | 0.0039 | 0.0038 | 0.0025 |
| 190-170 | 0.0038 | 0.0038 | 0.0027 | 0.0024 |
| 170-150 | 0.0035 | 0.0035 | 0.0023 | 0.0022 |
| 150-130 | 0.0035 | 0.0035 | 0.0022 | 0.0021 |
| 130-110 | 0.0035 | 0.0035 | 0.0020 | - |

G3b follows the G1 repeat to the end. So a watched, running fan does not cool like G2 did after 60 s, which makes a fan that slowed or
stopped unseen in G2 more likely. It is still not proven. G2's pass is not affected.

**Verdict:**

1. Full fan: keep 0.1018. Fan off: keep 0.0654.
2. Half fan is more than 5% off the line, so by the agreed rule `fan_ambient_transfer` becomes `0.0654, 0.0887, 0.1018`. **Waits for
   Ken's OK.** Kalico spaces the values evenly over 0 to 1, so the middle one is half fan, which is what was measured. The screen's MPC
   page only displays the last value, so three do not disturb it.
3. If the hotend ever cools like G2 again, look at the hotend fan first.

**Guessed:**
- G3b's faster first 20 K is the part fan running down and the head leaving the bed.
- The measurement is with the bed cold. Over a 75 C bed the loss will be somewhat lower.

## G3b applied: fan_ambient_transfer has three values (2026-12-27, Claude Sonnet 5.6)

Ken OK'd the change. `fan_ambient_transfer: 0.0654, 0.0887, 0.1018` in `voxelab-aquila-kalico.cfg` (comment updated) and in the
phone's own `printer.cfg`, that line only, uploaded through Moonraker. The printer was idle with both heater targets 0. After a
Klipper restart: `ready`, no config warnings, and the loaded `[extruder]` setting is `[0.0654, 0.0887, 0.1018]`. Nothing was
heated, so the half-fan value has not been re-checked in a hold.

## G4: bed PID autotune at 70 C from the knob (2026-12-27, Claude Sonnet 5.6)

Printer in the garage, build 4, started from the screen. Lines: `test-data/2026-12-27-bed-pid-70.log`.

**Pass** (Ken: everything works). 40 minutes (12:24 to 13:04), 16 samples, tolerance 0.0158 (limit 0.02), power settling
near 0.51, bed peak 73.2 C. No resent or invalid bytes and no print stall during the tune. Saved from the result page:
`pid_kp` 38.289, `pid_ki` 0.519, `pid_kd` 706.431 (before: 54.26, 10.60, 185.22). Klipper restarted, `ready`, no config
warnings, the new values loaded. This was the first real run of the redesign's autotune pages.

`SAVE_CONFIG` commented out the four old lines in the phone's `[heater_bed]` and added the values to its autosave block; the
mesh values are unchanged. `voxelab-aquila-kalico.cfg` on this branch now has the three new values.

## G5: PETG loaded and extruded from the quick menu (2026-12-27, Claude Sonnet 5.6)

Printer in the garage, build 4. **Pass** (Ken: extrude went fine). This closes the extrusion that the screen redesign's
indoor check left open (it only reached "Hotend too cold").

Target 240 from the screen; the hotend read 238.5 to 240.3 C once there. About 113 mm extruded in all. No shutdown, and no
resent bytes at the end of the log.

Ken found PLA still in the hotend and purged it. So G1, G2 and G3b, entered above as "hotend empty", ran with PLA left in the
nozzle: nothing was fed, but the block was not clean.

## T1 refit: both GATE 1 logs replay within 0.6 K (2026-12-27, Claude Sonnet 5.6)

`aquila` merged in first (`692f59f`: X `rotation_distance` 40, G12). 752 app tests (8 skipped) and 48 harness tests passed on
the PC; CI run 52198036133 green. No printer run.

`pc-harness/mpc/refit.py` refits the kit's "p6" plant, structure unchanged, open loop on logged power: Marlin `cold1`, `steps1`,
`real_start`, `real_petg_k05` and garage G1 repeat and G2. The two printers' logs count equally in the cost (garage samples
x1.86). Heater delays 2.0 and 3.0 s, 12 starting points each. New fits: `pc-harness/mpc/fits/p7_L2.0.npy`, `p7_L3.0.npy`.

**T1** (`replay_check.py`, seed settings, closed loop), rms / mean of simulation minus log, K. Seeds 1-5 in brackets:

| run | p7 L2.0 | p7 L3.0 | kit p6 L2.0 / L3.0 |
|---|---|---|---|
| G1 repeat | **0.39** / -0.07 (0.37-0.42) | **0.49** / +0.00 (0.45-0.49) | 0.55 / 0.54 |
| G2 | **0.54** / +0.12 (0.53-0.57) | **0.55** / +0.11 (0.50-0.55) | 1.51 / 1.55 |

**The garage logs' weight decides it** (12 starts, delays 1, 2 and 3 s; rms at seed 1):

| garage weight | G1 | G2 |
|---|---|---|
| x1 (per sample) | 0.63-0.72 | 0.66-0.77 |
| x1.5 | 0.55-0.61 | 0.58-0.63 |
| x1.86 (equal) | 0.39-0.49 | 0.54-0.57 |
| x2 | 0.38-0.50 | 0.52-0.57 |
| x3 | 0.38-0.44 | 0.49-0.57 |

The x1 row is from delays 0 to 5 s with 4 starts. A bed term (the room seen by the hotend raised by a fitted share of bed -
room) was tried at x1 and x2 and did not help G2 (0.64-0.87): left out.

**Not fitted: G3b** to the end of its fan-off hold (a cold start to 240, `35.12:240`, room 16.0): p7 0.81 / 0.84, kit p6
0.85 / 0.81, L2.0 / L3.0. The miss is the end of the full-power ramp (about +3 K at 80-90 s from `M109`); from 140 s on p7 is
0.31 / 0.33. With the target 0.5 s later it is 0.65 / 0.67: the 2 s samples and the send time limit what this run can say.

**What the refit costs on Marlin's side** (L2.0 / L3.0):

| | p7 | kit p6 |
|---|---|---|
| `validate.py` `cold1`, closed loop rms K | 0.71 / 0.73 | 0.53 / 0.45 |
| `validate.py` `steps1` | 0.65 / 0.65 | 0.56 / 0.54 |
| PETG start at the Marlin values, `rank.py`'s worse of the two: wait, peak (measured 27.0 s, +1.5 K) | 30.3 s, +0.6 | 27.0 s, +0.9 |

**G2's wait and peak** (measured 16.0 s, +0.0 K), seeds 1-5: p7 L2.0 16-17 s, -0.4 to +0.3; L3.0 16-20 s, -0.3 to +0.3. Kit:
11-13 s, +0.3 to +0.9.

The fit is partly on its bounds (`khb` 0.05, `Cb` 1, `A` 0.5), as the kit's is on others: the numbers describe the runs, not the
hotend's parts.

**Harness bugs fixed:** `kalico_loop.simulate` left its last tick unwritten when the run ended between two plant steps (G2's
438.6 s: a garbage value in the replay; rank's 330 s PETG runs had one too, past anything they read). `replay_check.py` could
not read `heat.py`'s csv (text `phase` column). 53 harness tests, among them T1 on both logs and both fits.

Scripts for the weight, bed-term and G3b tables: `.local/mpc/analysis-2026-12-27-refit/` on this computer, not committed.

**Guessed:**
- "Refit the plants" is the same 11-parameter plant, delays 2 and 3 s as `rank.py` pairs them.
- Equal weight per printer. The spec gives the logs, not their weights; Both pass from x1.86 to x3; at x1.5 only
  the 3 s delay does, and at x1 neither does. It is the
  choice to check first, and G1 and G2 are in the fit they are judged by, so the pass is in-sample.
- `rank.py` is left on the kit's plants: moving it belongs to T2.

## T1 read: passed as written, margins kept (2026-12-27, Claude Opus 5.6)

Review of "T1 refit" at `6a4d645`. No printer run, no code change. 53 harness tests pass. Scripts:
`.local/mpc/analysis-2026-12-27-t1-read/` on this computer, not committed.

**Hold-out refits**, `refit.py`'s cost with the garage logs left in scaled to Marlin's total, best of 11 starts; closed-loop rms K,
mean of noise seeds 1-3, L2.0 / L3.0:

| fit | G1 repeat | G2 | G3b (never fitted) |
|---|---|---|---|
| p7 as committed | 0.41 / 0.48 | 0.55 / 0.53 | 0.82 / 0.84 |
| without G2 | 0.42 / 0.44 | **1.27 / 1.24** (held out) | 0.69 / 0.69 |
| without G1 | **0.78 / 0.76** (held out) | 0.68 / 0.65 | 1.21 / 1.16 |
| garage logs only | 0.38 / 0.46 | 0.53 / 0.48 | 0.80 / 0.65 |

**Weight.**

- x1.86 is on the residual, so 3.5 on the squared cost. The two sets are one hotend (decision 7) under two firmwares, not two printers.
- A fitted heater-power gain for the garage logs, at x1 (3 starts, 40 evaluations), comes out at 0.996: power is not why the sets disagree.
- p7's minimum is not the usual one: from the starts tried here only p7 itself led to it (cost 73560 / 75344); the common minimum
  (91113 / 86508) gives G1 0.52 / 0.52 and G2 0.56 / 0.55, so the pass does not hang on it.
- `rank.py --mode kalico`, near grid, R 0.2673 only, best by key: x1.5 C18 M1 K0.05 D5.5; equal C16 M1 K0.07 D5; x3 C17 M2 K0.03 D5
  (then C18 M1 K0.07 D5.5). PETG wait 26 s for each. Kit plants: C18 M1 K0.05 D5.5, 23 s.

**G3b.** The full 0.5 s csv has the target set and the heater on between 34.86 and 35.37 s, so the 0.5 s shift in "T1 refit" (35.62 s) is
not supported; 35.37 gives the same 0.83 / 0.85 as 35.12. At the same time after heater on, G3b reads 1.8 to 3.8 K below G1 from 5 to
90 s. p7 L3.0 gives 0.4 to 0.9 K for their start and room temperatures.

**Verdict:**

1. Equal weight stays. It decides the pass, but hardly moves the ranking.
2. T1 passes as written, in-sample. G3b is not one of GATE 1's logs, and much of its miss is variation between runs.
3. The plants have not predicted a run they were not fitted to within 0.6 K. Ken ruled: decision 13's margins stay until they do.

**Guessed:** none.

## Decision 2026-12-29: stock and dead-time-only baselines, Kalico overlap (Claude Opus 5.6)

No printer run, no code change. 53 harness tests pass. Scripts: `.local/mpc/analysis-2026-12-29-baseline/` on this computer, not
committed. `rank.py`'s scenarios and caps in Kalico mode, on p7 L2.0 and L3.0, worse of the two; A 0.0654 unless noted.

Range of the wait and the cold release, and worst peaks, over noise seeds 1-8:

| setting | within caps | PETG wait s | PETG peak K | cold peak K | 220 to 240 peak K | cold release s |
|---|---|---|---|---|---|---|
| seed C17 M1 K0.03 D6 R0.2673 | 8/8 | 29-31 | 0.5 | 0.9 | 0.7 | 26-29 |
| dead time only, C17 D5 R0.35 | 0/8 | 25-26 | 1.7 | 0.8 | 2.0 | 21 |
| C17 D5.5 R0.35 | 2/8 | 26-27 | 1.0 | 0.8 | 1.4 | 22-23 |
| C17 D6 R0.35 | 8/8 | 27-29 | 0.4 | 0.9 | 1.0 | 25-49 |
| C17 D6.5 R0.35 | 8/8 | 30-32 | 0.4 | 1.0 | 0.6 | 44-55 |
| C19 D5.5 R0.2673 | 8/8 | 27-29 | 0.1 | 0.9 | 0.7 | 43-52 |
| C19 D6 R0.2673 | 8/8 | 29-56 | 0.4 | 0.9 | 0.6 | 47-54 |
| stock, C15 R0.1 | 8/8 | 62-67 | 0.7 | 1.2 | 0.5 | 60-64 |
| stock, C17 R0.08 | 8/8 | 66-73 | 0.6 | 1.3 | 0.6 | 70-72 |

Noise seed 1 only: the old lumped values (C20.99 R0.1397 A0.0821, no lag) wait 23 s and peak 4.0-5.6 K. Stock grid C 15-27 by
R 0.04-0.27: 4 of 42 within the caps, the best waiting 66 s. Dead-time-only grid C 16-20, D 4.5-7, R 0.2-0.35: 60 of 75.

- The simulator is not a measurement here: it reads the seed's wait as 30 s in this scenario, whose approach is 30 s; G2 measured
  16.0 s after a 45.4 s approach. Stock and dead time only have not been run on this printer at 240 C under Kalico.
- Trial merges of the controller (`control_mpc.py`, `heaters.py`, on v2026.11.00): v2026.12.00, `main` (`d13618c6`), #1128, #966 and
  #580 conflict in `control_mpc.py` only; #1059 doesn't conflict. The PR branches carry their own base, so their
  conflicts include v2026.12's.

**Guessed:** none.
