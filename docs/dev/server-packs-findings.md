# Server packs: findings

Recorded 2026-12-30 (Claude Opus 5.6) on `feat/server-packs`, cut from `aquila` at 0c530ac. Findings only: no plan, no
rulings, no code. Everything here comes from reading the code and comparing source trees; nothing was tried on the phone.

## The question

Ken, 2026-12-30: the servers ship inside the APK, so changing one means rebuilding the app. What would it take to download
them at install and run them from the phone's storage, so mods and version changes need no rebuild?

## Answer

The servers already run from the phone's storage. On first start the app unpacks them from the APK into its private
`files/` folder and runs them there. What is missing is a way to replace those files without the APK putting its own copies
back. Recommended: **server packs** (option 2 below), with the APK's copy kept as the fallback. Not yet ruled on.

## How it works today

- `BundleInstaller.init` copies `klipper`, `kalico`, `moonraker`, `octoeverywhere`, `obico` and `hh_wizard` from the APK's
  assets into `files/`. The services then run `files/<engine>/klippy` and `files/moonraker/moonraker` with Chaquopy
  (`BaseKlippyService`, `BaseMoonrakerService`, `BasePythonService.runPython`).
- **An app update wipes the folders.** They are replaced whenever `bundle_version` plus the app version differs from
  `files/.bundle_installed_version`. `bundle_version` holds the repo's HEAD commit (`getGitCommitHash` runs
  `git rev-parse HEAD`), so a CI build of any new commit should replace them, even if no server changed.
- **Some files are rewritten at every start.** The patches read the APK's copy, not the installed one, so an edit to these
  is lost each time a service process starts:
  - Klipper and Kalico: `chelper/__init__.py`, `mcu.py`, `extras/resonance_tester.py`, `extras/save_variables.py`,
    `extras/beam_beeper.py`, `extras/beam_camera.py`
  - Moonraker: `utils/sysfs_devs.py`
  - Obico: `utils.py`, `printer_discovery.py`, `moonraker_conn.py`
- **A changed Python file needs the process restarted.** Kalico loads its modules once per process, so `RESTART` in the
  console should not pick up an edit; stopping and starting the printer in the app does, because the service kills its process.
- Each service is its own process, and all of them run the installer. `withBundleInstallLock` keeps them from colliding.

## Why stock upstream can't simply be downloaded

The vendored trees carry Android changes. Compared with upstream at the versions we bundle:

| Server | Version | Files changed | What for |
|---|---|---|---|
| Kalico | v2026.11.00 | 8 | 5 for Android: `chelper/__init__.py`, `statistics.py`, `gcode.py`, `mcu.py`, `printer.py`. 3 are the fork's MPC work: `control_mpc.py`, `heaters.py`, `mpc_lag.py` |
| Klipper | v0.14.0 | 7 | Android: the same kinds of change, plus `serialhdl.py` and `resonance_tester.py` |
| Moonraker | 1cfb0c41 | 6 | 5 for Android: thumbnails read in-process, permissions, serial list. `zip_deploy.py` is a file upstream no longer has at that commit |

The build also adds Happy Hare, the Klipper add-ons (the DWIN screen among them), `beam_ext`, timelapse and a version file
(`bundleKlipper` in `app/build.gradle`). A pack has to be the finished tree that task produces.

## What stays in the APK

- **Python 3.10 and its packages**, installed at build time by Chaquopy. A server that needs a new compiled package still
  needs a rebuild; a pure-Python one could travel in a pack.
- USB serial, the camera, and the Kotlin side of the 4400 dashboard.
- **The C helper**, `libkalico_chelper.so` and `libklippy_chelper.so`, unless packs carry it. It must match the Python that
  calls it. The path is a placeholder filled in at install, so pointing it at a pack is easy. Android should allow loading
  it from app storage (Chaquopy loads its own compiled modules that way), but that is untested here.

**The next Kalico shows the limits.** v2026.11.00 to v2026.12.00 changes four C helper sources and one header, and one helper
function now returns something else (`steppersyncmgr_gen_steps`, which generates the steps). So it can't go out as Python files
alone: new Python with the old helper would be wrong in the code that moves the motors. It also changes the printer-side
firmware sources (8 files under `src/`), so check whether the printer needs reflashing. Its new requirement, matplotlib, is not
in the APK, but only `z_thermal_adjust` uses it, for a plot, and copes without it.
The known merge conflicts in `control_mpc.py` are in `open-issues.md`.

## Options

1. **Push files over adb, no app change.** The phone is rooted and runs a debug build, so `adb shell run-as
   com.brozinga.klippocket` or root should reach `files/`. Good for quick tests of files not in the rewritten list (the DWIN
   module, for example). Lost at the next app update. As root, keep the owner and SELinux label right. On 2026-12-06 Ken
   chose the app build over adb push for the DWIN module.
2. **Server packs (recommended).** One zip per server, made by CI from the vendored trees. The phone runs the pack if there
   is one, else the APK's copy.
3. **Nothing bundled, download at install** (the original idea). Needs everything option 2 needs, but a first start without
   internet fails, nothing is left to fall back on, and the fork moves further from upstream. Gains a smaller APK: zipped,
   Kalico is about 1.4 MB and Moonraker 0.35 MB, so little.

## What option 2 takes

- `BundleInstaller`: pick the pack or the APK's copy, and patch from the one picked. An app update must not wipe a pack.
  Code that reads server files straight from the assets or `files/<server>` has to follow: the default configs in both
  services, `Engines.KALICO_ENTRY`, and the config list in `InstanceEditorViewModel`.
- Download, unpack, swap and roll back: `FrontendOverlay` and `FrontendUpdateChecker` do most of this for Fluidd, Mainsail
  and Voyager. They check no checksum; `AppUpdateChecker` does (SHA-256), and packs should too. The front ends' swap allows
  for a running web server; a server pack should swap only while its services are stopped.
- C helper: built by CI into the pack, and refused if it does not match.
- Compatibility: a pack names the app version or Python package set it needs, and the app refuses one it can't run.
- CI: a job that builds and publishes packs, and a script that pushes a locally made one from the PC.
- UI: installed version, install, go back to the APK's copy. Refused during a print. `isPrintActive` treats a failed check
  as "no print", which is fine for a warning but not for a refusal.

**Size:** Large (it swaps the code that drives the printer). Possible phases: (1) packs pushed from the PC, Python only;
(2) the C helper, so Kalico versions can change; (3) downloads and the version picker. Phase 1 alone should end most rebuilds.

## Questions for Ken before a plan

1. Option 2, or is option 1 enough for now?
2. Which servers: Kalico and Moonraker only, or Klipper and the companions too?
3. Where do packs come from: releases on the fork, the PC over the LAN, or both?
4. Where is the picker: the 4400 dashboard, the app's Settings, or both?
5. Should a pack survive an app update, or should the newer of the two win?
6. If a pack fails to start, does the app go back to the APK's copy by itself, or wait for you?
7. Is this meant for upstream one day? That decides how far `BundleInstaller` may change.
