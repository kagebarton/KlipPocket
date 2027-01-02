# Plan: tune MPC from the PC after a hotend change

Model: Claude Sonnet 5.6 (build). Claude Opus 5.6 (spec, gates, reviews).

**Status (2027-01-02): Ken ruled on the GATE 2 read (rulings 10 and 11) and the code matches.** Next step: `rank`
on GATE 2's recording, then `try` with Ken in the garage. The log's last entry has where that stands.

Branch: `feat/mpc-autotune`, cut from `aquila` at `8a90022`. Results go in `mpc-autotune-log.md`, one entry per step, each phase's
last entry ending with a **Guessed** line.

Goal: after Ken fits a different hotend, a script on the PC finds its MPC values, dead time and side mass included, from fresh runs
alone, and proves them on the printer with a PETG start. Large: it heats and moves the printer.

Background, only if needed: `git show archive/feat/mpc-lag:docs/dev/mpc-lag-plan.md` (§1 the model, §2 decisions, §7 the brief) and
`mpc-lag-log.md` beside it ("G2 read", "T1 refit", "T1 read").

## 1. Rulings (Ken, 2026-12-29 unless dated)

1. **27 s is judged with the printer's own approach time.** The pass limits on the printer stay: at most 27.0 s from arriving at the
   wiper to `M109` returning (replaced by ruling 11), and at most 2 K over 240. The simulator takes the approach time (`M104` to the
   wiper) from the tune's own PETG start and ranks by the total, `M104` to release. Why: see §2.
2. **Three commands, not one:** `log` heats and records, `rank` fits and picks on the PC, `try` tests the picks on the printer. Ken
   sees the picks before anything heats again, and a failed step is repeated alone.
3. **It is for a whole new hotend:** block, heater, thermistor and nozzle height may all differ. Nothing may rest on today's values.
4. **Lost link: about 1 minute.** For the run, the script sets Klipper's idle timeout to 60 s and keeps it from expiring; afterwards
   it puts the old value back. No `printer.cfg` change. A command already running (`M109`, `M190`, `MPC_CALIBRATE`) finishes first.
5. **First heat-up:** `MPC_CALIBRATE` at 200 C under the script's own ceiling, then the recorded runs on its values with a slowed
   controller. Klipper is restarted in between, so the unsaved calibration can't be saved by accident later.
6. **No pass: 2 K is firm, the time is soft.** If no pick meets both, offer the fastest one tried that stays within 2 K, clearly marked as
   missing the 72 s of ruling 11. If none stays within 2 K, offer nothing. Every trial is reported either way.
7. **The script prints `[extruder]` lines; Ken pastes them** into the phone's `printer.cfg`, and the same lines go into `aquila`'s copy.
   The script never edits the config.
8. **GATE 1:** the three best picks from the two-run fit are all within the overshoot margins on p7, and the best of them is at most
   5 s slower there than p7's own best. If not, find which extra run fixes it; if none does, stop. Passed, Ken confirmed 2026-12-29.
9. **`rank` widens its grid** (at GATE 1) when a pick lands on the edge of a range it tried: the largest M or K, or either end of D. Those
   ranges are today's hotend's, and ruling 3 applies to them too.
10. **2027-01-02, fix the replay check and keep GATE 2's recording.** Each target is set at the first sample that logs it, no sensor
   noise, and the limit is 0.5 K, down from 0.6. Ranking keeps its noise. Why: log, "GATE 2 read".
11. **2027-01-02, a start is judged by its total: `M104` to release, at most 72 s** (§2's 27 + 45). 2 K stays firm. The wait at the
   wiper is reported, not judged: it grows when homing is quicker although the print starts no later.

Carried over from `mpc-lag-plan.md`: the simulator's margins (decision 13: cold start 1.5 K, steps and PETG start 1.0 K, dip 1.0 K)
and the abort at target + 5 K. Its decision 5 is replaced by ruling 6.

**Assumed (Ken may overrule):**

- Hotend only, empty of filament, in the garage, someone nearby. Test temperature 240 C, as now.
- Before `log`, Ken has set `sensor_type`, `heater_power` and `max_temp` for the new hotend, and redone the probe offset, Z and the bed
  mesh cold. The script asks for each and won't heat or move without a yes: with the old offsets a longer nozzle hits the bed.
- `heater_power` stays what the config says. If it is wrong, the fit absorbs the error in the other values.
- Part-fan losses are measured off, half and full in long holds, as in G3b, not taken from `MPC_CALIBRATE`.
- The winner runs a second PETG start, from cold, before it is offered. The same heat-up has differed by 2-4 K between runs.
- The script and its tests stay fork-only, in `docs/dev/pc-harness/mpc/`.

## 2. The 27 s question, settled

The refitted plants (p7) are not wrong about the seed; the simulator started its clock early. `rank.py` assumes the head reaches the wiper 30 s
after `M104`, as on Marlin. In G2 it took 45.4 s, because Kalico's docking `G28` is slower. Seed on both p7 plants, noise seeds
1-5, G2's room and soak:

| | wait at the wiper | `M104` to release |
|---|---|---|
| simulated, 30 s approach | 30-34 s | 60-64 s |
| simulated, 45.4 s approach | 15-19 s | 60-64 s |
| measured, G2 | 16.0 s | 61.4 s |

So the total doesn't depend on the approach. It is the number to rank by, and since ruling 11 the one judged: 27 s at the wiper
after 45 s of free heating makes its limit 72 s, some 11 s slower than today's seed. The limit is therefore easy, and the ranking,
not the limit, is what keeps the tune fast. (Today's rank.py scenario reads the seed as 29-31 s at the wiper, over the old 27 s
limit, though it passed on the printer.)

## 3. Design

Everything is in `docs/dev/pc-harness/mpc/`. Runs go to `.local/mpc/tune/<date>/` (git-ignored); each step reads the one before.

- **`heat.py`, `test_heat.py`**: from `.local/printer-session/` on Ken's PC, unchanged at first. They hold the safety code (cutoffs,
  confirmed heater-off, emergency stop) that `tune.py` uses. The tests must keep passing after every edit.
- **`refit.py`**: takes the runs to fit as arguments instead of its fixed lists. Without Marlin runs there is no equal weighting and no
  `steps1` start temperatures. It must never overwrite the p7 files.
- **`rank.py`**: options for plants, approach time, room, A and the grid's centre. The key becomes `M104` to release + 0.2 x the 220 to
  240 release. Caps unchanged.
- **`tune.py`**: the three commands.

**`tune.py log --room C`**, about 1 h 45 min, much of it cooling:

1. Preflight: `heat.py`'s checks minus the fixed `sensor_type`, then the questions from §1. Start only from cold (within 5 K of room).
2. Set the 60 s idle timeout. During holds send a tiny dwell (`G4 P1`) every 20 s, since status queries don't count as activity. A
   Klipper restart resets the timeout, so set it again after one.
3. Home, park at the bed centre at Z1, `MPC_CALIBRATE HEATER=extruder TARGET=200`. The usual target + 5 K cutoff can't apply: the heater
   runs flat out to 200 C and coasts. Here the cutoff is the 245 C ceiling. Simulated peak: 217 C with today's heater, 243 C with one twice as
   strong.
4. Read C, R, A and fan from `configfile.save_config_pending_items`. Cool below 50 C, `RESTART`, and check that nothing is pending.
   Then `MPC_SET` with those values, R x 0.6, and no dead time or side mass.
5. From cold: heat to 240, then hold 5 min each with the part fan off, half and full (`g3b`). Gives A and the fan values. `g3b`'s check
   that the hotend fan runs compares with today's hotend, so it is replaced by a reminder to watch the fan.
6. From cold: the PETG start (`g2`). Its wait is not judged; the slowed controller may take 30-80 s.

Slowed values, simulated on calibrate-like numbers: up to 2.2 K over with today's old lumped values (C 21, A 0.082), 2.6 K in the worst
case tried. At full R it is 3-6 K, which can trip the abort. That is why R is slowed. An abort also ends a running `MPC_CALIBRATE`:
`HEATER_INTERRUPT` stops its waits (`printer.py`, `wait_while`).

**`tune.py rank`**, PC only: fit two plants on the recorded runs, and check that each run replays within 0.5 K (ruling 10; else
stop and say which). Then rank with the measured A and approach time, drop picks whose neighbours fail (`robust.py`, noise seeds
1-5), and print the best three with their predicted totals and peaks. The old `picks.json` is removed first. The grid is centred on the calibration's C and R. On today's hotend that is a lower R than the
seed's, so the grid doesn't hold the seed, and needn't (log, "GATE 1 read"). When a pick is on an edge (ruling 9), add two steps past that
edge and pick again, at most twice; if a pick is still on an edge, print that beside it. If a pass finds none, widen D both ways and M and K up, within the
same two, and keep the last picks found. `robust.py`'s K steps must follow the grid's.

**`tune.py try --room C`**: for each pick, `MPC_SET` it with the heater off, then the PETG start. An abort marks that pick failed and ends the
run; `--only N` runs the rest. The winner by ruling 6 repeats the PETG start from cold; if that breaks 2 K, the next pick takes its place. Then the
report: every trial's wait, total and peak, and the `[extruder]` lines (C, R, A, the fan values, D, M, K; `ambient_transfer` equals
the first fan value). Every ending of `log` or `try` that may leave a calibration pending or `MPC_SET` values live says: restart
Klipper, no `SAVE_CONFIG`. A folder not named is the newest run's, never an older one.

## 4. Steps

Set up once in the branch's worktree: `KIT_REMOTE=/home/ken/projects/MriscocProUI bash docs/dev/pc-harness/mpc/setup.sh`. The harness
tests are the check for every step (`pytest docs/dev/pc-harness/mpc`): these are docs-only pushes, so CI doesn't run. `test_heat.py`
takes about 40 s; run it beside the others, not after them.

### Phase 1: does it work from two runs? (PC only)

- **A1. `Add the garage heat script and its tests`**: `heat.py` and `test_heat.py`, moved in unchanged except the log folder. Worth
  keeping whatever GATE 1 says.
- **A2. `Refit MPC plants from any set of runs`**: `refit.py` as in §3. Test: with the old run list it reproduces the p7 replay figures
  (0.39 / 0.49 K on the G1 repeat, 0.54 / 0.55 K on G2).
- **A3. `Rank MPC settings by the time from M104 to release`**: `rank.py` as in §3. Test: with G2's approach, room and soak the seed
  waits 15-19 s on p7.
- **A4. The gate run**, no commit but the log entry. Fit delays 2 and 3 s from the G1 repeat and G2 alone. Rank with G2's approach (45.4 s) and
  the A measured in the G1 repeat (0.0622). Take the best three as `rank` would. Evaluate them on p7 on noise seeds 1-5, with the same A, beside p7's
  own best and the seed.
- **GATE 1** (Opus reads, Ken confirms): ruling 8. Log the three picks, their totals and peaks on both plant pairs, and where
  the seed ranks.
  - On a fail, add one run at a time and repeat A4, in this order: G3b's fan-off part (a second cold start), Marlin's `steps1` (220/240
    steps). The first that passes joins `log`'s sequence. If neither does, stop: only A1-A3 land.
  - What a pass doesn't prove: p7 was fitted to the same two garage runs, so it isn't independent. Only `try` on the printer is.

### Phase 2: the script

- **B1. `Drop the heaters within a minute if the PC goes away`**: the idle timeout and keepalive in `heat.py`. Test: the fake Moonraker.
- **B2. `Record a new hotend's runs`**: `tune.py log`. Test: the fake Moonraker plays all six steps, an abort in each, and a refused
  preflight. Also run Kalico's own calibration maths on the p7 plants and check that R x 0.6 stays under 3 K; if not, change the factor and log it.
- **B3. `Fit and pick settings from a tune's runs`**: `tune.py rank`. Test: on the G1 repeat and G2, centred at C 19.5, R 0.16, its
  first pass gives the GATE 1 read's picks, which are on the M edge, and it then widens.
- **B4. `Try the picks and print the config lines`**: `tune.py try`. Test: the fake Moonraker with a pass, a pick over 2 K, one that
  misses 72 s, one that aborts, and none within 2 K.
- **Review:** `/code-review high` on B1-B4 (Opus, fresh session), before anything runs on the printer.
- **CHECK-LINK** (Ken at the printer, indoors is fine, 50 C, nothing moves): hold at 50 C for 3 min with the script running, and the
  heater must stay on. Then `kill -9` the script: the heater must be off within about 70 s. The script is `heat.py link`; it prints its
  PID. Restart Klipper after the kill, which puts the idle timeout back.
- **GATE 2** (Ken, garage, today's hotend): `log`, `rank`, `try` from scratch. The script may show today's values but must not use them.
  Pass: a winner within 72 s from `M104` to release and 2 K in both of its PETG starts (ruling 11). For information: its total against
  the seed's 61.4 s.
  Afterwards restart Klipper, which brings back today's values. Pasting the new ones is Ken's choice.

### Landing

`feature-process` §5 and §7, after GATE 2. The open-issues entry "MPC: the auto-tune from the PC is the next feature" keeps only its warning about
saving `MPC_CALIBRATE`, and names the script.

## 5. Risks

- **Only today's hotend can test it.** GATE 2 shows that the method finds good values without being told them, not that it copes with a very
  different hotend. The cutoffs, the 2 K limit and the printed report are what protect that first real use.
- **`MPC_CALIBRATE` has never run on this hotend at 200 C under Kalico.** Its values, how long it takes and the coast are estimates until GATE 2.
- **A wrong thermistor curve reads right when cold.** The cold check can't catch it, and every cutoff trusts the reading. Setting
  `sensor_type` correctly is Ken's step and the one that matters most.
- **The simulator reads overshoot 0.6-1.3 K low** (Marlin). The margins cover it; `try` decides.

## 6. Open questions

None. The two from the log's "GATE 2 read" are rulings 10 and 11.
