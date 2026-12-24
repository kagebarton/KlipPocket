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
