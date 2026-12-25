# Plan: the DWIN screen redesign

Model: Claude Opus 5.6 (plan, reviews); Claude Sonnet 5.6 (execution). Size: Large. Fork-only.

A modern look for the Aquila's DWIN screen, and fewer clicks for common jobs. The code is
`app/src/main/klipper_dwin_display/dwin_display/`; its design is `dwin-ui-plan.md`, which still holds wherever this plan
is silent. Results go in `dwin-redesign-log.md` (append-only).

**Mockup, approved by Ken 2026-12-24:** https://claude.ai/artifact/L57yfAwM5MYEAnfLeP725S. In the repo:
`dwin-redesign-mockup/screens.png` (18 screens) and `sim.js` (exact positions, colours, menu contents: `draw()` and the
functions after it, `build()`). Where `sim.js` and this plan differ, the plan wins.

## Before building starts

`feat/dwin-control` belongs to another session: never commit to it or use its worktree. Step J (restart after a shutdown)
and two fixes are built there (`bd0998a`) and wait for review. Once Ken says the review is done, `git fetch origin` and
merge `origin/feat/dwin-control` in; no phase starts before that. Don't edit `dwin-ui-plan.md` here, so merges stay clean.

## Rulings (Ken, 2026-12-24)

From the mockup:

1. Marlin's icons are restyled in place: same numbers, same pixel sizes. The font is restyled in the same cells.
2. What to fix: it looks dated, and common jobs take too many clicks.
3. Home stays buttons first (2x2 grid).
4. Look: dark, cool accent. Icons neutral; only the selected big buttons carry the accent.
5. Holding the knob opens a quick menu, instead of ProUI's toolbar (reverses "toolbar out", 2026-12-21).
6. Quick menu: Auto Home, Cooldown, Raise Z (20 mm), Hotend Temp, Extrude, Restart Printer. No Preheat: Ken purges at
   different temperatures.
7. A hold does nothing during a print, and nothing while a value is being edited.
8. Level becomes a real menu: Bed Tramming (moved from Prepare), Auto Bed Mesh (G29), Babystep Z.
9. Tune opens on Babystep Z, with Back above it.
10. Approved with the mockup: 8 rows a page instead of 6; no Voxelab logo on home; two new icons at numbers Marlin
    leaves empty (94 sound, 95 raise Z); a click acts on release.

From the planning interview:

11. **Mesh end:** a result page, then "Save mesh?" (Save / Cancel). Saving doesn't restart. Cancel keeps the mesh until
    the next restart, when the old one comes back.
12. **A hold does nothing while paused**, as during a print.
13. **A hold on a dark screen only wakes it.** The whole press is used up, however long; hold again for the menu.
14. **Red Stop** only in the "Stop print?" question, when selected. The print page's Stop uses the accent.
15. **Mesh heat:** none. "Start bed mesh?" shows the bed's temperature.
16. **Tramming turns** are fractions to the nearest 1/8 ("1/4 turn", "1 3/8 turn"). Replaces the clock form of
    2026-12-16 (step E, ruling 2).
17. **Voxelab logo:** icon 0 and the power-on picture stay as they are.
18. **Ken checks** after phase 2 (icon sheet) and phase 4 (virtual screen), then on the printer.

From the phase 4 review (2026-12-25):

19. **An autotune's Confirm names what else it saves,** as the mesh's page does: "Also saves: ...", a pending mesh as
    "bed mesh", the tune's own section left out. The mesh is named, never removed: `BED_MESH_PROFILE REMOVE` would erase
    the saved one.

Assumed; Ken can overrule:

- A press longer than 0.5 s is never a click, even where a hold does nothing. The beep sounds when something happens: on
  release for a click, when the quick menu opens, on the press that wakes the screen.
- Questions open on Cancel, as today, autotune results included (the mockup drew Confirm). "Save mesh?" opens on Save:
  it costs nothing.
- `SAVE_CONFIG` writes everything pending, so a cancelled autotune would be saved with the mesh. The question then adds
  "Also saves: bed PID" (or "hotend MPC").
- No-restart saving is Kalico's. Stock Klipper would restart; not handled (the phone runs Kalico).

## Phase 1: virtual screen

`docs/dev/pc-harness/dwin-screen/`. It runs the real `DwinDisplay` from the repo against a pretend printer, decodes the
frames it sends, and paints them as the panel would. Start from `.local/dwin-redesign/panel.py` and `fonts.py` (this PC;
they hold the frame decoder and the font reader) and replace their hardcoded paths with arguments.

- **Painter:** clear, rectangle, string, icon (with and without background), brightness (0 paints black), taking the font
  from a `0T5UIC1.HZK` and icons from a `9.ICO`. An unknown command or a missing icon number is an error, not a blank.
- **Pretend printer:** the objects `state.py`, `info.py`, `link.py` and `actions.py` read. Heaters move toward their
  targets; G28, tramming and autotunes take time and end; a print advances, pauses, resumes and stops; a shutdown
  serves step J's knob reader. Most of the fakes exist in `test_dwin_display.py`: move the shared ones to a module both
  import.
- **Browser page:** one command serves it on localhost, screen at 2x. Wheel and arrow keys turn the knob; mouse, Enter
  and Space press and release it as separate events (phase 4 needs both). Buttons set the scene: idle, printing, paused,
  halted, scripted probe failure.
- **Saved pictures:** a unit test in `app/src/test/python/` draws every page and popup at a fixed clock and compares each
  with its PNG, allowing 8 per colour channel for JPEG decoding. A mismatch fails and writes got, wanted and difference
  images; one flag rewrites the PNGs. CI gets a pinned Pillow in the Python test step.
- **Today's card files,** so CI can draw: Voxelab Red `9.ICO` and original `0T5UIC1.HZK`, from `MriscocProUI/display
  assets/Aquila Display Firmware/` to `firmware/dwin-set/voxelab-red/`.

**Done when:** every page `dwin-ui-plan.md` names is reachable in the browser and has a picture; a deliberate one-pixel
move fails the test; CI is green.

Commits: the shared fakes; the painter and pretend printer; the browser page; the pictures with the CI step.
Review: Self-Review (tools and tests only; the module doesn't change).

## Phase 2: font and icons

Output: `firmware/dwin-set/DWIN_SET/`, holding only `9.ICO` and `0T5UIC1.HZK`. Without the display's
own firmware, config and boot pictures, flashing can't touch them; MRiscoC's font folder is flashed alone the same way.
Generators go in `docs/dev/pc-harness/dwin-screen/assets/`, from `.local/dwin-redesign/fonts.py` and `icons.py`.

- **Font:** DejaVu Sans Mono as `fonts.glyphs(fonts.D)` draws it, characters 32 to 126 in all ten sizes, written over the
  same bytes of the original file. Everything else in the file stays byte for byte, and so does its length (392,769).
- **Icons:** all 105 numbers of the Voxelab Red pack plus 94 and 95. 57 are drawn already; about 50 remain. Names are in
  `~/projects/Marlin/Marlin/src/lcd/dwin/common/dwin_set.h`. Same line style. Icon 0 is copied unchanged. The text
  buttons 82 to 89 keep their words: the Chinese ones (82, 84, 86, 88) are the originals recoloured.
- **Tests:** every number has the pack's exact size; none missing, none extra but 94 and 95; `9.ICO` is at most 224 KB
  (229,376 bytes); the font file's other bytes are unchanged.
- **Sheet** for Ken, a private artifact: every icon at 3x with number and Marlin name, old beside new; the font in all
  sizes; today's screens drawn with the new card, as Marlin's layout will look.

**GATE sheet (Ken):** the icons and font are right, or a list of numbers to redraw.

Commits: the font; the icons; their tests with each. Review: Self-Review.

## Phase 3: layouts

`ui.py` and `screens.py` only: the look of every page that exists.

- **Colours (RGB565):** background 0841, card 1905, line 2166, text FFFF, soft B619, dim 8CD4, accent fill 0B70, accent
  3DFB, amber FDA8, green 4ED0, red D186, red text FBEF, idle button 29C8. They replace the Voxelab theme.
- **Every page:** title bar with the page title left and a state word right: Halted, Paused, Heating (more than 2 degrees
  below a target), Printing, Ready; the first that applies. Dashboard as `dash()`; an axis that isn't homed shows `--`.
  The status line is amber at y 355, for notices and the printer's message.
- **Lists:** 8 rows of 40 px, scroll bar past 8. Captions change to "Babystep Z" and "Extrude"; icons to 94 for Enable
  Sound and 47 for everything about the bed.
- **Questions:** one card for all of them, Print a file included; the name cut to 28 characters. Ruling 14's red.
- **Tramming result:** `tramres()`, ruling 16. All level: "Corners leveled" and "Now run Auto Bed Mesh", Done selected.
- **Not in the mockup:** Probing, Tuning and the failed pages keep their content, centred, in the new colours. The halted
  page keeps step J's five reason lines and its text for old firmware; its button moves to y 240 to clear them. Info
  puts each value on its caption's line, cut at the end, and drops "Machine".
- Partial redraws stay: a tick sends only the fields that changed. A shorter text must erase the longer one before it.
- Remove what this leaves unused (old colours, icons, logo), and `firmware/dwin-set/voxelab-red/` once no test reads it.

**Done when:** each page matches `screens.png` where it has one there; a test per page that drawing A then changing to B
gives the same picture as drawing B whole; bytes per idle tick are logged and no higher than before; CI is green.

Commits: theme, title bar and dashboard; lists; base pages; questions and result pages. Pictures ride with each.
Review: with phase 4.

## Phase 4: menus and the knob

**Knob** (`__init__.py`): `register_buttons([click_pin], ...)` replaces `register_button_push`, giving press and release.

- Press: remember the page drawn on the screen and start a 0.5 s timer. If the screen is dark, wake it and mark the press
  used up. So is a press received before the screen woke, which a stall can handle after the wake.
- Timer: mark the press used up, then `Ui.hold()`. It opens the quick menu only from home or a menu, with no edit open and
  the quick menu not already up; anywhere else it does nothing.
- Release: it counts once the knob has stayed up 30 ms; a down within that is the same press, its hold too (the switch
  bounces). No hold while the knob is up. Then: stop the timer. Click only if the press isn't used up **and the page
  drawn at its down is still open**. Otherwise a wizard that finishes between press and release would have its new
  question answered by a click meant for the old page.
- Edges are judged by their receive times, as klippy can handle them late: up 0.5 s or more after down is a hold; a
  down or a turn 30 ms or more after the up counts the click first; a knob timer run late waits 10 ms, once. A second
  click waiting in the same stall is lost if the first changes the page, which the user has not seen yet.
- While the knob is down, turns are dropped, so a twist can't move Cancel to Confirm. Check that on
  entry to the callback, before waiting for the mutex.
- A base page change forgets the press. In a shutdown the release never comes, and turns would stay dropped.
- Step J's polled clicks in a shutdown still act on the press, with no hold.

**Menus** (`menu.py`, `screens.py`; order as in `build()`):

| Menu | Items after Back |
|---|---|
| Quick menu (opens on Auto Home) | Auto Home, Cooldown, Raise Z 20 mm, Hotend Temp, Extrude, Restart Printer |
| Prepare | Auto Home, Move Axis, Disable Steppers, Cooldown |
| Level | Bed Tramming, Auto Bed Mesh, Babystep Z |
| Control | Temperature, Advanced Settings, Restart Printer, Info |
| Tune (opens on Babystep Z) | Babystep Z, Speed, Flow, Hotend Temp, Bed Temp, Fan Speed |

- The quick menu opens over whatever menu was up, and Back returns there. Opening it sets Extrude
  to 0, as opening Move Axis does. Home shows "Hold knob: quick menu".
- **Raise Z:** needs Z homed ("Home axes first"). Moves up 20 mm or to the top of travel, whichever is less, worked out
  from the toolhead when it runs, inside a saved G-code state, at the Z feed. Absolute (`G90`): a refused move skips
  the restore, and a relative one would leave `G91` behind (`open-issues.md`).
- **Auto Bed Mesh:** shown when the config has `[bed_mesh]` and `[gcode_macro G29]`. Question "Start bed mesh?", "Bed is
  23 C now". Refused while printing. Runs `G28` only if not all axes are homed, then `G29`. A "Probing..." page ignores
  the knob, as tramming's does; there is no cancel. A failure shows Kalico's message and Back, which loads the
  `default` mesh again (`G29` cleared it).
- **Mesh result:** lowest, highest and range in mm from `bed_mesh`'s `probed_matrix`, then "Save mesh?". Save runs
  `SAVE_CONFIG RESTART=0` and shows "Mesh saved", or the error, on the status line. Both answers return to Level. This
  is the third wizard after tramming and autotune: share the code instead of a third copy.
- Leaving Bed Tramming still loads the `default` mesh; after an unsaved run that is the new one, as Kalico keeps it.

**Tests:** press then release clicks once; a hold opens the menu and its release does nothing; hold ignored printing,
paused, halted, in an edit, a question, a wizard; dark press, short and long, only wakes; page changed while pressed;
turns while pressed; shutdown while pressed, then the polled knob works; every script above; Raise Z near the top and
unhomed; mesh done, failed, saved, cancelled, with other values pending; a print starting closes the quick menu.

**Review:** `/code-review high` over phases 3 and 4, before Ken's gate, with the production profile, the Guessed lines
and three angles: correctness (press, hold and mutex order), simplicity, robustness.

**GATE walk (Ken):** on the virtual screen: every page looks as approved, the hold feels right, the mesh flow reads well.

Commits: press and release; the quick menu; Level and the other menus; Auto Bed Mesh.

## Phase 5: the printer session

One checklist, in this order, so each fault has one cause. The kit is ready (log, "GATE walk, and the kit for phase 5"):
both APKs, step J's MCU firmware, our `DWIN_SET`, the saved pictures, and a way back for the firmware and the display.
Ken brings a card of 8 GB or less, FAT32 with 4096-byte clusters, holding `DWIN_SET` alone.

1. **GATE 2 first,** on the `feat/dwin-control` build and today's display, as `dwin-ui-plan.md` has it, step I's phone
   check and step J's printer checks included. Before it, the phone's `printer.cfg` gets `[save_variables]`. The APK goes
   on before the firmware: the old firmware's halted page can only be seen then. Result and any fix go on that branch,
   then merge here; a merged fix means a new APK for step 4.
2. **Flash the display:** printer off, back cover off, card in, power on, wait for blue to turn orange, power off, card
   out, power on.
3. **Old build, new card:** the ProUI layout shows the new font and icons, all in place. This is the Marlin check.
4. **Install the redesign's APK.** Every page against its saved picture. Look for dark
   specks around icons on coloured areas; accent and amber readable at arm's length; brightness 1 and 250.
5. **Knob:** click feel; hold from home, inside a menu, in an edit, printing, paused, dark; twist while pressing; sound off.
6. **Quick menu:** each item; Raise Z unhomed, then twice near the top.
7. **Level:** tramming with one screw turned 1/4: the fraction matches. A mesh, cancelled; then a mesh saved: still homed,
   and the profile is in `printer.cfg`.
8. **Print** of 30 minutes or more from the knob: Tune opens on Babystep Z and a babystep lands; pause, resume; link
   numbers as for the first GATE. Then `M112` from Mainsail, and restart from the knob.
9. Brightness, timeout, sound and direction survive an app restart.

**GATE printer (Ken):** 2 to 9 pass, and Ken keeps it. `feat/dwin-control` lands on `aquila` first, then this.

## Risks

- **Icons over coloured rows.** The panel drops near-black pixels by a rule we don't know (the virtual screen guesses at
  40 of 255), and today only the question popups' icon sits on a colour. If specks show,
  the row keeps its accent bar and loses its fill.
- **Order.** Without the new card, icons 94 and 95 are missing, so the APK follows the flash.
- **Version numbers.** Two builds numbered alike hold different modules. This branch's `addons_version` starts at 40.
