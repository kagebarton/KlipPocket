# Open issues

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
  `8ab0f61~1..7b0e38d` review.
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
