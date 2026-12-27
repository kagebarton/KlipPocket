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
   2×2 grid. (From step G, Control opens a menu: "Control menu" under "Code changes", 2026-12-21.)
2. **No preheat presets in the first build** (Ken, 2026-12-07, from the worksheet below). Cooldown stays. Temperatures
   are set from Tune during a print, and from Mainsail before one. The earlier plan (PLA 210/60, ABS 240/75 as config
   options) is dropped, and so is the Prepare > Preheat Hotend entry, which would open an empty submenu.
3. **Editing a value** works as in ProUI: click to edit, turn to change, click to apply. Axis moves are sent once,
   on the click that applies them, not live while turning. Live moves fill the gcode queue while the knob turns.
4. **Remaining time** is `elapsed × (1 − p) / p`, where `p` is `display_status.progress` (M73 if the slicer sends
   it, otherwise the file position). Blank until `p` > 1%.
5. **Stop asks first:** a confirm popup, as ProUI's `popupPauseOrStop`. Pause and resume don't ask.
6. **Klippy shutdown and errors** are out of scope. The screen keeps its last frame. (Replaced by the shutdown
   page in step J, 2026-12-21.)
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
| `menu.py` | Menu model: items, cursor, scroll, edit mode, back, popups, encoder rate. Pure logic, no I/O. | ~250 |
| `actions.py` | Effects to G-code scripts; a one-at-a-time runner on `reactor.register_callback` (step C, "Menu model") | ~100 |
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
`voxelab-aquila-kalico.cfg`), `G28`, relative moves inside `SAVE_GCODE_STATE`/`RESTORE_GCODE_STATE` (refused with
a message until the axis is homed; see "Menu model" below, which supersedes this paragraph where they differ), `M84`, `M104`/`M140`, `M106`/`M107` (the part fan is `[fan]`, so not `SET_FAN_SPEED`), `M220`/`M221`,
`SET_GCODE_OFFSET Z_ADJUST=… MOVE=1` for babystep.

### Knob and beeper

Config, with the pin modifiers measured in step C1 and the encoder order from "Menu model" (EN2 first):

```
[dwin_display]
encoder_pins: ^PB12, ^PB15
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

### Menu model (step C; Claude Opus 5.5, 2026-12-07)

The design for step C, decided so that execution needs no design calls. ProUI references are to
`~/projects/Marlin/Marlin/src/lcd/dwin/proui/` (`menus.cpp`, `dwin.cpp`, `dwin_popup.cpp`/`.h`, `dwinui.h`) and
`../common/encoder.cpp`. Where this section and an earlier paragraph of "Code changes" differ, this section holds.

#### 1. Who owns the UI state, and the page model

- **`menu.Ui` owns all UI state**, one instance held by `DwinDisplay`: the base page (`MAIN` or `PRINT`), the
  selected button on it, a stack of open menus and popups, the open edit (at most one), a status-line notice, and
  the Move menu's E counter. Pure logic: no printer, no screen, no reactor. Its two inputs return at most one
  *effect* (see 4), which `DwinDisplay` hands to `actions`.
- **The base page still comes from the snapshot**: `screens.base_page(snap)` is today's `page_for` renamed
  (`printing` → `PRINT`, else `MAIN`). The page drawn is `screens.page_for(ui)`: the name of the top of the stack
  (`files`, `prepare`, `move`, `tune`, `confirm_print`, `confirm_stop`), or the base page when the stack is empty.
  A change of that name is a whole-page draw, as a page change is today.
- **A print starting or ending resets the UI**: when `base_page(snap)` differs from the base `Ui` holds,
  `DwinDisplay._redraw` calls `ui.reset(base)` and `actions.clear()` before drawing. `reset` empties the stack,
  drops an unapplied edit, closes popups, clears the notice and selects button 0. `actions.clear()` drops queued
  scripts that have not started. Why: Prepare and Move send `G28`, `M84` and moves, which must not be one click
  away (or still queued) once a print runs; Tune means nothing after it ends. ProUI does the same (`gotoMainMenu`
  at print end, `gotoPrintProcess` at start). A klippy shutdown leaves `printing` false, so it lands here too.
  Pausing and resuming do not change the base page: Tune and the Stop popup stay open.
- **The button selection survives menus**: Back from Prepare returns to the main menu with Prepare still selected
  (ProUI keeps `select_page`). Only `reset` sets it to 0, so the print page opens on Tune, as ProUI and step B.
- **Input acts on what the screen shows**: `Ui.turn` and `Ui.click` take the last drawn snapshot
  (`DwinDisplay._snap`), not a fresh read.
- **Input is ignored** before the handshake, after the screen is given up on (`MAX_FAILURES`), before the first
  page is drawn, and while `printer.is_shutdown()` (no action can work there, and the status line must keep its
  `FIRMWARE_RESTART` text). No beep then either.

#### 2. Redraw: one path for the knob and the tick

- **One method draws, under one mutex.** `DwinDisplay._redraw(eventtime)` does what `_tick` does today (greet if
  needed, read, draw whole or changes, the catch-all and the failure count), inside `with self._mutex:` where
  `self._mutex = reactor.mutex()`. The tick calls it every `TICK`; each knob callback calls it right after
  updating `Ui`, so input draws at once. A callback that waits on the mutex while a tick flushes draws whatever
  is left to draw when it gets the mutex, often nothing: queued detents coalesce on their own.
- **The diff covers the UI too.** `screens.view(page, snap, ui)` returns the snapshot plus what `Ui` puts on
  screen: `button`, `rows` (one tuple per visible menu row: icon, caption, has-submenu, value text, editing),
  `cursor` (visible row of the selection, or `None`), `popup_yes`, and `message` (the notice when one applies,
  else the snapshot's). `draw_page(screen, page, view)` and `changes(screen, page, view, prev)` take views where
  they took snapshots; `DwinDisplay` keeps `_view` (last drawn, the diff baseline) and `_snap` (last read, for
  input). So a cursor move, a scroll, an edit value and a Mainsail temperature change are all the same field-level
  update, and a tick during an edit redraws only what changed.
- **What a change draws:**

  | Change | Drawn |
  |---|---|
  | `cursor` | Old cursor box in the background color, new one in white (ProUI `eraseMenuCursor`/`drawMenuCursor`) |
  | A row's icon, caption or has-submenu (a scroll changes them all) | Row erased (cursor column and rules kept), then icon, caption, value, "more" icon |
  | A row's value text or editing flag | Value cells only, on grey while editing |
  | `button` | The old and the new button (main or print page) |
  | `popup_yes` | The four highlight rectangles |
  | `message` | Status line |

  A scroll redraws the six rows instead of ProUI's `dwinFrameAreaMove` (`menus.cpp` L364): about 500 bytes, no new
  primitive. If the PC walk-through shows it as slow, frame-area-move is a later change.
- **The dashboard keeps updating under menus and popups**, as in ProUI (`dwinUpdate` updates it whatever the
  screen). Every page includes the dashboard frame, and no menu or popup covers y ≥ `STATUS_Y`.
- **The status line** shows the notice while one is set and the snapshot's message has not changed since it was
  set (`Ui.set_notice(text, under=message)`). Any knob input clears it. So a new M117, or the shutdown message,
  replaces a notice, and a notice never hides one.

#### 3. `menu.py`

**Items.** One class, `Item(kind, caption, icon, **fields)`, with `kind` one of:

| Kind | Fields | Click |
|---|---|---|
| `BACK` | none | Pop the stack |
| `SUBMENU` | `target`: menu name | Push `build(target)` |
| `ACTION` | `effect`: effect name, `arg` (optional) | Return the effect |
| `VALUE` | `key`, `effect`, `decimals`, `lo`/`hi` or `span`, `accel`, `live`, `relative`, `guard` | Open an edit (below) |

Every menu's first item is `BACK` (ProUI `BACK_ITEM`); it scrolls off like any other row.

**`Menu(name, title, items)`** holds `selected` and `top`. `ROWS = 6` (ProUI `TROWS = (STATUS_Y - TITLE_HEIGHT) /
MLINE`, Back included). `move(n)` changes `selected` by `n` clamped to the items, no wrap (ProUI `onScroll` with
`LIMIT`), then brings it into view: `top = selected` if above, `top = selected - ROWS + 1` if below.

**`Popup(name, text)`** holds `yes`, which starts `False`: both popups open on Cancel, as ProUI's `gotoPopup`.

**`Ui(build)`**, where `build(name)` returns a `Menu` (`DwinDisplay` supplies it; it reads the file list for
`files`, so `Ui` does no I/O and tests pass a fake). Methods: `reset(base)`, `turn(direction, eventtime, snap)`
with direction +1 (clockwise) or -1, `click(snap)`, `set_notice(text, under)`, and read-only `top`, `editing`.

**Turn**, by what is on top:

- Base page: move the button selection one per detent, clamped (main 0-3, print 0-2; ProUI `select_page.inc`).
- Menu, no edit: `menu.move(direction)`. One row per detent, never accelerated.
- Edit: `value += direction × multiplier`, clamped to the edit's range. Live items return their effect at once.
- Popup: clockwise selects Cancel (`yes = False`), counter-clockwise selects the confirm button; ProUI
  `hmiPopup`, where `change = state != CW`.

**Click**, by what is on top:

| On | Click |
|---|---|
| Main page | Print → push `files`; Prepare → push `prepare`; Control, Level → notice "Not available yet" |
| Print page | Tune → push `tune`; Pause → effect `pause`, or `resume` while `snap["paused"]` (no confirm, Assumption 5); Stop → push popup `confirm_stop` |
| Menu item | By kind, as the table above |
| Edit | Close it; for a non-live item return its effect if the value differs from the value it opened with |
| `confirm_stop` | Yes → effect `cancel`; either way pop the popup |
| `confirm_print` | Yes → effect `print` with the file path and empty the stack (ProUI `gotoMainMenu` then print); No → pop back to the file list, selection kept |

**Edits** (ProUI `setOnClick`/`hmiGet`). Values are scaled integers, `round(value × 10**decimals)`, and one detent
is one unit of the last decimal, so 0.1 mm steps never drift. The edit opens with `snap[key]` (the E counter for
`e`), clamped to its range as ProUI's `constrain`; its range is `lo..hi`, or `start ± span` for `span` items.
Effects carry display units: the new value, or for `relative` and `live` items the change (new − old, as a float).
There is no cancel gesture: the knob has only a click. An edit ends by its click or by `reset`.

**Guards** are checked on the click that would open the edit; refused, the edit does not open and the notice is
set. `homed:<axis>`: `snap[axis] is None` → "Home axes first". `extrude`: `not snap["can_extrude"]` → "Hotend too
cold" (ProUI `MSG_HOTEND_TOO_COLD`). Klipper refuses again at run time if things changed (idle timeout clearing
homing, the hotend cooling) and that error reaches the status line (see 4), so no second check here.

**Encoder rate** (`Rate`, used only by edits of `accel` items). ProUI (`projects/Marlin`, `KT-Oct-2026`)
multiplies by 5, 10 or 100 above 40, 70 or 110 detents a second (`Configuration_adv.h` L1593-1595,
`lcd/dwin/common/encoder.cpp` L95-118). It reads the pins only from its main loop and not for 10 ms after a detent
(`ENCODER_WAIT_MS`, `encoder.h` L48-60), and takes the rate as the detents of one read over the time since the
previous read. Here a gap is unreliable: detents batched into one `buttons_state` message share one receive
time, and a USB stall on the phone bunches them. So `Rate` counts the detents in the last `RATE_WINDOW = 0.15` s
in the same direction, this one included: ≥ 12 → ×1000, ≥ 9 → ×200, ≥ 6 → ×50, ≥ 4 → ×10, ≥ 3 → ×5, else ×1. A
change of direction starts the count again. It starts lower than ProUI (×5 from about 20 detents a second, not 40)
and climbs past its ×100 (Ken, 2026-12-13, "ladder G"). Earlier builds: 8/14/22 detents in 0.2 s for ×5/×10/×100,
then 4/8/11 in 0.1 s for ×10/×200/×1000 ("option 2"). See "Encoder rate on fast spins" and "Encoder ladder G" in
the C2 PC results.

**The menus** (built in `screens.py`; captions from `language_en.h`, icons from `common/dwin_set.h`; a new icon
ID goes in `ui.py` beside the others):

| Menu | Title | Items (icon) |
|---|---|---|
| `files` | SD Card Print | Back (13), then one `ACTION` `print` per file (14) |
| `prepare` | Prepare | Back, Auto Home (29, `home`), Move Axis (27, submenu `move`), Disable Steppers (28, `motors_off`), Babystep Probe Z (12, value), Cooldown (33, `cooldown`) |
| `move` | Move Axis | Back, Move X (35), Move Y (36), Move Z (37), Move Extruder (38) |
| `tune` | Tune | Back, Speed (11), Flow (`ui.ICON_FLOW`), Hotend Temp (`ui.ICON_HOTEND_TEMP`), Bed Temp (`ui.ICON_BED_TEMP`), Fan Speed (48), Babystep Probe Z (12) |

Prepare is flat: ProUI nests Auto Home in Homing and the babystep in Z Probe Wizard, but each of those submenus
would hold one item here, a click that chooses nothing. The worksheet items are reached either way. Tune has seven
rows, so it scrolls. The file list is `virtual_sdcard.get_file_list(check_subdirs=True)` (both engines), in its
order (case-folded path; ProUI sorts too), read once when `files` opens; a file uploaded while it is open shows the
next time. A row shows the path without its extension, cut at 24 characters (ProUI `MENU_CHAR_LIMIT`; no
scrolling names). No files: Back only.

**Value items:**

| Item | `key` | Range | Step | Accel | Effect |
|---|---|---|---|---|---|
| Speed | `speed` | 10-999 % (ProUI `SPEED_EDIT_MIN/MAX`) | 1 | yes | `speed` |
| Flow | `flow` | 10-999 % (`FLOW_EDIT_MIN/MAX`) | 1 | yes | `flow` |
| Hotend Temp | `hotend_target` | 0 to `max_temp` − 15 (285) | 1 | yes | `hotend` |
| Bed Temp | `bed_target` | 0 to `max_temp` − 10 (110) | 1 | yes | `bed` |
| Fan Speed | `fan` | 0-100 % (B3: percent, not ProUI's 0-255) | 1 | yes | `fan` |
| Babystep Probe Z | `z_offset` | start ± 1.00 mm | 0.01 | no | `babystep`, live; guard `homed:z` |
| Move X, Y, Z | `x`, `y`, `z` | `axis_minimum` to `axis_maximum` of that axis | 0.1 | yes | `move_x` …, relative; guard `homed:<axis>` |
| Move Extruder | `e` | start ± `max_e_dist` (100) | 0.1 | yes | `move_e`, relative; guard `extrude` |

Reasons, where they are not ProUI's own values:

- **Temperature tops.** ProUI's `MAX_ETEMP` is `HEATER_0_MAXTEMP − HOTEND_OVERSHOOT` (315 − 15), and the bed's
  `BED_MAXTEMP − BED_OVERSHOOT`. Klipper's `max_temp` is Marlin's `MAXTEMP` (the shutdown limit), so the same margins
  apply: a target at `max_temp` shuts down on its first overshoot. Read from the heater objects at ready
  (`heaters.lookup_heater(name).max_temp`, both engines), not hard-coded.
- **Babystep is live and never accelerated.** Live, as ProUI's `liveZOffset`: it is tuned by watching the first
  layer, and Assumption 3's "apply on click" is about axis moves. Never accelerated: a burst read as fast would
  move the nozzle 1 mm into a print in one detent. The range is relative to the edit's start (any offset the file
  set, like `mixed.gcode`'s Z=10, stays inside it) and bounds one edit to 1 mm. ProUI's range is ±20 mm.
- **Moves are relative.** The edit opens on the dashboard's position (live minus `homing_origin`) and sends the
  change. A relative move goes exactly that far whatever the G92 or gcode offsets, which an absolute G1 in gcode
  coordinates would not. Klipper refuses a move past the limits (`Move out of range`), which reaches the status
  line; the edit range only keeps the number sane.
- **E counter.** Opening Move sets it to 0.0 (ProUI sends `G92 E0` on entry; here it is a counter, no G-code). After
  an applied E move it holds the new value. Its range is per edit because Klipper's limit (`max_extrude_only_distance`,
  read as `extruder.max_e_dist`, both engines) is per move.
- An item whose value is `None` (an axis not homed) shows `---`.

#### 4. Actions (`actions.py`)

**Scripts**, one per effect. The Move effects run inside a saved gcode state, so a print file's G90/G91, M82/M83
and feed rate are back as they were afterwards, which a bare trailing `G90` would not do (it would also force
absolute mode on a host that had set relative). `RESTORE_GCODE_STATE` without `MOVE=1` does not move, and keeps the
E position continuous.

| Effect | Script |
|---|---|
| `print` path | `SDCARD_PRINT_FILE FILENAME="<path>"` |
| `pause`, `resume`, `cancel` | `PAUSE`, `RESUME`, `CANCEL_PRINT` (the config's macros) |
| `home` | `G28` |
| `motors_off` | `M84` |
| `cooldown` | `TURN_OFF_HEATERS` (Marlin's `cooldown()` turns off heaters, not the fan) |
| `speed` v, `flow` v | `M220 S<v>`, `M221 S<v>` |
| `hotend` v, `bed` v | `M104 S<v>`, `M140 S<v>` |
| `fan` v | `M106 S<round(v × 255 / 100)>`; `M107` at 0 |
| `move_x` d (y, z, e) | `SAVE_GCODE_STATE NAME=dwin_move` / `G91` / `G1 X<d:.1f> F<feed>` / `RESTORE_GCODE_STATE NAME=dwin_move` |
| `babystep` d | `SET_GCODE_OFFSET Z_ADJUST=<d:.2f> MOVE=1` |

Feeds are ProUI's `MANUAL_FEEDRATE` (`Configuration_adv.h` L1581): X and Y 3600, Z 600, E 120 mm/min. Klipper
caps Z at `max_z_velocity` (18 mm/s) anyway.

A file path containing `"`, `\`, `;`, `#`, `*` or a character below 0x20 is refused with the notice "File name not
supported" and nothing runs: Klipper strips `;` comments and parses parameters with `shlex` (`#` comments, `\`
escapes), and a newline would start a second command.

**Runner.** `Actions(printer, notify)`. `run(effect)` appends a job and, if no dispatch is pending, registers one
with `reactor.register_callback`; the dispatch runs the jobs in order, one at a time, through `gcode.run_script`,
as Klipper's own menu does (`display/menu.py` `queue_gcode`/`dispatch_gcode`). So a long `G28` never runs inside
the encoder callback or the draw, and blocks neither. `run_script` takes the gcode mutex, so a Tune change during
a print slots in between file lines (`virtual_sdcard` yields to it).

- **Babystep merging:** a `babystep` effect whose predecessor in the queue is a `babystep` that has not started
  adds to it. Three fast detents become one `Z_ADJUST=0.03`.
- **Errors:** `printer.command_error` → `notify(first line of the message)` and an INFO log line with the script;
  Klipper's refusals (`Must home axis first`, `Extrude below minimum temp`, `Move out of range`, `SD busy`) are
  this case. Any other exception → `logging.exception` and `notify("Error, see klippy.log")`. Neither stops the
  runner. `DwinDisplay._notify(text)` calls `ui.set_notice(text, under=self._snap["message"])`, and the next tick
  draws it (within a second, no extra draw path).
- `clear()` drops the jobs that have not started (see 1).

#### 5. Popups

Both are whole pages (their names are the page), so opening and closing one is a whole-page draw: about 1.5 KB,
once; ProUI also redraws the screen under a popup when it closes (`hmiReturnScreen`). The dashboard stays live
under both. Input: see 3.

- **`confirm_stop`** (ProUI `dwinPopupConfirmCancel` with `MSG_STOP_PRINT`): title bar "Printing...", main area
  (y 30 to `STATUS_Y` − 1) cleared, window `0x31E8` filled at (14, 60)-(258, 330) with a white frame, icon 78 at
  (100, 107), "Please confirm" and "Stop Print" centered at y 210 and 240 in `0xD6BA`, buttons Confirm at (26, 280)
  and Cancel at (146, 280).
- **`confirm_print`** (ProUI `Preview::drawFromSD` without a thumbnail, as ProUI draws it when the file has none):
  y 0 to `STATUS_Y` − 1 cleared (no title bar), icon `ICON_Info_0` (90) at (81, 115), the file path centered at y
  240, buttons Print at (26, 290) and Cancel at (146, 290). Thumbnails, time and filament lines are out of scope.
- **Buttons** (`DWINUI::drawButton`): 100 × 38, filled `ui.TITLE_BG` (Voxelab red, ProUI `colorButton`), caption
  centered in white.
- **Highlight** (`drawSelectHighlight`): two frame rectangles around each button, (25, y−1)-(126, y+38) and
  (24, y−2)-(127, y+39) for the left, (145, y−1)-(246, y+38) and (144, y−2)-(247, y+39) for the right; the selected
  side in white, the other in the background it sits on (`0x31E8` in the window; `ui.BACKGROUND` on the print
  confirm, where ProUI paints window grey on black).

New colors in `ui.py`: `CURSOR = WHITE`, `SELECTED = 0x8430` (edit background), `SPLIT_LINE = WHITE`,
`POPUP_BG = 0x31E8`, `POPUP_TEXT = 0xD6BA`, `HIGHLIGHT = WHITE` (`dwin_defines.h` L57-67, `dwin_color.h`).

**Menu geometry** (`dwinui.h` L188-205): `MLINE = 53`, row L's top `MYPOS(L) = 30 + 53 L`. Cursor box (0, top),
16 × 52. Icon at (26, top + 15), caption at (55, top + 17), "more" icon (26) at (226, top + 15). Values right-aligned
in 7 cells of `MENU_FONT` ending at x 250 (ProUI's `VALX` 210 plus four cells), at y top + 17, painted with
`show_bg`. Split line: a 1-pixel filled rectangle from x 16 to 255 at y `MYPOS(L + 1)`. Row erase: box (16, top + 1),
(`WIDTH` − 16) × 51, which keeps the cursor column and both rules.

#### 6. Knob and beeper wiring

- **Pin order `^PB12, ^PB15` (EN2 first).** `buttons.register_rotary_encoder(pin1, pin2, …)` reports pin1 as bit 0
  and pin2 as bit 1, raw levels (`^` is a pull-up, not an invert), so the knob rests at 3. `FullStepRotaryEncoder`
  calls clockwise for 3 → 1 → 0 → 2 → 3: pin2 falls first. C1 measured EN1 (`PB15`) falling first when turned
  clockwise, so EN1 must be pin2. With `^PB15, ^PB12` every turn would run backwards. (Marlin's Aquila build has
  `REVERSE_ENCODER_DIRECTION` on, for the same wiring.)
- Config: `encoder_pins` (two pins, split on the comma and stripped, as Klipper's `display`), `click_pin`,
  `encoder_steps_per_detent` (default 4; 2 and 4 are what `buttons` accepts) and `beeper_pin`, all optional:
  without `encoder_pins` and `click_pin` the screen works as step B, status only. `buttons` is
  `printer.load_object(config, "buttons")`. Clockwise is `direction = +1`: the next row down, the next button
  right, the value up.
- **Click** through `register_button_push` with `^!PB14` (C1: low while pressed). The callback beeps, then acts.
- **Beeper:** `printer.lookup_object("pins").setup_pin("digital_out", beeper_pin)`, default `max_duration` kept (a
  stuck-on buzzer then shuts down instead of sounding for ever; a beep is far shorter than it). A beep is
  `set_digital(t, 1)` and `set_digital(t + BEEP_TIME, 0)` with `t = max(mcu.estimated_print_time(now) + BEEP_LEAD,
  end of the last beep)`, `BEEP_LEAD = 0.1` (Klipper's `PIN_MIN_TIME`) and `BEEP_TIME = 0.02`. On the MCU's clock,
  not the toolhead's: the toolhead's lookahead can be seconds ahead during a print. ProUI clicks for 10 ms; 20 ms
  is a guess for an active buzzer, tuned on the PC.
- **Input callbacks** (`_on_turn(eventtime, direction)`, `_on_click(eventtime)`): return at once if input is
  ignored (see 1). Otherwise, inside `try`/`except Exception` (an exception in a reactor callback would shut klippy
  down): call `Ui`, pass any effect to `actions.run`, then `_redraw(eventtime)`. A failure is logged, makes the next
  draw whole, and counts toward `MAX_FAILURES` with the tick's.
- **Limits** for the menus (`state.limits(printer, eventtime)`: heater tops, `toolhead` `axis_minimum`/`axis_maximum`,
  `extruder.max_e_dist`) are read once, at the first tick. `state.read` gains `can_extrude` (from `extruder`'s
  status, both engines); it is not drawn.

#### Unit tests (step C)

In `app/src/test/python/test_dwin_display.py`, new classes beside the existing ones; the fake reactor gets back a
mutex that records whether it is held (B3 removed the old one).

| Group | Covers |
|---|---|
| Menu | One row per detent, clamped at both ends, no wrap; Back is row 0 and scrolls off; selecting row 7 of 7 sets `top` 1, back to row 0 sets it 0; never accelerated however fast |
| Navigation | Submenu click pushes, Back pops, Back from a first-level menu returns to the base page with its button kept; main buttons 0-3 and print buttons 0-2 clamp; Print opens `files` through `build`; Control and Level set "Not available yet" and change no page |
| Print page | Pause gives `pause`, `resume` while paused; Stop opens `confirm_stop` on Cancel; counter-clockwise selects Confirm, clockwise Cancel; Confirm gives `cancel` and closes; Cancel closes with no effect |
| Files | A file click opens `confirm_print` with its path; Print gives `print` and empties the stack; Cancel returns to `files` with the selection kept; names without extension, cut at 24; empty list is Back only |
| Edit | Click opens on `snap[key]`; a detent changes one unit; clamps at `lo`/`hi`; click with a changed value gives the effect, unchanged gives none; a new snapshot during the edit leaves its value alone; a start outside the range is clamped; 0.1 × 3 gives exactly 0.3 |
| Move and E | Move effects are relative (new − start); E counter is 0 on opening Move, holds the applied value, ranges start ± `max_e_dist` |
| Babystep | Each detent gives `babystep` ±0.01 at once; never accelerated; range start ± 1.00 from a start of 7.15; click gives nothing more |
| Guards | Unhomed axis: "Home axes first", no edit; cold hotend: "Hotend too cold", no edit; babystep needs Z homed |
| Reset | Clears stack, edit, popup, notice; button 0 |
| Notice | Cleared by the next input; superseded when the snapshot's message changes; shown otherwise |
| Rate | ×1 slow; 8, 14, 22 detents in 0.2 s give ×5, ×10, ×100; detents sharing one eventtime count as fast; a change of direction restarts the count; only edits of `accel` items |
| Scripts | Each effect's script, as the table in 4; fan 0 → `M107`, 50 → `S128`, 100 → `S255`; move script with a negative change and per-axis feed; path quoted; each refused character gives the notice and queues nothing |
| Runner | Jobs run in order, one at a time, from a registered callback, never inside `run`; three babysteps before the dispatch make one `Z_ADJUST=0.03`; `command_error` → its first line notified; another exception → logged and "Error, see klippy.log"; the runner continues after both; `clear` drops jobs not started, not the running one |
| Menu pages | Title; at most six rows; cursor on the selected row; value cells end at x 250; each whole page clean from clear to update, on screen, under 2000 B |
| Menu changes | Cursor move: two cursor boxes and the update only (under 60 B); scroll: six row redraws, no clear; a Tune value changed from Mainsail redraws only its cells; editing paints the cells grey, applying paints them back; button selection redraws exactly two buttons (main and print); popup toggle redraws only the highlight |
| Popups | `confirm_stop` and `confirm_print` at ProUI's coordinates; Cancel highlighted at first; the dashboard still updates under both and under a menu; notice on the status line, then back to the M117 text |
| Encoder | Loads `buttons.py` from both `app/src/main/kalico/klippy/extras/` and `app/src/main/klipper/klippy/extras/` (no imports at its top); with pin1 = EN2, pin2 = EN1, C1's clockwise sequence (EN1 falls, EN2 falls, EN1 rises, EN2 rises, i.e. 3, 1, 0, 2, 3) calls clockwise once and counter-clockwise never; the reverse sequence the opposite; C1's stray EN2 blip (3, 2, 3) calls neither; with the pins the other way round, the clockwise sequence calls counter-clockwise (why the order matters) |
| Wiring | A fake `buttons` records `register_rotary_encoder("^PB12", "^PB15", …, 4)` and `register_button_push("^!PB14", …)` from the config; no `encoder_pins` registers nothing and the screen still ticks; driving that `FullStepRotaryEncoder` through the recorded callbacks with the clockwise sequence moves the main menu selection right and flushes before the next tick |
| Beeper | A click sets the pin high then low `BEEP_TIME` later, at least `BEEP_LEAD` ahead; rapid clicks never schedule back in time |
| Input rules | Ignored before the handshake, after the screen stops, and in shutdown (no beep, no bytes); every flush holds the mutex; input during a tick's flush waits for it; an exception in input is logged, makes the next draw whole and counts toward `MAX_FAILURES` |
| Print start and end | A print starting with Prepare > Move in an edit: print page, empty stack, queued jobs dropped; a print ending with Tune or `confirm_stop` open: main page; pausing keeps Tune open |
| Runner notice | A failed script's message is on the status line after the next tick |

#### Commit split

1. **`menu.py` and its tests.** `Item`, `Menu`, `Popup`, `Ui`, `Rate`; test groups Menu to Rate. Nothing else
   imports it yet. Fork-only, so a plain-sentence message.
2. **Screens.** `screens.py`: `base_page`, `page_for(ui)`, `view`, the four menus and two popups, rows, cursor and
   button diffs; `ui.py` colors and helpers (menu line, cursor, button, highlight); `state.read` gains
   `can_extrude`, `state.limits` is new. `__init__` follows the new signatures with a `Ui` that never gets input,
   so the screen still behaves as step B. Test groups Menu pages, Menu changes, Popups, and the existing Pages
   and Timer tests moved to views.
3. **Wiring.** `actions.py`; `__init__`: config options, knob and click registration, beeper, mutex and
   `_redraw`, reset on page change, input rules, `_notify`. `addons_version` bump. Test groups Scripts, Runner,
   Encoder, Wiring, Beeper, Input rules, Print start and end, Runner notice. Then the PC walk-through (step C).

Each commit runs `python3 -m unittest discover -s app/src/test/python` clean. After each, set the worksheet status
of the items it finished (see "Scope worksheet").

### Screen timeout (step D; Claude Opus 5.5, 2026-12-13)

ProUI's `LCD_BACKLIGHT_TIMEOUT_MINS` (10 in `KT-Oct-2026` `Configuration_adv.h`). The screen goes dark after a set
time with no knob input. ProUI blanks it with the brightness command at 0 (`dwinLCDBrightness`, frame `0x30`),
resets the timer on every turn or click (`marlinui.cpp` `refresh_backlight_timeout`), and swallows the input that
wakes the screen (`dwin.cpp` `hmiWaitForUser`: `!ui.backlight` restores brightness and returns). The page goes on
updating while dark.

Decided (Ken, 2026-12-13):

- **Set in `printer.cfg` only.** `screen_timeout` under `[dwin_display]`, in minutes, default 10, 0 = never,
  0 to 99 as ProUI. No menu item and nothing saved at runtime (ProUI's edit item and M255 are left out).
- **The input that wakes the screen does nothing else**, as in ProUI. Only that one event is swallowed: the next
  detents of a spin act as usual.
- **What wakes it:** the knob, and a print starting or ending (the base page changing between main and print).
  Pause does not change the base page, so it does not wake the screen.
- **Brightness:** `brightness` under `[dwin_display]`, 1 to 250 (ProUI's `LCD_BRIGHTNESS_MIN`/`_MAX`), default 127
  (ProUI's `LCD_BRIGHTNESS_DEFAULT`). It is sent at startup and on every wake. Today nothing sends it, and the
  screen runs at its power-on level.

Design:

- **`screen.py`:** `brightness(level)` adds `AA 30 <level> CC 33 C3 3C` (`CMD_BRIGHTNESS = 0x30`).
- **`__init__`:** reads both options. It keeps `_dark` and `_dark_at`, the monotonic deadline (`None` when
  `screen_timeout` is 0). The handshake arms the deadline, and so does every input that `_accepts_input` lets
  through.
- **One value, sent when it differs.** The wanted level is 0 while dark, `brightness` otherwise. `_draw_whole`
  sends it with every whole page, next to portrait and for the same reason (it fixes the level after a lost
  write). A delta adds it only when it differs from `_level_sent`, which `_refresh` records with the page. A
  failed flush redraws the whole page, so the level is resent.
- **Going dark** happens in `_refresh`. Once the deadline has passed, `_dark` is set and that tick's delta carries
  `brightness(0)`. Ticks go on while dark (as ProUI), so a wake shows the current page at once. Skipping them
  would save link bytes during a print and cost a whole-page redraw on every wake.
- **Waking:** `_wake()` clears `_dark` and re-arms the deadline. `_refresh` calls it when the base page changes,
  so a print starting or ending lights the screen with its whole page. `_on_input` calls it when dark, after the
  beep: the click beeps as in ProUI, whose encoder buzzes before the page sees the click. Then it draws and
  returns without calling `act`.
- One INFO line on going dark and one on waking: a few per hour, and they show in `klippy.log` next to input.
- No `printer.cfg` change: the defaults are ProUI's.

Unit tests, group **Screen timeout**: the frame bytes for 127; the first whole page carries `brightness(127)`; with
a 1-minute timeout a tick at 59 s sends no brightness frame and a tick at 61 s sends `brightness(0)` and nothing
else that is unchanged; later dark ticks carry no brightness frame; a turn while dark sends `brightness(127)` and
leaves the selection where it was; a click while dark beeps, gives no effect and opens nothing; the next turn
moves the selection; an input at 50 s moves going dark to 110 s; `screen_timeout: 0` never goes dark; a print
starting, then ending, while dark redraws the whole page with `brightness(127)`; a failed flush while dark resends
the whole page with `brightness(0)`; options out of range are config errors.

One commit, fork-only (plain sentence), with the `addons_version` bump.

### Control menu (steps G to J; Claude Opus 5.5, 2026-12-21)

The main menu's Control button opens a menu. Level stays a stub. ProUI reference: `drawControlMenu` (`dwin.cpp`
L3469), `drawTemperatureMenu` (L4135), `drawAdvancedSettingsMenu` (L3509), `drawBedPIDMenu` (L4515), checkbox rows
`menus.cpp` L87-158. Worksheet items: the `control`, `temp`, `mpc`, `bedpid` and `adv` sections.

Decided (Ken, 2026-12-21, interview):

1. **Scope:** Temperature, the screen settings, and Machine (restart, info). Not Motion: no velocity, accel, SCV,
   pressure advance, input shaper or TMC current from the screen. Also out: anything with no Klipper runtime setter
   (steps/mm, homing feedrate, jerk, probe X/Y offsets, home offsets), colours, toolbar, lock screen, print stats.
2. **Heater values are shown, not edited.** MPC and bed PID each get an autotune item and read-only rows of the
   current values. Tuning by hand stays in `printer.cfg`, where it is saved.
3. **After an autotune:** a results page with the new values, then the popup "Save and restart?". Confirm runs
   `SAVE_CONFIG`; Cancel leaves the result pending (Mainsail shows `SAVE_CONFIG` pending).
4. **MPC autotune runs `MPC_TUNE_HOTEND`** (`mpc-lag-plan.md` §3.3 and §7, on `feat/mpc-lag`). The item is built now
   and shown only when the config defines `[gcode_macro MPC_TUNE_HOTEND]`, so the mpc-lag merge needs no DWIN change.
   The merge adds rows for dead time and side mass to the MPC menu.
5. **Bed PID page while tuning:** the target and the live bed temperature, knob ignored, no cancel (Klipper's
   `PID_CALIBRATE` has none), as the tramming wizard's "Probing..." page.
6. **Screen settings** (all four): Screen Timeout, Brightness, Enable Sound, Reverse Encoder. Saved at once with
   `[save_variables]` (`SAVE_VARIABLE`); the `[dwin_display]` options stay the defaults.
7. **Restart Printer** is `FIRMWARE_RESTART` behind a Confirm/Cancel popup. Klipper's host-only `RESTART` is not
   offered: `FIRMWARE_RESTART` covers it, and only it clears a shutdown.
8. **Restart works after a shutdown.** Today the knob is dead after any shutdown: every Klippy shutdown sends
   `emergency_stop` (`mcu.py` `_shutdown`), the MCU's `run_shutdown` clears all timers (`sched.c`), and `buttons.c`
   reads the knob from a timer. So the fork's firmware gets a shutdown-only knob reader (step J), and needs a reflash.
9. **The shutdown page** (replaces "keep the last frame", Assumption 6, and the "draw the shutdown reason" note):
   "Printer halted", Klipper's reason, "Click to restart". A click opens the Restart popup (turn to choose).
10. **Info screen:** versions, machine, network. No print stats.

Not asked, taken from ProUI: the menu names and order, the placement of the screen settings under Advanced
Settings, and checkboxes drawn as ProUI draws them.

#### Menus

Every menu starts with Back. Icons are `common/dwin_set.h` numbers; a new one goes in `ui.py`.

| Menu | Title | Items (icon) |
|---|---|---|
| `control` | Control | Temperature (40, submenu `temp`), Restart Printer (44, action `restart` with popup `confirm_restart`), Advanced Settings (34, submenu `adv`), Info (45, page `info`) |
| `temp` | Temperature | Hotend Temp (9), Bed Temp (47), Fan Speed (48), MPC Settings (9, submenu `mpc`), Bed PID Settings (10, submenu `bedpid`) |
| `mpc` | MPC Settings | MPC Autotune (40, popup `confirm_mpc`; only with the macro), then read-only: Heater Power W, Heat Capacity J/K, Sensor Resp. W/K, Ambient Coeff. W/K, Fan coeff. W/K (57) |
| `bedpid` | Bed PID Settings | Bed PID Autotune (10, popup `confirm_bedpid`), Temperature (40, value), then read-only: Kp, Ki, Kd (57) |
| `adv` | Advanced Settings | Screen Timeout (16), Brightness (205), Enable Sound (33, checkbox), Reverse Encoder (41, checkbox) |

- **Temp edits** are Tune's own `Item`s (same keys, ranges, effects, `accel`), built by one shared function. Control
  opens only from the main page, and a print starting resets the UI (§1), so these never run during a print.
- **Read-only rows** are a new kind, `INFO`: caption and value text, as a `VALUE` row draws them. A click does
  nothing and gives no beep. The values come from the snapshot, so the tick redraws them as they change.
- **MPC values** come from `heaters.lookup_heater("extruder").control`'s `const_heater_power`,
  `const_block_heat_capacity`, `const_sensor_responsiveness`, `const_ambient_transfer` and
  `const_fan_ambient_transfer` (Kalico only; the last one shows its full-fan value if it is a list). If the control
  is not MPC, the rows show `---`. On stock Klipper the `mpc` item is left out.
- **PID values** are shown as `printer.cfg` writes them (`control.Kp × PID_PARAM_BASE`, and the same for Ki and Kd;
  both engines), Kp and Ki to three decimals and Kd to one (it runs to the hundreds or thousands).
- **Bed PID Temperature** is a `VALUE` with no effect. It is held in `Ui`, as the E counter is: 60 at startup
  (ProUI's `PREHEAT_1_TEMP_BED`), range 40 to `max_temp` − 10, `accel`, not saved. ProUI's PID Cycles item is
  left out, because `PID_CALIBRATE` has no cycle count.
- **Checkboxes** are a new kind, `TOGGLE`. Its click flips the value and returns the effect at once, with no edit.
  The box is ProUI's `drawCheckbox`: an outline from (x+2, y+2) to (x+17, y+17), filled from (x+6, y+6) to
  (x+13, y+13) in the text color when checked, at x = `VALX` + 3 × font width and y = `MBASE(row)` − 1. Both are
  existing rectangle primitives.

#### Autotune flow (steps G; `tune.py`)

One wizard for both tunes, built as the tramming wizard is (`Wizard` in `menu.py`, the completion callback in
`__init__`, `_on_tram`'s pattern):

| | Bed PID | MPC |
|---|---|---|
| Popup | "Start bed PID autotune?" | "Start MPC autotune?" |
| Script | `PID_CALIBRATE HEATER=heater_bed TARGET=<t>` | `MPC_TUNE_HOTEND` |
| Running page | "Bed PID autotune", target, live bed temp | "MPC autotune", live hotend temp (the macro homes and parks first) |
| Results from | `configfile` status `save_config_pending_items["heater_bed"]`: `pid_kp`, `pid_ki`, `pid_kd` (keys compared case-folded: stock Klipper writes `pid_Kp`) | `save_config_pending_items["extruder"]`: the MPC keys above |

- **Running:** the knob is ignored and nothing cancels. The dashboard keeps updating. The screen timeout still
  applies, and the end of a run wakes the screen.
- **Done:** a results page lists the new values. The popup "Save and restart?" opens over it. Confirm runs
  `SAVE_CONFIG`, and Klippy restarts (the screen greets again). Cancel returns to the tune's menu.
- **Failed:** a `command_error`, or a run that leaves nothing pending, shows "Autotune failed" and the first line of
  the message, with Back to the tune's menu.
- **Refused** while `printing`, with the notice "Not while printing". It can't be reached from the print page, but
  a print started from Mainsail between the click and the confirm could get there.

#### Screen settings (step H)

| Item | Option (default) | Variable | Range | Applied |
|---|---|---|---|---|
| Screen Timeout | `screen_timeout` (10) | `dwin_screen_timeout` | 0-99 min, 0 = never | on click |
| Brightness | `brightness` (127) | `dwin_brightness` | 1-250 | live: each detent sends the brightness frame; saved on click |
| Enable Sound | `sound` (True, new) | `dwin_sound` | checkbox | at once: off means no click beep |
| Reverse Encoder | `reverse_encoder` (False, new) | `dwin_reverse_encoder` | checkbox | at once: `_on_turn` flips the direction, and so does the shutdown reader (J) |

- **Load:** at `klippy:ready`, from `printer.lookup_object("save_variables").allVariables`. Each variable that is
  present and in range replaces the option. An out-of-range variable is ignored and logged as a warning.
- **Save:** `SAVE_VARIABLE VARIABLE=<name> VALUE=<v>` through `Actions`, after the value has been applied.
- **No `[save_variables]`:** the items still work for the session. The first change sets the notice "Not saved: add
  [save_variables]".
- **Config:** `voxelab-aquila-kalico.cfg` gets `[save_variables]` with `filename:` in the kit's config folder, using
  the same path convention as the kit's other files (check where `printer.cfg` lives on the phone).

#### Info page (step I)

A page with only Back. Its rows are `INFO` rows that update each tick:

- Firmware: `software_version` from `printer.get_start_args()`. MCU: the mcu's `mcu_version`. KlipPocket: the
  installed `addons_version`.
- Machine: "Aquila" (the title bar's name). Bed: `axis_maximum` X × Y × Z from the toolhead. Link: `srtt` in ms,
  `bytes_retransmit` and `bytes_invalid` from the mcu's stats.
- Network: the phone's address, found with a UDP `connect` to 192.0.2.1 and `getsockname` (no packet is sent), then
  `Dashboard :4400` and `Mainsail :4409`. With no network: `---`.

#### Restart and the shutdown page (steps G and J)

- **Restart Printer** (G): its popup "Restart printer?" defaults to Cancel, as every popup does. Confirm runs
  `FIRMWARE_RESTART`.
- **Firmware** (J, `firmware/kalico-dwin/src/stm32/dwin_uart.c`, fork-only):
  - `config_dwin_knob oid=%c a_pin=%u b_pin=%u click_pin=%u pull_up=%c invert=%c`. The host sends it at config
    time, from the same `encoder_pins` and `click_pin` as `[dwin_display]` (read with `parse_pin`, since the
    buttons already hold them). It sets up three `gpio_in`s. Klipper takes a pin name only in a parameter ending
    in `_pin`; `pull_up` and `invert` have one bit per pin, because the click is inverted and the encoder is not.
  - Only while `sched_is_shutdown()`, `dwin_knob_task` wakes itself on every pass and samples the pins without a
    timer. It has its own wake flag, apart from `dwin_task`'s, so the screen's bytes still go in batches.
    It decodes the quadrature into a signed step count (the same state table as `buttons.c`'s host side) and
    debounces the click (stable for 10 ms by `timer_read_time`), counting presses. While the MCU is running, nothing
    changes: the `buttons` module owns the knob.
  - `dwin_knob_query oid=%c` with `HF_IN_SHUTDOWN` replies `dwin_knob oid=%c steps=%hi clicks=%c` (running counts;
    the host takes the differences).
- **Host** (J):
  - With `printer.is_shutdown()`, a reactor timer polls `dwin_knob_query` every 0.05 s. It turns steps into detents
    by `encoder_steps_per_detent`, keeping the remainder, and passes them to `Ui.turn` and `Ui.click`.
  - `_accepts_input` lets this input through in shutdown, and only this input. There is no beep: the beeper is a
    timed pin.
  - If the firmware has no `dwin_knob_query` (`mcu.try_lookup_command` returns None), it logs one INFO line, and the
    shutdown page reads "FIRMWARE_RESTART from Mainsail" in place of "Click to restart".
- **The `HALTED` page** (J): a third base page, chosen when `printer.is_shutdown()`. Changing to it resets the UI and
  wakes the screen, as any base-page change does.
  - Title "Printer halted". Below it, the first line of `printer.get_state_message()[0]`, wrapped to the screen's
    width and cut to 5 lines. Then "Click to restart". The dashboard stays drawn below, frozen as today.
  - A click opens `confirm_restart`. Confirm runs `FIRMWARE_RESTART` through `gcode.run_script`, which allows it
    in shutdown. Cancel returns to the page.
  - Lost communication with the MCU is out of scope: the screen is behind that same link.

#### Unit tests

- **Control navigation:** Control opens `control`; Level still shows "Not available yet"; Back returns with Control
  selected; the menus hold the items above; `mpc` is left out on stock Klipper, and its autotune row appears only
  with the macro.
- **INFO and TOGGLE rows:** an INFO click gives no effect and no beep; a TOGGLE click flips and returns its effect;
  the checkbox frame bytes for both states.
- **Autotune:** confirm → the script, PID with the set temperature; the running page ignores the knob; a done run
  shows the pending values and the save popup; Confirm → `SAVE_CONFIG`; Cancel → the menu; an error and an empty
  pending set both → "Autotune failed"; refused while printing; the case-folded `pid_Kp` key.
- **Screen settings:** variables override the options and out-of-range ones are ignored; each change sends
  `SAVE_VARIABLE`; brightness sends a frame per detent; Sound off → no beep frame; Reverse flips a turn; no
  `[save_variables]` → the notice once.
- **Info:** the rows from fake objects; the address lookup failing → `---`.
- **Shutdown:** the page's frames and its 5-line wrap; a polled click opens the popup and Confirm runs
  `FIRMWARE_RESTART`; polled steps make detents with the remainder kept; reverse applies; no `dwin_knob_query` →
  the Mainsail text and no polling; polling stops once the printer isn't shut down.
- Firmware: build only (`scripts/build_aquila_dwin_firmware.sh`); its behaviour is checked on the printer.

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
- Design, unit tests and commit split: "Menu model" under "Code changes".
- PC: Ken walks every menu item; a print started from the screen; pause, resume, stop with confirm; babystep
  shown on the dashboard and in `gcode_move`. Also settle on the printer: clockwise moves the selection down and
  right and raises values (pin order); a babystep up raises the nozzle and moves the Z offset field the way
  Marlin's did (open since B2); the click beep is audible at `BEEP_TIME`; a scroll in Tune doesn't feel slow;
  a fast spin on a temperature reaches ×10 and ×100, and the bunching on the phone doesn't trigger them at a
  normal turn (the GATE repeats this on the phone).

**D. Screen timeout.** Design and unit tests: "Screen timeout" under "Code changes".
- PC, with `screen_timeout: 1` in the kit's `printer.cfg`: the screen goes fully dark after a minute idle (Ken: dark,
  not dimmed). A turn lights it with the selection unmoved, and a click on a main-menu button lights it without
  opening anything. A print started from Mainsail while dark lights the screen on the print page, and cancelling
  it while dark lights it on the main page. `brightness: 127` looks as it did under ProUI (Ken; if it doesn't, the
  level he picks becomes the default). Record the INFO lines and the brightness frames from `klippy.log`.

**GATE: a real print from the phone with the screen active** (Opus). Ken, 2026-12-16: the GATE waits until
step E (the tramming wizard) is built, and the phone then gets steps D and E together. A print of an hour or more started from
the knob, with Tune used during it. Pass: the print completes, and `srtt`, `bytes_retransmit` and `bytes_invalid`
growth stay as in the soak run (memory `aquila-phone-soak-test`; `aquila-plan.md` "Phone bring-up"), with no
`Timer too close` or lost-communication errors. (Bytes per tick while printing: moved to "Later", Ken 2026-12-17.)
With the default `screen_timeout` the screen goes dark during the print, a turn lights it for Tune, and the end of
the print lights it on the main page. **Not passed** (Ken, 2026-12-17): the first start shut the MCU down; see
Results, "GATE". **Passed** at the re-gate after F (2026-12-17; Results, "GATE re-run after F").

**F. Screen writes at background priority** (Claude Sonnet 5.5; ruled by Ken 2026-12-17 after the GATE). One
commit, fork-only. In `link.py`, every `dwin_write` and `dwin_query` is sent with
`reqclock=BACKGROUND_PRIORITY_CLOCK` (`0x7FFFFFFF00000000`, defined in the module as Klipper's and Kalico's
`display/st7920.py` and `neopixel.py` define it; both hosts' `send` take `reqclock`), so the serial queue sends
every timed message (beeper, steppers, heaters, homing) before screen bytes. Nothing else changes: credit, chunking,
order on the one command queue, `BEEP_TIME` and `BEEP_LEAD`. `addons_version` 20.
- Unit test: the fake MCU's commands record the `reqclock` of each send; a flush's writes and its query all carry
  the background value. Run the Python suite.
- Self-Review covers it (two calls and a constant).
- **Re-gate** (Ken, 2026-12-17), on the phone with F's APK: ten prints of the cold file started from the knob, each
  stopped from the print page after its first `G28` (Stop with confirm); none may end in `Timer too close`. Then one
  cold print longer than the 10-minute `screen_timeout`, the knob left alone from start to end: the screen goes dark
  and the end of the print lights it on the main page. Record `srtt`, `bytes_retransmit` and `bytes_invalid` as for
  the GATE.

**G. Control, Temperature and Restart** (Claude Sonnet 5.5; design in "Control menu" under "Code changes"). The
`control`, `temp`, `mpc` and `bedpid` menus, the `INFO` kind, `tune.py` and its pages, Restart Printer and its
popup. No firmware, no config change. `addons_version` bump.
- Unit tests: Control navigation, INFO rows, Autotune.
- PC: walk Control > Temperature, and set a hotend and a bed target from there. Run a bed PID autotune at 60 from
  the knob: check the running page, the results against the console's `PID_CALIBRATE` lines, and that Confirm saves
  and restarts (the `printer.cfg` autosave block). Run it again and Cancel. The MPC menu shows the values and has
  no autotune row. Restart Printer → Cancel, then Confirm.
- **Review** (Ken, 2026-12-21): `/code-review high <range>` over G's commits, after the PC walk-through, naming
  the files, "Control menu" under "Code changes", G's Guessed lines and three finder angles (correctness, simplicity,
  robustness).

**H. Screen settings** (Claude Sonnet 5.5). The `adv` menu, the `TOGGLE` kind, the `sound` and `reverse_encoder`
options, `[save_variables]` in `voxelab-aquila-kalico.cfg`. `addons_version` bump.
- Unit tests: TOGGLE rows, Screen settings.
- **Review:** Self-Review covers it (rows, toggles and a `SAVE_VARIABLE` call), unless H's Guessed lines say
  otherwise.
- PC: each item changed, then Restart Printer: all four keep their values. Brightness follows the knob while
  turning. Sound off is silent. Reverse flips the selection's direction, then set it back.

**I. Info page** (Claude Sonnet 5.5). `addons_version` bump.
- Unit tests: Info.
- **Review:** Self-Review covers it (read-only rows from existing objects).
- PC and phone: the versions match Mainsail's, the link numbers move, and the address is the phone's (the PC shows
  its own).

**J. Restart after a shutdown** (Claude Sonnet 5.5). Two commits: the firmware (`dwin_uart.c`, built with
`scripts/build_aquila_dwin_firmware.sh`; the build needs the `klippocket-firmware` image), then the host (the
`HALTED` page, polling, `_accepts_input`). `addons_version` bump.
- Unit tests: Shutdown.
- Printer: flash the new firmware first. With the old firmware the page must show the Mainsail text. Then cause a
  shutdown three ways: `M112`; a host-side one (`SET_HEATER_TEMPERATURE` on a heater with its thermistor
  unplugged, or a `verify_heater` fault, whichever Ken prefers); and an MCU-side one if one can be made safely.
  Each time: the reason on the page, a turn moves the popup's choice, Cancel returns, and Confirm comes back to the
  main page.
- **Review** (Ken, 2026-12-21): `/code-review high <range>` over both commits, with the firmware first in the
  prompt, a shutdown-time reader that runs with every timer cleared; same angles and inputs as G.

**GATE 2** (Opus): the phone with G to J and the new firmware. A bed PID autotune saved from the knob, then a print
of at least 30 minutes started from the knob, link numbers as for the first GATE. Then `M112` from Mainsail and a
restart from the knob. The screen settings must survive the phone app restarting.

**Loosened** (Ken, 2026-12-25): the branch lands on the bed autotune that passed on the PC; the phone's autotune moves
to the garage session. The 30-minute print is one cold pass of about 10 min, with the 57-minute cold run of the
combined build as the long one. The second `M112` is dropped: it repeats step J's restarts.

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

### C2. Menu model, screens and wiring (2026-12-07, Claude Sonnet 5.5)

Built as the three commits of "Commit split": `8ab0f61` (`menu.py` and its tests), `7b9e358` (screens: menus, popups,
views, row/cursor/button diffs; `state.read` gains `can_extrude`, `state.limits`), `7b0e38d` (`actions.py`, knob,
click, beeper, mutex, `_redraw`, reset on a page change, input rules; `addons_version` 15 to 16). Nothing was run on
the printer. The PC walk-through below is Ken's.

Differences from "Menu model", none of which changes its behavior:

- `Ui.turn(direction, eventtime)` takes no snapshot. Nothing in a turn reads one (an edit opens on a click).
- `screens.view(page, snap, model)` uses `page` to give `button` only on the base pages. It also carries `title`
  and `popup_text`, so the whole-page draw needs nothing but the view.
- **File items.** The file rows are `ACTION` items with `effect="print"`, `arg=path` and a new field
  `confirm="confirm_print"`: the click pushes that popup on the path instead of returning the effect. Its Yes then
  returns `print` with the path. Without a field the model would have had to know the name `print`.
- `Item` takes its fields as keyword arguments, not `**fields`; same names.
- **`confirm_print` path redraw.** A queued input can replace one file's confirm popup with another's between two
  draws (Cancel, turn, click, all waiting on the mutex), and the page name would be the same, so no whole-page
  draw. The path is therefore drawn by `changes` (erase the band at y 240, draw the path), not by the frame.
  Without it the screen could name a file other than the one Yes would print.
- Failed input: the exception is logged and counted, and there is no redraw in that callback; the next tick draws
  the whole page. A redraw straight after would reset the count on success and the failures would never add up.
- `buttons.py` in the Klipper tree has `import logging` at its top (Kalico's has none). The encoder tests load both
  files; neither import breaks that.
- `virtual_sdcard.get_file_list(check_subdirs=True)` already sorts by lower-cased path in both engines, so the
  menu does not sort again.
- Cursor box is 16 x 52 as in "Menu model"; ProUI's `drawMenuCursor` is 15 wide (`{0, ypos, 15, MLINE - 1}`). One
  pixel, not changed.

Settled by the unit tests, not by the printer: with `encoder_pins: ^PB12, ^PB15`, C1's clockwise sequence (EN1 falls,
EN2 falls, EN1 rises, EN2 rises) is one clockwise call in the real `FullStepRotaryEncoder` of both engines, and the
pins the other way round give counter-clockwise. C1's stray EN2 blip calls nothing. Whether the knob feels right is
on the printer.

Whole-page sizes (bytes, update frame included): files 679, prepare 883, move 868, tune 935, `confirm_stop` 755,
`confirm_print` 649. Updates: cursor move 40, popup toggle 74, a scroll of Tune 455 (about 40 ms of ring time at
11.5 KB/s). Unit tests: `test_dwin_display.py` 229 (was 87); whole directory 447, OK, 8 skipped.

| Group | Covers |
|---|---|
| Menu, Navigation, Print page, Files | As "Unit tests (step C)": scroll window, clamping, base buttons, Stop popup both ways, file confirm and its Cancel keeping the row |
| Edit, Move and E, Babystep, Guards | Scaled-integer edits (0.1 x 3 is exactly 0.3), range and clamp, relative moves, E counter, live and never-accelerated babystep from 7.15, refusal notices |
| Reset, Notice, Rate, Rate in edits | Reset clears everything; notice cleared by input and superseded by a new message; 8/14/22 detents in 0.2 s give x5/x10/x100 (then 4/8/11 in 0.1 s for x10/x200/x1000, now 3/4/6/9/12 in 0.15 s for x5/x10/x50/x200/x1000; see "Encoder rate on fast spins" and "Encoder ladder G"), direction change restarts, only `accel` edits use it |
| Menu pages, Menu changes, Popups | Titles, six rows, cursor, rules, value cells ending at x 250, every page clean and on screen and under 2000 B; field-level diffs for cursor, scroll, value, edit grey, buttons, popup highlight, dashboard under popups, notice |
| Build menu, State | The four menus as the plan lists them, ranges from the limits, file names without extension cut at 24, `can_extrude`, `limits` |
| Scripts, Runner | One script per effect (fan 0/50/100/30, move with a negative change and per-axis feed, refused characters); order, one dispatch, merged babysteps, both error kinds, `clear` |
| Encoder, Wiring, Beeper | Both engines' state machine and pin order; config registration; a detent flushed before the next tick; beep timing and no scheduling back in time |
| Input rules, Print start and end, Runner notice | Ignored before the handshake, when stopped and in shutdown; every flush under the mutex; input failure logged, counted and followed by a whole draw; a print starting drops an open edit and queued jobs; pausing keeps Tune; a failed script's message reaches the status line |

Worksheet: the 27 items these commits built are `doing` (not `pc`): main Print/Prepare/Control/Level, files list and
confirm, print-page Tune/Pause/Stop, the Stop popup, the six Tune items, Prepare (Auto Home, Move Axis and X/Y/Z/E,
Disable Steppers, Babystep, Cooldown). Step A and B items were not touched.

**PC test: kit ready, not run.** `docs/dev/pc-harness/step-c-kit.sh <dest>` builds it (`setup.sh`'s harness, a
`printer.cfg` made from `firmware/printer-configs/voxelab-aquila-kalico.cfg` with the PC's serial port, the knob and
beeper, an `[idle_timeout]` of an hour and a `[virtual_sdcard]`, four test prints that only dwell, `run_reset.sh`,
`run_klippy.sh`). Built this session in `/tmp/claude-1000/s/196510717726/scratchpad/pc2`; rebuild it with the script if
that is gone. The offline check (`klippy.py -i x.gcode -o out.bin -d voxelab-aquila-gd32f103-dwin-kalico.dict`) exits 0
with the knob and beeper pins resolved. The test prints are `dwell-test.gcode` (2 min), `sub/second.gcode`, a name
longer than 24 characters, and `odd;name.gcode`; none moves the printer, but **Auto Home and Move do**: clear the bed.
There is no Moonraker in this kit: send G-code with `venv/bin/python gcode.py klippy.sock <seconds> '<gcode>'`.

Steps for Ken (kit directory = `<kit>`):

1. Printer USB on the PC. `<kit>/run_reset.sh`, then `<kit>/run_klippy.sh` (leave it running; `klippy.log` is next to it).
2. **Knob, main menu.** One detent clockwise moves the lit button Print, Prepare, Control, Level (right, then down);
   counter-clockwise goes back; it stops at both ends. A click beeps once, clearly but short. Control and Level:
   the status line says "Not available yet", and the next turn clears it. If clockwise goes the wrong way, swap the
   two pins in `printer.cfg` and tell me.
3. **Prepare, no homing yet.** Open Prepare: six rows, Back first. Move Axis > Move X, Y, Z: click shows "Home axes
   first" and no edit opens. Move Extruder: "Hotend too cold". Babystep Probe Z: "Home axes first".
4. **Home.** Auto Home (the toolhead moves). X, Y, Z on the dashboard show positions. Move X: click, turn (0.1 mm a
   detent, fast turning speeds up), click: the toolhead moves by exactly the change; the dashboard X follows. Same for
   Y and Z. Disable Steppers: the three show `- ? -`. Home again.
5. **Extruder.** `gcode.py klippy.sock 3 'M104 S200'`, wait for the hotend. Move Extruder opens, starts at 0.0; apply
   +5.0 and the extruder turns 5 mm; open it again and it starts at 5.0. Leave Move and reopen it: back to 0.0.
   `gcode.py klippy.sock 3 'TURN_OFF_HEATERS'` or Prepare > Cooldown: target 0.
6. **Babystep, settles an open item since B2.** Prepare > Babystep Probe Z: one detent clockwise changes the
   Z offset field on the dashboard by 0.01 at once, with no click needed. Read which way the nozzle moves and which way the
   number moves (`gcode.py klippy.sock 2 'GET_POSITION'` shows the gcode offset), and tell me both: Marlin's was
   "up raises the nozzle and the offset". A fast spin must stay at 0.01 a detent. The edit stops at 1.00 either way.
7. **Print from the screen.** Print opens the file list: Back, the long name, `dwell-test`, `odd;name`,
   `sub/second` (names without `.gcode`; the long one is cut at 24 characters). Pick `dwell-test`: the confirm popup shows the path, Cancel is
   highlighted; counter-clockwise lights Print, clockwise Cancel. Cancel returns to the list on the same row. Pick it
   again and Print: the print page appears (Tune lit), the file name, bar and percent move, `klippy.log` shows
   `SDCARD_PRINT_FILE`.
8. **During the print.** Tune: seven rows, scrolls by one at the sixth detent (does it feel slow?). Speed: click, turn,
   click: the dashboard Speed % follows (`M220`). Same for Flow and Fan (percent). Hotend Temp and Bed Temp: **they
   heat**; try one fast spin (it should go in steps of 5, then 10, then 100, never past 285 and 110) and a slow turn;
   at a normal turn, no jumps. Set them back to 0. Babystep in Tune works as in step 6.
9. **Pause and Stop.** Back out to the print page, select the middle button: Pause, and it reads Resume; click Resume.
   Pause again, then Tune is still reachable. Stop: the popup opens on Cancel; Cancel returns; Stop again and
   counter-clockwise to Confirm, click: the print ends, heaters off, and the screen returns to the main menu.
10. **Resets.** In Prepare > Move X open an edit (don't click it). `gcode.py klippy.sock 2 'SDCARD_PRINT_FILE
    FILENAME=sub/second.gcode'`: the screen goes to the print page, with no menu or edit left. Let it finish: the main menu.
11. **Refusal.** Print > `odd;name`, Print: the status line says "File name not supported" and nothing starts.
12. **Log.** No `Traceback`, `Timer too close`, `Lost communication` in `klippy.log`. `grep 'dwin_display:' klippy.log` has
    the page draws (INFO) and update sizes (DEBUG); send me any line well above the sizes in the table above.

PC test results (Ken and Claude Sonnet 5.5, 2026-12-07; kit rebuilt with `step-c-kit.sh`, firmware
`voxelab-aquila-gd32f103-dwin-kalico.dict`, printer on the PC's USB). **No heating** was part of this run, by Ken's
instruction, except the two sensor checks below.

| Step | Reported by Ken | Notes |
|---|---|---|
| 1 to 4 | All four correct | Knob order, click and beep, the three refusals, Auto Home, Move X/Y/Z, Disable Steppers, home again. |
| 5 | Not run | Needs a heated hotend. Move Extruder's "Hotend too cold" refusal was seen in step 3; applying +5.0, the 5.0 on reopening and the reset to 0.0 on leaving Move are untested. |
| 6 | Clockwise raises the nozzle, live while the knob turns; the Z offset number rises with it (-2.85 toward 0) | Paper-under-the-nozzle test. Marlin's rule, so the sign needs no change. A very fast spin stays at 0.01 a detent; the edit stops at 1.00 both ways. |
| 7 | Popup is the file name with an (i) icon; buttons work; Print starts the print page | The (i) icon is ProUI's no-thumbnail draw (`confirm_print` above). Log: `Starting SD card print`. |
| 8 | Speed, Flow, Fan follow on the dashboard | Hotend Temp, Bed Temp and the 5/10/100 rate steps at a fast spin were **not run** (heating). The Tune scroll feel was not reported. |
| 9 | Pause/Resume, Tune after Pause, Stop popup both ways, Stop ends the print and returns to the main menu | |
| 10 | Screen goes to the print page with no menu or edit left, back to the main menu at the end | `SDCARD_PRINT_FILE FILENAME=sub/second.gcode` sent from the shell while Move X had an edit open. |
| 11 | "File name not supported", nothing starts | |
| 12 | See below | |

- **Tune items took 10 to 15 s to apply** on `dwell-test` (lines of `G4 P20000`). `toolhead.dwell` ends in
  `_check_pause`, which waits until the move buffer is under `BUFFER_TIME_HIGH` while the file line still holds
  the gcode mutex, so a menu script (`run_script`) waits for it. On `short-dwell-test` (`G4 P1000`, made in the kit,
  not in the repo) the same change took about 1 s (Ken). A real print queues moves, so the mutex frees about every
  `BUFFER_TIME_HIGH` (2 s). **Not tested:** a single long command (`G28`, `M109`, `M190`) holding the mutex, so a
  Tune change or Stop waits for it; Stop during preheat is the one that matters on the Aquila.
- **Log (step 12):** no `Traceback`, `Timer too close` or `Lost communication`. Largest whole page: `tune` 944 B,
  then `files` 874, `prepare` 892, `move` 877, `print` 863, `confirm_stop` 764, `main` 675, `confirm_print` 668.
  Largest update 455 B (the Tune scroll, as in the table above); every other update under 125 B. Last `Stats`
  line: `bytes_retransmit=45 bytes_invalid=7` (cumulative over the session, cause not looked into).
- **Bench wiring:** the hotend and bed thermistors were swapped when the run began. Step 5 as written sent
  `M104 S200` (Claude; Ken had said no heating and stopped the call, which had already run); the hotend heater
  heated, the bed sensor read it (bed reading 20 to 62 C with bed target 0 and pwm 0), `TURN_OFF_HEATERS` stopped
  the heater. Ken swapped the thermistors back. The step 5 text still says `M104 S200`.
- **Sensor and heater check after the swap** (Ken's request): `M104 S80`, extruder sensor 40 to 87.4 C peak, then
  80.9 C, bed sensor flat at 20.4 C; then `M140 S30`, bed sensor 20.4 to 32.5 C, extruder only cooling; heaters
  off. The overshoot is on the pre-change Marlin MPC constants and bed PID that Ken had copied into
  `firmware/printer-configs/voxelab-aquila-kalico.cfg` that session (uncommitted at the time of writing).

- **Encoder rate on fast spins** (2026-12-07, Move X edit open, printer cold). Ken: his fastest spins never left
  0.1 a detent. Temporary logging in the kit only (`RATEDBG` in `Rate.multiplier`: detents in the window,
  multiplier, ms since the previous detent; `BTNDBG` in `buttons.py`: receive time, new states, states in the
  message), removed by re-running `setup.sh`.
  - Round 1 (8/14/22 in 0.2 s, ×5/×10/×100), Ken's 3 to 4 fast bursts: 31 detents, at most 4 in any 0.2 s, ×1
    throughout. Gaps between detents 8 to 1695 ms, most 170 to 1100; the shortest (8 to 52 ms) single, between
    longer ones. Split at gaps over 250 ms: runs of 5, 3, 4 and 8 detents at 8, 14, 15 and 11 a second. (The
    previous session's log, 46 detents without gaps: at most 3 in any 0.2 s.)
  - Round 2, same rule: a slow revolution (about 17 detents, one at a time), then three fast ones (Ken: not sure each
    was exactly a revolution): 19 detents in 258 ms (about 74 a second), 16 in 321 ms (50), 12 in 223 ms (54). The
    rule reached ×10, ×10 and ×5. At most 3 states in one `buttons_state` message (the MCU keeps 8 and drops new ones
    when full, `buttons.c` L48), so no state was dropped. Pin changes per detent: 4 for most; 6, 7, 9 and 10 seen
    (bounce; a detent lost each time).
  - Replay of those spins (Move X, mm, net; largest single detent in brackets). "ProUI model": a script modelling
    `KT-Oct-2026`'s `get_encoder_state`/`encoderReceiveAnalyze`/`get_encoder_delta` (pins read every 1 ms outside the
    10 ms lockout, 4 pin changes per detent spread evenly over detent times smoothed over 3); reads every 0.5 to 4 ms
    changed its results by under 3 mm. "Gap": x10/x200/x1000 at 40/75/105 a second from one gap.

    | Spin | ProUI model | 8/14/22 in 0.2 s | 4/8/11 in 0.1 s (option 2) | Gap |
    |---|---|---|---|---|
    | Round 1, 8 detents, 11/s | 1.2 (0.5) | 0.8 (0.1) | 1.7 (1.0) | 101.6 (100) |
    | Round 2, 19 detents, 74/s | 4.3 (0.5), 11 detents counted | 9.7 (1.0) | 187.3 (20) | 465.3 (100) |
    | Round 2, 16 detents, 50/s | 4.9 (1.0), 12 counted | 5.2 (0.5) | 88.4 (20) | 365.5 (100) |
    | Round 2, 12 detents, 54/s | 4.3 (1.0), 10 counted | 3.2 (0.5) | 9.3 (1.0) | 27.4 (20) |

  - Ken on the kit: option 2, "a really fast spin still caps, but below that it's better but still slow"; the gap
    rule, "these jumps don't feel like ProUI". Ken remembers ProUI as fast enough to overshoot often; the model does
    not show that on Move X (not checked on a ProUI printer). Ken chose option 2 for now, to fine-tune later.
  - Provenance: option 2's and the gap rule's x10/x200/x1000 came from an old ProUI snapshot
    (`MriscocProUI/.kilo/worktrees/confused-krill`, `lcd/e3v2/common/encoder.cpp`). `MriscocProUI`
    `KT-Sep-2026-MPC-side` uses x5/x25/x135; Ken's current build (`projects/Marlin`, `KT-Oct-2026`) uses x5/x10/x100.
  - Python unit tests after the change: 459, OK, 8 skipped. `./gradlew :app:testArm64DebugUnitTest` not run (no JDK
    on this PC; it runs the Kotlin tests only).

- **Encoder ladder G** (2026-12-13, Move X edit open, printer cold). Ken: option 2's middle speeds still slow. The
  2026-12-07 raw logs were lost (scratchpad), so candidates were compared on modelled evenly paced spins at that
  entry's speeds, which read low against the real spins (option 2 on 16 detents at 50 a second: 13 mm modelled,
  88 mm logged). Candidates, window and detents for each step:
  - option 2: 0.1 s, 4/8/11 → ×10/×200/×1000
  - B: 0.1 s, 2/4/6/8 → ×2/×10/×50/×200
  - C: 0.15 s, 3/5/7/9/11 → ×2/×5/×20/×100/×500
  - D: 0.1 s, 2/3/5/7/9 → ×2/×5/×20/×100/×500
  - E: 0.1 s, 2/3/5/7/9 → ×5/×10/×50/×200/×1000
  - F: 0.1 s, 3/4/6/8/10 → ×5/×10/×50/×200/×1000
  - G: 0.15 s, 3/4/6/9/12 → ×5/×10/×50/×200/×1000

  Modelled Move X mm (largest detent in brackets), mean of 20 runs, gaps jittered ±40 %:

  | Spin | option 2 | E | F | G |
  |---|---|---|---|---|
  | 5 detents, 8/s | 0.5 (0.1) | 0.9 (0.5) | 0.5 (0.1) | 0.5 (0.1) |
  | 8 detents, 11/s | 0.8 (0.1) | 2.5 (0.5) | 0.8 (0.1) | 1.2 (0.5) |
  | 8 detents, 15/s | 0.8 (0.1) | 3.8 (1) | 0.9 (0.5) | 2.7 (1) |
  | 8 detents, 20/s | 0.8 (0.1) | 5.2 (1) | 2.1 (0.5) | 4.7 (1) |
  | 8 detents, 25/s | 1.3 (1) | 6.4 (1) | 3.4 (1) | 5.6 (1) |
  | 10 detents, 35/s | 6.8 (1) | 12.0 (5) | 7.4 (1) | 23.3 (5) |
  | 12 detents, 54/s | 9.3 (1) | 55.4 (20) | 33.5 (5) | 81.2 (20) |
  | 16 detents, 50/s | 13.3 (1) | 70.2 (20) | 41.1 (5) | 86.2 (20) |
  | 19 detents, 74/s | 201.6 (20) | 452.6 (100) | 234.9 (100) | 661.7 (100) |

  B, C and D in the same model, 8 detents at 15 and at 25 a second: B 1.5 and 1.9 mm, C 1.3 and 1.8, D 1.6 and 3.2.
  - Claude proposed G over E (E gave occasional ×5 detents at 8 a second); Ken: yes.
  - Ken's feel test on the kit, general spins: "this is much better". Logged with temporary `RATEDBG` (detent time,
    direction, detents in the window, multiplier) in the kit's `menu.py` and `BTNDBG` in its `buttons.py`; the
    detent lines are in `docs/dev/test-data/2026-12-13-encoder-rate.log`. 243 detents in 18 spins (split at gaps
    over 0.25 s or a change of direction), 15 to 53 a second; ×1000 never reached. Replayed by
    `docs/dev/pc-harness/rate_replay.py` (units of 0.1 mm, before the 0 to 220 clamp; largest multiplier in
    brackets):

    | Spin | Detents | Per second | option 2 | G |
    |---|---|---|---|---|
    | 1 | 17 | 27 | 89 (x10) | 367 (x50) |
    | 2 | 7 | 27 | 34 (x10) | 47 (x10) |
    | 3 | 25 | 21 | 88 (x10) | 359 (x50) |
    | 4 | 15 | 53 | 503 (x200) | 1277 (x200) |
    | 5 | 6 | 17 | 6 (x1) | 27 (x10) |
    | 6 | 11 | 35 | 74 (x10) | 287 (x50) |
    | 7 | 18 | 23 | 54 (x10) | 207 (x50) |
    | 8 | 18 | 20 | 45 (x10) | 184 (x50) |
    | 9 | 11 | 23 | 29 (x10) | 64 (x10) |
    | 10 | 6 | 16 | 6 (x1) | 23 (x10) |
    | 11 | 5 | 22 | 5 (x1) | 22 (x10) |
    | 12 | 19 | 44 | 154 (x10) | 2037 (x200) |
    | 13 | 25 | 22 | 25 (x1) | 194 (x10) |
    | 14 | 20 | 19 | 38 (x10) | 135 (x10) |
    | 15 | 10 | 33 | 37 (x10) | 157 (x50) |
    | 16 | 10 | 28 | 55 (x10) | 197 (x50) |
    | 17 | 11 | 31 | 65 (x10) | 282 (x50) |
    | 18 | 9 | 18 | 36 (x10) | 98 (x50) |

  - Python unit tests after the change: 459, OK, 8 skipped.

- **Move Extruder and Cooldown at 100 C** (2026-12-13, kit at 60b2368, filament unloaded). Ken asked to test both
  without heating to melt temperature: the kit's `printer.cfg` had `min_extrude_temp: 90` (repo: 180) for the run,
  restored after; the screen's guard reads Klipper's `can_extrude`, so it followed. `M104 S100` from `gcode.py`:
  90 C reached 36 s after the command, peak 104.4 C, then 99.8 to 101.3 C.
  - Cold (about 21 C): Move Extruder refused with "Hotend too cold" (Ken).
  - At 100 C: Ken set about -23, clicked, then about +15, clicked. Drive gear turned back then forward, screen
    numbers as expected (Ken). `GET_POSITION` afterwards: toolhead and gcode E 15.5, the value shown (the second
    edit opened at the first's value and sent the change).
  - Cooldown from Prepare: extruder target 100 to 0 in the stats line, temperature falling (86.6 C at the last line
    read); bed target stayed 0. Ken: "it went to 0 and is cooling now".
  - Kit `menu.py` matched the repo's (the `RATEDBG` lines were gone by this run).

Still open: Hotend Temp and Bed Temp edits not run on PC (same rate code as Move X with a 1-degree unit; ladder G
gives ×5 to ×50 at middle speeds, 5 to 50 degrees a detent on Hotend Temp; the GATE uses Tune), the Tune scroll
feel (menus take no rate: one row a detent), and slow single-detent turning and a hard spin with ladder G (not
tried separately). Ken, 2026-12-13: "if it's all the same spin feel we can just move on".

### D. Screen timeout (2026-12-16, Claude Sonnet 5.5)

Built as designed, one commit: `screen.brightness()`; `screen_timeout` and `brightness` options (config errors out of
range); `_wake()` and the deadline in `__init__.py`; `addons_version` 16 to 17. Unit tests: group Screen timeout
(18). Three existing tests moved: a whole page is now portrait, brightness, clear. Python suite: 477, OK, 8 skipped.

PC run (2026-12-16, kit with `screen_timeout: 1`, `brightness` default; lines in
`docs/dev/test-data/2026-12-16-screen-timeout.log`):

- Dark after a minute idle, fully dark not dimmed (Ken). INFO lines "screen dark after 1 min idle" and "screen awake".
- A turn lit it on the main page, selection unmoved (Ken). A click on a main-menu button while dark lit it, beeped
  and opened nothing (Ken).
- A print started while dark (script through `klippy.sock`): the screen lit on the print page. Cancelled while dark:
  it lit on the main page (Ken: "went to the main screen after you canceled").
- `brightness: 127` looks about the same as ProUI (Ken), so 127 stays the default.
- Not run on the PC: the default 10 minutes (unit test only), and the brightness frame bytes (klippy.log does not
  log them; the unit tests check them).

Guessed: a dropped input (made for the old page) still wakes the screen and restarts the countdown, as an accepted
one does. A wake from a failed `state.read` leaves the brightness resend to the next tick.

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
  Do it while the printer is next to the PC (Ken, 2026-12-13), as step E after D. Design below (rulings 2026-12-16).

- **MPC dwell time** (Ken, 2026-12-07; a missed feature). Not in Kalico's MPC (see the `voxelab-aquila-kalico.cfg`
  header, where Marlin's MPC dead-time and side-mass are listed as values that do not carry over). Not worked out yet.
  Remote work over Mainsail, so it can wait for the garage (Ken, 2026-12-13).

- ~~**Knob fast-spin acceleration** (Ken, 2026-12-07; a missed feature). In the PC test (step 6) a fast spin on the
  babystep stayed at 0.01 a detent. That is the design (babystep is live and never accelerated, see the babystep
  rule above), so Ken misses acceleration there. The x5, x10, x100 rate steps for `accel` items (temperatures) were
  not run at a fast spin (heating). Decide whether babystep gets a gentler acceleration, and keep the 1.00 limit.~~
  Dropped (Ken, 2026-12-13): 0.01 a detent stays, since the babystep should never change by much at once.

- **Faster refresh, if the bandwidth is there.** Not before the printer moves to the garage (Ken, 2026-12-13).
  The status tick is 1 s (`TICK`) and the screen link runs at 115200 baud (`baud:` option, about 11.5 KB/s). Once
  step B's bytes per tick are measured idle and while printing, test higher screen baud rates (the DWIN firmware's supported rates, the MCU's USART3, and a shorter
  `TICK`) and keep the fastest that draws cleanly. The measured update sizes (28 to 71 B) say a faster tick fits
  easily at today's rate; the open question is whether a menu redraw feels better at a higher baud rate.
  Measure bytes per tick while printing first (moved here from the GATE, Ken 2026-12-17: the lines log only at
  DEBUG, so measure on the PC).

### Tramming wizard: step E design (rulings, Ken, 2026-12-16)

Questions drafted 2026-12-13 (Claude Opus 5.5), answered by Ken 2026-12-16. Scope: step E, after D. The fork-only
DWIN package plus `[screws_tilt_adjust]` in `voxelab-aquila-kalico.cfg`; nothing upstream. Add the tramming items to
the scope worksheet.

Background. ProUI (`KT-Oct-2026` `Marlin/src/lcd/dwin/proui/dwin.cpp` 2667-2835, menu 3430-3467): `M420 S0`, `G28 O`,
probes the four corners at `BED_TRAMMING_INSET_LFRB {35,35,35,35}`, names only the worst corner ("Raise"/"Lower")
against the average, tolerance 0.05 (`BED_TRAMMING_PROBE_TOLERANCE`), "Corners leveled / Tolerance achieved!".
Kalico's `SCREWS_TILT_CALCULATE` (`klippy/extras/screws_tilt_adjust.py`) probes all screws in one command (with
`auto_attach_detach: True` the probe attaches once, so no attach macro), against screw 1 as base. `get_status` gives
per screw `z`, `sign`, `adjust` ("HH:MM") and `is_base`, but not the gap in mm. Screw coordinates are **nozzle**
positions, chosen so the probe sits over the screw. Its `MAX_DEVIATION` raises an error, so we don't use it.

Rulings:

1. **Output:** a turn amount for every screw, front-left fixed as base (Kalico's method). No "Calculate Average".
2. **Words:** "Raise" / "Lower" for that bed corner, plus the turn ("Raise 00:15"). The screen computes direction and
   turn from each screw's `z` against the base (the knobs are turned from below, so CW/CCW would read reversed).
   Pitch from the M4 thread (0.7 mm a turn); handedness doesn't matter. `screw_thread: CW-M4` in the config.
3. **Screw positions** (Ken): screw centres 32 mm from each adjacent edge of the 235 bed: (32,32), (203,32),
   (203,203), (32,203), order FL, FR, BR, BL. Config (nozzle = screw - probe offset {4.5, 26.5}): (27.5,5.5),
   (198.5,5.5), (198.5,176.5), (27.5,176.5); all within travel (the offset turned out {6.5, 26.5}, below). **Verify with a printer move first** (nozzle over
   each screw centre, then the probe offset at a plate corner: Ken, 2026-12-17, since the probe can't be sighted
   over a screw and the offset is the only unknown, the same for all four). The numbers here
   are the Marlin-origin guess; the printer move found the machine's own, in the E entry below.
4. **Bed heat:** none; trams cold, as ProUI.
5. **Menu** (Prepare > Bed Tramming): Back, Tramming Wizard, then Front-Left, Front-Right, Back-Right, Back-Left,
   Center as paper-test moves: nozzle to the screw centre (32 mm points above; Center 117.5,117.5) at Z0, no probe.
   Home first if not homed. No checkboxes, no inset edit.
6. **Start:** refused while printing. "Start Tramming Wizard?" popup. Then `BED_MESH_CLEAR`, home only if not homed
   (ProUI's `G28 O`), `SCREWS_TILT_CALCULATE`.
7. **While probing:** a "Probing..." page; the knob is ignored. No cancel (only an emergency stop could interrupt).
8. **Results page:** four blocks placed as the screws sit on the bed (FL bottom left, labelled "base"), each Raise /
   Lower and the turn in red, or "OK" in green within tolerance. Again (re-runs, no popup) and Done. All OK:
   "Corners leveled / Tolerance achieved!" and "Re-run bed mesh".
9. **Tolerance:** 0.05 mm from the base, an option under `[dwin_display]`.
10. **Mesh** (amended 2026-12-17, see 14): only the active mesh is cleared; the saved profile is untouched. Leaving
    the Bed Tramming menu loads it back (14); the success page's "Re-run bed mesh" stays the reminder to redo it.
11. **On error** (attach fails, samples out of tolerance past retries): "Tramming failed" plus Kalico's message cut
    to fit, Back to Bed Tramming. The probe's own detach logic decides where it ends up.
12. **Detach first** (Ken, 2026-12-17, after the review of `233cdaa..38298d1`): a paper-test move runs `DETACH_PROBE`
    before it moves. Kalico skips `multi_probe_end` when probing raises an error, which leaves the Klack on the
    carriage; `DETACH_PROBE` does nothing when the probe is docked.
13. **Never down before across** (Ken, 2026-12-17): a paper-test move rises to the larger of the toolhead's Z and the
    5 mm clearance, then goes across in XY, then down to Z0. The script is given the toolhead Z, as it is `homed`.
14. **Mesh back** (Ken, 2026-12-17): leaving the Bed Tramming menu runs `BED_MESH_PROFILE LOAD=default`, only if a
    wizard run or a paper-test move happened during that visit. A load error goes to the status line.

**Gate E** (Ken): the screw positions check out by printer move (ruling 3); with one knob put about half a turn off,
following the screen's amounts and pressing Again brings all four to OK by the second round; the paper-test corners
then drag about the same at each screw. Result goes in this plan.

### E. Screw positions and the X scale (2026-12-16, Claude Sonnet 5.5)

Step 1 and 2 of step E, on the printer (PC kit `.local/step-e-kit`, klippy on `/dev/ttyUSB0`, plate on). Ken judged each
position by eye, nozzle at Z2 to Z6, to about 0.5 mm. Nothing committed yet.

- **X ran 0.86% long.** With `rotation_distance: 40` the plate's front corners read X2.5 and X235.5 (233 commanded, 235
  by tape; Y exact: 0 to 235). Ken: stock Aquila, never touched. I first set 39.66 (the wrong way: a smaller number
  gives more steps a mm); the right corner then read about 3 mm short of 238. `rotation_distance: 40.34` (40 x 1.0086)
  puts the corners at (2.5, 0), (237.5, 0), (237.5, 235), (2.5, 235), confirmed again after Ken tightened the X belt.
  Cause not found (a Marlin EEPROM `M92 X` the config lacks is a guess).
- **X0 is 2.5 mm left of the plate corner** (Ken's adjustable endstop); Y0 is on the edge. Left as is.
- **Screws, nozzle over each centre** (new scale): front-left (34.5, 32), front-right (205.5, 32), back-right (205.5, 202
  to 203), back-left (34.5, 202 to 203): 32 mm from each side edge, 32 or 33 from the back edge (Ken: the bed is
  machined, so 203; a 1 mm error moves a reading about 0.002 mm, far under the 0.05 tolerance). The plate centre is
  (120, 117.5), not 117.5.
- **Probe dock moved with the scale.** Dock and insert 247 to 249.1, approach, extract and detach 200 to 201.7
  (`(old + 2) * 1.0086 - 2`). Ken checked the pick-up point by moving there at Z20 ("as it was"); `G28` then ran the
  attach and detach cycle clean (probe DOCKED, no error). Ken has not yet said how the detach looked.
- **Probe offset check (2026-12-17, Ken watching; `docs/dev/test-data/2026-12-17-probe-offset.log`).** With the probe
  attached and the nozzle at (233, 208.5), the pin was 2 mm short of the back-right corner (237.5, 235) in X; it sat on
  the corner at nozzle X231. So **`x_offset` is 6.5, not Marlin's 4.5**. Y held at 26.5 (a fuzzy read: the Klack pin is
  longer in Y than in X). Ken then put the bare nozzle over all four plate corners, (2.5, 0), (237.5, 0), (237.5, 235),
  (2.5, 235): on each, which confirms the X scale and the 2.5 mm origin. The back-left probe check was dropped for
  that.
- Config now: `rotation_distance` 40.34, the dock positions, `x_offset` 6.5, and `[screws_tilt_adjust]` at
  screw (machine 34.5 or 205.5, 32 or 203) minus {6.5, 26.5}: (28, 5.5), (199, 5.5), (199, 176.5), (28, 176.5). klippy
  restarts on it clean. Not yet shown to put the probe over a screw: that is gate E's wizard run, where the readings
  agree or they don't.
- Not done: the menu and wizard code (step 3).
- Follow-ups for `open-issues.md`: `safe_z_home` `home_xy_position` 113, 91: the plate centre is (120, 117.5), so with
  offset {6.5, 26.5} the nozzle wants (113.5, 91), half a millimetre off, and its comment still says 4.5; `[bed_mesh]`
  `mesh_min` and `mesh_max` assume X0 is the plate corner.

Guessed: the back screws at Y203 (Ken's eye said 202 at Z2); the dock values from the 0.86% scale, not measured; the
Y offset kept at 26.5 on a fuzzy pin read; `horizontal_move_z: 5` and `speed: 150` in
`[screws_tilt_adjust]`.

### E2. Tramming menu and wizard code (2026-12-17, Claude Sonnet 5.5)

Step 3 of step E: the code for rulings 1 to 11, on the PC only. Nothing run on the printer's motion yet: that is gate E.

- **New `tram.py`:** the four corner names, the nozzle positions (each `[screws_tilt_adjust]` screw plus the probe
  offset, then their middle, read once into `state.limits["tram"]`, so the paper-test points follow the config: with
  offset {6.5, 26.5} they are (34.5, 32), (205.5, 32), (205.5, 203), (34.5, 203) and the centre (120, 117.5)), and
  `evaluate`: per screw the height against the base's, "Lower" when higher, "Raise" when lower, OK within
  `tramming_tolerance` (new `[dwin_display]` option, default 0.05), the turn text being Kalico's own `adjust`.
- **Menu:** Prepare gains Bed Tramming (only when `[screws_tilt_adjust]` has four screws) after Disable Steppers:
  Back, Tramming Wizard, Front-Left, Front-Right, Back-Right, Back-Left, Center. Tramming Wizard asks "Start
  Tramming Wizard?" in the stop popup's style (own title and icon), Cancel selected.
- **Wizard** (`menu.Wizard`, a stack entry like a popup): `tram_probing` ("Probing...", knob ignored), then
  `tram_result` (four blocks as the screws sit, Again and Done, Done selected when all are level) or `tram_failed`
  (Kalico's first error line wrapped to six lines of 32, Back). Again runs it again with no popup; Done and Back
  return to the Bed Tramming menu. A report arriving after a print reset the UI is ignored.
- **Actions:** `tram` is `BED_MESH_CLEAR`, `G28` only if X, Y and Z are not all homed, `SCREWS_TILT_CALCULATE`, then
  the results read from `screws_tilt_adjust`'s status and reported to the display; an error reports its first line
  (never the previous run's results). `tram_move` is `BED_MESH_CLEAR`, homing if needed, then in a saved gcode state
  Z5, X and Y, Z0 at ProUI's feeds (F300, F5000, F300).
- Tests: 525 pass (the 48 new ones cover the arithmetic, scripts, runner, menu walk, wizard pages and the display
  receiving a result, a failure, a shutdown, a late report and a dark screen). Writing them found a bug: the two
  pages with nothing to diff fell into the menu diff and crashed the draw. `addons_version` 18. Klippy started on
  the kit (`.local/step-e-kit`, package synced) loads it under Kalico and draws the main menu; no printer move.
- Not done: the scope worksheet (the tramming items are not in it yet); Gate E's wizard run.

Guessed: the paper-test moves clear the active mesh, as ProUI's do (`M420 S0`), since a mesh would bend what the paper
feels; Z5 first and Z0 last at F300, ProUI's; icons from the standard set (Step for the wizard and the menu entry,
Axis for the corners, Leveling for the popup) since the custom corner icons may not be on the screen's card; the
result colours are plain red 0xF800 and green 0x07E0; the layout (blocks 120 wide at y 44 and 128, buttons at y 300,
the Back button centred as ProUI's Continue) is my own, never seen on the screen; a screw is OK at exactly the
tolerance; Done is selected when all four are level, else Again; a shutdown during probing still reaches the wizard
as a failure.

### E3. Review rulings 12 to 14 (2026-12-17, Claude Sonnet 5.5)

The three rulings Ken made on the review of `233cdaa..38298d1`, on the PC only; nothing run on the printer.

- **Detach (12):** `tram_move`'s script is `BED_MESH_CLEAR`, `G28` if not homed, `DETACH_PROBE`, then the saved-state move.
- **Rise (13):** `actions.script(effect, homed, z)`; the runner reads the toolhead's `homed_axes` and commanded Z in one
  call. The `G1 Z5 F300` is left out when Z is already 5 or more, so a move never descends before the XY leg; the Z0
  at the end is unchanged.
- **Mesh back (14):** a new effect `mesh_load` (`BED_MESH_PROFILE LOAD=default`). The UI notes a visit to the Bed
  Tramming menu as tramming when the wizard is confirmed or a paper-test move is clicked; Back out of that menu then
  returns `mesh_load` and clears the note. A failure of it goes to the status line like any other effect (it is not a
  tram effect). A reset (a print started) forgets the note.
- Tests: 9 new and 2 changed in `test_dwin_display.py`: script lines, the rise by Z, the runner reading Z, a failed load, and
  a new group `TramMeshReloadTests` (nothing ran, a move, the wizard, once only, a reset). The whole Python suite: 534
  pass, 8 skipped. `addons_version` 19.
- Not done: Gate E's wizard run on the printer, which is Ken's.

Guessed: `DETACH_PROBE` goes after the `G28` when the printer is not homed, not before (it moves, so it needs the axes
homed first; a Klack left on the carriage is then put back before the move); with the axes unhomed the height is
unknown after `G28`, so the move always rises to Z5 (which may be a drop from the homing height, with the nozzle over
the bed centre); the commanded Z is compared with 5 as it is, without the babystep offset; the saved profile's name is
`default` as Ken wrote it, and a printer without one gets the status-line error on leaving; a print starting while the
menu is open forgets the note and loads nothing, since the print's own start does the mesh.

### E4. Gate E wizard run on the printer (2026-12-17, Claude Sonnet 5.5)

Printer run by Ken; APK from CI run 50097870605 (`da8b2d1`, addons_version 19) installed over the old one by `adb install -r`
(same signing key, data kept).

- **The phone's `printer.cfg` was behind the repo.** It lacked `[screws_tilt_adjust]`, the X scale 40.34, the probe X offset
  6.5, the dock positions and the speeds and heater values. Uploaded the repo file through Moonraker, keeping the phone's
  `[dwin_display]` and `[virtual_sdcard]`; Klipper restarted `ready`. The old file is in `.local/phone-printer.cfg`.
- **The knob was dead** because the phone's `[dwin_display]` was empty (the app does not add the knob pins). Added
  `encoder_pins`, `click_pin`, `encoder_steps_per_detent` and `beeper_pin` as in "Knob and beeper"; knob and click then worked.
  `firmware/printer-configs/voxelab-aquila-kalico.cfg` has no `[dwin_display]` section, so a fresh phone needs the same by hand.
- **Result (Ken):** the wizard works as it should.
- **Front-left retries.** Four runs in `klippy.log`: front-left, the first point probed, had its two samples 0.015, 0.015,
  0.0125 and 0.0125 mm apart against `samples_tolerance` 0.0125, so runs 1 and 2 retried once; the other three corners
  agreed to within 0.005 and never retried. The retried pair agreed within 0.0025, and the tilt readings are the same
  either way. Ken: leave it. Cause not found.
- **Paper-test move (Ken):** fine; it detaches the probe when it is attached (ruling 12 holds on the printer).
- **Round two (Ken):** all four read OK by round two with one knob put about half a turn off.
- **Mesh back (Ken):** leaving the Bed Tramming menu after a run shows the status line as it should (the phone has no
  saved `default` mesh, so this was the load error; ruling 14).

**Gate E passed** (Ken, 2026-12-17). The paper-test corners' drag was not reported separately.

Guessed: nothing new in the code; the knob pins are the plan's own values.

### E5. Review decision and worksheet (2026-12-17, Claude Sonnet 5.5)

**No review of `233cdaa..2acf022`** (Ken, 2026-12-17). `233cdaa` is config and test data; `38298d1` was reviewed
(rulings 12 to 14); `2acf022` is the small fix for those rulings, covered by Self-Review and by Gate E on the printer.
The risks a review would check (the unhomed drop to Z5, the commanded Z compared without the babystep offset) are on
E3's Guessed line.

Worksheet: set to `printer` the eight tramming items built and run: Prepare > Bed Tramming, Tramming Wizard, the
Start Tramming Wizard popup, the four corners and Center. Not built, left alone: Home Z, Manual Tramming, Calculate
Average, Bed Screw Inset, and the toolbar entry.

Guessed: the corners and Center are `printer` on the strength of "paper-test move: fine"; their drag was not reported
separately.

### GATE. The print from the phone (2026-12-17, Claude Opus 5.5)

Printer run by Ken from the phone (APK `da8b2d1`, addons_version 19); logs in `.local/gate/`, the lines that matter in
`docs/dev/test-data/2026-12-17-gate-timer-too-close.log`.

- **Second start: completed.** `GXP chainring spacer v1_KLIPPER-COLD-x6.gcode`, 57 min cold, started from the knob, no
  errors. `srtt` 6 to 12 ms; `bytes_invalid` flat at 483 (all of it before the print); `bytes_retransmit` 1109 of
  10.5 MB written (soak: 595 of 15.3 MB). The screen went dark twice after 10 min and lit on a turn; Tune drew.
  Not seen: the end of the print lighting the screen (Ken turned the knob first). Bytes per tick: not measured
  (DEBUG-only lines); moved to "Later".
- **First start: MCU shutdown, `Timer too close`,** 0.14 s after the confirm click, as the print's first `G28` began.
  `srtt` 9 ms, no retransmits: the link was healthy.

**Cause: the click's beep-off message reached the MCU after its time, held back by screen writes.** From the send and
receive dumps (clock converted to host time):

- The click at 357.77 queued the beep: on at 357.876, off at 357.896 (`BEEP_LEAD` 0.1 s, `BEEP_TIME` 0.02 s). Klipper's
  `set_digital` gives the off message a `minclock` of the on time, so it may leave the host only in the 20 ms between
  357.876 and 357.896.
- In that window the link was full of screen writes: the click's main-page redraw (682 bytes in 15 writes, 357.78 to
  357.85) and, from 357.868, the print-page redraw (877 bytes; 10 of its 19 writes went first). `dwin_write` goes out with `reqclock` 0, and Klipper's serial queue
  always sends the lowest `reqclock` first, so every screen write went ahead of the beep-off. Its window was the busy
  part of the second redraw; it left at 357.904, 8 ms late, and the MCU shut down at 357.913 on adding a timer already
  past.
- Not the Z move or the TMC traffic: the Z enable and first step were scheduled for 358.06, 0.15 s after the
  shutdown, and `tmcuart_send` is untimed.
- The previous click (354.38, Files > confirm) shows the normal case: off sent about 20 ms before its time.
- The second start drew the same two pages after the confirm click (main, then print); it won the race by timing.
  Any click whose beep window lands on a redraw can lose it, and a print start always redraws twice.

Klipper's own displays send their bytes at `BACKGROUND_PRIORITY_CLOCK`, which the serial queue sends only when no
timed message is due. That is step F. It also keeps screen bursts from delaying homing's `trsync` timeouts, which
have never failed here. Left as is: the 20 ms window itself (after F only small untimed messages, button acks, clock
queries and TMC reads, can come before the beep-off), and the wasted main-page draw after the confirm click (harmless
once the writes yield).

Rulings (Ken, 2026-12-17): the GATE is **not passed**; the long print and the link numbers stand. Fix as step F;
re-gate with ten knob starts and one print left alone to its end (Steps, F). Bytes per tick move to "Later".

Worksheet: Print, the file list and the Tune button set to `printer` (GATE run); the confirm-to-print popup set to
`doing`, back to `printer` at the re-gate.

Guessed: none in code; the reading above rests on the dump alone (no reproduction).

### F. Screen writes at background priority (2026-12-17, Claude Sonnet 5.5)

`link.py`: `dwin_write` and `dwin_query` are sent with `reqclock=BACKGROUND_PRIORITY_CLOCK` (`0x7fffffff00000000`,
defined in the module). Nothing else changed: credit, chunking, order on the one command queue, `BEEP_TIME`,
`BEEP_LEAD`. `addons_version` 20. The fake MCU's `FakeCommand.send` records each send's `reqclock`; the new
`LinkTests` test checks that a flush's 5 writes and all its queries (refill and closing) carry the background value.

Tests: `test_dwin_display` 317 OK; full Python suite 535 run, OK, 8 skipped. Not run on the phone: the re-gate
(Steps, F) is Ken's, with the CI APK build of this commit.

Guessed: both `send` calls take `reqclock` as a keyword on the hosts' `CommandWrapper` and `CommandQueryWrapper`
(checked in the bundled `mcu.py`; Kalico's is the same per the spec, not read here). The query's `retry` is left at
its default.

### GATE re-run after F (2026-12-17, Claude Opus 5.5)

Printer run by Ken from the phone (APK `e352661`, addons_version 20); full logs in `.local/regate/`, the lines that matter
in `docs/dev/test-data/2026-12-17-regate-f.log`.

- **Ten knob starts, each stopped from the print page with confirm: no errors.** One Klippy session (16:27). Six were
  stopped at the first `G28`, four further into the file. No `Timer too close`, no shutdown, no lost communication;
  every such line in the phone's `klippy.log` comes from the sessions before the re-gate. `srtt` 5 to 9 ms;
  `bytes_retransmit` 0 to 50 over 572 KB written; `bytes_invalid` flat at 17 (all of it at connect).
- **Run 11, the knob left alone:** a 180 s dwell file with `screen_timeout: 2` (Ken's stand-in for a cold print longer
  than the 10-minute default). The screen went dark about 121 s after the start ("screen dark after 2 min idle"), the
  print finished at about 178 s, and the screen lit on the main page ("screen awake", then a main-page draw). `srtt` 5 to
  7 ms; `bytes_retransmit` 0; `bytes_invalid` flat at 483 from the first stats line, before the print, as at the GATE.

**GATE passed** (re-gate criteria in Steps, F; read by Opus from Ken's data, 2026-12-17). The failure that stopped the
GATE did not come back in ten starts, the link numbers are in line with the soak run and the GATE's long print, and the
end of a print lit the screen on the main page, which the GATE had not seen. The hour-long print and Tune during it
stand from the GATE's second start. Run 11 used a short dwell file, not a cold print with the heaters and steppers
working while the screen was dark; the GATE's 57-minute print already covered that.

Worksheet: the confirm-to-print popup set back to `printer`; the Stop button and the stop-print popup set to `printer`
(ten stops on the phone; Stop during a long `M109` wait still untested).

Guessed: none; no code changed.

### G. Control, Temperature and Restart (2026-12-21, Claude Sonnet 5.5)

Commit `2b04ab4`, built on `feat/dwin-control` after merging `aquila` in (the branch's plan copy kept). Not run on the PC or the
printer: the walk-through under "Steps, G" is Ken's.

- **Menus:** Control opens from the main page, with Temperature and Restart Printer. Advanced Settings (step H) and
  Info (step I) come with their steps. Temperature holds Hotend Temp, Bed Temp, Fan Speed (Tune's own rows, now
  built by shared functions in `screens.py`), MPC Settings and Bed PID Settings. `INFO` is a new row kind for the
  read-only values (`menu.Item`); a click does nothing and gives no beep (`Ui.on_info`, asked from `_on_click`).
  Bed PID Settings holds the autotune row, a Temperature row (60, 40 to the bed's top, held by `Ui` like the E
  counter, not saved) and Kp, Ki, Kd. MPC Settings holds the five constants, and the autotune row when the config
  defines `[gcode_macro MPC_TUNE_HOTEND]`.
- **Snapshot:** `state.read` gains `bed_kp/ki/kd` (gain x 255, as `printer.cfg` writes them) and `mpc_power`,
  `mpc_capacity`, `mpc_response`, `mpc_ambient`, `mpc_fan` (the fan's list gives its last, the full-fan value). A
  control without them gives `None`, drawn `---`. `state.limits` gains `mpc` (Kalico has registered `MPC_CALIBRATE`)
  and `mpc_tune` (the macro exists).
- **Autotune:** `tune.py` holds the scripts and reads the new values from `configfile`'s
  `save_config_pending_items` (section = the heater's name, options compared in lower case). `Actions` takes a
  fourth argument, `on_tune(rows, message)`, as `on_tram`; `DwinDisplay._on_report` is the one place both enter
  (the tramming report moved onto it). `menu.Autotune` is the page model: running (knob ignored), result, failed.
  Refused while printing with "Not while printing".
- **Restart:** `confirm_restart` runs `FIRMWARE_RESTART`. `SAVE_CONFIG` is the result page's Confirm.
- `addons_version` 21. Tests: `test_dwin_display` 383 run, OK; the full Python suite 601 run, OK, 8 skipped.

Guessed:
- **The result page carries its own question.** The spec says the "Save and restart?" popup opens over the results
  page. The popups are whole pages, so one on top would hide the values. The result page lists the values, asks
  "Save and restart?" and has the Confirm and Cancel buttons itself (as the tramming result has Again and Done).
  Ken sees this on the PC walk; changing it back to a window popup is a drawing change only.
- **Popup icons:** every new confirm popup uses the stop popup's icon (78) and its own title.
- **Icons from ProUI's header:** the plan's "Bed PID Settings (10)" is `ICON_PIDBed`, which `dwin_set.h` defines as
  `ICON_BedTemp` (47); the read-only rows use `ICON_PIDValue` (`ICON_Contact`, 57), the restart row `ICON_Reboot`
  (44).
- **MPC captions** are cut to fit beside the value cells ("Heater Power W", "Heat Capacity J/K", "Sensor Resp.",
  "Ambient W/K", "Fan Coeff. W/K"): a longer caption would be painted over by the value's padding.
- **Result rows:** the MPC result lists the four values `MPC_CALIBRATE` writes, not the heater power (the user's
  config value). Values are shown as Klipper stored them, cut to 22 characters.
- **A run with no new values** shows "No new values" on the failure page.
- **The MPC Settings item** is shown when Kalico has registered `MPC_CALIBRATE` (an MPC extruder), not on every
  Kalico config.
- **The running page** shows "Tuning..." and "actual / target" in the head font, redrawn each tick; nothing in
  the plan fixed its layout.

### G. PC walk-through, first part (2026-12-21, Ken; read by Claude Sonnet 5.5)

Kit `.local/step-g-kit` (Kalico, Aquila config, commit `2b04ab4`), the printer on the PC. Lines in
`docs/dev/test-data/2026-12-21-step-g-bed-pid.log`.

- **Hotend and bed targets set from Control > Temperature: work** (Ken).
- **Bed PID autotune at 60 from the knob: passed.** It ran 17 samples in about 45 minutes and converged at a
  power tolerance of 0.0193 (limit 0.02), with the power settling near 0.50. The screen followed it to the results
  page. Confirm ran `SAVE_CONFIG`: the kit's `printer.cfg` got the autosave block (`pid_kp` 34.813, `pid_ki` 0.415,
  `pid_kd` 729.763), klippy restarted, and the screen greeted again (`handshake ok`).
- **Cancel on the results page: skipped** (Ken). Covered by `test_cancel_leaves_the_values_pending` and the
  Control display tests.
- **MPC menu (values, no autotune row) and Restart Printer (Cancel, then Confirm): good** (Ken, same session).
- The klippy log has two `BlockingIOError` tracebacks from `gcode.py` `_respond_raw`: nothing reads the harness's
  console pipe, so the autotune's progress lines fill it. Seen in the PC harness only; not checked on the phone.

Guessed: none; no code changed.

### G. Review fixes (2026-12-21, Claude Sonnet 5.5)

Commit `98a159d`. The review of `15333ce..2b04ab4` found nothing Critical and two Easy findings, both fixed in it. Self-Review only; not
run on the PC or the printer.

- **A Kd of 1000 or more lost its leading digit** in Bed PID Settings (the value cells keep the last 7 characters).
  `bed_kd` is now rounded and drawn to one decimal.
- **The MPC result page showed the fan's whole coefficient list**, which overprinted its caption. It now shows the
  last value, the full-fan one, as the MPC menu does. The 22-character cut is gone: it was wider than the room beside
  a caption, and Kalico writes these values to six significant figures.
- `open-issues.md`: the entry on a job queued behind a running one now names `FIRMWARE_RESTART` and the bed autotune.
- `addons_version` 22. Tests: `test_dwin_display` 385 run, OK; the full Python suite 603 run, OK, 8 skipped.

Guessed: the cut is dropped rather than set to 15 (the task allowed either); stock Klipper's PID results are three
decimals and fit beside "Kp".

### H. Screen settings (2026-12-21, Claude Sonnet 5.6)

Commit `73db4e7`, built on `feat/dwin-control-h` (cut from `feat/dwin-control` at `ed4ea56`, before G's review
fixes). Not run on the PC or the printer: the walk under "Steps, H" is Ken's.

- **Menu:** Control > Advanced Settings holds Screen Timeout, Brightness, Enable Sound and Reverse Encoder. The
  last two are the new `TOGGLE` row kind.
- **Values:** `Ui.settings` holds the four. The `[dwin_display]` options (`sound` and `reverse_encoder` are new)
  set them at config time, and `klippy:ready` replaces each with its `dwin_*` variable when that is in range,
  else logs a warning. `menu.SETTINGS` holds each default and range once.
- **Save:** a click runs `SAVE_VARIABLE`. An edit closed at the value it opened with saves nothing.
- **Config:** `voxelab-aquila-kalico.cfg` gets `[save_variables]` with `~/printer_data/config/variables.cfg`. On
  the phone that folder doesn't exist, and the app's `patchSaveVariables` puts the file next to `printer.cfg`
  (read from the code, not run on the phone). A PC kit is not patched: point `filename` into the kit folder, or
  klippy stops at startup.
- `addons_version` 22. Tests: `test_dwin_display` 401 run, OK; the full Python suite 619 run, OK, 8 skipped. Both
  engines' `save_variables` read back the four values as written (run by hand, Klipper's file writer faked).
- **Merged** with G's review fixes (`feat/dwin-control` at `fae29df`): the plan was the only conflict.
  `addons_version` 23, since both builds numbered 22 hold different modules. Tests: `test_dwin_display` 403 run,
  OK; the full Python suite 621 run, OK, 8 skipped.

Guessed (none needs more than Self-Review):
- **Sound off:** the click that turns sound off still beeps, and the click that turns it on is silent: the beep
  comes before the click acts, as in ProUI.
- **Fast spins** multiply the step on Screen Timeout and Brightness, as on the temperature edits.
- **A print starting during a Brightness edit** leaves the new level for the session, unsaved.
- **The countdown** to dark now counts from the last wake with the current timeout, so a new timeout counts from
  the click that set it.
- **Reverse Encoder** is applied in `Ui.turn`, so step J's shutdown reader gets it without its own flip.
- **The "Not saved" notice** shows once per klippy run.
- **A checkbox variable** set by hand may be 0 or 1.
- **Brightness's icon (205, as the spec names it)** is a ProUI custom icon, which `ui.py` otherwise avoids since
  the screen's card may lack them. Check it on the PC walk.

### H. PC walk-through (2026-12-21, Ken; read by Claude Sonnet 5.6)

Kit `.local/step-h-kit` (Kalico, Aquila config, commit `ce40c62`, `[save_variables]` pointed into the kit), the
printer on the PC. Lines in `docs/dev/test-data/2026-12-21-step-h-walk.log`.

- **The checks under "Steps, H": passed** (Ken). The four values persist across Restart Printer; the log has one
  restart from the screen's popup, then a new handshake, and `variables.cfg` holds all four.
- **Brightness's icon (205) shows** on this screen's card, which settles that Guessed line.
- The klippy log has no tracebacks, errors or warnings.

Guessed: none; no code changed.

### I. Info page (2026-12-21, Claude Sonnet 5.6)

Commit `7f60f6b`. Not run on the PC or the phone: the check under "Steps, I" is Ken's.

- **Menu:** Control > Info, below Advanced Settings. `info.py` builds the page's lines; `__init__` asks for them only
  while the page is up, and a tick redraws the lines that changed.
- **KlipPocket version:** `addons_version` is not unpacked on the phone, so it is read from the app's installed-bundle
  marker (`.bundle_installed_version`, `_addons-<n>_`). A PC has no marker and shows `---`.
- **Firmware line on the phone:** the klippy logs from the phone say `Git version: '?'` (the bundle is not a git
  checkout), so the line will read `?` there.
- `addons_version` 24. Tests: `test_dwin_display` 415 run, OK; the full Python suite 633 run, OK, 8 skipped.

Guessed (Self-Review covers them):
- **Layout.** The spec says the rows are `INFO` rows. A version does not fit a row's seven value cells, and read-only
  rows in a menu would have to be scrolled, so the page is a menu holding only Back, with thirteen text lines under
  it, all on one screen. Ken sees this on the PC walk.
- Each version has a line of its own under its caption, cut to 28 characters; the MCU's build date and host fall off.
- **Captions:** "Link srtt", "Bytes retransmit", "Bytes invalid", "Address", "Dashboard", "Mainsail"; srtt in whole
  ms, which is the resolution Klipper reports.
- Ports 4400 and 4409 are constants, as the spec gives them.

### Two open issues (2026-12-24, Claude Sonnet 5.6)

The printer was not available, so none of this has run on it. `aquila` had only the CI speed-up to merge in
(`afb46fd`).

- **A queued job and a print** (`299734d`): the runner takes the gcode mutex itself and drops a job if the printer
  has left the base page it was asked on. The open-issues entry's proposal, a fresh snapshot alone, would have missed
  its own case: `print_stats` says "printing" only once `virtual_sdcard`'s work timer has run, after
  `SDCARD_PRINT_FILE` has released the mutex, and a waiting job can run first. So an active `virtual_sdcard` counts
  as a print too (read from Kalico v2026.11.00's `virtual_sdcard.py` and `reactor.py`). The toolhead, which the
  tramming scripts read, is now read under the mutex as well. `addons_version` 25.
- **E after a refused move** (`b8c7ba5`): `Actions` reports the failed effect, and the menu takes its change back
  out of E. A move from before Move was last opened is ignored.
- Found while reading that path, not fixed: a refused screen move skips its `RESTORE_GCODE_STATE`, so a refused E
  move leaves `G91`. In `open-issues.md`.

Guessed:
- A dropped job says nothing on the screen (one INFO line): the page it was asked on has gone.
- `Actions.clear()` on a page change stays, beside the new check.
- E is now the sum of the edits' changes, not the last edit's value, so a refusal during an open edit stays out.

### J. Restart after a shutdown (2026-12-24, Claude Sonnet 5.6)

Commits `f961f9e` (firmware) and `51d1bf2` (host). **Not run on the printer**: the checks under "Steps, J" are all
still to do, and the new firmware is not flashed.

- **Firmware:** as designed. Built with `scripts/build_aquila_dwin_firmware.sh`: 18196 B of 36864, and the dictionary
  lists `config_dwin_knob`, `dwin_knob_query` and `dwin_knob`.
- **Checked on the PC instead:** `docs/dev/pc-harness/dwin-knob.sh` compiles the decode and debounce code with stub
  pins: one detent reads +4, two back -4, bounces and a jump of both pins count nothing, a 3 ms glitch is no click,
  and a button held at the shutdown is none. Kalico's parser encodes the config command with `PB12`, `PB15`, `PB14`
  against the built dictionary. The pins, the 10 ms debounce and the task's wake-ups in shutdown are untested.
- **Host:** the `HALTED` page, the 50 ms poll and its input, and the old-firmware text. A queued job is dropped by a
  shutdown (the check from `299734d`); the restart itself is asked on the halted page and runs.
- `addons_version` 26. Tests: `test_dwin_display` 449 run, OK; the full Python suite 667 run, OK, 8 skipped.

Guessed:
- **Command names** `a_pin`, `b_pin`, `click_pin` and the bit masks (see the design above). A pull-down (`~`) pin
  gets no pull.
- **The knob reader needs both `encoder_pins` and `click_pin`**; with either alone the page shows the Mainsail text.
  A knob on another MCU than the screen is now a config error.
- **First reading:** it only sets the baseline, so a turn or click in the first 50 ms is lost.
- **A read that fails** ends the polling with one logged error: the screen is behind the same link.
- **The reader stops** once the screen is given up on.
- **The status line** keeps "Shut down - FIRMWARE_RESTART" under the halted page.
- **Layout:** title, the reason from y 80 in the menu font, the hint at y 220.
- **The wizard pages** no longer show a failure after a shutdown: the halted page replaces them. The step G test of
  that was changed to match.

### J. Review fixes (2026-12-24, Claude Sonnet 5.6)

`/code-review high` of `afb46fd..51d1bf2`: the two open-issues fixes and step J. All four findings are fixed, with
tests. **Not run on the printer**, and the new firmware is not flashed.

- **The handshake's reply lost bytes in a shutdown.** The knob reader re-woke `dwin_task` on every pass, so each
  byte from the screen went as a message of its own. It now has its own task and wake flag. `dwin-knob.sh` now
  compiles all of `dwin_uart.c` against stubs and fails on a wrong value: the 8-byte reply goes as 1 message, where
  the driver before sent 8.
- **A dropped tramming or autotune job left its page waiting** if the print ended before a tick. It now reports
  "Not run: a print started" through `on_tram` or `on_tune`.
- **A setting saved just before a print was lost.** The runner now runs `save_setting` across a change between the
  main and print pages; `Actions.clear()`, which the tick calls on that change, keeps it too. A shutdown still
  drops it.
- **A refused screen move left its G-code mode behind.** After a failed `move_*` script the runner sends
  `RESTORE_GCODE_STATE NAME=dwin_move`, under the same mutex. Both engines' `RESTORE_GCODE_STATE` puts the modes
  back without moving (read from `gcode_move.py`). `tram_move` is unchanged. The open-issues entry is removed.
- Firmware: built, 18196 B of 36864. `dwin-knob.sh` passes. `addons_version` 27. Tests: `test_dwin_display` 459
  run, OK; the full Python suite 677 run, OK, 8 skipped.

Guessed:
- **The dropped text** also goes out for a job a shutdown dropped; the halted page replaces the wizard's.
- **A restore that itself fails** (a shutdown during the move) reports its own error in place of the move's;
  `klippy.log` has both.

### GATE 2 at the printer (2026-12-26, Ken at the printer; recorded by Claude Sonnet 5.6)

Build 1 (`073fb64`, CI run 51659921828) with the phone's `printer.cfg` plus `[save_variables]`. Lines and saved
settings: `test-data/2026-12-26-gate2.log`. **Not yet read by Opus.**

- **Old firmware's halted page** (before flashing): after `M112` the screen said to `FIRMWARE_RESTART` from Mainsail.
- **New firmware** (`20261225_205416`): flashed from the SD card, connected, `G28` fine.
- **Restart from the knob:** after `M112` (`Shutdown due to webhooks request`) and after unplugging the cold hotend
  thermistor (`MCU shutdown: ADC out of range`). The page read "Click to restart"; the popup's Cancel returned and
  Confirm restarted.
- **Info page:** as expected, except "Bed" reads the travel limits (252 x 245); in `open-issues.md`, left for later.
- **Cold pass:** `gxp_cold_x9.gcode`, 617 s, stopped from the knob. No `Timer too close` or lost communication,
  print stall 0, `srtt` 5 to 9 ms, 20 resent bytes, invalid bytes unchanged at 483 (they came with the last restart).
  The screen went dark after 10 min and a knob turn woke it.
- **Screen settings:** all four changed from the knob (timeout 5, brightness 200, sound off, reverse on) and still set
  after an app restart, in `variables.cfg` and on the screen. Restored by Ken, sound left off.


### Pause fix (2026-12-26, Claude Sonnet 5.6)

Found in the redesign's 57 min print (its log, phase 5): on pause the percentage dropped and "Left" jumped. Kalico's
`display_status` forgets `M73` 5 s after the printer goes idle and reports the file position until the next `M73`.
`state.py` now holds the last `M73` value while a print is on, and drops it when the print ends or Klipper shuts down.
`addons_version` 28 (42 on the redesign). PC: `test_dwin_display` 460 run, OK, one new test. Not yet seen at the printer.

Guessed: held for the whole rest of the print, not only while paused, since the value stays gone after a resume until
the next `M73`.

**Pause fix at the printer (2026-12-26, Ken): pass.** Build 4; the lines are in the redesign's log and test data.

### GATE 2 read (2026-12-26, Claude Opus 5.6)

**GATE 2 passed**, as loosened on 2026-12-25, read from the entries above, `test-data/2026-12-26-gate2.log` and the full
`klippy.log`. The long run is the 57 min cold print on the combined build (the redesign's log, phase 5). The phone's bed
autotune stays with the garage session. Ken, 2026-12-26: the branch is done and lands on `aquila`, before the redesign.
