# Results log: tune MPC from the PC after a hotend change

Append-only. The spec is `mpc-autotune-plan.md`; section names below refer to its steps.

## A1. The heat script and its tests (2026-12-29, Claude Sonnet 5.6)

No printer run in A1 to A4. Commit `7061200`. `heat.py` and `test_heat.py` moved from `.local/printer-session/`; the diff is the default
log folder (now `<repo>/.local/mpc/logs/`) and the docstring line naming it. The tests are unchanged: 28 passed, 11 subtests, 41 s.
Harness baseline before A1 (`setup.sh`, kit `0fa1a6e69`): 53 passed.

## A2. refit.py on any set of runs (2026-12-29, Claude Sonnet 5.6)

Commit `f3d12fb`. With the old run list (four Marlin logs, G1 repeat, G2), delays 2 and 3 s, 84 s on 16 cores:

| | largest relative difference from p7 in any entry | G1 repeat rms K | G2 rms K |
|---|---|---|---|
| L2.0 | 6.8e-06 | 0.39 | 0.54 |
| L3.0 | 2.2e-05 | 0.49 | 0.55 |

## A3. rank.py by the time from M104 to release (2026-12-29, Claude Sonnet 5.6)

Commit `39dafec`. At the default scenario, `rank.py --mode kalico` on the near grid gives the same 780 settings and the same first seven
metrics as before the change; the new column is `petg_total`. The seed, room 12.3, `M104` S240 at 327 s, approach 45.4 s, seeds 1-5:
every wait in 15-19 s (`test_rank.py`). All harness tests after A3: 88 passed, 11 subtests, 2 min.

## A4. The gate run: picks from two runs, judged on p7 (2026-12-29, Claude Sonnet 5.6)

Data: `test-data/2026-12-29-mpc-autotune-gate1.log`. Plants fitted at delays 2 and 3 s from the G1 repeat and G2 alone. Scenario: G2's
approach 45.4 s, room 12.3, `M104` S240 at 327 s. A 0.0622. Near grid (780 settings), centre C 16, R 0.2673.

**The two-run plants.** Replay at the seed settings, rms K (limit 0.6): L3.0 0.47 (G1 repeat) / 0.45 (G2); L2.0 0.40 / 0.46. L2.0 has
`khb` 0.05 and `tau` 15 on their bounds.

**Picking**, on each pair of plants: the grid in `rank.py`'s key order (noise seed 1), then the first three whose neighbours all stay
within the caps on seeds 1-5.

| plants | within the caps on seed 1 | dropped before three were found | of those, over a cap themselves on some seed |
|---|---|---|---|
| two-run | 236 of 780 | 109 | 52 |
| p7 | 256 of 780 | 100 | 49 |

**The picks and p7's own**, seeds 1-5; total mean (range) in s; peaks K: PETG / cold / 220 to 240 / dip under 220.

| | C M K D R | two-run total | two-run peaks | p7 total | p7 peaks | rank two-run ; p7 |
|---|---|---|---|---|---|---|
| pick 1 | 16 2 0.05 6 0.2673 | 61.6 (61.4-62.4) | 0.61 / 0.36 / 0.71 / 0.63 | 61.2 (60.4-62.4) | 0.43 / 0.37 / 0.58 / 0.75 | 98 ; 110 |
| pick 2 | 18 2 0.03 6.5 0.2673 | 62.6 (61.4-64.4) | 0.68 / 0.44 / 0.53 / 0.64 | 63.2 (61.4-65.4) | 0.39 / 0.51 / 0.46 / 0.81 | 102 ; 139 |
| pick 3 | 17 2 0.05 6.5 0.2673 | 62.4 (61.4-63.4) | 0.55 / 0.41 / 0.83 / 0.65 | 62.0 (61.4-63.4) | 0.29 / 0.26 / 0.48 / 0.85 | 112 ; 147 |
| p7 best 1 | 18 1 0.05 6 0.2673 | 61.2 (60.4-62.4) | 0.22 / 0.71 / 0.91 / 0.65 | 60.2 (59.4-62.4) | 0.04 / 0.54 / 0.63 / 0.74 | 48 ; 50 |
| p7 best 2 | 16 1 0.05 6.5 0.35 | 61.2 (60.4-61.4) | 0.45 / 0.52 / 0.88 / 0.62 | 60.0 (59.4-60.4) | 0.29 / 0.51 / 0.69 / 0.87 | 70 ; 89 |
| p7 best 3 | 18 1 0.03 6 0.2673 | 61.8 (61.4-63.4) | 0.39 / 0.67 / 0.77 / 0.64 | 61.8 (60.4-64.4) | 0.18 / 0.52 / 0.50 / 0.76 | 92 ; 103 |
| seed | 17 1 0.03 6 0.2673 | 63.4 (62.4-65.4) | 0.41 / 0.65 / 0.58 / 0.60 | 68.2 (62.4-87.4) | 0.11 / 0.41 / 0.41 / 0.55 | 129 ; 158 |

- All three picks pass every cap on p7 on all five seeds, and their neighbours do too. So does the seed. p7's bests 1-3 pass the
  neighbour check on p7, not on the two-run plants.
- **Ranks** are places among the settings within the caps on seed 1, of 236 and 256. Ties are wide: pick 1 shares its two-run key with
  10 others. Releases come from 1 s polls, so totals step in whole seconds, and grid order decides within a tie.

**Pick 1 on p7, mean total 61.2 s, against three readings of "p7's own best":**

| p7's best taken as | setting | mean total | pick 1 slower by |
|---|---|---|---|
| its first robust pick (as above) | C18 M1 K0.05 D6 R0.2673 | 60.2 | 1.0 |
| fastest within the caps itself on all five seeds (200 of 256), neighbours not asked | C18 M1 K0.05 D5.5 R0.2673 | 58.0 | 3.2 |
| rank 1 on seed 1, over `up_max` and `petg_peak` itself | C18 M1 K0.03 D5 R0.2673 | 56.6 | 4.6 |

**The top of the two-run list** (total seeds 1-5; the peaks the worst of them; `up` is the 220 to 240 step, cap 1.0, PETG cap 1.0):

| setting | total mean | PETG / up |
|---|---|---|
| C17 M1 K0.03 D5 | 59.0 | 0.58 / 1.37 |
| C17 M2 K0.03 D5 | 58.4 | 0.93 / 1.40 |
| C17 M3 K0.03 D5 | 58.4 | 1.00 / 1.29 |
| C17 M2 K0.05 D5.5 | 58.8 | 1.13 / 1.22 |
| C18 M0 K0 D5 | 60.2 | 0.22 / 1.15 |

The first of them on p7: passes 4 of 5 seeds, total 57.4-58.4, `up` +1.13.

**For the script (B3):** checking one candidate at a time took about 6 of the gate run's 7 minutes; `robust.over_seeds` on a whole batch
is several times faster.

**Guessed** (A1 to A4):
- A2: the output names are `fit_L<L>.npy` in `--out`; e0 and m0 are NaN without `steps1`; Marlin logs stay an option, as reproducing
  p7 needs them.
- A3: `rank.py` also takes `--soak`, which §3 doesn't list but its test needs. `--centre C R` gives C-2 to C+2 and R, 1.31 R (the old
  grid's two values), so it isn't centred in R. Marlin mode keeps its key, and the default scenario is still Marlin's. `robust.py` now
  takes a candidate with no side mass, and its positional usage line, which never worked, is gone.
- A4: room and `M104` time are G2's as well as the approach. The grid is at its default centre, as no calibration exists yet. "As `rank`
  would" and "p7's own best" are the picking above, and "slower" compares mean `M104`-to-release. The scripts stay in `.local/`, as the
  spec gives A4 no commit but this entry.

## GATE 1 read (2026-12-29, Claude Opus 5.6)

Same data file, from "Added by the GATE 1 read". Ken's confirmation is not in yet.

**Ruling 8 on A4's numbers.** `gate1.py` run again gives the same output, line for line. The three picks are within every cap on p7
on seeds 1-5. Pick 1 is 1.0, 3.2 or 4.6 s slower than p7's best, by the three readings of it.

**The grid's centre.** A4 used today's C 16, R 0.2673. Kalico's calibration maths on the four plants gives R 0.13-0.16 and C 15-19.6, by
sensor noise (0 to 0.2 K), so `rank`'s grid would hold neither R 0.2673 nor the seed. A4's picking repeated from two such centres:

| centre C, R | robust picks (C M K D R) | p7 total mean, s | worst p7 peaks K: PETG / cold / 220 to 240 / dip | p7's fastest on seed 1, s |
|---|---|---|---|---|
| 19.5, 0.16 | 21.5 3 0.1 5 0.16; 19.5 3 0.1 4.5 0.16; 20.5 3 0.07 4.5 0.16 | 57.0; 57.6; 58.6 | 0.55 / 0.35 / 0.99 / 0.79 | 55.4 |
| 17.4, 0.14 | 19.4 3 0.07 5 0.1833; 17.4 3 0.07 4.5 0.1833; 17.4 3 0.1 5 0.1833 | 58.0; 58.6; 59.0 | 0.56 / 0.35 / 0.37 / 0.85 | 56.4 |

All six pass 5/5 on both pairs of plants. All six have M 3, the grid's largest; three have K 0.1, also its largest.

**A.** The seed's 87.4 s in A4 comes from A 0.0622: the printer and §2 have 0.0654. A4's picks on p7, 20 noise seeds, worst total at A 0.0591 /
0.0622 / 0.0654: pick 1 63.4 / 62.4 / 61.4; pick 2 87.4 (one seed; the next is under 72.4) / 66.4 / 64.4; pick 3 64.4 / 63.4 / 62.4. Pick 1
goes over the 1.0 K step cap on 1 seed of 20 at A 0.0622 (1.03 K on p7, 1.24 K on the two-run plants).

**Ken, 2026-12-29:** GATE 1 confirmed as a pass, and `rank` is to widen its grid when a pick lands on an edge (ruling 9).

## B1. Heaters off within a minute if the PC goes away (2026-12-29, Claude Sonnet 5.6)

`heat.py` sets the idle timeout to 60 s for a run and puts the old value back after the heaters and part fan are off. It
dwells (`G4 P1`) every 20 s in a hold, and appends a dwell to each command's own script, because Kalico's idle timeout
would otherwise fire as soon as a heat wait longer than 60 s returned (`idle_timeout.py`: it holds off only while a command
runs, and a heat wait is not motion). Arming also needs motion: a run that only sets a target would never start the timer.
`link` is new, for CHECK-LINK. `test_heat.py`: 33 passed, 11 subtests, 47 s; its fake now models the idle timeout. The other
harness tests before B1: 60 passed, 87 s. Not run on the printer.

## B2. Record a new hotend's runs (2026-12-29, Claude Sonnet 5.6)

`tune.py log`, with `heat.py`'s PETG start, fan holds and idle checks split out for it. It writes `cal.csv`, `g3b.csv`,
`g2.csv` and `log.json` in `.local/mpc/tune/<date-time>/`; the two fitted runs each start cold at t = 0. `g3b.csv`'s fit
window ends with its fan-off hold. `MPC_CALIBRATE` runs under a ceiling only (reading or target over 245 C).

R x 0.6 (`test_slowed_values.py`): Kalico's first-pass maths on simulated 200 C heat-ups of p7, sensor noise 0, 0.05,
0.1 and 0.2 K, three seeds each, then a cold start to 240 and a PETG start, room 12.3. A is the loss holding 215.

| plant | C | R | A | worst K over: 240 cold / 120 soak / 240 PETG | the same at full R |
|---|---|---|---|---|---|
| p7 L3.0 | 14.1-19.6 | 0.092-0.169 | 0.0632 | 1.11 / 1.32 / 0.22 | 2.86 / 4.08 / 3.95 |
| p7 L2.0 | 14.1-19.5 | 0.092-0.169 | 0.0628 | 1.30 / 1.31 / 0.56 | 1.71 / 3.48 / 2.85 |

The factor stays 0.6. `test_tune.py` and `test_heat.py`: 42 passed, 15 subtests, 71 s. Not run on the printer: Klipper's
`RESTART` and `MPC_CALIBRATE` over Moonraker are modelled by the fake only.

## B3. Fit and pick settings from a tune's runs (2026-12-29, Claude Sonnet 5.6)

`tune.py rank` (`picking.py`): fits delays 3 and 2 s on the folder's two runs, stops unless each replays within 0.6 K on
both, and picks on a grid around the calibration's C and R, widening past edges. The configured `heater_power` now
reaches the simulator, the fit and the replay check (`kalico_loop.simulate(power=)`, `refit.load_sets(power)`); before,
all three had 53 W built in. At 53 W the numbers are unchanged.

`test_picking.py`, the whole command on the G1 repeat and G2, centre C 19.5, R 0.16, A 0.0622, 3 min on 16 cores:
replay 0.47 / 0.40 (G1 repeat) and 0.45 / 0.46 K (G2). The first pass gives the "GATE 1 read" picks, then:

| pass | grid | within the caps | picks (C M K D R), total s |
|---|---|---|---|
| 1 | D 4-6.5, M to 3, K to 0.1 | 637 of 780 | 21.5 3 0.1 5 0.16, 58.6; 19.5 3 0.1 4.5 0.16, 59.6; 20.5 3 0.07 4.5 0.16, 60.0 |
| 2 | M to 5, K to 0.16 | 1041 of 1860 | 20.5 3 0.13 5 0.16, 58.4; 20.5 3 0.16 5 0.16, 57.6; 21.5 3 0.1 5 0.16, 58.6 |
| 3 | K to 0.22 | 1293 of 2460 | the same three, none on an edge |

The pass 3 picks on p7 (same scenario, seeds 1-5): all pass 5/5; totals 57.0 / 56.6 / 57.0 s; worst 220 to 240 peaks
+0.67 / +0.86 / +0.99 K (cap 1.0). Some neighbour of each breaks a cap on p7.

All harness tests: 107 passed, 15 subtests, 6 min 22 s.

## B4. Try the picks and print the config lines (2026-12-29, Claude Sonnet 5.6)

`tune.py try`: per pick, `MPC_SET` then `heat.petg_start`; the winner by ruling 6 again from cold until one holds up; then
every trial and the `[extruder]` lines. Trials are kept in `try.json`; `rank` removes it. The 27 s and 2 K limits are now
`heat.WAIT_LIMIT_S` and `OVER_LIMIT_K`. All harness tests: 115 passed, 15 subtests, 5 min 41 s. Not run on the printer.
Phase 2 is built; the printer has seen none of it.

**Guessed** (B1 to B4):
- B1: every command carries its own dwell, not only holds. `heat.py link` is new, to have something for CHECK-LINK. The
  older `heat.py` tests get the 60 s timeout too.
- B2: the run folder is `<date-time>`, so a second `log` the same day keeps the first. `log` also refuses when a
  `SAVE_CONFIG` is already pending, as its `RESTART` would drop it. It asks six yes/no questions, showing the configured
  `sensor_type`, `heater_power` and `max_temp`. "From cold" is within 5 K of `--room`, reached without the part fan, with no
  time limit; `g3b`'s 5 min cool-down is replaced by that wait. `RESTART` gets 120 s.
- B3: the heater's configured power goes into the simulator, fit and replay (the spec is silent; 53 W was built in). The
  replay is driven with the run's live values (`MPC_CALIBRATE`'s A, R x 0.6). Grid centre C to 0.1, R to 4 places; A is the
  fan-off loss to 4 places. Widening steps: M 1, K 0.03, D 0.5, D kept within 0-8; C and R never widen. Predicted total is
  the mean over the noise seeds, wait and peaks the worst.
- B4: a pick "fails" on a cutoff or a lost link, not on Ctrl-C. `--only` takes several numbers, and a pick tried again
  starts over. A pick is judged on all its starts (worst wait and peak); "fastest" is the lowest mean total. First starts
  don't wait for cold, only the repeat does. The winner's values are set again at the end, so they are the live ones. `try`
  refuses if `heater_power` or `sensor_type` differs from the runs'. `--room` overrides the recorded one for the repeat.

## B5. Phase 2 review fixes (2026-12-29, Claude Sonnet 5.6)

Findings 1-8 of the Phase 2 review, a test for each; 9 is logged in `open-issues.md`.

- 1+2: `log` and `try` end with "RESTART it, and do NOT run SAVE_CONFIG" once `MPC_CALIBRATE` or `MPC_SET` has been
  sent and no `RESTART` has been confirmed since.
- 3: a folder not named is the newest run's, refused if it lacks the file; `rank` removes `picks.json` as it starts.
- 4: the idle timeout restored is `configfile.settings.idle_timeout.timeout`.
- 5+6: "from cold" is within 5 K of room on both sides, `try`'s repeat included; `try` requires `--room`, and
  `picks.json` no longer carries one.
- 7: the replay check starts the surroundings at the run's start temperature (`kalico_loop.simulate(surroundings=)`).
- 8: a pass with no picks widens D both ways and M and K up, within the same two; the last picks found are kept.

Replay on the G1 repeat and G2 (delays 3 / 2 s), from the whole `rank` command:

| run | start / room C | B3, K rms | now, K rms |
|---|---|---|---|
| G1 repeat | 17.6 / 14.6 | 0.47 / 0.40 | 0.52 / 0.51 |
| G2 | 12.3 / 12.3 | 0.45 / 0.46 | 0.45 / 0.46 |

The limit is 0.6. The picks of all three passes print as B3's.

All harness tests: 124 passed, 18 subtests, 5 min 38 s. The new tests were not run against the B4 code to see them fail. Not run on the
printer.

**Guessed:** the warning replaces the two "live until Klipper restarts" lines. `log` also gives it, and refuses, when a
calibration is already pending: it used to say "save or restart first". "Newest run" is the last folder name under
`--root`. With no picks, the widening is two steps each way, as past an edge.

## CHECK-LINK (2027-01-01, Claude Sonnet 5.6)

**Pass.** Run from the PC at Ken's request, hotend cool and filament out, on `7dbeecb`. Data:
`test-data/2027-01-01-mpc-autotune-check-link.log`.

- Left to finish: the heater stayed at 50 C through the 180 s hold, three times the 60 s idle timeout. The script then
  turned it off and put the timeout back to 600 s.
- Killed (`kill -9`) 30 s into the hold: Klipper's idle timeout turned the heater off 50 s later (limit about 70 s).
- Klipper restarted afterwards: timeout 600 s, no target, no save pending.

## GATE 2: `log` done, `rank` stopped at its replay check (2027-01-02, Claude Sonnet 5.6)

Ken at the printer in the garage, today's hotend, the script at `ee260b2`. Run `.local/mpc/tune/20270102-110336/` on this PC.
Data: `test-data/2027-01-02-mpc-autotune-g3b.log` and `-g2.log`. `try` was not run. The gate is not read.

**`log`: finished cleanly.** `--room 11`.
- `MPC_CALIBRATE` took 550 s and peaked at 218.6 C. C 19.22, R 0.1181, A 0.0638, fan 0.0638 / 0.0946 / 0.1026.
- Fan holds: 0.0629 / 0.0885 / 0.0975 W/K off / half / full.
- PETG start on the slowed values: waited 74.1 s, peak +0.6 K (not judged). Approach 32.4 s (G2: 45.4 s).
- Heaters confirmed off, idle timeout back to 600 s.

**`rank`: no picks.**

| fit | fan holds, K rms | PETG start, K rms |
|---|---|---|
| L3.0 | 0.47 | 0.67 |
| L2.0 | 0.43 | not checked by `rank` (0.71 from `residuals.py`) |

The limit is 0.6. About half of the PETG start's squared error is from `M104 S240` to release (338-445 s); the worst point is
369 s, with the simulation 2.1-2.4 K above the reading as the head reaches the wiper. The first 105 s hold about a fifth.

**Off the plan:**
- The front panel came off during the cool-down before the PETG start, on Claude's advice: the bed sensor read 19.4 C after the
  holds (10.7 C before the run), and the hotend looked likely to stall above the 16 C it had to reach. Ken put it back at about
  100 C hotend and 38 C bed (as Ken recalls), which is about 40-70 s into the run; the 240 step is at 338 s. No
  thermometer reading was noted.
- Klipper's restart after the run was sent from the PC once the hotend was below 50 C.

`residuals.py` is new: the replay error by time window.

## GATE 2 read (2027-01-02, Claude Opus 5.6)

PC only, on the same run folder; nothing in it was changed. Scripts: `.local/mpc/gate2-read/` on this PC. Ken's rulings are not in yet.

**The plant against the replay.** Driven open loop by the logged power, rank's own L3.0 fit gives the PETG start within 0.23 K rms and
the fan holds within 0.37; L2.0 0.67 and 0.64. A plant fitted to the PETG start alone: 0.14 K (L3.0) open loop, still 0.77 K in
`rank`'s closed-loop replay.

**What the closed-loop replay adds:**
- Start time. It sets the target when `M104` was sent. The log shows the new target 0.24 s later and full power by 0.50 s, and the fit uses
  the logged power. At 2.7 K/s, 0.3 s is 0.8 K. G2 (December) has the same error on p7: +1.15 K at 365-380 s, +0.37 with 0.3 s added.
- Noise. It adds 0.2 K of raw sensor noise. At 120 C the recorded jitter matches about 0.03 K, at 240 about 0.13 K. At 0.2 K the soak
  reads 0.4 K high, and the PETG start's rms on L3.0 is 0.50-0.79 K over eight seeds (`rank` uses seed 1: 0.67).

**Corrected replay**: the target set at the first sample that logs it, and no noise. Rms K, old -> corrected:

| plant | fan holds | PETG start |
|---|---|---|
| rank's L3.0 | 0.47 -> 0.32 | 0.67 -> 0.32 |
| rank's L2.0 | 0.43 -> 0.38 | 0.71 -> 0.36 |
| the same two, side mass (Cm) +/-15% | 2.64-4.47 -> 2.51-4.56 | 1.06-2.03 -> 1.00-1.69 |
| A +10% | 1.10, 1.11 -> 0.87, 0.89 | 0.70, 0.72 -> 0.49, 0.55 |
| delay +0.5 s | 0.67, 0.62 -> 0.54, 0.56 | 0.50, 0.54 -> 0.46, 0.44 |
| delay -0.5 s | 0.70 -> 0.65, 0.69 | 1.09, 1.08 -> 0.65, 0.70 |
| p7 (December's) | 1.64, 1.60 -> 1.65, 1.67 | 1.32, 1.27 -> 0.99, 0.93 |

On December's G1 repeat and G2, p7 goes from 0.46-0.55 to 0.33-0.43, and the two-run fits from 0.45-0.52 to 0.27-0.36.

**`rank`'s picking with the check skipped**, on its own fits; two passes, 2 min 30 s. Pass 2's picks, none on an edge:

| C M K D R | total mean s | worst wait s | peaks K: PETG / cold / 220 to 240 / dip | on p7: PETG / 220 to 240 |
|---|---|---|---|---|
| 20.2 3 0.1 4 0.1546 | 60.0 | 28.0 | 0.65 / 0.38 / 0.63 / 0.18 | 0.64 / 1.39 |
| 21.2 3 0.13 4.5 0.1546 | 59.6 | 28.0 | 0.38 / 0.51 / 0.53 / 0.15 | 0.68 / 1.47 |
| 20.2 4 0.05 3.5 0.1546 | 61.2 | 30.0 | 0.90 / 0.93 / 0.52 / 0.59 | 0.63 / 1.53 |

On p7 each breaks the 1.0 K step cap on all five seeds.

**The approach.** `G28` took 25.4 s here and 37.4 s in G2. Mean wait on this run's plants at a 32.4 / 45.4 s approach: pick 1 27.0 / 14.0 s,
pick 2 26.7 / 13.7, pick 3 28.1 / 15.1, the seed 32.4 / 19.4.

**Not explained:** at full power the hotend heated 2-5% slower than in December (150-190 C: cold start 2.36-2.46 K/s against 2.46-2.51,
PETG start 2.56-2.67 against 2.62-2.78). Both January runs agree with each other, so the fit is consistent. The front panel can't be
ruled out as a small effect, but one plant gives both runs, panel on and off.

## Rulings 10 and 11 in the code, and `rank` on GATE 2's recording (2027-01-02, Claude Sonnet 5.6)

PC only. Code at `bc78b5d`; harness tests 126 passed. Run `.local/mpc/tune/20270102-110336/`, the same recording. Data:
`test-data/2027-01-02-mpc-autotune-rank.log`.

- **Replay:** each target at the first sample that logs it, no sensor noise, limit 0.5 K. `residuals.py` uses the same replay.
- **Limit:** 72 s from `M104` to release, in `heat.py g2`'s verdict and in `try`'s winner and report.

| plant | fan holds, K rms | PETG start, K rms |
|---|---|---|
| L3.0 | 0.32 | 0.32 |
| L2.0 | 0.38 | 0.36 |

**`rank`: three picks, none on an edge** (pass 2, 2 min 30 s). A 0.0629, fan 0.0629 / 0.0885 / 0.0975.

| pick | C M K D R | `M104` to release, s | longest wait, s | peaks K: PETG / cold / 220 to 240 / dip |
|---|---|---|---|---|
| 1 | 20.2 3 0.1 4 0.1546 | 60.0 | 28 | 0.65 / 0.38 / 0.63 / 0.18 |
| 2 | 21.2 3 0.13 4.5 0.1546 | 59.6 | 28 | 0.38 / 0.51 / 0.53 / 0.15 |
| 3 | 20.2 4 0.05 3.5 0.1546 | 61.2 | 30 | 0.90 / 0.93 / 0.52 / 0.59 |

The same picks as the GATE 2 read's trial with the check skipped. `try` has not been run.

**Guessed:** "the first sample that logs it" is the first at or after the time the target was sent; `heat.py g2` takes the
72 s limit too and reports the wait; a pick is marked as missing it by its longest start; `rank` doesn't drop picks by time.
