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
