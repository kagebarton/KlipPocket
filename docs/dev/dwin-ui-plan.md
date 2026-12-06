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
2. **Preheat presets** come from the Marlin config: PLA 210/60, ABS 240/75 (`Configuration.h` `PREHEAT_1/2`).
   They become config options with these defaults.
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
extrude_factor, homing_origin Z = babystep, gcode_position), `toolhead` (homed_axes), and `virtual_sdcard`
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
- Beeper through `mcu.setup_pin("pwm", …)`: a short click on each press. Whether it's an active buzzer (on/off
  is enough) or passive (needs a tone: a PWM cycle time around 1/2 kHz) is found on the printer. PB13 is TIM1_CH1N,
  which hardware PWM can't drive, so it's software PWM.

### Screens in scope (ProUI reference in `proui/dwin.cpp`)

| Screen | ProUI source | Contents |
|---|---|---|
| Main menu | `drawMainMenu`, `ICON_Print` … `ICON_Level` (L337-) | Title "Aquila", `ICON_LOGO` at 71,52, four buttons, dashboard |
| Dashboard | `dwinDrawDashboard` (L1122) | Hotend and bed temp/target, speed %, flow %, fan %, Z offset, X/Y/Z, status line |
| File list | `drawPrintFileMenu` (L1082) | Files from `virtual_sdcard`, scrolling; select → confirm → print |
| Print process | `drawPrintProcess` (L620) | File name header, progress bar and %, elapsed/remaining, Tune / Pause-Resume / Stop |
| Tune | `drawTuneMenu` (L3745) | Speed %, flow %, hotend and bed target, fan, babystep Z |
| Prepare | `drawPrepareMenu` (L3382) | Auto home, Move, Disable steppers, Preheat PLA / ABS, Cooldown, Z offset |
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
