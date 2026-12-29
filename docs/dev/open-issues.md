# Open issues

## Open branches

One line per open feature branch (cut from `aquila`; plan and log are on the branch, read them with `git show <branch>:docs/dev/<file>`). Add a line when a branch starts, take it off when it is retired (`feature-process` §7).

- `feat/dwin-split`: move the DWIN screen to its own repo, `kagebarton/klipper-dwin-display`, and sync a copy back (`dwin-split-plan.md`). Planned 2026-12-29, not built; the repo does not exist yet.

**Archived plans.** Finished plans live in tags, not on `aquila`: `git show archive/aquila-plan:docs/dev/aquila-plan.md`, `git show archive/feat/dwin-control:docs/dev/dwin-ui-plan.md` and `git show archive/feat/dwin-redesign:docs/dev/dwin-redesign-plan.md` (its log is `dwin-redesign-log.md`). The WebRTC camera's is `git show archive/feat/webrtc-camera:docs/dev/webrtc-camera-plan.md` (its log is `webrtc-camera-log.md`). MPC dead time and side mass is `git show archive/feat/mpc-lag:docs/dev/mpc-lag-plan.md` (its log is `mpc-lag-log.md`). Code comments and entries that cite these plans mean those.

## Issues

Real findings not worth fixing now. Each entry names the files, the cause, and why it was left.

## DWIN screen: Z shows the offset for about 0.25 s after a babystep

- **Where:** `app/src/main/klipper_dwin_display/dwin_display/state.py`, the X/Y/Z lines (live position minus
  `homing_origin`).
- **What:** `SET_GCODE_OFFSET Z_ADJUST=0.05 MOVE=1` changes `homing_origin` at once, while
  `motion_report.live_position` follows the nozzle a moment later. Live minus origin reads 10.00 - 0.05 = 9.95
  until the nozzle arrives, then 10.00. Seen on the PC test, 2026-12-06 (sampler table in `dwin-ui-plan.md`, B3).
- **Why not fixed:** it lasts at most one 1 s tick, once per babystep, and the value is a real position
  (the nozzle's, against the new offset). Reading `toolhead.position` always would remove it, but that runs
  ahead of the nozzle by the planner's buffer during a print, which Marlin's display does not.
- **If it matters later:** use `toolhead.position` only while no print is active, or hold the previous Z for one
  tick after the origin changes.

## WebRTC: the start-up probe fails in about half of first viewers

- **Where:** libwebrtc's GoogCC inside `WebRTCManager` peers; the start estimate is `START_BITRATE_BPS` (2.5 Mbit/s).
- **What:** when the viewer's first TWCC arrives later than about 90 ms, the first probe cluster is dropped and the estimate
  climbs about 8 % a second. On the phone (2026-12-20, 23 first viewers after a `/snapshot` and an idle gap) 11 failed (48 %);
  a failed start takes about 6 s to reach 3 Mbit/s, against 3.7-5.9 s when the probe works. Which libwebrtc rule drops the
  cluster is not known. Phase 8 `FINDINGS.md` issue 1; results in `phase9-verify/RESULTS.md`.
- **Why not fixed:** the 2.5 Mbit/s start removed the bad outcome (a session stuck at 0.2-0.35 Mbit/s). A Wi-Fi high-performance
  lock, held from the first peer, turned the phone's power save off before ICE finished and made no difference (reverted), so
  the phone is not the cause; the laptop's power save is the remaining suspect and can't be switched off from here.
- **If it matters later:** capture on the laptop during a failed start; try the field trial
  `WebRTC-Bwe-ProbingBehavior/abort_delayed_probes:false/` through `InitializationOptions.setFieldTrials` (untested); hold the
  high-performance mode through the idle gap too, as phase 8's forced `cmd wifi force-hi-perf-mode` runs did (2 of 16 failed).

## WebRTC: the picture sometimes dips mid-session

- **Where:** the Wi-Fi path after the phone; not `:camera`.
- **What:** 3 of 26 sessions in phase 7 fell to about 2.1-2.5 Mbit/s after reaching 3, and a few viewers show one freeze tick
  mid-session (phase 9: Chrome once, Firefox in two of four Mainsail opens, one with no packet loss). Cause not found.
- **Why not fixed:** brief, self-recovering, no stall; finding it needs a laptop-side capture.

## WebRTC: eviction closes a peer that is still connecting before a stale one

- **Where:** `WebRTCManager.evictIfFull`.
- **What:** with three peers open, the first peer that is not connected or is in its 15 s disconnect grace goes, even when
  a peer in its grace has certainly left and an older one is only 50-300 ms into negotiation. Intended, as the comment says.
  FINDINGS.md issue 5 has the diff (grace first, then not yet connected, then oldest) and a test plan.
- **Why not fixed:** the order only matters with four viewers on one page, and G11 now describes what the code does.

## Mainsail: TRY AGAIN after the viewing laptop's Wi-Fi goes off for over 5 s

- **Where:** Mainsail's `WebrtcCameraStreamer.start()` (bundled frontend, not patched).
- **What:** the retry fetch has no retry and the socket gives up after 5 tries, so the page stops at TRY AGAIN; pressing it
  makes two overlapping `start()`s that each build a peer (the first is closed in silence by the second, and the phone sees
  one extra peer that goes after 15 s). Confirmed in Ken's own Firefox, 2026-12-20; the 4409 proxy and the camera server play
  no part.
- **Why not fixed:** it is upstream's. Fix for their report: call `restartStream()` in that catch, and give each `start()` a
  generation number so a result after `terminate()` is dropped.


## DWIN screen: a bounce after a base page change is a new click

- **Where:** `app/src/main/klipper_dwin_display/dwin_display/__init__.py`, `_refresh` calling `_forget_press`.
- **What:** a print starting or ending forgets the knob's press. If that lands between a release and its bounce (under
  30 ms), the bounce's down is a new press, and its release clicks on the new page.
- **Why not fixed:** the change has to fall inside one bounce, and the click opens the page's first selection (the file
  list from home, Tune while printing); nothing moves or heats.
- **If it matters later:** keep the forgotten press's release time and treat a down within 30 ms of it as used up.

## DWIN screen: turns queued in a stall can apply out of order

- **Where:** `app/src/main/klipper_dwin_display/dwin_display/__init__.py`, `_on_turn`.
- **What:** a turn that finds a release waiting counts the click first, so it takes the mutex twice. A turn queued
  behind it, run while that click waits or draws, gets in between and applies first. At a popup, opposite turns can then
  leave the wrong button selected.
- **Why not fixed:** it takes a click and two turns within one stall or one draw. Nothing runs until the next click,
  which the user makes with the popup in front of them.
- **If it matters later:** apply the click and the turn under one hold of the mutex.

## DWIN screen: the Info page's "Bed" line shows the travel limits

- **Where:** `app/src/main/klipper_dwin_display/dwin_display/info.py`, `lines` (the "Bed" pair).
- **What:** it prints `toolhead.axis_maximum`, so the Aquila reads 252 x 245 x 250. The bed is 235 x 235 (Marlin's
  `X_BED_SIZE`/`Y_BED_SIZE`); X and Y travel past it, X to the probe dock. Z is right. Seen at the printer, 2026-12-26.
- **Why not fixed:** cosmetic; Ken said to leave it for later (2026-12-26).
- **If it matters later:** Klipper has no bed-size option. Put 235 x 235 beside `MACHINE_NAME` in `screens.py`, keeping Z
  from `axis_maximum`, or rename the line to "Travel".

## First start after an update: Moonraker can fail to load "template"

- **Where:** Chaquopy's extraction of a Python package on first import (`java/android/importer.py`, `extract`), reached
  from Moonraker and Klippy, two processes. `KlipperApp.withChaquopyLock` covers the Python start, not later imports.
- **What:** on the first start after installing an APK (2026-12-26), both extracted `markupsafe/_speedups.pyi` at once;
  Moonraker's rename of its temp file raised `FileNotFoundError`, "Failed to load 'template' component" followed and
  Moonraker stayed down. One app restart fixed it.
- **Why not fixed:** seen once, during the printer session. It would hit any KlipPocket user: an upstream candidate.
- **If it matters later:** import the packages both use while the lock is held, at Python start.

## Tests: "an idle printer is not polled even when selected" is flaky

- **Where:** `app/src/test/java/ru/ytkab0bp/beamklipper/ui/state/PrintMonitorViewModelTest.kt` (upstream's test).
- **What:** failed once in CI (run 52033263924, 2026-12-26, 1 of 677) and passed on the rerun of the same commit. It
  sleeps 1.5 s and expects no request on its fake server. Cause not looked into.
- **Why not fixed:** seen once; a rerun passes. An upstream candidate if it comes back.
- **If it matters later:** check whether a poller left over from another test reaches the server.

## Print macros for the Orca presets: drafted, not installed

- **Where:** the draft is `docs/dev/print-macros/macros.cfg`, for `firmware/printer-configs/voxelab-aquila-kalico.cfg`; the
  presets are in `~/.config/OrcaSlicer/user/default/machine/` on Ken's Linux PC.
- **What:** `PRINT_START`, `PRIME`, `FILAMENT_SWAP` and `PRINT_END` replace the inline machine G-code. New `PAUSE`, `RESUME`
  and `CANCEL_PRINT` fix two faults in today's: a pause leaves the hot nozzle on the part and the 10 min idle timeout then
  drops heat and position; a cancel leaves the nozzle on the part. `PRIME` purges 15 mm if the filament is the one last
  purged, else 40 mm, starting at the old one's temperature if that was hotter; the name is kept in `[save_variables]`.
- **Why not done:** Ken, 2026-12-27: implement when a high-temperature filament print needs a PLA first layer.
- **Tested:** offline only (2026-12-27): `offline-test.gcode` through Kalico's batch mode, homing faked, no heat. Orca 2.5.5
  test slices ran the swap once, at the right layer, and added no heating commands before the macros. The remembered
  filament was tested the same way on 2026-12-28 (changed, repeated, swapped, cancelled mid-swap), but not yet sliced.
- **To do then:**
  1. Ken decides whether both presets end at the purge box (X178.5 Y245, as drafted; "Aquila 0.4mm" ends at X20 Y200
     today), and the size (Large by the rules; Medium was proposed).
  2. Replace `PAUSE`, `RESUME` and `CANCEL_PRINT` in `printer.cfg` with the draft; keep `G12`, which it calls. Put it on the
     phone before changing the presets: the old presets work with the new macros, not the other way round.
  3. With Orca closed, set the machine G-code:
     - Start: `PRINT_START BED=[first_layer_bed_temperature]`, then
       `PRIME FILAMENT="{filament_preset[initial_extruder]}" TEMP=[first_layer_temperature]`, the same in both presets.
     - Filament change: `FILAMENT_SWAP FILAMENT="{filament_preset[next_extruder]}"
       TEMP={first_layer_temperature[next_extruder]} RETRACT={retraction_length[next_extruder]}`, on one line
     - Check in a test slice that `filament_preset` fills in.
     - End: `PRINT_END`
  4. On the printer: a cancel, a pause and resume, then one small print with the swap.
- **Traps:** lines after `PAUSE` in a macro run at once, so the purge has to be in `RESUME`. The presets inherit "manual
  filament change" from Creality's profile; without it Orca also runs the swap before the first layer. The wipe after a swap
  is skipped once the print is about 5 mm tall, because it is done at Z1. `PRIME` compares preset names: two colours of one
  preset count as the same, and filament changed by hand is not seen unless `SET_NOZZLE_FILAMENT` is run.

## MPC: the auto-tune from the PC is the next feature

- **Where:** `docs/dev/pc-harness/mpc/` (`refit.py`, `rank.py`), and `heat.py` with `test_heat.py`, still only in
  `.local/printer-session/` on Ken's PC.
- **What:** one command that heats, logs, fits, ranks and tries the best settings after a hotend change (Ken,
  2026-12-29). Large; its own branch `feat/mpc-autotune`, planned before it is built. The brief is §7 of
  `git show archive/feat/mpc-lag:docs/dev/mpc-lag-plan.md`.
- **Until then:** `MPC_CALIBRATE` (console or knob) fits a model without dead time or side mass, and saving it sets
  both to 0, which replaces the values that passed on the printer.

## MPC: the dead-time and side-mass hooks are fork-only, so a Kalico bump must re-apply them

- **Where:** `klippy/extras/control_mpc.py`, `heaters.py` and `mpc_lag.py`, in both `app/src/main/kalico/` and
  `app/src/main/assets/kalico/`.
- **What:** there is no Kalico PR (Ken, 2026-12-29; `mpc-lag-plan.md` decision 19). Merging v2026.12.00 gives two
  conflicts in `control_mpc.py`, both "keep both sides", and none in `heaters.py`.
- **At every Kalico bump:** run `docs/dev/pc-harness/mpc/setup.sh`, then
  `.local/mpc/venv/bin/python -m pytest docs/dev/pc-harness/mpc/test_mpc_lag.py`. These tests are not in the Gradle
  suite, so CI does not catch a change in behaviour.
