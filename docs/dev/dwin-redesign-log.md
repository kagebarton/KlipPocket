# Log: the DWIN screen redesign

Append-only. The spec is `dwin-redesign-plan.md`. Each phase's entry ends with a **Guessed** line.

## Planning (2026-12-24, Claude Opus 5.6)

Branch `feat/dwin-redesign`, cut from `origin/feat/dwin-control` at `c5001c6` (steps G to I built, J not). Nothing built.

**Sources.** Ken's nine mockup rulings and the "assumed" list: `.local/dwin-redesign/RULINGS.md` (Ken's PC only). Copied to
the repo: `dwin-redesign-mockup/sim.js` (unchanged) and `screens.png` (its 18 screens, rendered by `shots.py` today). The
other generators (`fonts.py`, `icons.py`, `panel.py`) stay in `.local/dwin-redesign/` until phases 1 and 2 bring them in.

**Interview, 2026-12-24** (two rounds; the option not taken in brackets):

- Mesh end: ask "Save mesh?", no restart [save at once; "Save and restart?"].
- Hold while paused: nothing [a short menu with Raise Z, Hotend Temp and Extrude, for filament changes].
- Hold on a dark screen: only wakes it [wake and open the menu].
- Red Stop: only in the question [both places; nowhere].
- Mesh heat: none, the question shows the bed's temperature [heat first; say nothing].
- Screw turns: fractions to 1/8 [clock form, the 2026-12-16 ruling].
- Voxelab logo (icon 0, power-on picture): unchanged [restyle icon 0; "Aquila" wordmark].
- Ken's checks before the printer: after phases 2 and 4 [2, 3 and 4; only 4].

Counted as approved with the mockup, not asked again: 8 rows, no logo on home, icons 94 and 95, click on release.

**Read in the code, not run:**

- The bundled Kalico's `SAVE_CONFIG` takes `RESTART=0` (`klippy/configfile.py`, `cmd_SAVE_CONFIG`): it writes the file and
  clears `save_config_pending`, but leaves `save_config_pending_items` as it was. So after such a save, a value already
  written still counts as pending, and "Also saves" can name it again. Harmless.
- `BED_MESH_CALIBRATE` stores the result as profile `default` in memory and in the pending config (`bed_mesh.py`,
  `save_profile`), so `BED_MESH_PROFILE LOAD=default` gives the new mesh in the same session, saved or not.
- The Aquila config's `G29` is `BED_MESH_CALIBRATE` alone: it doesn't home.
- Buttons: both engines' `register_buttons` reports press and release. Each event is its own reactor callback.

**Measured from files:** Voxelab Red has 105 icons; the largest existing `9.ICO` for this display is 227,641 bytes. The 57
icons already drawn total 78,644 bytes. The font file is 392,769 bytes, of which the ten ASCII sizes take the first 125,440.
Rounding a turn to 1/8 is off by at most 1/16 turn, 0.044 mm on the 0.7 mm thread, against the 0.05 mm tolerance; the
smallest turn shown (0.05 mm, 0.071 turn) rounds to 1/8, never to 0.

Guessed: nothing built. The plan's "Assumed" list holds what Ken was not asked.

**Later the same day:** `origin/feat/dwin-control` moved to `bd0998a` (step J, two fixes; `addons_version` 26). Its diff was
read against this plan. The `HALTED` page, the polled knob input and the five reason lines are as the plan assumes; its
note on refused moves leaving `G91` is why Raise Z is absolute. Not merged here yet: J's review comes first.

## Phase 1: virtual screen (2026-12-24, Claude Sonnet 5.6)

`origin/feat/dwin-control` at `073fb64` (step J's review and fixes logged) merged first (`3ec63aa`, no conflicts). The
`dwin_display` module is unchanged by this phase.

| Commit | What |
|---|---|
| `eb44516` | The tests' fakes moved to `app/src/test/python/dwin_fakes.py`; the two inline config fakes are `FakeConfig` |
| `b1e597b` | `docs/dev/pc-harness/dwin-screen/panel.py` and `pretend.py`; Voxelab Red `9.ICO` and the original font in `firmware/dwin-set/voxelab-red/` |
| `eef4ce4` | `serve.py` and `page.html` |
| `bf0b637` | `test_dwin_screens.py`, 30 PNGs in `app/src/test/python/dwin_screens/`, Pillow 12.1.1 in CI |

**Open it:** `python3 docs/dev/pc-harness/dwin-screen/serve.py`, then http://localhost:8272. The G-code the screen
sends is printed in the terminal. Restart it after changing the module.

**Pictures:** the 26 pages of `dwin-ui-plan.md`, plus `print_paused`, `halted_old_firmware`, `move_editing` and
`tram_level`. After a change of looks:
`DWIN_SCREENS_WRITE=1 python3 -m unittest discover -s app/src/test/python -p test_dwin_screens.py`.

**Checked:**

- Each page is reached with the knob and matches its picture, twice over on this PC and in CI.
- One-pixel move (`ui.ROW_CAPTION_X` 55 to 56, reverted): every menu page failed, naming the region.
- The page, driven in headless Chromium: wheel, keys and mouse; Auto Home; Pause; restart from the halted page; a
  failed probe in the tramming wizard; a shutdown while probing, then the restart.
- CI run 51662334280 green: Kotlin 588 tests, 0 failed, 4 skipped; Python 679 run, OK, 43 skipped. Here: 679 run,
  OK, 8 skipped.

**Not checked:** nothing was compared with the real panel. The painter's two guesses are the near-black cut (40 of 255)
for icons drawn without their background, and backlight as only on or off.

**For phase 4:** `World.release()` does nothing and `dwin_fakes.FakeButtons` has only `register_button_push`; both need
the release when the module takes `register_buttons`.

Review: Self-Review.

Guessed:
- **CI's path filter** now also runs on a push that only touches `docs/dev/pc-harness/dwin-screen/`, since the picture
  test imports it.
- **The pretend printer's numbers:** heating rates, a 10-minute print, 3 s homing, 6 s tramming, 8 s autotune, the file
  list, and screws that are half as far off after each wizard run.
- **Scene buttons:** "Next probe fails" lasts one probe; Idle, Printing and Paused restart a halted printer first.
- **The server** listens on 127.0.0.1 only, port 8272 (`--port`); `--card` picks other card files.

## Phase 2: font and icons (2026-12-24, Claude Sonnet 5.6)

| Commit | What |
|---|---|
| `881b848` | `dwin-screen/assets/font.py`; `firmware/dwin-set/DWIN_SET/0T5UIC1.HZK`; `test_dwin_card.py` |
| `54e4a16` | `assets/icons.py`; `DWIN_SET/9.ICO` (107 icons, 142,927 bytes); `panel.read_library`, which the generator and test share with the painter |

**Sheet for Ken:** https://claude.ai/artifact/BNneAYwJTJwNzXVXP78WfT (private): a list of icons to check first, every
icon old beside new, the font in ten sizes, and the 30 pages drawn with the new card. Its script is
`.local/dwin-redesign/sheet.py <worktree> <out.html>` (this PC, not committed); after redraws, rebuild and republish
to the same link.

**Checked:**

- CI run 51664785881 green: Kotlin 588 tests, 0 failed, 4 skipped; Python 684 run, OK, 43 skipped.
- The font file is 392,769 bytes and differs from the original only in the cells of characters 32 to 126.
- Every number has the pack's size; 94 and 95 are the only additions; icon 0 is the original's bytes.
- The 57 icons drawn for the mockup come out of the new generator pixel for pixel the same.
- All 30 pages draw with the new card on the virtual screen, so none asks for a missing icon.

**Not checked:** nothing was on the real panel or a real Marlin. The picture tests still draw with Voxelab Red; phase 3
moves them.

Review: Self-Review.

Guessed:
- **Glyphs moved left one pixel** where the right edge cut them (R at widths 6, 8 and 12; `&` and `@` at 14; X at 16
  and 20). The plan's `fonts.glyphs` cuts them, as the mockup did.
- **The 50 new drawings.** Per-axis acceleration, jerk and steps are a letter and a mark; 62 is a bare E like 59 to 61;
  249 (Marlin: move nozzle to bed) an arrow to a line; 250 to 254 a square with a dot; 93 a line drawing of the
  printer; PLA and ABS in 5x7 pixel letters.
- **Text buttons:** 82 and 86 sit on the idle colour 29C8, 84 and 88 on the accent. The English ones are DejaVu Sans,
  not the panel's font; "No longer prompt" is at 11 px to fit.
- **Marlin's names.** Where the 57 follow the screen's use instead (34, 41, 54, 57, 59 to 61, 74, 78, 79, 81), they
  are left so; the sheet lists them.
- **The tests pin sizes and hashes** and do not read `voxelab-red/`. Both generators still take its files as input
  (`--pack`, `--original`): when phase 3 removes it, point them at MriscocProUI's copies.
- **The generators** need this PC's DejaVu fonts and Playwright; CI does not run them.

## GATE sheet (2026-12-24)

Ken: the icons and font look right. He then asked whether the card could stay fully compatible with Marlin.

**Read in Ken's Marlin build (`KT-Oct-2026`), not run.** `proui/dwinui.h` renames several of `dwin_set.h`'s numbers, so
the phase 2 entry's "Marlin's names" line and the sheet's "Check these first" notes overstate the mismatch. ProUI
itself uses 74 for Flow, 54 for tramming, 57 for PID and MPC values, 59 to 61 for the dashboard's axis letters, 41 for
Reverse Encoder and 34 for Advanced Settings: the new pictures match those.

- **One real gap:** the dashboard shows the heat state by swapping icons, 46 for 9 (hotend) and 10 for 47 (bed)
  (`dwin.cpp`, `updateVariable`). 10 and 47 are drawn alike, so Marlin would lose the bed's. The screen module draws
  only 47.
- **Numbers ProUI shares between rows,** where one picture cannot fit both: 54 (also Steps/mm), 74 (also E steps and
  firmware retract), 41 (also Motion, lights, power-loss), 34 (also Language), 33 (also Sound).

**Fixed (Ken approved):** `969aa4b` redraws icon 10 with a solid bed, as 46 is a solid nozzle; a test keeps each heater's
two icons apart. CI run 51666393161 green: Kotlin 588 tests, 0 failed, 4 skipped; Python 685 run, OK, 43 skipped. The
sheet is republished at the same link with its notes corrected. The shared numbers are left as they are. Not run on
a Marlin build.

## Phase 3: layouts (2026-12-25, Claude Sonnet 5.6)

| Commit | What |
|---|---|
| `a02b340` | Theme, title bar with the state word, dashboard, status line; `voxelab-red/` removed, pictures drawn with `DWIN_SET` |
| `1e433cc` | Lists: 8 rows, switch, scroll bar, captions, Info page |
| `f480936` | Home, print and halted pages |
| `a9e9124` | Question card, tramming result, autotune result and failure pages |
| `1f17378` | The question pages listed once |
| `4a1a43e` | `addons_version` 40 (it was still 27) |

**Bytes to the screen** (`test-data/2026-12-25-dwin-screen-bytes.log`, `dwin-screen/tickbytes.py`; PC, pretend
printer):

| Tick or input | Before | After |
|---|---|---|
| Idle tick: nothing changed / hotend 1 degree / both 1 degree | 0 / 24 / 42 | 0 / 24 / 42 |
| Printing tick: X and Y moved | 50 | 50 |
| Printing tick: percentage and hotend changed | 92 | 129 |
| Cursor down one row | 40 | 124 |
| File list scrolled one row | 346 | 517 |
| Whole page: home / files / Prepare / Info | 682 / 894 / 915 / 1169 | 658 / 1173 / 1083 / 1196 |

A cursor move costs more because the selected row is filled, so both rows are redrawn whole.

**Checked:**

- CI run 51802467063 green on `4a1a43e`: Kotlin 588 tests, 0 failed, 4 skipped; Python 688 run, OK, 43 skipped.
  Here: 688 run, OK, 8 skipped.
- Every page the mockup has was compared by eye with `screens.png`. What differs is phase 4's: home's hint, the quick
  menu, Level, and the order of the Prepare, Control and Tune menus.
- A new test draws each of the 30 pages, then only what changes to a second view, both ways, and compares with the
  second view drawn whole. On its first run it found the old progress bar painting one row past its picture.
- The browser page starts from this checkout and draws.

**Not checked:** nothing was on the real panel. Icons drawn over a card or an accent fill rest on the painter's
near-black guess (plan, Risks). How long a redraw takes on the panel is not measured.

For phase 4: `two_views` in `test_dwin_screens.py` makes the two views, so a page whose new fields change in place
needs them added there.

Review: with phase 4.

Guessed:
- **Home has no "Hold knob: quick menu"** and no rule above it: the plan puts them in phase 4.
- **Titles:** the file list is "Print a file"; an autotune's result is "Bed PID" or "MPC" as the mockup, while its
  running and failed pages keep "... autotune". Questions are titled "Aquila".
- **Question texts from `sim.js`:** "Start tramming?" over "Homes, then probes 4 corners", "Start bed PID tune?",
  "Stop print?" over the percentage done.
- **Screw names lose their hyphen** ("Front Left"), in the Bed Tramming menu too.
- **Turns:** at least 1/8, whatever `tramming_tolerance` lets through; more than one whole turn is still "turn".
- **The halted page keeps the status line** "Shut down - FIRMWARE_RESTART", which the mockup does not show.
- **An unhomed axis in the Move menu stays "---"**; "--" is the dashboard's.
- **Outside `ui.py` and `screens.py`:** eight rows in `menu.py`, and its stop question; the Info pairs in `info.py`;
  the screw names and the fractions in `tram.py`; font numbers in `screen.py`.
- **The asset generators** now require `--pack` and `--original`, pointing at MriscocProUI's copies.

## Phase 4: menus and the knob (2026-12-25, Claude Sonnet 5.6)

| Commit | What |
|---|---|
| `8537563` | A click acts on release; a 0.5 s press is no click; dark press only wakes; turns dropped while down |
| `96748fc` | Quick menu on a hold, Raise Z, home's hint |
| `0d241a0` | Level menu; Prepare, Tune and Control as the plan's table |
| `c92ee8b` | Auto Bed Mesh and `mesh.py`; tramming, autotunes and mesh on one `Wizard` |

**Checked:**

- CI run 51805652258 green on `c92ee8b`: Kotlin 588 tests, 0 failed, 4 skipped; Python 732 run, OK, 43 skipped.
  Here: 732 run, OK, 8 skipped.
- The browser server in real time: a hold opens the quick menu and its release does nothing, then Back and a click.
- New pictures: `quick`, `level`, `confirm_mesh`, `mesh_probing`, `mesh_result`, `mesh_result_also`, `mesh_failed`.
  `main`, `prepare`, `tune` and `control` changed.

**Not checked:** nothing was on the real knob, panel or printer: the feel of 0.5 s, `G29` and
`SAVE_CONFIG RESTART=0` on real Kalico, and switch bounce. The firmware reports a change after two reads 2 ms apart,
so a bounce on release could click after a hold, on Auto Home; the old code would have clicked on such a bounce too.

**Open, for Ken:** an autotune's Confirm is a plain `SAVE_CONFIG`, so after a cancelled mesh it saves that mesh
too, and its page does not say so. Ruling 11 has a cancelled mesh go at the next restart.

Review: phases 3 and 4, `1f8ccf5..HEAD`, `/code-review high` (plan, Phase 4).

Guessed:
- **The page a press is on** is the one drawn on the screen, not the menu's, while a redraw is on its way.
- **A hold that opens nothing does not beep.** A press before the first page, or in a shutdown, is not kept.
- **Raise Z** stops 0.001 mm short of the top, so rounding cannot pass the limit; at the top it sends a move to where
  it is. A refused one has its G-code state restored, as Move's.
- **Mesh pages** are not in the mockup: the autotune result's layout with 3 decimals, title "Auto Bed Mesh",
  "Save" / "Cancel", heading "Mesh failed". A save dropped because a print started says nothing.
- **"Also saves"** names a section that is not an autotune's by its own name ("probe"). Kalico keeps what
  `RESTART=0` saved in its pending list, so the line can name values already saved.
- **The mockup's passing notices** ("Homing...", "Heaters off", "Steppers off") are not built.
- **Outside `__init__.py`, `menu.py` and `screens.py`:** `actions.py` (the new scripts, one report for all wizards),
  `state.py` (whether there is a mesh to run), `ui.py` (icons 95 and 203), the new `mesh.py`, and `pretend.py`
  (release, `G29`, `RESTART=0`).

## Phase 4: four review fixes (2026-12-25, Claude Sonnet 5.6)

| Commit | What |
|---|---|
| `c4ae6dc` | A release counts after 30 ms up; a down within that continues the press, its hold too |
| `a8d1109` | Autotune results say "Also saves: ..." (ruling 19) |
| `a650775` | Closing a failed mesh page loads the `default` mesh |
| `3dab23b` | A press on a dark screen is used up as it arrives, before the mutex |

This closes "Open, for Ken" above: the autotune page now names the cancelled mesh its Confirm would save.

**Checked (PC):**

- `test_dwin*.py`: 520 run, OK. The whole Python suite here: 738 run, OK, 8 skipped.
- CI run 51835890090 green on `3f76f24`: Kotlin 588 tests, 0 failed, 4 skipped; Python 738 run, OK, 43 skipped.
- The browser server in real time: a click draws 42 to 49 ms after the release, a hold opens at 0.52 s. It now re-reads
  its timers after an input; before that, a release would have waited for the next tick.
- The MPC result with the note drawn (four rows, the longest page): the line fits between the last rule and the question.

**Not checked:** the real knob. 30 ms is a guess at how long its bounce lasts.

Guessed:
- **Release delay:** 30 ms by the reactor's clock, not the receive times, so two edges delivered together after a USB
  stall count as one press. A click lost that way does nothing.
- **A hold that falls due while the knob is up** waits for the release to count, and is then a click.
- **The note's width** is 34 characters; a third name (say "probe") is cut at the edge, on either page.
- **A failed mesh page that a print's start closes** loads nothing; the print's G-code has to.
- **Virtual screen:** its autotunes now add to the pending list, as Klipper's `configfile` does.


## Phase 4: the knob through a klippy stall (2026-12-25, Claude Sonnet 5.6)

| Commit | What |
|---|---|
| `a7669ac` | A late knob timer waits once for queued edges; presses, releases and turns judged by receive time |
| `d91f668` | `serve.py` publishes the picture once per input |

Cause: after a stall, Kalico runs the overdue hold and release timers before the callbacks queued meanwhile.
`docs/dev/pc-harness/dwin-knob-stall.py` shows it on Kalico's own reactor. Before the fix: a hold with a bouncing
release also clicked on the quick menu; a bouncing click clicked twice; one click, and two clicks, each became a hold.

**Checked (PC):**

- `dwin-knob-stall.py`, all seven cases after the fix: the holds hold once with no click, the single clicks click
  once, the two clicks click twice.
- New unit tests order timers and queued edges as Kalico does (`StalledKnobTests`). Seven of the eight failed on the
  old code (a bounce across the hold time already worked); the hold-through-a-stall one fails without the new hold
  on release.
- `test_dwin*.py`: 528 run, OK. The whole Python suite here: 746 run, OK, 8 skipped.
- The browser server answers a press and release.

**Not checked:** the real knob, and a real stall on the phone.

Guessed:
- **Late** is more than 2 ms after the timer's time, and it then waits 10 ms, once after each edge. A stall that ends
  within those 2 ms still runs the timer ahead of the edges.
- **A release received 0.5 s or more after its down is a hold**, also where the hold timer never ran. So is a bounce
  across the 0.5 s mark.
- **A turn within 30 ms of the release** is still dropped.
- **Two clicks in one stall:** the second acts on the page the first opens, which the user had not yet seen.
- **Click, turn, click in one stall** can lose the last click, if the first click's draw waits on the MCU.
- **A stall in the USB link**, unlike one in klippy, delivers both edges with one receive time: still one press.

CI run 51839184839 green on `251119b`: Kotlin 588 tests, 0 failed, 4 skipped; Python 746 run, OK, 43 skipped.

## Phase 4: a click in a stall stays on the page it was made on (2026-12-25, Claude Sonnet 5.6)

| Commit | What |
|---|---|
| `d35a2fe` | A press keeps the page drawn at its down; one received before the screen woke is used up |

Two review findings on `a7669ac`, both a click the user never saw the target of:

- A down that counts the click before it then took that click's new page as its own. A hold then a click in one stall
  clicked Auto Home on the quick menu.
- Two presses on a dark screen in one stall: the first woke it, and the second, handled after the wake, clicked.

This reverses the Guessed line "Two clicks in one stall" above (Ken): the second click is now lost if the first changes
the page. It still counts if the page stays.

**Checked (PC):**

- `dwin-knob-stall.py`, now with a draw that pauses holding the mutex, and the two cases above. Before the fix: "CLICK
  on quick" after the hold, and a click from the dark press. After: the hold only, and nothing. The other seven cases
  read the same before and after.
- `StalledKnobTests` now run each timer and edge as a greenlet, with a mutex that waits and a flush that pauses. Five
  tests of the eleven failed on the old code. CI installs `greenlet` for them.
- `test_dwin*.py`: 531 run, OK. The whole Python suite here: 749 run, OK, 8 skipped.

**Not checked:** the real knob, and a real stall on the phone.

Guessed:
- **A press handled after the wake but received before it** wakes nothing and clicks nothing. One received in the few
  tens of ms while the woken page is still being sent counts, on a screen that may not be lit yet.

CI run 51845654440 green on `b780109`: Kotlin 588 tests, 0 failed, 4 skipped; Python 749 run, OK, 43 skipped. All eleven
`StalledKnobTests` ran.

## GATE walk, and the kit for phase 5 (2026-12-25, Claude Opus 5.6)

**GATE walk (Ken, on the virtual screen): good, no changes.** Phase 4 is done. The feel of the real knob is phase 5's.

**Kit** in `~/projects/KlipPocket/.local/dwin-phase5/` (this PC only). Nothing has touched the phone or the printer.

| Folder | What | From |
|---|---|---|
| `apk-dwin-control/` | GATE 2's APK, `addons_version` 27 | CI run 51659921828, `073fb64` |
| `apk-redesign/` | the redesign's APK, `addons_version` 40 | CI run 51845654440, `b780109` (only the log changed since) |
| `mcu-new/` | step J's firmware, 18196 B, sha256 `5219f1de` | built today from this branch |
| `mcu-old/` | the way back: the build of 2026-12-06, 17600 B | `firmware/output/` of the main checkout |
| `display-new/` | our `DWIN_SET`, two files | this branch |
| `display-old/` | the way back: Voxelab Red and the original font | MriscocProUI, `display assets/Aquila Display Firmware/` |
| `pictures/` | the 37 saved pages, to hold beside the screen | `app/src/test/python/dwin_screens/` |

**Checked (PC):**

- Both APKs are signed with Ken's key (the digest in each run's log).
- The firmware sources here and on `feat/dwin-control` are the same, so one flash serves both builds. Today's build has
  the same config and, but for the version, the same dictionary as the one of 2026-12-24.
- `display-old/` has the hashes of the pack this repo held until phase 3. **MriscocProUI has a second "Voxelab Red"**
  under `.kilo/worktrees/`, with a smaller `9.ICO` (156,047 bytes): not the set the screen runs.

**Found while preparing** (read in the code, not run):

- **The phone's `printer.cfg` needs `[save_variables]`** from `feat/dwin-control`; without it no screen setting is saved.
  It is the only config change on either branch.
- **An unplugged thermistor halts the MCU by itself, cold.** `dwin-ui-plan.md` (step J) lists it as a host-side shutdown
  that needs a target set. `adccmds.c` shuts down on "ADC out of range" whatever the target; `M112` is the host-side one.
  So `M112` and one cold unplug cover both kinds with no heat.

Guessed: none; no code changed.

## Phase 5 at the printer: screen and knob (2026-12-26, Claude Sonnet 5.6)

Run in the combined printer session, on build 2 (`test/printer-session` at `ecfd93b`, `addons_version` 40). Steps 1 to 3
passed earlier the same day: GATE 2's results are in `dwin-ui-plan.md` on `feat/dwin-control`, and the old layout looked
right on the new card.

**Steps 4 to 7: pass (Ken, at the printer):** pages, knob, quick menu, mesh cancelled and saved (the profile is in the
phone's `printer.cfg`), tramming. On a dark screen a long hold wakes it at knob down and does nothing else, as intended.

Restart Printer from the quick menu came back `ready` and unhomed.

The screen settings came back after a restart (Ken): a Klipper restart, as the app has run since the install, so a
restart of the app itself is still unchecked on this build (it passed on `feat/dwin-control`'s).

**Left:** step 8's print.

**One change (Ken):** the switch keeps the grey track when on; only the knob takes the accent. Before, the whole track was
accent with a dark knob. `addons_version` 41, so the app unpacks the new module. PC: the DWIN tests pass and `adv.png` is
rewritten. CI run 52020542817 green; the APK is built (run 52020545611) and not yet on the phone.

## Phase 5 at the printer: print and M112 (2026-12-26, Claude Sonnet 5.6)

Same session, build 3 (`test/printer-session` at `7c4132c`, `addons_version` 41). Ken: the new switch looks good.
Evidence: `test-data/2026-12-26-printer-print.log`.

**Step 8: pass.** 57 min cold print from the knob. Tune opened on Babystep Z and a babystep moved the nozzle; pause and
resume worked. No "Timer too close" or lost communication; `srtt` 5 to 11 ms; 194 bytes resent, 0 invalid. The screen
went dark after 10 idle minutes. Then `M112` from Mainsail: the halted page, "Restart printer?", Cancel back to the
halted page, Confirm, and Klipper came back with the screen connected (Ken: fine). The print and paused pages were not
reported against their saved pictures.

**Found (Ken):** on pause the percentage drops and "Left" jumps. Kalico's `display_status` forgets `M73` 5 s after the
printer goes idle and reports the file position, which the screen then extrapolates from. In the file's first pass the
two differ by up to 9 points, so early in a print "Left" can about double. The fix goes on `feat/dwin-control`.

**Left:** step 9, a restart of the app itself on this build.

**Build 4** (`test/printer-session` at `de8e28d`, `addons_version` 42, CI run 52033263924): the pause fix.

- **Pause: pass (Ken).** Cold x6 file, paused at 52 % and "Left" 00:04, resumed from there. The file position was 8 %,
  which is what the screen fell back to before.
- **Step 9: pass (Ken).** After two app restarts (the installs) the knob is still silent; `variables.cfg` is unchanged.

With these, phase 5's steps 2 to 9 have passed, the print and paused pages not compared with their pictures. The GATE
is Ken's to call.

Run 52031596644 had built `aquila` for this by mistake (dispatched without `-f ref=`) and was on the phone for a few
minutes; Klipper stopped on the MPC option `dead_time`.

## Phase 5 read (2026-12-26, Claude Opus 5.6)

**GATE printer passed:** steps 2 to 9, read from the entries above, the test data and the full `klippy.log`. Ken,
2026-12-26: the branch is done and lands on `aquila` after `feat/dwin-control`. Two gaps go with it: the print and paused
pages were not compared with their pictures, and a real extrusion from the quick menu waits for the garage session.

The log's "Lost communication" at 18:07, idle with the heaters off, is the USB link dropping between the 150 C test and
the print, while Ken was getting the phone to charge again (Ken). Nothing to fix.
