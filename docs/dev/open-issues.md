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
