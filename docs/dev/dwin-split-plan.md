# Plan: move the DWIN screen to its own repo

Model: Claude Sonnet 5.6 (build). Claude Opus 5.6 (plan, review).

Size: Medium. Branch: `feat/dwin-split`, cut from `aquila` at `9613a9b`.

The DWIN screen moves to `kagebarton/klipper-dwin-display`, a standalone repo (not a fork: GitHub's default search
leaves forks out). That repo is the master copy; KlipPocket carries a synced copy at the same paths, so the APK build
does not change.

## Rulings (Ken, 2026-12-29)

1. First version: Kalico and Klipper, probe optional.
2. Klipper is proven by CI only (firmware compiles, tests run on its code). The README says it has never run on a printer.
3. The card files ship as they are, with credits: Voxelab logo and Chinese buttons (Voxelab Red pack), the panel's
   original font outside characters 32-126, DejaVu Sans Mono inside. The README says the GPL does not cover those parts.
4. History is kept, filtered to the DWIN files.
5. Name `klipper-dwin-display`; module and config section stay `dwin_display`. Public from the first push.
6. Releases hold source and the build script, no firmware files.
7. Done when CI is green in both repos. No printer check is required.

Assumed (Ken may overrule): MPC work and `dwin_uart.c` are untouched. Outside the app, the Info page leaves out the
KlipPocket, Dashboard and Mainsail lines. Without a probe, "Z off" shows the babystep alone and probe-only menu items
are hidden. The first tag is `v0.1.0`.

## New repo

| Here | There |
|---|---|
| `app/src/main/klipper_dwin_display/dwin_display/` | `dwin_display/` |
| `app/src/test/python/{test_dwin_*,dwin_fakes}.py`, `dwin_screens/` | `tests/` |
| `docs/dev/pc-harness/dwin-screen/` | `virtual-screen/` |
| `firmware/kalico-dwin/` | `firmware/` (one patch per engine) |
| `firmware/configs/voxelab-aquila-gd32f103-dwin.config` | `firmware/configs/` |
| `firmware/dwin-set/DWIN_SET/` | `DWIN_SET/` |

Commits there, in order:

1. The filtered history: `uvx git-filter-repo` on a fresh clone of `aquila`, never on a working checkout. Include the old
   single file `klipper_dwin_display/dwin_display.py`; drop `__pycache__` and `firmware/dwin-set/voxelab-red/`. Before
   the first push, list every path in the history and check that nothing else came along.
2. Fix paths for the new layout; add `LICENSE` (GPLv3) and CI. CI fetches the engines at the app's pins (Kalico
   `v2026.11.00`, Klipper `v0.14.0`), runs the tests with `load_klippy` pointed at them, and builds both firmwares.
3. Klipper: its own patch (the Kalico one fails on `src/stm32/Makefile`), and tests of the module on both engines.
   Check that every G-code command and object the module uses exists there. Known: `actions.py` always sends
   `DETACH_PROBE`, which only Kalico's `dockable_probe` has; send it only when that is configured.
4. Probe optional: `state.py` looks up `probe` with no default. Tests and a picture for a printer without one.
5. Info page outside the app, as assumed above.
6. `install.sh` (link the module into `klippy/extras` or Kalico's `klippy/plugins`), a firmware build script that needs
   no KlipPocket image, and the README: what it is (the screen runs through the printer's own board, no extra wiring),
   a screenshot, what is tested and what is not, required config sections, install, flashing the card, credits, and
   where the old plans are (KlipPocket's `archive/` tags, which code comments cite).

## KlipPocket, on this branch

1. `scripts/sync_dwin.sh <ref>`: copies the module, `dwin_uart.c`, the Kalico patch and the firmware config from the new
   repo to their present paths, and records the commit in `app/src/main/klipper_dwin_display/SOURCE`. Any commit will do
   for a test; `aquila` takes only tags. Run it for `v0.1.0`.
2. Delete the moved tests, pictures, virtual screen and card. Replace them with one small test that the module loads and
   finds what it needs in both bundled engines. Drop Pillow and `greenlet` from CI if nothing else imports them, and the
   `dwin-screen` path rule. The scripts that drive the printer (`dwin-knob*`, `rate_replay.py`, `setup.sh`) stay.
3. Move the DWIN entries of `open-issues.md` to GitHub issues there. Link the new repo from the fork's docs and
   `CLAUDE.md`, with the rule: change the screen there, then sync.

`feat/mpc-lag` also edits `pc-harness/setup.sh`: leave that file alone here.

## Checks

- Before the probe change, the moved tests pass unchanged except for paths.
- After the sync, `git diff aquila -- app/src/main/klipper_dwin_display firmware/kalico-dwin` shows only commits 3-6.
- Both CI runs green, then one `/code-review medium` by Opus over both repos' new commits.
- Not required, but the synced module changes status code that runs every second: look at the screen at the next print.
