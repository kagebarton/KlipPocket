# Open issues

## Open branches

One line per open feature branch (cut from `aquila`; plan and log are on the branch, read them with `git show <branch>:docs/dev/<file>`). Add a line when a branch starts, take it off when it is retired (`feature-process` §7).

- `feat/webrtc-camera`: WebRTC camera on the 8889 server and the 4400 dashboard, headed upstream (Large). Built: 33 commits on `aquila`, CI green. The on-device GATE is mostly run but not written into the log's GATE entry; G12, G13, G17 and G27 are left, G4 and G30 skipped. Next: Ken calls it done, then it lands.
- `feat/dwin-control`: the DWIN Control menu, screen settings, info page and restart after a shutdown (steps G to J of `dwin-ui-plan.md`), with two DWIN fixes from the issues below (their entries are removed on the branch). All built; J and the two fixes have only unit tests behind them. `aquila` merged in 2026-12-24. Left: the review of J and the fixes, step I's PC and phone check, step J's printer checks (new firmware to flash), then GATE 2.
- `feat/dwin-redesign`: a modern look for the DWIN screen (font, icons, layouts), a Level menu and a quick menu on holding the knob (Large; `dwin-redesign-plan.md`, `dwin-redesign-log.md`). Plan only so far. Cut from `feat/dwin-control`, not `aquila`: merge that branch in once its step J review is done, before phase 1, and land it first.
- `feat/mpc-lag`: MPC dead time and side mass for Kalico (`mpc-lag-plan.md`, `mpc-lag-log.md`). L0 to L3 are in the log (model, review, PC ranking, seed values in the Aquila config); the printer checks are next. 24 commits behind `aquila`: merge `aquila` in first.

**Archived plans.** Finished plans live in tags, not on `aquila`: `git show archive/aquila-plan:docs/dev/aquila-plan.md` and `git show archive/dwin-ui-plan:docs/dev/dwin-ui-plan.md` (`feat/dwin-control` keeps editing its own copy of the latter). Code comments and entries that cite `aquila-plan.md` or `dwin-ui-plan.md` mean those.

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

## DWIN screen: the Move menu's E counts an extrusion Klipper refused

- **Where:** `app/src/main/klipper_dwin_display/dwin_display/menu.py`, `Ui._close_edit` (sets `Ui.e`), and
  `actions.py`, `Actions._run_one` (where the refusal arrives).
- **What:** the E value is set when the edit closes, before its script runs. Closing re-checks the extrude guard
  on a fresh snapshot, which catches a hotend that cooled during the edit. A script that fails later (a cold
  extrude still slipping past, or any other `command_error`) leaves E at the value sent. Found by the
  `8ab0f61~1..7b0e38d` review, finding 6.
- **Why not fixed:** E moves nothing by itself: the next E edit sends only its own change, so the cost is a wrong
  number until Move is opened again, which resets E to 0. Fixing it properly means Actions reporting each
  job's outcome back to the menu model, a new path for one display counter.
- **If it matters later:** give `Effect` an `on_done` the runner calls on success, and set `Ui.e` there.

## DWIN screen: a job queued behind a running one can start after a print begins

- **Where:** `app/src/main/klipper_dwin_display/dwin_display/actions.py`, `Actions._dispatch` and `_run_one`.
- **What:** the runner pops a job, then waits in `run_script` for the gcode mutex. Say Auto Home is running
  and Disable Steppers is queued behind it, and a print is started from Mainsail during the homing. Its
  `SDCARD_PRINT_FILE` waits on the mutex first, so it runs as soon as G28 ends. M84 is popped in that same moment
  and runs right after it, at the start of the print. The tick's `Actions.clear()` drops only jobs not yet popped,
  and the check on input (468e73c) runs only when the click arrives. Found while fixing finding 1 of the
  `8ab0f61~1..7b0e38d` review. Since the Control menu (step G of `dwin-ui-plan.md`), the queued job can also be
  `FIRMWARE_RESTART` or a bed autotune; still not fixed.
- **Why not fixed:** it needs a print started from the web UI while a screen action is still running with another
  queued behind it. With one user, that means using the screen and Mainsail at once.
- **If it matters later:** stamp each job with the base page when it is queued. In `_run_one`, take
  `gcode.get_mutex()`, drop the job if `screens.base_page` of a fresh read differs, else run it with
  `run_script_from_command` (what `run_script` does inside that mutex).

## Printer: the X scale fix (rotation_distance 40.34) is not yet proven

- **Where:** `firmware/printer-configs/voxelab-aquila-kalico.cfg`, `[stepper_x]` `rotation_distance`, and the
  `[dockable_probe]` X positions scaled with it (`cfd27e6`). Findings in `dwin-ui-plan.md`, "E. Screw positions and the X scale".
- **What:** at 40, X seemed to run 0.86% long: the plate edges read X2.5 and X235.5 against 235 mm by tape, while Y
  read exact. A GT2 belt on a 20-tooth pulley moves exactly 40 mm a turn, and belt tension cannot change that
  (tightening the belt changed nothing). The hardware causes come in large fixed steps: one pulley tooth is 5%, a
  microstep or motor mismatch is 2x. So the error is either a wrong steps/mm or a wrong measurement. Marlin's
  header has said 80 steps/mm in every commit, so Marlin probably ran the same. Edge readings by eye with the nozzle
  2 mm up can be off by about 1 mm a side from viewing angle, which covers the whole error. Against that, the screw
  centres are 171 mm apart in X on the new scale, matching 170.5 in Y; the old scale gives 169.5. That holds only
  if the screw pattern is square, and those readings were also by eye. Second opinion, 2026-12-16.
- **Why not fixed:** 40.34 is safe for the hardware: it only shortens physical travel, and the probe pick-up point
  was checked on the printer. If the measurement was wrong, though, every print comes out about 0.86% narrow in X
  (0.17 mm on a 20 mm cube).
- **Settle it with:** print a square frame or cross about 100 mm a side and compare X with Y by caliper (comparing
  the two cancels plastic shrinkage). Or tape a steel rule along X, put the nozzle on a mark at Z0.2, command
  `G1 X+200`, and read the rule from straight above, at 40 and at 40.34. Side checks if X is really off: `M503` on
  Marlin (`M92 X` near 79.3 means a calibration the config lacks); one hand turn of the pulley moves 40 mm, and it
  has 20 teeth; `DUMP_TMC STEPPER=stepper_x` shows `mres=4` (16 microsteps).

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

