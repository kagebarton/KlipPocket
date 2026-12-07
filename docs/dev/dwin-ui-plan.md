# Plan: the DWIN screen UI on the Aquila

Model: Claude Opus 5.5 (plan); Claude Sonnet 5.5 (execution); Opus for the GATE.

Follows `aquila-plan.md` §6.6. The minimal host module (`app/src/main/klipper_dwin_display/dwin_display.py`,
commit `05dd04f`) proved the path on the PC and the phone: klippy handshakes with the screen through the MCU
passthrough and draws. This plan turns it into a usable UI. Fork-only work: nothing here goes upstream.

## Decided (Ken, 2026-12-06)

- **Scope of the first version:** a status screen plus knob menus. That covers start a print from the file list,
  pause/resume/cancel, preheat/cooldown, home, move axes, and babystep Z. Mesh view, settings editing (temps,
  speeds, PA, MPC), filament change and the host-lost fallback screen come later.
- **Look:** ProUI, as in `kagebarton/Marlin` `KT-Oct-2026` (local clone `~/projects/Marlin`,
  `Marlin/src/lcd/dwin/proui/`), Voxelab theme (`dwin_defines.h`: black background, white text, Voxelab red title
  bar and buttons). Copy layout, coordinates and icon IDs; write new Python, don't port `dwin.cpp`.
- **Input:** knob and beeper, from MCU pins: ENC `PB14`, EN1 `PB15`, EN2 `PB12`, beeper `PB13`.
  `CONFIG_WANT_BUTTONS=y` and `CONFIG_WANT_HARD_PWM=y` are already in the flashed firmware, so no reflash.
- **Refresh:** status fields once a second, redrawing only the fields that changed. Menu input redraws at once.

## Assumptions (confirmed by Ken, 2026-12-06)

1. **Main menu:** all four ProUI buttons are drawn (Print, Prepare, Control, Level). Control and Level do nothing
   yet; selecting them shows "Not available yet" on the status line. Removing them would leave a gap in ProUI's
   2×2 grid.
2. **No preheat presets in the first build** (Ken, 2026-12-07, from the worksheet below). Cooldown stays. Temperatures
   are set from Tune during a print, and from Mainsail before one. The earlier plan (PLA 210/60, ABS 240/75 as config
   options) is dropped, and so is the Prepare > Preheat Hotend entry, which would open an empty submenu.
3. **Editing a value** works as in ProUI: click to edit, turn to change, click to apply. Axis moves are sent once,
   on the click that applies them, not live while turning. Live moves fill the gcode queue while the knob turns.
4. **Remaining time** is `elapsed × (1 − p) / p`, where `p` is `display_status.progress` (M73 if the slicer sends
   it, otherwise the file position). Blank until `p` > 1%.
5. **Stop asks first:** a confirm popup, as ProUI's `popupPauseOrStop`. Pause and resume don't ask.
6. **Klippy shutdown and errors** are out of scope. The screen keeps its last frame.
   (Drawing the shutdown reason is cheap, since `dwin_write` runs in shutdown. It's a candidate for the next
   version.)

## Code changes

### Layout: one package replaces the single file

`app/src/main/klipper_dwin_display/dwin_display/` becomes a package, and `dwin_display.py` is deleted (superseded).
`app/build.gradle` copies subfolders as they are, and both engines load `extras/<name>/__init__.py` (Klipper
`klippy.py` `load_object`; Kalico `printer.py` module scan). The config section stays `[dwin_display]`.

| File | Job | Size (est.) |
|---|---|---|
| `__init__.py` | `load_config`, config options, wiring, `klippy:ready` startup, the 1 s timer | ~120 |
| `link.py` | MCU transport: credit-tracked writes, RX reassembly, handshake | ~120 |
| `screen.py` | Drawing primitives: frames as `bytes`. Starts from `DWIN_Screen.py` (GPL-3.0, `odwdinc/DWIN_T5UIC1_LCD`, attribution in the header). `Send()`/`time.sleep` removed; each call appends to a frame buffer that `link` flushes. | ~300 |
| `ui.py` | ProUI drawing helpers (title bar, menu line, icon button, status line), from `dwinui.cpp`/`menus.cpp` | ~200 |
| `screens.py` | Main menu, dashboard, print process, file list, Prepare, Move, Tune, confirm popup | ~500 |
| `menu.py` | Menu model: items, cursor, scroll, edit mode, back. Pure logic, no I/O. | ~150 |
| `state.py` | Reads printer objects into a snapshot; field-level change detection | ~100 |

### Transport (`link.py`)

- **Track credit locally.** The minimal module sends one `dwin_query` per 48-byte chunk, which is fine for six
  frames. A full screen is a few KB: at the phone's ~8 ms round trip that is about 0.6 s of queries. Instead:
  query once, then spend the returned `free` locally, and query again only when the next chunk doesn't fit.
  The MCU ring drains at 11.5 KB/s, so credit comes back fast.
- **Pack frames.** Frames are raw bytes to the MCU, so several small frames share one 48-byte `dwin_write`. A frame
  may be split across writes; the ring keeps order (§6.6 protocol).
- **Flush once per redraw**, ending with the update frame (`3D`). Log the bytes per flush at debug level, for
  the bandwidth check.
- On `overflow=1` (shouldn't happen with local credit): log a warning and redraw the whole screen.

### State (`state.py`)

All from `get_status(eventtime)` of `print_stats` (state, filename, print_duration), `display_status` (progress,
message), `extruder` and `heater_bed` (temperature, target), `fan` (speed), `gcode_move` (speed_factor,
extrude_factor, homing_origin Z = babystep), `motion_report` (live_position, for X/Y/Z), `probe`
(`get_offsets()` Z), `toolhead` (homed_axes), and `virtual_sdcard`
(file list via `get_file_list()`). A snapshot is a dict of display fields, rounded as drawn (whole degrees,
2-decimal Z offset), so the dirty check compares what the screen would show, not raw floats.

### Actions

Gcode runs through `gcode.run_script` inside a `reactor.register_callback`, never from inside the encoder
callback or the draw timer, so a long `G28` doesn't block input or redraws. A `command_error` shows on the
status line. Commands: `SDCARD_PRINT_FILE FILENAME=…`, `PAUSE`, `RESUME`, `CANCEL_PRINT` (the macros in
`voxelab-aquila-kalico.cfg`), `G28`, `G91`/`G1`/`G90` for moves (refused with a message until the axis is homed),
`M84`, `M104`/`M140`, `M106`/`M107` (the part fan is `[fan]`, so not `SET_FAN_SPEED`), `M220`/`M221`,
`SET_GCODE_OFFSET Z_ADJUST=… MOVE=1` for babystep.

### Knob and beeper

Config, with pin modifiers to be confirmed on the printer (step C1):

```
[dwin_display]
encoder_pins: ^PB15, ^PB12
click_pin: ^!PB14
encoder_steps_per_detent: 4
beeper_pin: PB13
```

- Knob through `buttons.register_rotary_encoder` and `register_button_push` (same API in both engines).
- Beeper through `mcu.setup_pin("digital_out", …)`: a short beep on each press. It is an active buzzer (C1), so
  on/off is enough.

### Screens in scope (ProUI reference in `proui/dwin.cpp`)

| Screen | ProUI source | Contents |
|---|---|---|
| Main menu | `drawMainMenu`, `ICON_Print` … `ICON_Level` (L337-) | Title "Aquila", `ICON_LOGO` at 71,52, four buttons, dashboard |
| Dashboard | `dwinDrawDashboard` (L1122) | Hotend and bed temp/target, speed %, flow %, fan %, Z offset, X/Y/Z, status line |
| File list | `drawPrintFileMenu` (L1082) | Files from `virtual_sdcard`, scrolling; select → confirm → print |
| Print process | `drawPrintProcess` (L620) | File name header, progress bar and %, elapsed/remaining, Tune / Pause-Resume / Stop |
| Tune | `drawTuneMenu` (L3745) | Speed %, flow %, hotend and bed target, fan, babystep Z |
| Prepare | `drawPrepareMenu` (L3382) | Auto home (ProUI nests it in Homing), Move, Disable steppers, Cooldown, Z offset (ProUI reaches it through the Z Probe Wizard: Babystep Probe Z) |
| Move | `drawMoveMenu` (L3600) | X, Y, Z, E edit items |
| Confirm | `popupPauseOrStop` (L425) | Stop print? Yes / No |

Strings in English only; the language JPG isn't used (ProUI draws English captions as text).

## Steps

Each step is one commit with its tests, and its result goes in this file. Each APK build bumps
`app/src/main/assets/klipper/addons_version`. PC first (harness as in `aquila-plan.md` §6.6, module copied into
`klippy/extras/`, `mcu_reset.py` before klippy if a script configured the MCU), phone at the GATE.

**A. Transport and drawing layer.** Package layout, `link.py`, `screen.py`, `ui.py`; the startup draws the main
menu (static, no state).
- Unit tests (`app/src/test/python/test_dwin_display.py`, plain `unittest`, as `test_beam_ext.py`): frame bytes
  for each primitive used, checked against the six frames from the phone run; credit and packing with a fake
  MCU (never exceeds `free`, order kept, one query per refill); RX split on the tail.
- PC: Ken sees the ProUI main menu; `klippy.log` shows the bytes for the full draw and the time it took.

**B. Live status.** `state.py`, dashboard, print process screen, 1 s timer with field-level redraw.
- Unit tests: snapshot rounding; only changed fields produce frames.
- PC: heat the bed and hotend from Mainsail and watch the numbers move; start a short print from Mainsail and
  watch the screen switch to print process and back. Log bytes per tick idle and while printing.

**C. Knob, beeper and menus.** `menu.py`, input wiring, all screens above, actions.
- C1 first, on the printer: pull-ups, click polarity, steps per detent, active or passive buzzer. Record them.
- With the knob's callbacks, `Link.flush` gets its second caller: put a `reactor.mutex()` around it then
  (it was in from step B to B3, ahead of any second caller).
- Unit tests: menu navigation (cursor, scroll, edit, apply, back) with fake input; action → gcode string.
- PC: Ken walks every menu item; a print started from the screen; pause, resume, stop with confirm; babystep
  shown on the dashboard and in `gcode_move`.

**GATE: a real print from the phone with the screen active** (Opus). A print of an hour or more started from
the knob, with Tune used during it. Pass: the print completes, and `srtt`, `bytes_retransmit` and `bytes_invalid`
growth stay as in the soak run (memory `aquila-phone-soak-test`; `aquila-plan.md` "Phone bring-up"), with no
`Timer too close` or lost-communication errors. Record bytes per tick while printing next to the link's use.

## Risks

- **Icon IDs.** `ICON_LOGO` is confirmed on the screen; the rest are taken from `common/dwin_set.h`, which
  ProUI and Creality's UI share, and are assumed to match MRiscoC's `9.ICO`. A wrong icon shows in step A or B
  and is a lookup fix.
- **Reactor stalls.** A full redraw is built in Python on the phone's slow cores. Build frames in one pass and
  flush; keep any single callback well under 100 ms. Step A logs the build time.
- **Bandwidth while printing.** One-second changed-field ticks are a few hundred bytes. A full-screen menu redraw
  during a print is a few KB in a burst; the GATE measures it.

## Results

### A. Transport and drawing layer (2026-12-06, Claude Sonnet 5.5)

Built: `dwin_display/` package (`__init__.py`, `link.py`, `screen.py`, `ui.py`, `screens.py`), replacing
`dwin_display.py`; `addons_version` 12 → 13. Unit tests: `app/src/test/python/test_dwin_display.py`.

Differences from the plan text:

- `screens.py` exists already, with only `main_menu` (the plan lists it for later). The main menu is a screen,
  not a drawing helper, so it doesn't belong in `ui.py`.
- The main menu includes the dashboard frame: icons, the two rules, the `/` and `%` marks, no values. That
  puts the dashboard icon IDs on screen in step A, where the plan's icon-ID risk says they should show.
  Values arrive in step B. The status line is blanked, with no text.
- `Link.flush` ends with one `dwin_query`, so a dropped write (`overflow=1`) is seen at the end of the draw it
  belongs to. Cost: one round trip per flush. It also leaves a fresh credit for the next flush.
  `__init__._draw` redraws the whole screen once if the flush reports a drop.
- The language JPG (`25 01 01`) and the boot-screen JPG are not sent: nothing in the English text path uses them.
- Colors are the Aquila theme from `dwin_defines.h`/`dwin_color.h`: background `0x0841` (not `0x0000`),
  title bar `0xA804`. The Marlin build has `PROUI_TOOLBAR` on; the main menu here uses the no-toolbar button
  positions (y 110 and 226).
- `screen.py` follows Marlin's `dwin_api.cpp`, not `DWIN_Screen.py`, where they differ. `DWIN_Screen.py`
  sets IBD on every icon and never BFI; ProUI uses IBD=1/BFI=0 for buttons and IBD=0/BFI=1 for
  everything else. The phone run's icon frame (`29`) is the second form.

Unit tests (`python3 -m unittest app/src/test/python/test_dwin_display.py`): 39 tests, all pass.
Whole directory (`python3 -m unittest discover -s app/src/test/python`): 257 tests, OK, 8 skipped (not these).

| Group | Covers |
|---|---|
| Frames | The six frames of the phone run, byte for byte (handshake, direction, clear, string with background, icon, update); string without background; icon with background; rectangle and box corners; non-ASCII text; `take()` empties the buffer |
| Link | Config commands; small frames share one write; writes are 48 B, in order, frames may span writes; 5000 B through a draining 511 B ring with no drop; one query per refill (300 B through a 100 B ring = 5 queries); credit carried between flushes; waits for a full ring; gives up after `WRITE_TIMEOUT`; overflow returns `False`, logs, and clears |
| Replies | Reply whole, tail split across messages, one byte per message, arriving during the wait, partial kept for the next wait, other command's reply ignored, OK after another reply, timeout |
| Main menu | Stream is clean frames from clear to update; title and four captions; only the selected button is lit and framed; every rectangle and icon is on the screen; status text centered; size under 1500 B |
| Startup | Handshake, then portrait, then menu; no reply stops after the handshake; the timer fires once at 750 ms; a dropped write redraws once |

Main menu draw: 453 bytes, 0.07 ms to build on the PC (the phone will be slower; the real number is in the
`klippy.log` line below). At the MCU's 11.5 KB/s drain that is about 40 ms of ring time.

Offline check (no printer): `klippy.py -i x.gcode -o out.bin -d voxelab-aquila-gd32f103-dwin-kalico.dict`
with `[dwin_display]` in a harness copy of the Kalico tree, package in `klippy/extras/dwin_display/`. Exit 0,
no error in the log; the real loader found the package and resolved `dwin_write`, `dwin_query` and
`dwin_state` against the firmware's dictionary.

**PC test: ready, not run.** Kit in the session scratchpad (not kept): a copy of the harness from the minimal-module
PC test, with the package in `klippy/extras/dwin_display/`, `pcrun/printer.cfg` = `main.cfg` (the Aquila
config, serial `/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0`) plus an empty `[dwin_display]`, and
`run_reset.sh` / `run_klippy.sh`. Steps for Ken:

1. Printer USB on the PC. `run_reset.sh` (the MCU may still be configured from the phone), then `run_klippy.sh`.
2. On the screen: ProUI main menu: red title bar "Aquila", logo, Print lit with a white frame, Prepare, Control and
   Level unlit, status line blank, the dashboard icons at the bottom with no numbers.
3. `klippy.log` has `dwin_display: handshake ok` and `dwin_display: main_menu: N bytes, built in … ms, sent in … ms`.
4. Nothing in the log at error level.

**PC result (2026-12-06): pass.** Firmware `voxelab-aquila-gd32f103-dwin-kalico.bin` as built in
`firmware/output/`, config `main.cfg` plus an empty `[dwin_display]`, `55792f4`'s package in the Kalico harness.
`run_reset.sh` first (the MCU was still configured from the phone: `is_config=1`).

```
dwin_display: handshake ok
dwin_display: main_menu: 453 bytes, built in 0 ms, sent in 25 ms
```

- **On the screen (Ken):** correct: the main menu as listed in step 2 above, including the dashboard icons.
  No icon ID needed fixing.
- **Log:** 56 `Stats` lines, last `bytes_write=2694 bytes_read=11013 bytes_retransmit=0 bytes_invalid=0
  send_seq=225 receive_seq=225 retransmit_seq=0 srtt=0.003`. No `Traceback`, `Timer too close`,
  `Lost communication` or `Shutdown`. Idle run of about a minute, no gcode sent.

Carried forward:

- A drawing bug that raises anything but `command_error` inside the timer shuts klippy down. Harmless at
  startup; step B's 1 s timer runs during prints and should catch and log.
- Replies after the handshake (the direction `OK`) sit unread in the receive buffer. A few bytes; revisit if
  the screen ever sends more.

**Review of `55792f4` (2026-12-06), fixed in the next commit.** `/code-review high 50c5c95..55792f4`; no
printer test needed, the unit tests cover each fix.

- Status text wider than the screen got a negative x, and `_word` raised `OverflowError`, which shut klippy
  down. `centered_x` and the button caption now stop at 0, and `Screen.string` cuts text at the right edge
  (it needed all ten font widths, so `FONT_SIZE` now lists them).
- The startup timer catches any exception, logs it and stops drawing. Step B's timer needs the same.
- A dropped write can cut a frame short, now that frames span writes. The redraw is led by a bare TAIL
  that closes the cut frame, and repeats the whole draw, portrait frame included (portrait now shares the
  menu's flush, so a dropped portrait frame is redrawn too).
- `Link.wait_for_ok` became `Link.request(data, cmd)`: it listens only while it waits, so bytes between
  requests are dropped instead of kept, and it searches for the reply, skipping noise as Marlin does.
- Removed `ui.clear_main_area` (unused).
- The `main_menu: N bytes, built in … ms` line stays at INFO: it is the phone's build time at the GATE and
  fires once per klippy start. Step B logs its repeated redraws at debug, as the Transport section says.
- Left for step B: a `reactor.mutex()` around `Link.flush` once the 1 s timer makes a second caller.

### B. Live status (2026-12-06, Claude Sonnet 5.5)

Built: `state.py` (new), `screens.py` (main menu and print screen as pages, field-level `changes`), the 1 s timer
in `__init__.py`, `reactor.mutex()` around `Link.flush`; `addons_version` 13 → 14. Before it, `d793e2c` untracked
the five `__pycache__` files that `f413d9e` had committed, and added `app/src/main/klipper_dwin_display/.gitignore`.

Differences from the plan text:

- **One timer, not two.** The startup timer and the 1 s timer are the same callback `_tick`: the first call
  (at `STARTUP_DELAY`) does the handshake and portrait, and every call after that refreshes. So `Link.flush` still
  has one caller until step C; the mutex is in for the knob's callbacks.
- **Failure policy.** Any exception in a tick is logged with its traceback, the next tick redraws the whole page,
  and five failures in a row stop the screen. No handshake reply still stops it at once, as in step A.
  A page that stays incomplete after the resend (`overflow` again) also forces a whole redraw next tick.
- **Pages.** `MAIN` and `PRINT`, chosen by `print_stats.state` (`printing` or `paused` → `PRINT`; anything else,
  including `complete` and `cancelled`, → `MAIN`). No print-done screen. `screens.draw_page` is the whole-page
  draw (clear, static frame, dashboard frame, every value, update); `screens.changes(…, prev)` draws only fields
  whose snapshot value differs, and sends nothing when none does. A tick with no change sends no bytes and
  makes no round trip.
- **Status line** shows `display_status.message` (M117), so it is no longer blank; cleared when the message goes.
- **Not done, not in the plan's list:** ProUI's hot/cold icon swap on the hotend and bed, the blinking `- ? -`
  for unhomed axes (here a plain `- ? -`), the speed indicator, the runout blink.
- **Print screen** follows `drawPrintProcess`: title "Printing...", file name (cut at 30) at y 60, bar and
  percent, "Print Time" and "Remaining" labels with elapsed and remaining as `hh:mm`, Tune / Pause (Resume
  while paused) / Stop. Tune is drawn lit like ProUI's default, but nothing responds yet. Remaining is blank
  until progress is over 1%.
- **Logging.** A whole page logs at INFO (`dwin_display: main: N bytes, built in … ms, sent in … ms`, and
  `print:`); a one-second update logs the same line at DEBUG with `update` after the page name. Klippy only
  writes DEBUG lines when started with `-v`.

Unit tests (`python3 -m unittest app/src/test/python/test_dwin_display.py`): 83 tests, all pass (39 before).
Whole directory: 301 tests, OK, 8 skipped (not these).

| Group | Covers |
|---|---|
| State | Idle snapshot; rounding as drawn (whole degrees, fan and speed in percent, 2-decimal offset); `-0.0` shown as `0.0`; sensor noise below a degree gives equal snapshots; axes `None` unless homed; printing/paused/finished states; remaining time from elapsed and progress, blank at 1%; progress clamped to 0-100; message |
| Pages | Page choice; every dashboard value at its ProUI coordinates; values paint their background; no change draws no bytes; one changed field draws one frame; each field draws at its own place; status message set and cleared; print screen fields, buttons follow `paused`, pause redraws only that button; bar fill at 0%, 50%, 100%; `hh:mm` format; long name cut and centered; each whole page is clean from clear to update and on the screen; size under 1500 B (main) and 2000 B (print) |
| Timer | Handshake once; repeats every `TICK`; no change, no traffic; heating sends two string frames and the update (under 80 B); print start switches page and print end switches back; pause swaps the button; a drawing error is logged, retried, and given up on after `MAX_FAILURES`; a good tick clears the count; after an error the next tick redraws the whole page; dropped write and incomplete page redraw |
| Mutex | Every write is made holding it; released when the ring stays full |

**PC test: ready, not run.** Same kit as step A (harness copy in `klippy/extras/dwin_display/`, `run_reset.sh`
then `run_klippy.sh`), with klippy started `-v` so the update lines are logged. Steps for Ken:

1. Main menu as in step A, now with numbers: 0/0 temperatures, 100% speed and flow, 0% fan, 0.00 offset,
   `- ? -` for X, Y and Z until homed, and the Z offset reads -2.85 (the probe offset, Marlin's sign). Hotend and bed temperatures read the real ones.
2. Heat the bed and hotend from Mainsail: the actual and target numbers change, and nothing else flickers.
   Home: X, Y, Z show positions. `M220 S120`, `M221 S90`, `M106 S128`, `SET_GCODE_OFFSET Z_ADJUST=0.05`: speed,
   flow, fan (50%) update, and the offset goes from -2.85 to -2.80. `M117 Hello`: text on the status line; `M117` alone clears it.
3. Start a short print from Mainsail: the screen switches to "Printing..." with the file name, the bar and
   percent advance, elapsed counts up, remaining appears after 1%. Pause from Mainsail: the middle button reads
   Resume. Resume, then let it finish (or cancel): back to the main menu.
4. `klippy.log`: `dwin_display: main: N bytes …` and `print: N bytes …` at INFO; `update` lines at DEBUG with
   bytes per tick, idle and printing. No `Traceback`, `Timer too close`, `Lost communication`.

Carried forward from A, now done: the catch-all in the timer, the mutex around `Link.flush`, repeated redraws
at debug. Still open: replies after the handshake sit unread in the receive buffer (a few bytes).

### B2. Z shown as Marlin shows it (2026-12-06, Claude Sonnet 5.5)

Ken asked whether the Z height matches Marlin's. It did not, so `state.py` changed:

- **Position.** Marlin's build has `SHOW_REAL_POS` (`Configuration.h` L3664): the dashboard shows
  `planner.get_axis_position_mm`, the stepper position in machine coordinates, so no workspace offset is in it.
  Step B showed `gcode_move.gcode_position`, which has `SET_GCODE_OFFSET` applied. Now X/Y/Z come from
  `motion_report.live_position` (loaded by `stepper.py` in both engines).
  Seen in the step B PC run (cold file, `SET_GCODE_OFFSET Z=10`), on the live klippy:

  | Object | Z |
  |---|---|
  | `toolhead.position` | 10.44 |
  | `gcode_move.gcode_position` | 0.44 |
  | `gcode_move.homing_origin` | 10.0 |

- **Probe offset in the position.** Already there in both: Marlin sets Z to the trigger height on homing
  (`set_axis_is_at_home`), and `dockable_probe` sets the Z endstop position to `z_offset` (2.85), so Z0 is the
  nozzle on the bed. Nothing is added on the screen.
- **"Z offset" field.** Marlin's is `probe.offset.z` (`BABY_Z_VAR`, `dwin.cpp` L171), -2.85 here, and it moves
  with the babystep. Now `homing_origin.z - probe z_offset`, with `probe.get_offsets()[2]` (both engines;
  `dockable_probe` registers a `PrinterProbe` as `probe`). Klipper's `z_offset` is Marlin's with the opposite
  sign. **Not confirmed:** that a babystep up moves this number the same way as Marlin's. Check in step C1/C
  with a real babystep.
- Unit tests: 85 (was 83): position taken from the toolhead and not the gcode position; offset is the probe
  offset with Marlin's sign and moves with the babystep.

### B3. Review fixes (2026-12-06, Claude Opus 5.5)

`/code-review high d793e2c..b1aa349`, four finder angles (correctness, simplicity, robustness, Marlin parity
against `proui/dwin.cpp`). Ten findings; Ken's calls on the four that were choices, the rest fixed as found.

- **Position (reverses B2).** B2's reasoning was backwards: its own table shows `toolhead.position` (10.44)
  includes `homing_origin` (10.0), and Marlin's `SHOW_REAL_POS` (`planner.get_axis_position_mm`, the stepper
  count) leaves the babystep out, since `Stepper::do_babystep` does not change `count_position`. Marlin's
  `Configuration_adv.h` describes babystepping as moving the axes "without changing the current position
  values" (quoted from memory, not checked in the source), so this is design, not a Marlin bug. Ken
  (2026-12-06): leave the babystep out, as Marlin does. Now X/Y/Z are `motion_report.live_position` minus
  `gcode_move.homing_origin` per axis; mesh compensation stays in, as in Marlin's stepper position. Klipper
  itself is split: its `display.cfg` status screen draws `toolhead.position`, its `menu.cfg` uses
  `gcode_position`.
- **Print Time includes heat-up** (Ken). `elapsed_min` is now `print_stats.total_duration`, which Marlin's
  `print_job_timer` matches from print start. Unlike Marlin it also counts time paused: `print_stats` does not
  report pause time on its own (only inside `print_duration`, together with `init_duration`). Remaining time
  still extrapolates from `print_duration`, since heat-up makes no progress.
- **Fan stays 0-100** (Ken), where ProUI draws `fans[0].speed` 0-255 with no unit. A comment in `state.py`
  marks it as a choice.
- **Mutex removed** (Ken): one caller until step C, so it is a speculative abstraction. Step C adds it back.
  `MutexTests` (2 tests) and the fake mutex went with it.
- **Temperatures round half up**, as ProUI's `wholeDegHotend` (`+ 0.5`, truncate); Python's `round()` rounded
  half to even (200.5 showed 200).
- **A dropped write in an update redraws the whole page**, led by the bare TAIL, instead of resending the
  delta. Until that TAIL the screen reads the next frames' bytes as the cut frame's parameters, which can draw
  anywhere; the delta only repaints its own fields, so the damage stayed until a page change.
- **Portrait goes with every whole page** (`DwinDisplay._draw_whole`), not just the first flush. Before, a first
  page lost twice in a row left the screen in its default orientation until klippy restarted. About 9 bytes
  per whole page.
- **No handshake reply is retried** under the same `MAX_FAILURES` count as drawing errors (raised as
  `command_error` from `_greet`), instead of stopping the screen at once. Log lines now read
  `dwin_display: failed, will try again` / `failed N times, screen stopped`.
- **Klippy shutdown** (`printer.is_shutdown()`, both engines): the snapshot is not `printing`, so the screen
  leaves the print page (a shutdown leaves `print_stats` paused, which drew Resume), and the status line reads
  `Shut down - FIRMWARE_RESTART`. Temperatures stay at their last reading: heaters stop reporting in shutdown.
  `dwin_write` and `dwin_query` are `HF_IN_SHUTDOWN` in `firmware/kalico-dwin/src/stm32/dwin_uart.c`, so the
  draw should still reach the screen. **Not confirmed on the printer.**
- The `state.py` comment that named `gcode_move.position` as offset-free is gone with the position rewrite.

Unit tests: 86 (was 85; +5 new, -2 mutex, the rest changed): position leaves out the babystep (X and Z, mesh
kept); half degrees round up; Print Time counts heat-up and remaining does not; shutdown leaves the print screen
and shows the message; no reply retried then given up; a late reply brings the screen up; a dropped update
redraws the whole page with portrait; page switches start with portrait. Whole directory: 304 tests, OK,
8 skipped.

PC test, in addition to step B's:

1. Home, then `SET_GCODE_OFFSET Z_ADJUST=0.05 MOVE=1`: the Z field does not change (the nozzle rises 0.05, the
   babystep, which the field leaves out); the Z offset field goes from -2.85 to -2.80. Without `MOVE=1` the toolhead stays put and the Z field drops by the offset (10.44 to 10.39), by
   design: the gcode Z follows the offset, so the field shows where the nozzle now is in it.
2. Start a print with a heat-up: Print Time counts from the start, not from the first extrusion.
3. During a print, `M112`: the screen goes to the main menu with `Shut down - FIRMWARE_RESTART` on the status
   line. `FIRMWARE_RESTART`: the handshake and the main menu come back.

PC test results (Ken and Claude Sonnet 5.5, 2026-12-06):

- Step 1 first ran without `MOVE=1`: the Z field went 10.44 to 10.39, which is the design above, not a bug.
  The step now says `MOVE=1`.
- **Position flashed (0, 0, 0)** on a move after a long idle: X 0, Y 0, and Z -0.05 with a 0.05 offset, for
  one reading. A sampler of the status objects caught `motion_report.live_position` = (0, 0, 0) for one
  0.25 s reading while `toolhead.position` stayed correct (114.709, 88.627, 10.44). Cause, from Klipper's
  `klippy/extras/motion_report.py` (`get_status`): `get_trapq_position` finds no move at the current print
  time once a move is queued after more than 30 s idle (the old history is dropped, the new move has not
  started), and the status then reports its (0, 0, 0) default.
  Fix (Claude Opus 5.5, 2026-12-06): `state.py` reads `toolhead.position` when `live_position` is exactly
  (0, 0, 0) in X/Y/Z. The commanded position can run ahead of the nozzle by the queued move for that reading;
  a true (0, 0, 0) shows the same either way. One unit test: a zero reading gives the same X/Y/Z as the real
  one. Unit tests: 87 in `test_dwin_display.py`; whole directory 305, OK, 8 skipped.
- Only Z's flash was seen on the screen (Ken, first run, without the fix); X and Y were not noticed. Both are
  built by the same line, so X and Y drew 0 in the same update, but that is from the code and the sampler, not
  from the screen. The reading lasts 0.25 s against the 1 s tick.
- With the fix (Klippy restarted on `42a5c5b`'s `state.py`): after 40 s idle, `Z_ADJUST=0.05 MOVE=1` showed Z
  9.95 for a moment, no zeros, then 10.00 and Z offset -2.80; `Z_ADJUST=-0.05 MOVE=1` showed no flash, Z 10.00,
  offset -2.85. Sampler, same run: `live_position` still reads (0, 0, 0) for one 0.25 s reading at +0.25 s, so
  Klippy's reading is unchanged; only the screen is covered.
  | t after send | live Z | toolhead Z | homing_origin Z |
  |---|---|---|---|
  | -1.00 s | 10.000 | 10.000 | 0.00 |
  | +0.00 s | 10.000 | 10.050 | 0.05 |
  | +0.25 s | (0, 0, 0) | 10.050 | 0.05 |
  | +0.50 s | 10.050 | 10.050 | 0.05 |
  The 9.95: the origin moves at once and `live_position` follows the nozzle later, so live minus origin is
  10.00 - 0.05 until the nozzle arrives. Not fixed (`open-issues.md`).
- Step 2, `mixed.gcode` (3 layers of the chainring file and two 90 s dwells), run twice:
  - Run 1 was paused by `PAUSE` at `total_duration` 111 s, `print_duration` 79 s, file position 44952. Print Time
    read 00:00 for the first minute and counted from the print start through homing and the purge, not from
    the first extrusion. 00:10 at `total_duration` 655 s, 00:11 a minute later: it counts paused time. Middle
    button read Resume, selection highlight on Tune (left, the start position). After 11 min paused `RESUME`
    failed: `print_stats` state `error`, message `Must home axis first: 92.607 91.752 10.200 [59.308]`,
    `toolhead.homed_axes` empty, `idle_timeout` state `Idle`. The config has no `[idle_timeout]` section, so
    Klipper's 600 s default turned the motors off and cleared homing. The screen went to the main menu.
  - Run 2, no pause: print page with `mixed.gcode`, Print Time counting from the start, Z offset field 7.15
    (the file's `SET_GCODE_OFFSET Z=10`), bar and percent advancing, no zero flashes on X, Y or Z (Ken: all
    correct). `total_duration` 20 s with `print_duration` 0 at the first poll, 40 s with 11 s once extruding.
  - **Not tested:** the middle button back to Pause after a resume, and Print Time after a resume. Both need a
    pause shorter than 600 s.
- Step 3: `M112` at `total_duration` 241 s, file position 70678, inside the first dwell. Klippy: `webhooks`
  state `shutdown`, `print_stats` state `paused`. Log: `dwin_display: main: 718 bytes, built in 0 ms, sent in
  40 ms` after the shutdown line. Screen (Ken): main menu with `Shut down - FIRMWARE_RESTART`, off the print
  page. This confirms the line in B3's list that said **Not confirmed on the printer**, for an `M112` during a
  dwell; an `M112` mid-move was not tried.
- `FIRMWARE_RESTART` after that: `webhooks` `startup` at 1 s and `ready` at 2 s; log `handshake ok` then `main:
  675 bytes, built in 0 ms, sent in 39 ms`. Screen (Ken): main menu, status line clear, `- ? -` for X/Y/Z (homing
  lost), Z offset -2.85, real temperatures. No `Traceback`, `Timer too close` or `Lost communication` in the
  log.
- The PC kit is in the session scratchpad (`pc/gcode.py` sends G-code to Klippy; `pc/pcrun/gcodes/mixed.gcode`
  is a 6.5 min test print).

### C1. Knob and beeper on the printer (2026-12-07, Claude Sonnet 5.5)

PC harness rebuilt (the old one was in a cleared scratchpad): a copy of `app/src/main/kalico/klippy` patched as in
`aquila-plan.md` §4, a venv, `c_helper.so` compiled by hand, `mcu_reset.py` run before each klippy start that follows
one with a different config. Printer on the PC's USB; firmware `v2026.11.00-0-g488b45d-dirty-20261206_194249-f7d0281e70af`.
Config: `kinematics: none`, three `[gcode_button]` sections on the encoder pins logging each transition, then
`[output_pin]` on PB13.
- **Click `PB14`:** reads high at rest with `^` (pull-up), low while pressed. Config `^!PB14`. A normal press was
  200 ms with no bounce.
- **Encoder `PB15` (EN1), `PB12` (EN2):** both high at rest with `^`. One detent is one full quadrature cycle,
  4 edges, and the knob rests at (1, 1) between detents. Ten detents in one go gave exactly 10 cycles. So
  `encoder_steps_per_detent: 4`.
- **Direction:** clockwise: EN1 falls first, then EN2, EN1 rises, EN2 rises. Counter-clockwise: EN2 leads. Not yet
  checked which order Klipper's `register_rotary_encoder` calls clockwise for `^PB15, ^PB12`; step C's tests and
  the PC walk-through settle it, and the pins swap if it is backwards.
- One stray EN2 blip (low for 0.5 s, then back to rest, no EN1 change) during a counter-clockwise turn at 268.3 s. It
  returned to the resting state, so the step counter takes it as no step.
- **Beeper `PB13`: active buzzer.** Driven high for 0.5 s as a plain `[output_pin]`, Ken heard one long steady
  beep. On/off is enough: no PWM, no tone. Use `digital_out` with `beeper_pin: PB13`, and drop the PWM wording in
  "Knob and beeper" above.
- Not tested: whether the encoder pins need the `^` pull-up (the board may have external ones). Keeping `^` costs
  nothing.
- Harness gotcha: failed klippy starts stay alive and hold the serial port, so kill them before the next start
  (anchor the `pgrep` pattern so it can't match the shell running it).

## Scope worksheet (Ken, 2026-12-07)

The menus the first build includes were chosen in a worksheet, `https://claude.ai/artifact/PJcTp9oEAn5V5Z1heVEuTH`
(every ProUI menu of Ken's Marlin build, with source line, config flag and a Klipper-equivalent note). It keeps its
ticks in the artifact's database, with a porting status per item (not started, in progress, passed on PC, passed
on printer) and a note for a commit or result. **It is the living progress record: after each step, set the status
of the items that step finished** (documents `items/<item id>` with `status` = `doing`, `pc` or `printer`, and
`note`; read them with `db_list` on the `items` collection; an item with no document is at the plan's default tick
and not started). Ken's selection is the plan's own list minus the two preheat items, 41 items:

- Main menu: title bar and logo, Print, Prepare; Control and Level as stubs
- Dashboard: hotend and bed temp and target, speed %, flow %, fan, Z offset, X/Y/Z, status line
- Print: file list, confirm-to-print popup
- Print process: header, progress bar and percent, elapsed, remaining, Tune, Pause/Resume, Stop (with confirm popup)
- Tune: speed, flow, hotend temp, bed temp, fan, babystep Z
- Prepare: Homing > Auto Home, Move Axis (X, Y, Z, E), Disable Steppers, Z Probe Wizard > Babystep Probe Z, Cooldown

Everything else in ProUI is out of the first build. Ken's worksheet note: of the missing features, the **tramming
wizard** is the most missed. Not now.

## Later (Ken, 2026-12-06)

- **Bed tramming wizard** (Ken, 2026-12-07; the feature he misses most). ProUI's Prepare > Bed Tramming (Tramming
  Wizard, Manual Tramming, the four corners and Center) has no Klipper twin. Start from `SCREWS_TILT_CALCULATE` or
  `BED_SCREWS_ADJUST` with a guided screen; the Aquila's probe is magnetic and docks, so the macro has to attach it.

- **Faster refresh, if the bandwidth is there.** The status tick is 1 s (`TICK`) and the screen link runs at
  115200 baud (`baud:` option, about 11.5 KB/s). Once step B's bytes per tick are measured idle and while
  printing, test higher screen baud rates (the DWIN firmware's supported rates, the MCU's USART3, and a shorter
  `TICK`) and keep the fastest that draws cleanly. The measured update sizes (28 to 71 B) say a faster tick fits
  easily at today's rate; the open question is whether a menu redraw feels better at a higher baud rate.
