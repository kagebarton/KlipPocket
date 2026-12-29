# Plan: MPC dead time and side mass for Kalico

Model: Claude Sonnet 5.5 (build). Claude Opus 5.5 (spec, gates, reviews).

Branch: `feat/mpc-lag`, cut from `aquila` at `591b538`. All of this feature's work lives on the branch:
the code, this plan, `mpc-lag-log.md`, the PC harness, test data, and later the edits to
`dwin-ui-plan.md` and `voxelab-aquila-kalico.cfg`. `aquila` is left untouched until the merge after
GATE 2 (Ken, 2026-12-21: `aquila` may lag the other dev computer's unpushed work). Read the plan from
another branch with `git show feat/mpc-lag:docs/dev/mpc-lag-plan.md`.

Port the two MPC extensions from Ken's Marlin build to Kalico's MPC: the heater dead time
(`MPC_DEADTIME`, `M306 D`) and the side mass (`MPC_SIDE_MASS`, `M306 M`/`K`). Then teach
`MPC_CALIBRATE` to find all five model values (C, R, D, M, K) by itself, with A and F measured as
today. Fork-only.

Context: `dwin-ui-plan.md` "Later" (MPC dwell time), `aquila-plan.md` §8 Phase 2, the header and
`[extruder]` of `firmware/printer-configs/voxelab-aquila-kalico.cfg`.

## 1. Background

The Volcano block with its cartridge thermistor responds late: heat reaches the sensor many seconds
after the heater changes, and part of the block heats more slowly than the rest. Stock MPC lumps
both into one heat capacity. In Marlin that made it ring (fixed with dead time,
`kagebarton/MriscocProUI` `d7a9f48e6`), then sit 1-3 K low for about 40 s after a cold heat-up
(fixed with side mass, `cbfc2074c`). Tuned by closed-loop trials on 2026-09-30 to
`M306 E0 P53 C16 D5.5 M2 K0.05 R0.2673 A0.0654 F0.1018 H0.0035` (`dc0002bc5`). The tuning kit
(plant fits, a closed-loop simulator, logs and scorers) is `mpc-tuning/` on branch
`KT-Sep-2026-MPC-side` (`0fa1a6e69`). `kagebarton/Marlin` `KT-Oct-2026` carries the port
(`7fc4cb65c`) plus review fixes: out-of-range D, M and K are rejected, not clamped (`9df7e90b3`),
and `M306 T` settles longer (`3a55a6625`).

Kalico today: `[extruder]` holds the lumped values from before dead time existed (`d7a9f48e66~1`).
The first Kalico `M104 S80` on them peaked at 87.4 C (+7.4 K, `dwin-ui-plan.md`, 2026-12-07).

What the Marlin model adds (Marlin 0.16 s steps):

- **Dead time D.** The model block is heated with the power from D seconds ago. The power plan
  starts from `planned_block`, the block temperature once the heat already on its way has arrived:
  `block + (in_flight_energy - (ambient_loss + side_flow) * D) / C`. Both the target term and the
  ambient term use `planned_block`.
- **Side mass M, K.** A second node: `side_flow = (block - side) * K` leaves the block and heats
  the side mass, `side += side_flow * dt / M`. The plan adds `(planned_block - side) * K`. With
  M = 0, `side` follows the block.
- D = 0 and M = 0 reduce exactly to stock. `M306 T` measures neither: D can't be fitted from logs
  (the kit's fit error barely moves across D 3.5-7 s), and the physics fit gave M 8-11 J/K, but
  M2 K0.05 won on the printer.

Kalico's `ControlMPC` (`klippy/extras/control_mpc.py`) has the same block, sensor and ambient
structure, plus filament and fan terms. It updates about every 0.3 s on the serial thread, its PWM
lands one update later, and its smoothing of 0.83 per second equals Marlin's 0.25 per 0.16 s step.
Its `steady_state_rate` is 0.5 (Marlin 1.0). `heaters.py` hard-codes the control list and parses
every MPC option.

## 2. Decisions (Ken, 2026-12-21)

1. **Goal.** The PETG start sequence (`mpc-tuning/seqs/start_petg.seq`, in Kalico form). From
   arriving at the wiper to the `M109` release: no worse than Marlin's 27.0 s, with overshoot at
   most 2 K (Marlin: +1.5 K). Release means the moment Kalico's `M109` returns. The time from
   `M104` is logged for information only, because Kalico's docking-probe `G28` takes a different
   time from Marlin's and would partly measure motion.
2. **Tuning in Klipper.** `MPC_CALIBRATE ... LAG=1` searches C, R, D, M and K; the hold measures
   A and F. Without `LAG=1` the tune behaves exactly as stock. A closed-loop search, because that
   is how the Marlin values were found and fitting alone gets them wrong.
3. **Simulate, then confirm.** Fit a plant on the phone (numpy only: the phone has no scipy or
   numba), rank the grid in a simulator of Kalico's controller, then try the top 2-3 settings on the
   printer and keep the best. The simulator alone is too optimistic (it read overshoot 0.6-1.3 K
   low in Marlin).
4. **Budget.** One full run takes at most 30 minutes.
5. **No pass.** If no setting tried on the printer stays within 2 K: save nothing, report every
   trial (release, overshoot) and the measured A and F.
6. **Conditions: Marlin's.** A `printer.cfg` macro homes, turns the bed off, parks at the bed
   centre at Z1, runs the tune, then lifts to Z10. `MPC_CALIBRATE` itself never moves.
7. **The hotend is unchanged** since 2026-09-30, so the Marlin logs and fits are valid test data
   and seed values.
8. **Two phases.** Phase 1: the controller, with values re-ranked on the PC harness around the
   Marlin values (the Marlin values are the fallback). Phase 2: the calibration.
9. **Code: new files plus small hooks.** All new logic goes in fork-owned files that upstream never
   touches (`mpc_lag.py`, `mpc_tune.py`). The in-place edits are a few hook lines. Kalico's history
   shows why this is safe: the model math hasn't changed in 29 months, and changes around it
   (`5ae413a4`, `05c89140`, in v2026.12) arrive by git merge as loud conflicts. A separate control
   class would have to copy `temperature_update` and would already have gone stale once
   (`5ae413a4`).
10. **Fork-only, on its own branch.** Everything, plans included, goes on `feat/mpc-lag`, unlike
    the usual plans-on-`aquila` rule, so `aquila` stays untouched until the other dev computer's
    work is pushed, and the feature lands in one merge. No user docs in 4 languages.
11. **Start now**, alongside `feat/webrtc-camera`. The PC work needs no printer.
12. **One supervised low-temperature check indoors** (about 150 C, through the PC harness kit).
    Full-temperature tests wait for the garage, run remotely over Mainsail.
13. **Trust in the harness.** Its Marlin mode must reproduce the Marlin logs first. Before it
    ranks Phase 2 settings, it must replay the 150 C Kalico log within 0.6 K rms. Until then,
    rankings keep the Marlin margins (simulated overshoot at most 1.0 K per step, 1.5 K cold).
    **Ruled (Ken, 2026-12-27): the margins stay although T1 passed**, until the refitted plants replay a
    run they were not fitted to within 0.6 K. GATE 2's PETG start is the first such test: replay it
    before any refit that includes it (log, "T1 read").
14. **Hotend thermistor: beta 3950, as Marlin** (Ken, 2026-12-21). Kalico's `Generic 3950` is not
    Marlin's table 11: it reads 5.5 K lower at 150 C and 24.5 K lower at 240 C (log, "CHECK-150
    analysis"). A `[thermistor]` section with beta 3950 matches table 11 within 1 K, so the plant,
    the Marlin logs, decision 1's goal and Ken's print temperatures share one scale.
15. **T1 is judged on GATE 1's garage logs** (Ken, 2026-12-21; premise corrected 2026-12-26).
    CHECK-150 is not a T1 pass, and it is not used for a refit either: the hotend lost about 35%
    less heat because its own fan was unplugged (Ken), not because it was indoors. The same goes for
    the 150 C run of 2026-12-26 and the first G1. Refit only if GATE 1's logs miss, on the Marlin
    logs plus the garage logs made with that fan running. The G1 repeat replays within 0.6 K, barely
    (log, "G1 repeat"). **Result 2026-12-27: T1 fails on G2** (1.4-1.6 K, nearly all in the 120 to 240
    ramp), so the refit is due, before T2. The kit's fits never saw a 120 C soak and miss Marlin's own
    PETG start too, so the refit includes the PETG starts (log, "G2 read").
16. **GATE 1 starts with an A check** (Ken, 2026-12-21). Hold at 240 for 5 min; A = 53 x duty /
    (reading - room). Within about 5% of 0.0654: run the seed. Otherwise set `ambient_transfer` and
    the first `fan_ambient_transfer` breakpoint to the measured A and recheck the seed with
    `rank.py --one` before the PETG start. The seed passes with A matched to the real loss and
    fails with A 50% high (log, "CHECK-150 analysis").
    **Result 2026-12-26: A holds** (0.0622, 4.9% under, hotend fan running), so the seed runs as it is.

Assumed (Ken may overrule): hotend only, the bed stays on PID. D, M and K default to 0. D is
0-8 s and out-of-range values are rejected, as in `9df7e90b3`. A confirmation trial aborts at
target + 5 K. Kalico's filament defaults are kept. The in-flight plan leaves out the filament loss,
as Marlin does.

## 3. Design

### 3.1 `klippy/extras/mpc_lag.py` (new, Phase 1)

A class `MpcLag` that `ControlMPC` owns, with no Klipper imports, so it can be tested alone:

- A power history of `(time, watts)` pairs covering `dead_time`. It is time-based, because
  Kalico's ticks are irregular. `delayed_power(t)` returns the power that was in effect at `t - D`;
  `in_flight_energy(t)` integrates the power from `t - D` to `t`. The history is seeded at the
  first update with the heater's current power, as Marlin fills it with the current PWM, so a
  control swap mid-print doesn't plan as if no heat were on its way.
- The side node `temp_side`, plus `side_flow(block)` and `step(block, dt)`.
- `planned_block(...)` and `plan_extra(...)` from §1.

The hooks in `ControlMPC.temperature_update`, about 5 lines:

- the model's `expected_heating` becomes `lag.delayed_power`
- the block update subtracts `side_flow`
- the losses in the power plan use `planned_block`
- the plan adds the side term
- the applied power is recorded

With all three values at 0, every hook returns the stock value.

Other in-place edits:

- **`heaters.py`:** the options `dead_time`, `side_heat_capacity` and `side_transfer`, in the MPC
  profile parsing and in `PID_PROFILE SAVE`.
- **`MPC_SET`:** `DEAD_TIME=`, `SIDE_HEAT_CAPACITY=` and `SIDE_TRANSFER=`.
- **`get_status`:** adds `temp_side`.

Both copies get the same edits: `app/src/main/kalico/klippy/extras/` and
`app/src/main/assets/kalico/klippy/extras/`.

### 3.2 PC harness (`docs/dev/pc-harness/mpc/`)

- `setup.sh` fetches `mpc-tuning/` from `kagebarton/MriscocProUI` `KT-Sep-2026-MPC-side` (logs,
  `fits/*.npy`, `plant.py`, `closedloop.py`) into `.local/mpc/`, and makes a venv with numpy,
  scipy and pytest.
- `kalico_loop.py` drives the **real** `ControlMPC` and `MpcLag` (stub heater and printer, no port)
  against the fitted plants. It models Kalico's 0.3 s ticks, the one-tick PWM delay, `max_power`,
  and the `M109` release rule (the smoothed reading within 1 K).
- `rank.py` ranks settings with the kit's scenarios (cold start, 220/240 steps, PETG start from a
  120 C soak) on the L2 and L3 plant fits, taking the worse of the two for each setting.
- `test_mpc_lag.py` (pytest): with 0/0/0 the output is identical to stock, tick by tick; with
  values set, it matches a reference written straight from Marlin's equations. Run it at every
  Kalico vendor merge (it isn't in the Gradle suite).

### 3.3 `MPC_CALIBRATE LAG=1` (Phase 2; T3 on Kalico v2026.12)

`mpc_tune.py` (new) does the work. `MpcCalibrate.run` calls it when `LAG=1`.

1. Wait for ambient, then heat up at full power (stock), recording time, temperature and power.
2. Hold at the target with the current model, measuring A and F (stock fan breakpoints). The first
   settle is extended by `3*M/K`, capped at 300 s (`97b188063`).
3. During the hold, in reactor slices of 50 ms or less: fit the plant with a numpy-only
   least-squares fit, then rank a C, R, D, M, K grid around the fit with the same simulator as
   §3.2.
4. Confirm the top 2-3 on the printer: `MPC_SET` each setting, soak at 120 C, step to the target,
   and record the release and the overshoot. Abort at target + 5 K: heater off, old control
   restored, trial failed.
5. Keep the fastest release with overshoot at most 2 K and save C, R, D, M, K, A and F through
   `configfile`. If none passes, decision 5 applies.

Macro in `voxelab-aquila-kalico.cfg`: `MPC_TUNE_HOTEND` runs `G28`, `M140 S0`, the bed centre at
Z1, `MPC_CALIBRATE HEATER=extruder TARGET=240 LAG=1`, then Z10.

## 4. Steps

Each step ends with its test. Its results, and a **Guessed** line, go in `mpc-lag-log.md`.

- **P0. `Plan MPC dead time and side mass for Kalico`**: this plan and the empty log, new files
  only. The `dwin-ui-plan.md` pointer and its "Later" note for the DWIN menu item wait for the
  merge, since the other dev computer may have changed that file. Test: none (docs).

### Phase 1: controller

- **L0. Harness baseline** (no Kalico change). §3.2 setup. The kit's own `validate.py` must replay
  the D-only logs as recorded (0.45 K and 0.54 K rms).
- **L1. `feat: model MPC dead time and side mass`**: `mpc_lag.py`, the hooks, the options,
  `MPC_SET` and status. Test: `test_mpc_lag.py`, an out-of-range option rejected at config load,
  and the full unit suite.
- **L2. Re-rank on the PC.** `kalico_loop.py` and `rank.py`. Sanity check: in Marlin tick mode the
  ranking lands near C16 D5.5 M2 K0.05. Output: Kalico seed values within the decision 13 margins,
  logged with their predicted releases.
- **A0. Catch up with `aquila`.** After Ken pushes from the other dev computer, merge `aquila` into
  `feat/mpc-lag`. Required before L3, the first step that edits a file `aquila` may also have
  changed. Test: the full unit suite and `test_mpc_lag.py`.
- **L3. `Seed MPC dead time and side mass in the Aquila config`**: the seeds in `[extruder]`
  (Marlin values in a comment as the fallback), and an updated header, since dead time and side
  mass now carry over. Test: klippy loads the config in the harness kit.
- **CHECK-150** (Ken, at the PC, supervised): the PC harness kit. Cold start to 150 C, hold 5 min,
  then 150 to 160 to 150. Heaters off at the end or on any fault. Pass: no error, peak within 2 K.
  Trimmed log to `docs/dev/test-data/<date>-mpc-150.log`. It is also the first Kalico replay: run
  it through `kalico_loop.py` and log the rms.
- **L4. `Read the Aquila hotend thermistor on Marlin's beta 3950 curve`** (decision 14): a
  `[thermistor]` section with `beta: 3950` (100k at 25 C) in the Aquila config, `sensor_type` set to
  it, and the comment that calls `Generic 3950` Marlin's table fixed. Test: the harness kit's klippy
  loads the config. The phone takes it with the GATE 1 build.
- **H1. Harness replay fix** (no Kalico change): `replay_check.py` and `kalico_loop.py` start at the
  logged hotend temperature and the room (parameters, not the fixed 23 C), and can convert a log
  recorded on `Generic 3950` (CHECK-150) to the beta 3950 scale. Test: the CHECK-150 replay
  reproduces the "CHECK-150 analysis" numbers.
- **GATE 1** (Ken, garage, phone APK from `feat/mpc-lag` with `aquila` merged in): first the A
  check (decision 16), then the PETG start
  sequence (bed 75, soak at 120, `G28`, mesh, wiper at X177 Y245 Z3, `M109 S240`). Pass: decision
  1. Also a cold start to 240 for the log. If it fails: Marlin values, then a re-rank with the new
  logs. **Passed 2026-12-27**: 16.0 s at the wiper, +0.0 K (log, "G2 read").

### Phase 2: calibration

- **T0. Kalico v2026.12** merged into `aquila` from upstream, then into `feat/mpc-lag`. Re-apply the
  hooks if they conflict. Test: `test_mpc_lag.py`, T2's tests and the full unit suite. Needed before T3, not T2.
  Trial merge of `control_mpc.py` alone (2026-12-29, v2026.12.00): two conflicts, `cmd_MPC_SET` and the top of
  `temperature_update`, both fixed by keeping both sides. Not run; `heaters.py` changes too and was not checked.
- **T1. Replay gate.** GATE 1's garage logs through `kalico_loop.py`: at most 0.6 K rms (decision
  15; no run made with the hotend fan unplugged counts). No Phase 2 ranking is trusted before this passes.
  First run 2026-12-27: failed on G2. **Passed 2026-12-27 on the refitted plants** (`fits/p7_L2.0`, `p7_L3.0`; log,
  "T1 refit"), confirmed on review with decision 13's margins kept (log, "T1 read"). `rank.py` still ranks on the
  kit's plants: T2 moves it. T2's ranking is a shortlist for the printer, not a final order.
- **T2. `feat: fit and rank MPC lag settings`** (on Kalico v2026.11, ruled 2026-12-29): the `mpc_tune.py` fitter, simulator and grid. PC
  tests:
  - fitting from only the calibrate-shaped parts of the Marlin logs (heat-up plus hold) gives a
    plant whose ranking picks the same top settings as the full three-log fit
  - every slice takes 50 ms or less on the PC
  - grid size and resolution are set from the measured time (open question 1)
- **T3. `feat: tune MPC lag in MPC_CALIBRATE`**: the `LAG=1` flow, the confirmations, the save rules
  and the macro. Test: a harness run end to end against a plant-driven stub heater, covering a
  pass, the no-pass path (saves nothing), an abort at +5 K, and no `LAG` (stock, unchanged).
- **T4. Phone timing** (no heating): run the ranking on stored CHECK-150 data on the Redmi; the whole
  grid must finish within the hold.
- **GATE 2** (Ken, garage): `MPC_TUNE_HOTEND` finishes within 30 min and saves; then the PETG start
  meets decision 1 with the saved values. Replay that start on the p7 plants before any refit (decision 13). Then merge into `aquila`, with the `dwin-ui-plan.md`
  pointer and the DWIN "Later" note from P0.

Reviews: L1, T2 and T3 get `/code-review high` (new algorithm, heater control); L3 and T0 are
covered by Self-Review.

## 5. Risks

- **Simulator optimism.** It read overshoot 0.6-1.3 K low in Marlin. Mitigation: the margins, the
  printer confirmation, and the no-pass rule.
- **One run may not pin the plant.** The Marlin fit used three logs. T2 tests this. Fallback: keep
  the Marlin plant's structure and time constants, and fit only the gains.
- **Phone CPU.** A Redmi Note 4 may be 10-50 times slower than the PC. Fallback: take C and R from
  the fit and grid only D, M and K, or a coarser grid.
- **Stalling Klipper.** A long computation would starve the reactor. Mitigation: slices. Kalico's
  `MAX_MAINTHREAD_TIME` already cuts the heater if the main thread stops.
- **Kalico merges.** Hook conflicts are loud. A behaviour change elsewhere is caught only if
  `test_mpc_lag.py` is run, so it goes on the vendor-merge checklist.
- **Two branches in flight.** The garage APK has to come from `feat/mpc-lag` with `aquila` (and so
  the camera work) merged in.
- **Plan out of sight.** Until the merge, `aquila` and other branches don't show this plan, and
  `dwin-ui-plan.md` on `aquila` still says "not worked out yet". A cold resume must check out or
  `git show` this branch.
- **Remote, unattended heating.** `verify_heater` stays active, the +5 K abort, and the camera.

## 6. Open questions

1. Grid size and resolution, after T4 measures the phone.
2. Whether a single calibrate run pins the plant (T2). If not, which fallback (§5).
3. ~~If upstream hasn't bumped Kalico to v2026.12 by T0: wait, or bump on the fork.~~ **Ruled (Ken, 2026-12-27): wait** for
   upstream; no bump on the fork. **Amended (Ken, 2026-12-29):** only T0 and T3 onward wait; T2 starts now on
   v2026.11. Kalico v2026.12.00 leaves the model math alone but reworks the calibration flow T3 plugs into.
4. Whether to include the filament loss in the in-flight plan (Marlin leaves it out; kept out for
   now).
5. Whether GATE 1 also runs the PLA start (210). Marlin never measured it at K0.05.

## 7. Later

- **DWIN menu item for the tune** (Ken, 2026-12-21): a Control-menu entry that runs
  `MPC_TUNE_HOTEND`. To be noted in `dwin-ui-plan.md` "Later" at the merge.
- MPC for the bed.
- Offering it upstream (KlipPocket or Kalico) after GATE 2.
