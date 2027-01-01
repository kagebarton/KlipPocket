# Open issues

## Open branches

One line per open feature branch (cut from `aquila`; plan and log are on the branch, read them with `git show <branch>:docs/dev/<file>`). Add a line when a branch starts, take it off when it is retired (`feature-process` §7).

- `feat/mpc-autotune`: tune MPC from the PC after a hotend change, in three commands: `log`, `rank`, `try` (`mpc-autotune-plan.md`). Phases 1 and 2 built 2026-12-29 (PC only; GATE 1 passed). Next: the Phase 2 review, then CHECK-LINK.
- `feat/server-packs`: change the bundled servers (Kalico, Moonraker) on the phone without rebuilding the app. Findings only, 2026-12-30 (`server-packs-findings.md`): no plan or code yet. Next: Ken picks an option, then the planning questions.

**Archived plans.** Finished plans live in tags, not on `aquila`: `git show archive/aquila-plan:docs/dev/aquila-plan.md`, `git show archive/feat/dwin-control:docs/dev/dwin-ui-plan.md` and `git show archive/feat/dwin-redesign:docs/dev/dwin-redesign-plan.md` (its log is `dwin-redesign-log.md`). The WebRTC camera's is `git show archive/feat/webrtc-camera:docs/dev/webrtc-camera-plan.md` (its log is `webrtc-camera-log.md`). MPC dead time and side mass is `git show archive/feat/mpc-lag:docs/dev/mpc-lag-plan.md` (its log is `mpc-lag-log.md`). The DWIN screen's move to its own repo is `git show archive/feat/dwin-split:docs/dev/dwin-split-plan.md`; the screen's issues are now on <https://github.com/kagebarton/klipper-dwin-display/issues>. Code comments and entries that cite these plans mean those.

## Issues

Real findings not worth fixing now. Each entry names the files, the cause, and why it was left.
The DWIN screen's are on its repo: <https://github.com/kagebarton/klipper-dwin-display/issues>.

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

## Print macros: installed, partly tested

- **Where:** the print macros in `firmware/printer-configs/voxelab-aquila-kalico.cfg`, called by the presets in the private
  repo `kagebarton/aquila-orca-presets`.
- **Tested:** 2027-01-01, a PETG pressure advance tower: `PRINT_START`, `PRIME` (same filament, then 30 mm) and
  `PRINT_END` were fine.
- **Not tested on the printer:** the 20 mm same-filament purge, cancel, pause and resume, the PLA raft swap, and
  `FILAMENT_SWAP` with two filaments (never sliced either). `docs/dev/print-macros/offline-test.gcode` runs them in
  Kalico's batch mode.
- **What is left:** a cancel during `PRINT_START` waits for the bed to finish heating, because a macro runs to its end.
  The fix is to split the macro; until then, use emergency stop.
- **Traps:** lines after `PAUSE` in a macro run at once, so a purge after a swap has to be in `RESUME`. The presets inherit
  "manual filament change" from Creality's profile; without it Orca also runs the swap before the first layer. The wipe
  after a swap is skipped from Z10 up, because it is done at Z1. `PRIME` compares preset names: two colours of one preset
  count as the same, and filament changed by hand is not seen unless `SET_NOZZLE_FILAMENT` is run.

## MPC: the auto-tune from the PC is the next feature

- **Where:** `docs/dev/pc-harness/mpc/` (`refit.py`, `rank.py`), and `heat.py` with `test_heat.py`, still only in
  `.local/printer-session/` on Ken's PC.
- **What:** a script that heats, logs, fits, ranks and tries the best settings after a hotend change (Ken, 2026-12-29).
  Large; the plan is `git show feat/mpc-autotune:docs/dev/mpc-autotune-plan.md`.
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
