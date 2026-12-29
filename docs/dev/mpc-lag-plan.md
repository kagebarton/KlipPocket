# Plan: MPC dead time and side mass for Kalico

Model: Claude Sonnet 5.6 (landing). Claude Opus 5.6 (spec, gates, reviews).

**Status (2026-12-29): Phase 1 is done and lands on `aquila` now; Phase 2 is dropped as designed
and comes back as a PC script, its own feature; no Kalico PR** (decisions 17-20).
Next step: "Landing" in §4.

Branch: `feat/mpc-lag`, cut from `aquila` at `591b538`. All of this feature's work lives on the branch:
the code, this plan, `mpc-lag-log.md`, the PC harness, test data, and later the edits to
`voxelab-aquila-kalico.cfg`. Read the plan from another branch with `git show feat/mpc-lag:docs/dev/mpc-lag-plan.md`.

Port the two MPC extensions from Ken's Marlin build to Kalico's MPC: the heater dead time
(`MPC_DEADTIME`, `M306 D`) and the side mass (`MPC_SIDE_MASS`, `M306 M`/`K`). Fork-only.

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
17. **Phase 2 is dropped** (Ken, 2026-12-29): no `MPC_CALIBRATE LAG=1`, no GATE 2, no DWIN tune item. This replaces
    decisions 2-6 where they concern the tune. Why: the hotend is tuned and passed GATE 1 with 11 s to spare, so the
    feature pays off only when the hotend changes. The fit needed a cold heat-up, 220/240 steps and 120 C soaks to replay
    the printer, which one calibrate run doesn't give. A changed hotend is re-tuned on the PC: log a hold and a PETG start,
    then `refit.py` and `rank.py`. `refit.py` must first be pointed at the new logs and drop the Marlin ones, which are this
    hotend's. The garage logs alone did fit within 0.6 K (log, "T1 read"). Decision 13's margins apply to that ranking.
    **Amended the same day by decision 20:** dropped in Kalico, back as a PC script.
18. **Phase 1 lands on `aquila` now** (Ken, 2026-12-29), then the branch is retired. Why: until it lands, an `aquila` build stops
    Klipper on the phone's MPC lines.
19. **No Kalico PR; the controller stays in the fork** (Ken, 2026-12-29). Decision 10's fork-only stands and §7's upstream
    offer is off. The cost is re-applying the hooks when a Kalico bump touches them. If this is ever reopened:
    - It would not need the calibration, but would need a run nobody has made: the same PETG start on this printer under
      Kalico with stock MPC, dead time only, and the seed. Kalico's rules ask for measured benefit and for options users
      can reasonably configure.
    - Dead time alone may be enough (simulation only; log, "Decision 2026-12-29"). Marlin needed the side mass on the printer.
    - Base it on Kalico `main` (its MPC file is the same as v2026.12.00's). Commits need a Signed-off-by with a real name.
    - Open PRs on the same file: #1128 (ambient learning gate), #966 (`USE_DELTA` calibration), #580 (PTC power) and
      #1059 (several fans). None adds dead time or side mass.
20. **The auto-tune is a PC script** (Ken, 2026-12-29), for his own use after a hotend change (nozzle, block, heater or
    thermistor). It works from fresh runs alone, without the Marlin logs. It gets its own branch and plan, after the landing;
    the starting point is §7. Why a script: `heat.py` already heats over Wi-Fi with its own cutoffs and the PC tools
    already fit and rank, so nothing runs on the phone and nothing needs Kalico v2026.12.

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

### 3.3 `MPC_CALIBRATE LAG=1`: dropped (decision 17)

The design is in this file at `41112b3`.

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

### Phase 2: calibration, dropped (decision 17)

T1 (the replay gate) passed 2026-12-27 on the refitted plants (`fits/p7_L2.0`, `p7_L3.0`; log, "T1 refit", "T1 read").
T0, T2, T3, T4 and GATE 2 are dropped; their text is in this file at `41112b3`.

### Landing (Sonnet; `feature-process` §5 and §7)

1. On this branch: merge `origin/aquila`. Then:
   - `rank.py`: rank on the p7 plants in `fits/`, not the kit's p6. Check: the seed still passes the caps.
   - `voxelab-aquila-kalico.cfg`: the header and `[extruder]` still call the values a seed not confirmed on the printer. Say they
     passed GATE 1 (2026-12-27).
   Test: `pytest docs/dev/pc-harness/mpc`, then CI green.
2. Copy the code, config and harness commits onto `aquila`. Leave out the plan and log, and the test data **except** what the harness
   reads: `mpc-stock-golden.json`, `2026-12-21-mpc-150.log`, `2026-12-26-mpc-g1-repeat.log` and `2026-12-27-mpc-g2.log`. The
   harness tests must pass on `aquila` too.
3. Before pushing `aquila`: show Ken the diff between its `printer.cfg` and the one on the phone, and wait for his OK.
4. Open issues on `aquila`: take `feat/mpc-lag` off Open branches, name the archive tag, and add two entries. One: the auto-tune
   script is next, its brief is §7 of the archived plan. Two: MPC is fork-only
   (decision 19), and a Kalico bump must re-apply the hooks and run `test_mpc_lag.py`. v2026.12.00 gives two conflicts in
   `control_mpc.py`, both "keep both sides", and none in `heaters.py`.
5. Retire the branch. Deleting it needs Ken's OK.

## 5. Risks

- **Kalico merges.** Hook conflicts are loud. A behaviour change elsewhere is caught only if
  `test_mpc_lag.py` is run, so it goes on the vendor-merge checklist.

## 6. Open questions

None. The Kalico bump still waits for upstream KlipPocket (Ken, 2026-12-27), but nothing here depends on it any more.

## 7. Later

### Auto-tune from the PC (decision 20): brief for its plan

Large: it heats and moves the printer. Branch `feat/mpc-autotune` from `aquila` after the landing. Opus writes the plan there.

One command: preflight, heat and log, fit, rank, try the best 2-3 on the printer with `MPC_SET`, report the winner as
`[extruder]` lines. Joins `heat.py` (now only in `.local/printer-session/` on Ken's PC; it and `test_heat.py` get committed),
`refit.py` and `rank.py`.

- **First step, on the PC, decides whether the rest is built:** fit from the G1 repeat and G2 alone, then rank. The top settings
  should include the seed or settings that also pass on p7. For now only the fit is known: 0.38-0.53 K on those two runs and
  0.65-0.80 K on G3b, which it never saw (log, "T1 read"). If two runs don't pin the plant, find which extra run does.
- **To settle in the plan:** how a hotend with unknown values gets its first safe heat-up (stock `MPC_CALIBRATE` for C, R, A and
  F is the obvious candidate); whether the script writes `printer.cfg` or Ken pastes the lines.
- **Carried over:** decision 1's limits (27.0 s at the wiper, 2 K), decision 5 (nothing passes: keep the old values, report
  every trial), decision 13's margins, abort at target + 5 K.
- **Known risk:** if the PC or Wi-Fi drops, the script's cutoffs are gone and the heaters stay on until Klipper's idle timeout,
  about 10 min after its last command. `verify_heater` and `max_temp` still act.
- **Gate:** in the garage, a tune from scratch, then a PETG start with its values within decision 1's limits.

### Other

- MPC for the bed.
