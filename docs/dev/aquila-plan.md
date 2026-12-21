# Plan: KlipPocket on a Voxelab Aquila, with its DWIN screen

This fork of [KlipPocket](https://github.com/Brozinga/KlipPocket) runs one specific printer, a
Voxelab Aquila, from an Android phone (a Redmi Note 4). It adds what upstream KlipPocket doesn't
have for this printer: an Aquila board and firmware profile, a WebRTC camera, and a driver for the
printer's own DWIN touchscreen. Where a change is useful beyond this printer, it goes upstream as a
pull request, so the fork stays small.

This replaces an earlier plan to turn octo4a (an OctoPrint host app) into a Klipper host. Most of
that plan's work already exists in KlipPocket (§2).

**Decisions so far**

- Build on KlipPocket instead of converting octo4a. octo4a stays as the OctoPrint app.
- **Engine: Kalico**, not mainline Klipper. Kalico has MPC hotend control, which the printer
  already uses under Marlin (§1.1). Mainline Klipper stays a fallback, using PID.
- Firmware is always built from source, from the same engine version the app bundles, and never
  taken prebuilt (§4).
- The DWIN screen stays on its existing cable. No extra wiring (§6).
- A working, tuned Marlin build for this printer lives in `kagebarton/Marlin`, branch
  `KT-Oct-2026`. It is the source for the printer config and the rollback firmware.

## 1. Target printer

Facts taken from the Marlin build (`Configuration.h`, `Configuration_adv.h`,
`pins/stm32f1/pins_CREALITY_V4.h`), which prints correctly on this machine:

| Item | Value |
|---|---|
| Board | Voxelab Aquila (`BOARD_VOXELAB_AQUILA`, FFP0173 1.0.1 pinout) |
| MCU | GD32F103RET6. Marlin's `STM32F103RE_creality` env builds and runs on it. |
| Bootloader | Creality-style, 28 KiB offset, flashes `*.bin` from the SD card |
| Host serial | USART1 (`PA9`/`PA10`) through the board's CH340 USB chip, 250000 baud. Under Marlin, through the CH9340C module to octo4a on the phone, 500000 dropped 0.5–1% of printer-to-host bytes (clean gaps, no garbage) and 1M "had trouble on big dumps" (MriscocProUI `boot-hang/notes/`, 2026-09). Never tested on a PC, through the onboard CH340G, or with Kalico. |
| Drivers | TMC2208 ×4 in UART mode, after a hardware mod: single-wire UART on X `PC6`, Y `PC9`, Z `PA13`, E `PA14`. StealthChop on XY and Z. |
| Probe | KlackEnder dockable magnetic probe (Marlin `MAG_MOUNTED_PROBE`), on `Z_STOP_PIN` `PA7`. Offset `{4.5, 26.5, -2.77}` in `Configuration.h`; the live M851 value is Z −2.85. Dock at X247 Y114, on the X gantry. |
| Bed / Z | 235 × 235, Z max 250 |
| Screen | DWIN Ender-3 V2-class screen, driven by ProUI (`DWIN_LCD_PROUI`) on USART3 (`PB10`/`PB11`) at 115200. Uses MRiscoC's DWIN_SET (`9.ICO`). |
| Encoder / beeper | MCU pins on the EXP3 header: ENC `PB14`, EN1 `PB15`, EN2 `PB12`, beeper `PB13` |
| Other | Part fan `PA0` (soft PWM), hotend `PA1`/`PC5`, bed `PA2`/`PC4`. The filament runout sensor has been removed. |

### 1.1 printer.cfg from the Marlin config

Start from upstream Klipper's `config/printer-voxelab-aquila-2021.cfg` for the pins. Take the
values from the Marlin build where they differ. This printer isn't stock.

| Marlin | Kalico / Klipper |
|---|---|
| steps/mm 80 / 80 / 400 / 702 at 1/16 microstepping | `rotation_distance` 40 / 40 / 8 / ~4.558. The example's 34.406 is the stock extruder. |
| `INVERT_Z_DIR true` | `!` on the Z `dir_pin` (as the example) |
| `TEMP_SENSOR_0 11`, `TEMP_SENSOR_BED 1` | hotend `Generic 3950`, bed `EPCOS 100K B57560G104F`. The example's hotend sensor is wrong for this printer. |
| TMC currents 900 / 1000 / 700 / 800 mA RMS | `[tmc2208 stepper_*] uart_pin:` as in §1, `run_current` 0.9 / 1.0 / 0.7 / 0.8 |
| KlackEnder probe, offset `{4.5, 26.5, -2.77}`, live M851 Z −2.85 | `[dockable_probe]` (Kalico), `x_offset` 4.5, `y_offset` 26.5, `z_offset` 2.85 (the sign is the opposite). The user's live Marlin value is −2.85, and the user declined `PROBE_CALIBRATE`, so keep 2.85. Z endstop `probe:z_virtual_endstop`. Dock moves come from Marlin's `MAG_MOUNTED_*` settings (§4). |
| `INPUT_SHAPING` X 48.4 Hz ζ 0.20, Y 44.4 Hz ζ 0.10 | `[input_shaper]` `shaper_type: zv` with the same frequencies and damping |
| `ADVANCE_K 0.22` | `pressure_advance` starting near 0.22, then re-tune |
| Runout sensor | None. The sensor is gone from the printer, so there is no `[filament_switch_sensor]`. |
| UBL | `[bed_mesh]` |
| `MPCTEMP` | **Kalico:** `control: mpc` (`extras/control_mpc.py`), then calibrate. Marlin's MPC values don't carry over directly. **Mainline Klipper:** `control: pid` and `PID_CALIBRATE`. |
| `restart_method` | `command`. The CH340 doesn't reset the MCU on DTR. |

`PA13` is a debug pin. On the GD32 clone it is only usable as a normal pin with the "Disable SWD at
startup" firmware option (§4). Without it, the Z driver's UART won't respond.

KlipPocket's Kalico notes (`docs/kalico.md`) apply. In particular, Z Calibration
(`klipper_z_calibration`) needs a physical Z endstop, so it can't be used with the probe as the
Z endstop.

The committed config is `firmware/printer-configs/voxelab-aquila-kalico.cfg`. Corrections found while
checking it against the Kalico source: the fan section is `cooling_fan`, not `part_cooling_fan`;
`sense_resistor: 0.110` on all four TMC sections; no `baud:` line (the app's `mcu.py` rejects it, and
Kalico defaults to 250000); `z_offset` is required by `[dockable_probe]`.

## 2. What KlipPocket already covers

| Need | KlipPocket today |
|---|---|
| Klipper host, Moonraker, frontends | Klipper v0.14.0 and Kalico v2026.11.00 vendored into the APK and run in embedded Python (Chaquopy 3.10). Moonraker, Fluidd, Mainsail and Voyager bundled. No Linux environment, no proot. |
| Installing beside octo4a | Separate app (`com.brozinga.klippocket`), so nothing to do |
| USB serial | usb-serial-for-android behind a pty. The CH340 is in the default probe table. |
| Baud rate | Explicit per-board setting, default 250000 (`serial/UsbBaud.kt`) |
| USB re-enumeration | The virtual port stays open while the board is gone (`serial/UsbSerialManager.kt`) |
| Multiple MCUs | Supported (`docs/multi-mcu.md`) |
| Battery optimization, autostart | Prompted at launch, autostart per printer |
| Firmware build | Docker menu on a PC (`scripts/firmware_menu.sh`): engine's own menuconfig, build, validation, flash, verify. SD-card boards are supported. Board profiles live in `firmware/configs/*.config`. |
| Camera | Phone or USB camera as MJPEG and snapshot on port 8889, with timelapse |
| Without an accelerometer | `docs/mods/input-shaper-manual.md` (ringing tower). Not needed at first: the Marlin frequencies carry over. |

## 3. What this fork adds

1. An Aquila firmware profile and printer config (§4, §1.1). Upstreamable.
2. A WebRTC camera (§5). Upstreamable.
3. The DWIN screen driver (§6). The host module is upstreamable. The MCU side needs a firmware
   fork, which upstream may not want.

## 4. Firmware

Earlier attempts with prebuilt Klipper firmware (through BeamKlipper) never connected. The likely
causes are all things a prebuilt can get wrong for this board without a visible error:

- a build for a different Aquila MCU (N32G452, or the HC32F460 boards)
- the wrong bootloader offset, or USB instead of USART1 as the interface
- a baud rate that doesn't match the app's setting
- a flash that silently didn't take, so the board still runs Marlin and answers with text
- firmware from a different engine version than the host

So the firmware is built from source with KlipPocket's firmware menu, using a committed profile.

**Profile** `firmware/configs/voxelab-aquila-gd32f103.config`, following the Neptune 3 Pro
profile's format (`#!` directives plus a normal `.config`):

| menuconfig option | Value | Directive |
|---|---|---|
| Micro-controller architecture | STMicroelectronics STM32 | |
| Processor model | STM32F103 | `assert: CONFIG_MCU="stm32f103xe"` |
| Enable extra low-level configuration options | yes | |
| Disable SWD at startup (for GigaDevice stm32f103 clones) | **yes.** Frees `PA13` for the Z driver's UART. | `assert: CONFIG_STM32F103GD_DISABLE_SWD=y` |
| Bootloader offset | 28KiB bootloader | `assert: CONFIG_FLASH_APPLICATION_ADDRESS=0x8007000` |
| Clock reference | 8 MHz crystal | |
| Communication interface | Serial (on USART1 PA10/PA9) | `assert: CONFIG_STM32_SERIAL_USART1=y` |
| Baud rate | 250000 | `assert: CONFIG_SERIAL_BAUD=250000` |
| Screen UART (DWIN fork only, §6) | USART3 (`PB10`/`PB11`), 115200 | |

**Status (2026-12-02):** the profile is committed and builds with Kalico v2026.11.00 (16,204 B). The
`CONFIG_MCU` string and option names are confirmed against Kalico's Kconfig. The assert lines
in the file cover the table above.

**Flash size.** Klipper assumes 64 KiB of flash for every STM32F103 (the `stm32f103x8` size,
`FLASH_SIZE` in `src/stm32/Kconfig`). With the 28 KiB bootloader that leaves a 36,864 B application
area, though the GD32F103RET6 has more flash. The Kconfig value has no prompt, so menuconfig can't
change it. The first build, with every optional feature on, came out at 38,396 B and the build
refused it. The profile turns off what this printer doesn't use: SPI, I2C, the accelerometers,
thermocouples, load-cell ADCs, LDC1612, ST7920, HD44780, NeoPixel, the pulse counter and TMC SPI
endstop. ADC, hard PWM (a BLTouch needed it; the KlackEnder doesn't, so it could go if flash runs short), buttons (encoder) and TMC UART stay. Adding a feature to this MCU
later means giving up another. The DWIN passthrough (§6) is about 250 lines and should fit easily.

**Hardware results (2026-12-05).** Proving the connection on a PC (the steps below), with the
printer on USB:

- The MCU connects, the config loads and klippy reaches Ready. Firmware, bootloader offset,
  interface and baud are right.
- `DUMP_TMC` answers on X, Y and Z. `PA13` works, so the SWD option does its job.
- **Fixed: the extruder TMC moved from `PA15` to `PA14`.** On `PA15`, Klipper couldn't read E
  (`Unable to read tmc uart 'extruder' register IFCNT`, later `GCONF`). The driver did reply, but
  the reply arrived garbled, so the fix was to rewire E's single-wire UART to `PA14`. `PA14` is the
  SWD clock pin, which the firmware frees with `SWJ_CFG_DISABLE` along with `PA13` and `PA15`.
  Verified on 2026-12-05 with the PSU on: all four drivers initialise with no TMC errors, and 5
  `DUMP_TMC REGISTER=IFCNT` reads each on X, Y, Z and E all return clean replies (E: 25 of 25
  earlier). The last Marlin build (bugfix-2.1.x, `KT-Oct-2026`, with `TMC_UART_PIN_E` set to
  `PA14` and rebuilt) passes `M122` "Testing X/Y/Z/E connection... OK" 11 times in a row, and
  `M906` reads 900/1000/700/800 mA. Reflashed Kalico afterwards reads all four clean again.
  - *What `PA15` looked like, for the record.* Marlin passed on it (`M122` OK, so it got at least
    one CRC-valid reply). The wiring and firmware setup were ruled out: the idle level was normal,
    a pull-up and bauds from 19200 to 50000 didn't help (0 CRC-valid replies at every rate), and
    X/Y/Z read clean at every one of those rates. The raw bytes were the right frame (`05 FF <reg>
    ...`, correct CRC once realigned by hand), but the bits slipped: the first 2-3 bytes read clean,
    then every sample was a bit late. A sampling model fit only with E's falling edges arriving
    late, about 0.3-0.4 bit at 40000, and its bits 0.5-1 % short. Klipper's `tmcuart.c` polls for
    the start bit once per bit time and samples all 80 bits on that fixed grid, so it drifts over
    the edge within a few bytes. Marlin's `SoftwareSerial` resyncs on every byte's start bit, so it
    copes. The likely cause was a poor joint or too weak a pull-down on E's single-wire mod at
    `PA15`, never confirmed with a scope. If another driver ever shows this, the firmware fallback
    is to patch `tmcuart.c` to poll the start bit more finely and resync on every byte.
  - *Also on 2026-12-05.* The thermistors read right once nothing else was in their headers: hotend
    21 °C and bed 21 °C at room temperature (ADC 0.9615). An earlier bed reading of 106.8 °C was the
    hotend fan plugged into a thermistor header, about 5 kOhm. Hot-plugging a connector on the
    powered board dropped the MCU's USB link twice, so connect things with the PSU and USB off.
- X and Y endstops read and flip correctly.
- Probe: docked reads TRIGGERED/DOCKED, on the carriage reads open/ATTACHED, pin pushed reads
  TRIGGERED. So `check_open_attach: True` is correct.
- `FORCE_MOVE` +10 mm moves X right, Y away from its switch, and Z up.
- `G28 X Y` works. `G28 Z` with the probe works (with auto attach/detach off).
- Pickup works step by step (`MOVE_TO_APPROACH/DOCK/EXTRACT_PROBE`). Detach works step by step:
  `G0 Z20`, `MOVE_TO_INSERT_PROBE`, `G0 Z1`, `MOVE_TO_DETACH_PROBE`, `G0 Z20`, and the probe ends
  DOCKED.
- The automatic cycle works (`SET_DOCKABLE_PROBE AUTO_ATTACH_DETACH=1`, then `G28`): it picks up
  the probe, homes Z, stows it via Z20/Z1/X200/Z20, and ends at Z10 over X113 Y91 with the probe
  DOCKED, no errors, and the motion looked right at the printer.
- *Tweak later (seen 2026-12-06 on the phone run):* the probe cycle wastes time. Around the dock the
  head drops from about Z20 to Z10 and climbs back to Z20. Likely cause: two Z heights fighting.
  `[safe_z_home] z_hop: 10` versus `[dockable_probe] z_hop: 20` and the `G0 Z20` in
  `pre/post_detach_gcode`, with `restore_toolhead: True` putting the head back to Z10 between them.
  Things to try, one at a time and watched at the printer: `[safe_z_home] z_hop: 20`, or
  `restore_toolhead: False`. Don't touch the Z1 detach path; the catch needs it exactly.
- Not yet run: `MPC_CALIBRATE`, the bed `PID_CALIBRATE`, a bed mesh and pressure advance.
  Deferred on purpose (2026-12-06): the printer is indoors, so the timing tests use cold "air
  prints" and heating waits until it is back in the garage.

**Cold air-print run on the PC (2026-12-06).** With the DWIN passthrough firmware flashed (§6.6),
the board connects, all four TMC drivers read IFCNT clean, and `G28` does the full probe
pickup/home/stow and ends DOCKED at X113 Y91 Z10. Then `GXP chainring spacer v1` as a Klipper cold
run (below) printed to completion: 574 s, 1.72 MB sent to the MCU, `srtt` 2-3 ms, no retransmits
during the print (9 bytes at connect only), nothing in the error log.

- *Cold-run files.* `~/Downloads/klipper_coldrun.py IN OUT [--repeat N] [--z-lift MM]` converts a
  Marlin-flavoured Orca file. It drops Marlin-only and heater commands (`G29`, `G12`, `M92`,
  `M302`, `M900`, `M306`, `M201/203/205`, `M104/109/140/190`, `M75`, `@Object` markers), keeps every
  move and extruder step at full 702 steps/mm, adds `SET_GCODE_OFFSET Z=10` after `G28`, and wraps
  the run in Kalico's `COLD_EXTRUDE HEATER=extruder ENABLE=1/0` (session-only, no config change; a
  cancelled run leaves it on until restart). Unload the filament first and back off the Sherpa
  tension. Made so far: `GXP chainring spacer v1_KLIPPER-COLD.gcode` (~10 min) and `…-x9.gcode`
  (9 passes, each with its own `G28`, ~1.5 h).
- *Offline checks.* Batch mode (`klippy.py cfg -i x.gcode -o out.bin -d dict`) can't do `G28` with
  `[dockable_probe]` ("Probe detach failed!": there is no pin to read), so swap `G28` for
  `SET_KINEMATIC_POSITION X=113 Y=91 Z=10` in a copy. Batch mode also always allows cold extrusion
  (`heaters.py` `is_fileoutput`), so it can't prove `COLD_EXTRUDE` works.
- *Louder than Marlin.* The StealthChop thresholds match (100/100/3, E SpreadCycle). Two real
  differences: the Marlin cold run used `M92 E40`, so its extruder barely moved; and the SpreadCycle
  chopper differs. Marlin `CHOPPER_DEFAULT_24V` writes TBL 1, TOFF 4, HEND 5, HSTRT 0; Kalico
  defaults to TBL 2, TOFF 3, HEND 0, HSTRT 5. To match Marlin, add `driver_TBL: 1`, `driver_TOFF: 4`,
  `driver_HEND: 5`, `driver_HSTRT: 0` to each `[tmc2208 …]` section. Not done yet: one change at a
  time, after the phone run.
- *PC harness, rebuilt 2026-12-06.* As above, plus: a venv with `pyserial cffi greenlet jinja2
  markupsafe numpy` (system python has no pyserial); compile `c_helper.so` by hand from
  `SOURCE_FILES` with `COMPILE_ARGS`; set `self._baud = 250000` where `mcu.py` sets 0; wrap the
  config in a `printer.cfg` that includes it and adds `[virtual_sdcard]`; drive it through the API
  socket (`-a`). Today the PC saw the onboard CH340G (`1a86:7523`, `usb-1a86_USB_Serial-if00-port0`),
  not the CH9341 module.

**Dock geometry.** The dock rides on the X gantry, so only X matters for attaching. The catch that
strips the probe is on the right frame upright, so detaching needs Marlin's exact path: into the dock
at Z20, drop to Z1 at X247, slide to X200. Kalico's detach has no Z hop of its own, so
`pre_detach_gcode` and `post_detach_gcode` each do `G0 Z20`, mirroring Marlin's `MAG_MOUNTED_STOW_1`
and `STOW_4`. Don't change `detach_position: 200,114,1`. The detach runs after `home_rails_end`, so Z
is already in true coordinates.

**Harness used for the PC checks.** A copy of `app/src/main/kalico/klippy` with three patches:
`${DEST_LIB}` replaced by a `c_helper.so` compiled by hand with chelper's `COMPILE_ARGS`;
`${TTY_PATH}` replaced by `/dev/serial/by-id`; and `mcu.py` forced to `self._baud = 250000`, because
the app's `mcu.py` opens the port as a pipe with no baud set. For the extruder TMC work,
`extras/tmc_uart.py` was also patched to log each raw reply (`DBG tmcuart read … raw=…`) and to
take `TMC_BAUD` from the environment, which needs a fresh process, not `RESTART`. A printer power cycle needs
`FIRMWARE_RESTART`. A config change needs `RESTART`, which turns auto attach/detach back on and
clears homing. A config can also be checked offline, with no serial port, using `klippy.py <cfg> -i
in.gcode -o out.bin -d firmware/output/voxelab-aquila-gd32f103-kalico.dict`.

**Filename.** Don't set a fixed `#! flash_filename:`. Use a unique name per build, as the Marlin
builds already do (`firmware-<timestamp>.bin`), so the SD bootloader doesn't skip a file it has
already flashed. Check whether the Aquila's bootloader needs this before settling it.

**Engine.** Build with Kalico, at the tag the app bundles. `FW_KLIPPER_SRC` / `FW_ENGINE_TAG` in
`scripts/build_firmware.sh` point the build at another source tree, which is how the DWIN fork
gets built later (§6).

**Proving the connection, one layer at a time.** Don't test the firmware through the phone first.

1. On a PC, with the printer on USB: `klippy/console.py -b 250000
   /dev/serial/by-id/usb-1a86_USB_Serial-if00-port0`. If it connects and prints the MCU's
   identify data, the firmware, bootloader offset, interface and baud are all right.
2. On the PC: full klippy with the §1.1 config. Home, heat, check the drivers with `DUMP_TMC`.
3. On the phone with KlipPocket. Only app and USB problems are left at this point.

**Switching back to OctoPrint.** octo4a needs Marlin on the board. Keep the last print-verified
Marlin `.bin` beside the Kalico one. Going back means reflashing it from the SD card and opening
octo4a.

## 5. WebRTC camera

KlipPocket's camera (`service/CameraService.kt`) encodes YUV frames to JPEG and serves MJPEG over
its own socket server on port 8889. octo4a has a WebRTC camera that is already tuned on this phone.
The port is planned in `docs/dev/webrtc-camera-plan.md` on `feat/webrtc-camera`: design, commits, and an
on-device GATE that holds the PR. Code goes on `feat/webrtc-camera` (first cut from `main` at `a67453b`, rebuilt on `aquila` 2026-12-21).

Decided 2026-12-08:

- WebRTC is a route on the camera server, next to MJPEG and snapshots.
- MJPEG and WebRTC switches, both on by default.
- The app lists one camera in Moonraker through an include file, WebRTC when it is on, with
  absolute URLs. Relative ones can't reach port 8889.
- The 4400 dashboard plays WebRTC with MJPEG as the fallback; the preview tab stays on MJPEG.
- The AGPL-3.0 origin of the octo4a code needs Ken's decision before any PR.

## 6. The DWIN screen

### 6.1 Approach

[DGUS-reloaded-Klipper](https://github.com/Desuuuu/DGUS-reloaded-Klipper) targets T5UID1 "DGUS
II" screens, whose UI lives in the screen's firmware. The Aquila's screen is the Ender-3 V2-class
DWIN that Marlin's ProUI drives with drawing commands. Its UI lives entirely in the printer
firmware, so DGUS-reloaded's pages, variables and routines don't apply.

Desuuuu's [Klipper fork](https://github.com/Desuuuu/klipper) (`dgus-reloaded` branch, archived,
last upstream merge Aug 2022) has a separate MCU-side part that does carry over: a UART
passthrough (`src/generic/t5uid1/serial_irq.c`, `src/stm32/t5uid1/`, about 250 lines). It
configures a second UART and adds `config_t5uid1`, `t5uid1_write` (host to screen) and
`t5uid1_received` (screen to host). It also has a watchdog: if the host stops sending
`t5uid1_ping`, the MCU sends a preset frame to the screen by itself. Only its framing is
DGUS-specific: `5A A5 len cmd …` on send, and the receive parser.

So the work is a new display module on that transport, not a port of DGUS-reloaded.

### 6.2 Why this screen suits that design

From Marlin's `lcd/dwin/common/dwin_api.cpp` and the pins file:

- **The screen only receives drawing commands.** Each frame is `AA <cmd> <args> CC 33 C3 3C` at
  115200 baud. The only thing read back is a startup handshake.
- **The knob isn't on the UART.** The encoder and beeper are MCU pins (§1). Klipper's
  `buttons.py` already decodes rotary encoders from MCU pins.
- **The screen stays on USART3 on its existing cable.** The host link stays on USART1.
- **The icons and fonts are already on the screen**, in MRiscoC's DWIN_SET (`9.ICO`), the set ProUI
  uses. The new UI draws the same icons by ID, with no screen reflash.

### 6.3 Where the pieces go

- **MCU side: a Kalico fork** with the rebased UART passthrough, built through the firmware menu
  with `FW_KLIPPER_SRC` (§4). It has to match the Kalico version the app bundles, so every Kalico
  update in the app means rebasing the fork, rebuilding and reflashing.
- **Host side: a module directory** like `app/src/main/klipper_beam_ext`, which `app/build.gradle`
  already copies into both engines' `extras/`. The host module doesn't depend on the engine, but
  it needs the matching firmware commands to be present.

### 6.4 Work

| Piece | Size | Source |
|---|---|---|
| MCU: rebase the UART passthrough onto the bundled Kalico tag, add `AA … CC 33 C3 3C` raw framing, Kconfig for USART3 on STM32F103 | small | Desuuuu's `src/` + Marlin `dwin_api.cpp` |
| MCU: buffer frames split across messages. A text-draw frame can be about 100 bytes, but a Klipper message holds at most 64. | small | new |
| MCU watchdog: on host loss, draw a "host disconnected" screen | small | Desuuuu's timeout mechanism |
| Host: Python port of the drawing primitives (text, icons, rectangles, lines, area copy) | ~540 lines of C++, mechanical | `dwin_api.cpp` |
| Host: the UI (status screen, menus, print/temperature/move, mesh view), driven by printer objects | **the bulk of the work** | ProUI's `dwin.cpp` is 4,800 lines tied to Marlin internals. Use it for layout and icon IDs, not as code to port. |

Community projects already run E3V2 screens with Klipper using a Python port of Marlin's DWIN
drawing code, over a separate host serial port. Swapping their transport for the MCU passthrough
could save most of the UI work. Check their state and licences first.

### 6.5 Order and risks

1. **Proof first.** Rebase only the MCU passthrough, flash it, and have a few lines of host code
   complete the handshake and draw one string and one icon. Do this on the PC (§4 step 2), then in
   KlipPocket.
2. **Bandwidth.** Screen traffic shares the 250000-baud host link with step commands. Status
   updates are small, but a full menu redraw is a few KB. Rate-limit redraws, and watch `srtt` and
   `bytes_retransmit` during a print with the screen active.

### 6.6 Progress (2026-12-06)

The MCU passthrough is written from scratch (not rebased from Desuuuu's code) and builds; it is
flashed on the printer. A throwaway host proof drew on the screen through it (below); no host
module yet.

- **Files.** `firmware/kalico-dwin/src/stm32/dwin_uart.c` (new file) and
  `firmware/kalico-dwin/kalico-dwin.patch` (adds `WANT_DWIN_UART` to `src/stm32/Kconfig`, under
  `LOW_LEVEL_OPTIONS`, F1 only, not with USART3 as host serial, and one line to
  `src/stm32/Makefile`). The vendored Kalico in `app/src/main/kalico` stays stock. Profile
  `firmware/configs/voxelab-aquila-gd32f103-dwin.config` = the §4 profile plus
  `CONFIG_WANT_DWIN_UART=y`, asserted, so a build against stock Kalico stops.
  `scripts/build_aquila_dwin_firmware.sh` copies the image's `/opt/kalico`, overlays and patches it,
  and runs `build_firmware.sh` with `FW_KLIPPER_SRC`. Output
  `firmware/output/voxelab-aquila-gd32f103-dwin-kalico.bin`: 17,552 B (stock 16,204), no warnings
  (17,600 B with the RX batching fix below).
- **Protocol.** `config_dwin oid baud` (one instance; sets up USART3 `PB10`/`PB11`, IRQ priority 1,
  reserves the pins), `dwin_write oid data` (raw bytes into a 512 B ring; a write that doesn't fit
  is dropped whole and flagged, so a frame is never cut; frames longer than one message arrive in
  order and need no reassembly), `dwin_query oid` → `dwin_state oid free overflow` (credit flow
  control: never send more than `free`), `dwin_set_fallback oid timeout_ticks data` (≤48 B sent once
  if no write/query arrives for the timeout; 0 disarms), `dwin_received oid data` (screen → host,
  ≤16 B per message). Write and query are `HF_IN_SHUTDOWN`, so the host can still draw the shutdown
  reason.
- **Screen protocol facts, from Marlin `lcd/dwin/common/dwin_api.cpp` and `proui/dwin_lcd.cpp`
  (`kagebarton/Marlin` `KT-Oct-2026`).** Frame `AA <cmd> <args> CC 33 C3 3C`, words big-endian.
  Handshake `00` → reply `AA 00 'O' 'K' …`. ProUI init: wait 750 ms, handshake, `34 5A A5 01`
  (portrait, 272×480), `25 01 01` (JPG 1 into cache 1). Clear `01 color`; line `03`; rectangle `05
  mode color x1 y1 x2 y2`; area move `09`; string `11 (bShow<<6)|size color bcolor x y text`; icon `23
  x y (IBD<<7|BIR<<6|BFI<<5|lib) id`, where ProUI's `drawIcon` uses BFI=1 and lib 9 (`ICON 9`,
  `ICON_LOGO` 0); area copy `27`; brightness `30 level`; update `3D`. Fonts 0-9 = 6x12 … 32x64.
- **Screen assets.** The screen runs the MRiscoCProUI `DWIN_SET (Voxelab Red)` set,
  `classicrocker883/MRiscoCProUI` @ `c2836e9`, `display assets/Aquila Display Firmware/Firmware
  Sets/`: `0_start.jpg` (10,255 B), `1_English.jpg` (32,403), `2_Chinese.jpg` (32,048), `9.ICO`
  (193,867), `T5UIC1.CFG` (16), `T5UIC1_V20_4页面_191022.BIN` (17,937). Fonts are built into the
  screen's kernel; icons come from `9.ICO`.

#### Host proof (2026-12-06): pass, with one firmware bug

PC harness (§4), printer USB moved from the phone to the PC (`/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0`,
250000). Firmware: the DWIN build above, version `v2026.11.00-0-g488b45d-dirty-20261206_162949-a0c6eb7d73d0`.
Throwaway script (session scratchpad, not kept): klippy `serialhdl` + reactor, raw commands only.
The MCU was configured with `allocate_oids count=1`, `config_dwin oid=0 baud=115200`,
`finalize_config crc=0` and nothing else (no steppers, heaters or fans). Writes ≤48 B, each gated
by `dwin_query` free space. Run log (run 3; runs 1-2 found a harness bug and the MCU still
configured, then `reset`):

```
   0.548 free/overflow at idle: (511, 0)
   1.305 dwin_received aa / 00 / 4f / 4b / cc / c3   (one message per byte)
   1.323 HANDSHAKE PASS
   1.329 dwin_received aa / 34 / 4f / 4b / cc / c3   (reply to 34 5A A5 01)
   1.343 drawn: title + ICON_LOGO; update sent
   1.453 CREDIT write 48 B: free right after (467, 0), 100 ms later (511, 0)
  16.566 OVERFLOW burst 40 writes x 48 B: query1 free=35 overflow=1, query2 free=71 overflow=0
  16.616 rows updated
  16.617 stats bytes_write=3118 bytes_read=3729 bytes_retransmit=9 bytes_invalid=0 srtt=0.003 rto=0.025
```

Frames sent: handshake `AA 00`; direction `AA 34 5A A5 01`; clear `AA 01 0000`; string `AA 11 43
FFFF 0000 0028 012C "KlipPocket DWIN"` (font 3 at 40,300); icon `AA 23 0047 0034 29 00`
(`ICON_LOGO`, lib 9, BFI=1, at 71,52 as ProUI); update `AA 3D`; each followed by `CC 33 C3 3C`.
Overflow burst: clear, then 40 string frames `"%02d:" + "ABCDEFGHIJ"*3`, font 0, at y = 12·n,
sent with no query between, then update.

- **On the screen (Ken):** the title and logo appeared. After the burst the screen showed numbered
  rows with gaps, and from row 18 on only even rows. Rows drawn were whole, none garbled.
- **Handshake and commands:** the screen answers the handshake and the direction command with
  `AA <cmd> 'O' 'K' CC 33 C3 3C`; clear, string, icon and update get no reply.
- **Credit flow:** works as designed (511 idle; 467 right after a 48 B write; 511 again by 100 ms).
- **Overflow:** a write that doesn't fit is dropped whole and flagged once; the flag clears on the
  next query.
- **Bug: screen-to-host bytes are lost.** Both 8-byte replies arrived without bytes 5 and 7 (`33`,
  `3C`). `dwin_task` sends one `dwin_received` per byte (the IRQ wakes the task per byte), so about
  9 wire bytes go to the host per screen byte, more than the 250000 link carries at the screen's
  115200 rate; the MCU's transmit buffer fills and `sendf` drops whole messages, unretransmitted.
  The handshake still works (the host only needs `OK`), but a burst can also crowd out other
  MCU-to-host messages. Fix: batch RX, sending once `RX_SIZE/2` bytes are waiting or the line has
  been quiet for a few byte times (a timer). Needs a rebuild and reflash.

#### RX batching fix (2026-12-06): pass

`dwin_uart.c` now wakes the task only once `RX_BATCH` (16) bytes are waiting or the USART reports
an idle line (`IDLEIE`), so a screen reply goes up as one `dwin_received`. No timer needed: the
idle-line interrupt is the "quiet for a byte time" signal. Output 17,600 B (sha256 `9f7f7d7b…`),
version `v2026.11.00-0-g488b45d-dirty-20261206_194249-f7d0281e70af`, flashed. Same PC harness and
script; run log:

```
   0.571 free/overflow at idle: (511, 0)
   1.330 dwin_received aa 00 4f 4b cc 33 c3 3c
   1.345 HANDSHAKE PASS
   1.356 dwin_received aa 34 4f 4b cc 33 c3 3c
   1.366 drawn: title + ICON_LOGO; update sent
   1.476 CREDIT write 48 B: free right after (467, 0), 100 ms later (511, 0)
  16.590 OVERFLOW burst 40 writes x 48 B: query1 free=35 overflow=1, query2 free=71 overflow=0
  16.641 rows updated
  16.641 stats bytes_write=3131 bytes_read=3658 bytes_retransmit=9 bytes_invalid=0 send_seq=145 receive_seq=144 retransmit_seq=2 srtt=0.003 rttvar=0.000 rto=0.025
```

- Both replies arrive as one message each, all 8 bytes.
- Handshake, credit and overflow results are the same as the first run.
- **On the screen (Ken):** title, logo and whole, ungarbled rows, as before.

#### Minimal host module (planned 2026-12-06)

Model: Claude Opus 5.5 (plan); Claude Sonnet 5.5 (execution).

Goal: prove the host path once on the phone. KlipPocket bundles a klippy extra, klippy configures
the passthrough, handshakes and draws one screen, and the printer stays healthy. No UI: the UI is
built afterwards on the PC and specced separately.

Decided (Ken, 2026-12-06): deliver it through the app build (module list plus an `addons_version`
bump), not by adb push; add it to both engine lists; write a few frame helpers now and leave
`DWIN_Screen.py` for the UI; test on the PC first, then on the phone.

- **Files (one fork-only commit).**
  - `app/src/main/klipper_dwin_display/dwin_display.py` (new), the `[dwin_display]` extra.
  - `app/build.gradle`: `'klipper_dwin_display'` appended to both add-on module lists (Klipper and
    Kalico, the two lists that start with `'klipper_tmc_autotune'`).
  - `app/src/main/assets/klipper/addons_version`: 11 → 12. The app re-unpacks its Python only when
    `bundle_version` changes, and that string carries no hash of the module folders. Without
    the bump, a new APK installs but the phone keeps the old files.
- **Config.** `[dwin_display]` with `mcu` (default `mcu`) and `baud` (default 115200). No pins:
  the firmware fixes USART3 on `PB10`/`PB11`.
- **MCU commands** (formats from `dwin_uart.c`). At config time: `create_oid()`,
  `add_config_cmd("config_dwin oid=%d baud=%d")`, `register_response(..., "dwin_received", oid)`.
  In the config callback: `lookup_command("dwin_write oid=%c data=%*s", cq=...)` and
  `lookup_query_command("dwin_query oid=%c", "dwin_state oid=%c free=%hu overflow=%c", oid=...,
  cq=...)`, sharing one command queue so writes and queries stay in order.
- **Behaviour.** On `klippy:ready`, a reactor timer fires once after 750 ms (ProUI's wait), so
  nothing blocks klippy startup. The timer does the handshake (`AA 00`), waits up to 1 s for
  `AA 00 'O' 'K'` and logs pass or fail. On pass it sends direction (`34 5A A5 01`), clear, one
  string (`"KlipPocket"`, font 3 at 40,300), `ICON_LOGO` (lib 9, BFI=1, at 71,52) and update
  (`3D`). Frames are the proof's, byte for byte. Each write is ≤48 B and is sent only after a
  `dwin_query` shows that much free; the query waits on the reactor, which is fine inside a timer.
  Received bytes go into a buffer and are split on the `CC 33 C3 3C` tail.
- **Frame helpers.** One function per frame (handshake, direction, clear, string, icon, update),
  each returning `bytes` with the tail appended, about 40 lines. `DWIN_Screen.py` is vendored
  later, for the UI.
- **Out of scope.** Fallback (`dwin_set_fallback`), drawing on shutdown, gcode commands, periodic
  updates, the encoder, any state from klippy objects.

**PC test (gates the phone test).** The PC harness (§4) with the Aquila config plus
`[dwin_display]`, the module copied into the harness's `klippy/extras/`, the printer on the PC's
USB. Pass:

1. klippy reaches ready, and `klippy.log` shows the handshake pass and the frame bytes as sent.
2. Ken sees the title and logo on the screen.
3. A `G28` with the probe cycle completes, and 5 min idle afterwards shows `srtt` and retransmits
   like the cold run (§4), with nothing in the error log.

**PC test result (2026-12-06): pass, all three checks.** Module as written (not yet committed),
copied into the harness (`klippy/extras/`); firmware `v2026.11.00-0-g488b45d-dirty-20261206_194249-f7d0281e70af`;
config = `voxelab-aquila-kalico.cfg` with the PC serial path, plus an empty `[dwin_display]`.

```
dwin_display: send aa 00 cc 33 c3 3c
dwin_display: handshake ok
dwin_display: send aa 34 5a a5 01 cc 33 c3 3c
dwin_display: send aa 01 00 00 cc 33 c3 3c
dwin_display: send aa 11 43 ff ff 00 00 00 28 01 2c 4b 6c 69 70 50 6f 63 6b 65 74 cc 33 c3 3c
dwin_display: send aa 23 00 47 00 34 29 00 cc 33 c3 3c
dwin_display: send aa 3d cc 33 c3 3c
```

1. klippy reached `ready`; the handshake passed and the six frames are the host proof's, byte for
   byte (only the string text differs: `"KlipPocket"`).
2. **On the screen (Ken):** white "KlipPocket" and the small logo near the top.
3. `G28` (full probe cycle) completed with X, Y and Z homed. Then 5 min idle. Over the whole run
   (158 `Stats` lines): `srtt` 0.002-0.003, `bytes_retransmit=0`, `bytes_invalid=0`
   (`bytes_write=25078 bytes_read=55882` at the last line). Nothing in the error log: no
   `Traceback`, `error`, `Timer too close` or shutdown.

Harness gotcha: the proof script leaves the MCU configured (`crc=0`). A klippy started on top of
that skips its config callbacks and TMC fails at connect with `'NoneType' object has no attribute
'send'`, with or without `[dwin_display]`. Send `reset` first (scratchpad `mcu_reset.py`, not kept).

**Phone test (once).**

0. Before installing: check that the installed 0.0.12 shares the debug build's signing key. If
   it doesn't, the install is refused, and uninstalling first wipes the app's files (profile,
   `printer.cfg`, gcodes). That is Ken's call before going on; `printer.cfg` is backed up through
   Moonraker either way.
1. `./gradlew :app:assembleArm64Debug`, install over adb, start the profile; the bundle re-unpacks
   (the new `bundle_version` shows in the app log).
2. Add `[dwin_display]` to `printer.cfg` through Moonraker and restart; printer USB back on the phone.
3. Pass: the same three checks as on the PC, read from the app's Logs tab and Moonraker.

**Phone test result (2026-12-06): pass, all three checks.** Redmi Note 4, KlipPocket 0.0.12 built from
`951e46b` (aquila), Kalico engine, `[dwin_display]` empty, same printer and firmware as the PC run
(`v2026.11.00-0-g488b45d-dirty-20261206_194249-f7d0281e70af`).

1. Step 0 failed as feared. Installed app: signed `CN=KlipPocket, O=Brozinga` (SHA-256
   `2d3a56d1b3f7311ede9ffdcb9057a133bd363710daa63d09d1eee23a954165b7`). No local key matches it. The
   debug build has no `signingConfig`, so it uses `~/.android/debug.keystore`, which didn't exist;
   `app/debug.keystore` is a tracked symlink to `/home/tovi/.android/debug.keystore` (dangling).
   Ken's own key, `~/Downloads/debug.keystore` (`CN=Android Debug`, SHA-256
   `43dca23b8d16850fd3f77f597e45d0f2496699dfb95685287510437377ac9ae2`), is what octo4a on the phone is
   signed with, and is now what KlipPocket on the phone is signed with.
2. The APK was built by `.github/workflows/build-aquila-apk.yml` (run 47696512932, 4 min): `assembleArm64Debug`,
   then `apksigner` with Ken's key from repo secrets (`SIGNING_KEY`, `ALIAS`, `KEY_STORE_PASSWORD`,
   `KEY_PASSWORD`; same names as octo4a). A `workflow_dispatch`-only trigger is not usable: GitHub 404s
   a manual run of a file that isn't on the default branch (`main`, kept equal to upstream). The workflow
   therefore runs on a push to `aquila` that touches the workflow file itself.
3. Swap: root `tar` of `/data/data/com.brozinga.klippocket` (2,422 entries, 3 sockets skipped, 41 zero-byte
   files all `__init__.py` or locks) to the PC; uninstall; install; restored only `databases`,
   `shared_prefs` (minus `chaquopy.xml`, which records an extraction that no longer existed), `files/instance`,
   `files/serial`, `files/web_port`; `chown` to the new uid 10235, `restorecon`, `sync`. `printer.cfg` 11,052 B
   and the gcode 4,951,327 B came back intact.
4. The bundle re-unpacked on first profile start: `.bundle_installed_version` went from `…_addons-11_…_beam-0.0.12`
   to `…951e46b0bc…_addons-12_…`, and `files/kalico/klippy/extras/dwin_display.py` is present. The bump works.
5. Two things not in the plan:
   - The fresh install has no USB grant, and the permission prompt is raised only on attach. The CH340 had attached
     before the profile started, so klippy found no device (`failed to configure <auto>, no devices found`).
     Toggling `authorized` over sysfs does not re-enumerate. Replugging at the printer end of the cable
     (not the phone end) raised the prompt; granted.
   - After the grant, `FIRMWARE_RESTART` failed once with `Failed automated reset of MCU 'mcu'`. The board had stayed
     powered and configured from the earlier session, and the config checksum changed with `[dwin_display]`. That
     first restart had no serial link to send the reset through, and klippy refuses to reconfigure a configured MCU
     after a `firmware_restart`. A second `FIRMWARE_RESTART`, with a live link, reset the board and klippy reached ready.

**Check 1:** `klippy.log`, same six frames as the PC run byte for byte:

```
dwin_display: send aa 00 cc 33 c3 3c
dwin_display: handshake ok
dwin_display: send aa 34 5a a5 01 cc 33 c3 3c
dwin_display: send aa 01 00 00 cc 33 c3 3c
dwin_display: send aa 11 43 ff ff 00 00 00 28 01 2c 4b 6c 69 70 50 6f 63 6b 65 74 cc 33 c3 3c
dwin_display: send aa 23 00 47 00 34 29 00 cc 33 c3 3c
dwin_display: send aa 3d cc 33 c3 3c
```

**Check 2 (Ken):** white "KlipPocket" and the small logo on the screen.

**Check 3:** `G28` (full probe cycle) homed X, Y and Z; then 5 min idle. Over 155 `Stats` lines (from the first
line after connect, through the `G28` and the idle):

| Metric | Phone | PC run (above) |
|---|---|---|
| `srtt` | 0.007-0.009 (83 at 0.008, 71 at 0.007, 1 at 0.009) | 0.002-0.003 |
| `bytes_retransmit` | 0 on all 155 | 0 |
| `bytes_invalid` | 483 on all 155, constant from the first line | 0 |
| `bytes_write` / `bytes_read` at last line | 22122 / 44439 | 25078 / 55882 |
| `Traceback`, `Timer too close`, shutdown, lost comms | none; state `ready` | none |

`bytes_invalid=483` appears at connect, after the reset, and never grows. Not investigated.

Then the UI work moves to the PC.

#### Community E3V2-on-Klipper ports (checked 2026-12-06)

All drive the screen from a Raspberry Pi GPIO UART (`/dev/ttyAMA0`) with their own `pyserial`
port, read the encoder with `gpiozero`, and get state from Moonraker or the klippy API socket. None
runs inside klippy or through the MCU. Sizes and licences read from shallow clones:

| Repo | Licence | Last commit | Files (lines) |
|---|---|---|---|
| `odwdinc/DWIN_T5UIC1_LCD` (origin) | GPL-3.0 | 2021-03-31 | `DWIN_Screen.py` 513, `dwinlcd.py` 2,336, `printerInterface.py` 501, `encoder.py` 67 |
| `bustedlogic/DWIN_T5UIC1_LCD` (fork, Moonraker) | GPL-3.0 | 2021-10-11 | same layout |
| `RobRobM/DWIN_T5UIC1_LCD_E3S1` (fork, archived 2025-03-20) | GPL-3.0 | 2025-03-20 | `DWIN_Screen.py` 515, `dwinlcd.py` 2,369, `printerInterface.py` 522 |
| `Biorn1950/DWIN_T5UIC1_LCD` (fork) | GPL-3.0 | 2021-09-04 | same layout |
| `jpcurti/ender3-v3-se-klipper-with-display` | not confirmed | 2026-11-26 | Klipper fork, in klippy, MCU USART bridge; Ender 3 V3 SE screen (TJC, different protocol) |

- `DWIN_Screen.py` is a straight Python port of Marlin's DWIN drawing API (handshake, direction,
  clear, point, line, rectangle, area move, circle, string, int/float, JPG, icon, area copy,
  animation, QR). Its only I/O is `Send()`/`Read()` on its own serial port with `time.sleep`.
- `dwinlcd.py` is a port of Creality's 2020 stock E3V2 UI, not ProUI. It uses icon library
  `0x09` and draws `ICON_LOGO` at 71,52, as the proof did. It runs in threads with blocking sleeps
  and HTTP calls, which can't run inside klippy's reactor as is.
- Licences match: GPL-3.0, as KlipPocket and Kalico.
- Not checked: whether MRiscoC's `9.ICO` keeps Creality's icon IDs beyond `ICON_LOGO`.

- **Next.** The minimal host module, as planned above. The UI's drawing layer can then start from
  `DWIN_Screen.py` with `Send()` replaced by credit-gated `dwin_write`. The UI is specced for
  another model or session. (2026-12-06: specced in `dwin-ui-plan.md`.)

## 7. Risks

1. **A timing-sensitive host on Android.** klippy shuts down ("Timer too close", "Lost
   communication with MCU") if the host stalls for a few hundred ms. Doze, throttling and little
   cores are worse than on a Pi. **This decides whether the project works, and Phase 1 tests it
   before any code is written.**
2. **The upstream moves fast.** KlipPocket is at 0.0.x, with about 100 commits since September
   2026, mostly from one maintainer. A private fork means frequent rebases. Upstreaming §4 and §5
   keeps the fork down to the screen driver.
3. **The firmware fork tracks the app's Kalico version** (§6.3). Every engine update means a
   rebase and a reflash.
4. **No shell.** Python runs embedded in the app, so there's no SSH and no pip on the phone.
   Debugging goes through the app's Logs tab and the dashboard on port 4400.
5. **USB host mode on this phone.** Booting with the charging Y-cable plugged in can leave USB in
   device mode. The `otg-host` Magisk module from the octo4a work forces host mode at boot and
   doesn't depend on which app is running.
6. **Lost while the screen driver is unfinished:** the screen. The printer works without it, but
   the screen stays dark.

## 8. Phases

1. **Spike, with no code.** *Progress (2026-12-05): flashed and proven on the PC through
   homing and the full automatic probe attach/home/detach cycle (§4, "Hardware results"). The
   extruder TMC reads clean since its UART moved to `PA14` (§4). Next: `MPC_CALIBRATE`,
   `PID_CALIBRATE` on the bed (the gains are stock placeholders), a bed mesh and pressure advance
   (0.22 is a starting point). (2026-12-06: the 10-minute cold run passed on the PC (§4). The 1.5 h
   cold run from the phone passed the same day: go. Heating is deferred. See "Phone bring-up"
   below.)* Build Kalico firmware with the §4 profile, flash it from SD, and prove
   it on the PC (§4 steps 1–2). Then install stock KlipPocket on the phone, load the §1.1 config,
   and run a multi-hour print, watching `srtt` and retransmits. Go or no-go.
2. **Aquila profile.** Commit the firmware profile and `printer.cfg`. Calibrate MPC, pressure
   advance and the mesh. Offer the profile upstream.
3. **WebRTC camera** (§5). Offer it upstream.
4. **DWIN screen** (§6). The MCU passthrough proof first, then the UI.
5. **Later.** A USB accelerometer board through multi-MCU, to re-measure input shaping.

### Phone bring-up (2026-12-06): go

- The phone runs KlipPocket **0.0.12** (Redmi Note 4, LineageOS, Magisk 29; adb over Wi-Fi works,
  and root for the shell is now allowed in Magisk → Superuser).
- **App bug, worth an upstream issue.** The app unpacks the engines into `files/` only when a printer
  profile first starts (`bundleInstallJob` in `KlipperApp.kt`). Before that, Settings → Firmware
  engine silently stays on Klipper, because `Engines.isInstalled` checks for
  `files/kalico/klippy/klippy.py` (`SettingsRules.kt`). Workaround: start any profile once (it fails
  with "MCU error during connect", which is fine), stop it, then switch.
- Done: the bundle is unpacked; the profile's `printer.cfg` is replaced with
  `voxelab-aquila-kalico.cfg` through Moonraker (`POST /server/files/upload`, root `config`; the
  app re-inserts `[virtual_sdcard]` on every start; the default config is saved in the session
  scratchpad only); `gxp_cold_x9.gcode` is uploaded to the gcodes root. Moonraker is at
  `192.168.1.3:7125`, the dashboard at `:4400`.
- **USB root cause:** a faulty phone-to-printer cable, not the PSU. With a new cable the CH340
  (`1a86:7523`) attached straight away.
- **Replugging at the phone end reset the phone, and every file the app had just written came back
  0 bytes** (the Chaquopy runtime, `printer.cfg`, `moonraker.conf`, the gcode). Klippy and Moonraker
  then exited with code 1 about 200 ms after start and logged nothing. Fix: clear the app's storage,
  run a generic profile once, switch the engine to Kalico, re-upload. **Run `sync` over adb after any
  setup.**
- **App bug, worth an upstream issue.** Stopping a profile leaves the `:klippy_0` process alive, so
  stop and start keeps the old config. Workaround: kill that process as root (the watchdog restarts it
  with the new config), then `FIRMWARE_RESTART`, because the CH340 doesn't reset the MCU on DTR
  ("oids already allocated").
- Bring-up checks all passed: Kalico Ready; all 4 TMC2208s clean over UART (GSTAT 0, IFCNT 20,
  version 0x20); the probe reads TRIGGERED while docked (correct); `G28` takes 37 s.
- **Soak run: go.** `gxp_cold_x9.gcode` (9 passes, cold, each with its own `G28`) ran from 12:47:54
  to 14:15:30, 88 min, phone screen off, and finished `complete`. No "Timer too close", no "Lost
  communication", no shutdown. `srtt` 7–13 ms (`rto` at most 27 ms). `bytes_invalid` stayed at the
  483-byte baseline left by the reconnect. `bytes_retransmit` totalled 595 of 15.3 MB written
  (0.004%): mostly 33-byte bursts during the probe dock at the start of a pass, plus two mid-print
  bursts (183 and 140 bytes) in passes 3 and 5. None caused a stall. The `mcu_awake` peak was 0.024.
  One pass takes about 9.5 minutes; the probe dock's homing pause (see the z_hop note above) shows
  up as a 40 s stop at each pass start.
- Slicer fix for later: Kalico rejects the separate `M204 P500` and `M204 T500` lines ("Invalid M204
  command"), so those acceleration changes are skipped. Emit `M204 S…`, or P and T on one line.

### StealthChop at every speed (2026-12-06)

- Ken moved the printer indoors and it is too loud. `voxelab-aquila-kalico.cfg` now sets
  `stealthchop_threshold: 999999` on X, Y and Z (was 100 / 100 / 3), so those three never switch to
  SpreadCycle. The extruder stays at 0 (SpreadCycle).
- **Correction to "Louder than Marlin" above.** The thresholds did not match Marlin. In both
  `~/projects/Marlin` and `~/projects/MriscocProUI`, `Configuration_adv.h` has `//#define
  HYBRID_THRESHOLD` (off), `STEALTHCHOP_XY` and `STEALTHCHOP_Z` on, `STEALTHCHOP_E` off. So Marlin ran
  StealthChop at every speed on XY and Z; the 100/100/3 in `Configuration_adv.h` are unused
  defaults, and the earlier config copied them. The new setting is what Marlin did. The SpreadCycle
  chopper timing difference listed there now only matters for the extruder.
- Not tested on the printer yet. Check after the config is re-uploaded: `DUMP_TMC STEPPER=stepper_x`
  shows `en_spreadcycle=0` (StealthChop on) and `tpwmthrs=0` (no switch to SpreadCycle). Then a
  fast move should stay quiet. Marlin ran this way on the same machine, so skipped steps are not
  expected, but print a fast test before trusting it.

### Homing and probe-dock speeds matched to Marlin (2026-12-13)

- `voxelab-aquila-kalico.cfg` moved to Marlin's speeds. Marlin values are from
  `~/projects/Marlin/Marlin/Configuration.h` and `Configuration_adv.h`.

  | Move | Marlin | Before | Now |
  |---|---|---|---|
  | X/Y homing, first pass | `HOMING_FEEDRATE_MM_M` 60 mm/s | 50 | 60 |
  | X/Y homing, second pass | 60 / `HOMING_BUMP_DIVISOR` 2 = 30 mm/s, after a 5 mm backoff | 25 (default) | 30 |
  | Move to the Z-homing point | `XY_PROBE_FEEDRATE` 180 mm/s | 100 | 180 |
  | Probe attach/detach | `PROBE_DEPLOY/STOW_FEEDRATE` 133 mm/s | 70 | 133 |
  | Dock Z lifts (`pre/post_detach_gcode`) | Z capped at `max_z_velocity` 18 | F600 (10 mm/s) | F1080 (18 mm/s) |

  Z homing (9 / 2.5 mm/s) and the 10 mm Z hop at 8 mm/s already matched. The dock `travel_speed`
  (150) was left alone.
- **Not matched: `QUICK_HOME`.** Marlin homes X and Y together on a diagonal at about 85 mm/s.
  Klipper homes each axis on its own, and `[homing_override]` cannot change that (it also competes
  with `[safe_z_home]` for G28). Homing XY stays sequential.
- **Tested on the printer 2026-12-13 (PC harness, Auto home from the screen):** the whole
  sequence ran fine. The probe attached and detached at 133 mm/s with no trouble at the dock, and
  X/Y homing and the 180 mm/s move to the bed centre were normal. Separate attach and detach
  commands were not run on their own.
