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
| Host serial | USART1 (`PA9`/`PA10`) through the board's CH340 USB chip, 250000 baud. 500000 garbles on Linux. |
| Drivers | TMC2208 ×4 in UART mode, after a hardware mod: single-wire UART on X `PC6`, Y `PC9`, Z `PA13`, E `PA15`. StealthChop on XY and Z. |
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
- **Open:** Klipper can't read the extruder TMC on `PA15` (`Unable to read tmc uart 'extruder'
  register IFCNT`, later `GCONF`). The driver *does* reply, but the reply arrives garbled. Don't
  extrude until E reads cleanly: until then its current comes from the potentiometer.
  - *Marlin reads it.* The last Marlin build (bugfix-2.1.x, Oct 17 2026, `KT-Oct-2026` @
    `0f887c54cc`), reflashed on the same board and wiring, passes `M122` "Testing X/Y/Z/E
    connection... OK", and `M906` reads 900/1000/700/800 mA. That test reads `DRV_STATUS`, and
    TMCStepper returns 0 ("Error: All LOW") after two CRC failures, so Marlin gets at least one
    CRC-valid reply.
  - *Firmware setup ruled out.* Kalico frees `PA15`/`PB3`/`PB4` with `SWJ_CFG_DISABLE` at startup,
    like Marlin's `DISABLE_DEBUG`. `src/tmcuart.c` and `src/stm32/gpio.c` treat every pin the same
    way (and the bundled Klipper v0.14.0's `tmcuart.c` is identical). The MCU config dump shows no
    other user of `PA15`.
  - *Idle level is normal.* Read as a plain input (`[gcode_button]`, TMC sections removed), `PA15`
    reads high with no pull, with the internal pull-down and with the pull-up, the same as `PC9`
    and `PA13`. The line is held high when idle, like the working ones.
  - *Pull-up and baud don't fix it.* Earlier claims to the contrary weren't backed by the logs.
    `TMC_BAUD_RATE` is a module constant (40000) that `RESTART` doesn't reload. This time each baud
    got a fresh klippy process, and the log shows the `bit_time` sent. `^PA15` at 40000: no change.
    Baud sweep, CRC-valid E replies: 19200, 25000, 30000, 35000, 40000, 45000, 50000 → 0 every time.
    X/Y/Z read clean at every one of those rates.
  - *What the reply looks like* (raw bytes logged per read). It is the right frame, `05 FF <reg>
    …` with a correct CRC once realigned by hand, but the bits slip. The first 2–3 bytes read clean.
    After that, bit 7 of each byte (a 0 before the stop bit) reads as 1, and by bytes 5–8 every
    sample is one bit late. A sampling model fits the 25000 and 40000 replies **exactly** only with:
    E's bits 0.5–1 % shorter than Klipper's, and **E's falling edges arriving late** (about 0.3–0.4 bit
    at 40000) while its rising edges are on time. Without the late falls, the best fit still has 3–7
    wrong bits. At 19200 the same effect shows as every high stretched by about a bit, and the
    single-bit lows of the sync byte disappear.
  - *Why Marlin copes and Klipper doesn't.* Klipper's `tmcuart.c` polls for the start bit once
    per bit time, then samples all 80 bits on that fixed grid without resyncing. The late start-bit
    fall puts the grid 72–90 % into each bit, and the short bits drift it over the edge within a few
    bytes. Marlin's `SoftwareSerial` resyncs on every byte's start bit (3× oversampling), so the
    drift never builds up. Marlin may still be marginal on E.
  - *Suspect: the E UART line itself.* The usual cause of late falls with on-time rises is a "low"
    that isn't pulled down hard enough: a stronger pull-up, a higher series resistance or a poor
    joint on E's single-wire mod compared with X/Y/Z. **Next:** with a scope, compare `PA15` and
    `PA13` during a `DUMP_TMC` read. Without one: with the power off, measure the resistance from the
    `PA15` end of the mod to E's `PDN_UART` end, and from E's `PDN_UART` to 3.3 V and to GND. Compare
    with Z's mod, and inspect E's joints.
  - *Firmware fallback* if the line can't be fixed: patch `tmcuart.c` to find the start bit with
    finer polling (e.g. ¼–⅛ bit) and resync on every byte, as Marlin does. That needs a reflash and a
    carried patch on Kalico, so it comes after the hardware check.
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
- Not yet run: `MPC_CALIBRATE`, the bed `PID_CALIBRATE`, a bed mesh and pressure advance.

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

- Port `camera/WebRTCManager.kt` (about 360 lines) and the `/webrtc` signaling from octo4a's
  `MJpegServer.kt`. The signaling already speaks camera-streamer's protocol: both the
  client-offers flow and the `request` → server offer → `answer` flow.
- Add it as a route on the existing camera server, beside MJPEG and snapshot, which stay for
  timelapse, Obico and OctoEverywhere.
- Register it in the generated Moonraker config, so Mainsail and Fluidd pick it up:

  ```ini
  [webcam phone]
  service: webrtc-camerastreamer
  stream_url: http://<host>:8889/webrtc
  snapshot_url: http://<host>:8889/snapshot
  ```

  Check how `service/MoonrakerConfig.kt` and `service/web/ProxyRules.kt` route the camera. If the
  frontends' port proxies it, use relative URLs, so a changed phone IP doesn't break it.
- Dependency: octo4a uses `com.infobip:google-webrtc`. Check that it ships every ABI KlipPocket
  builds (armeabi-v7a, arm64-v8a, x86_64), and measure the APK size increase.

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
   homing and the full automatic probe attach/home/detach cycle (§4, "Hardware results"). Open: the
   extruder TMC's replies arrive garbled (late falling edges on `PA15`, §4). Next: `MPC_CALIBRATE`,
   `PID_CALIBRATE` on the bed (the gains are stock placeholders), a bed mesh and pressure advance
   (0.22 is a starting point), the last two needing a working E driver.* Build Kalico firmware with the §4 profile, flash it from SD, and prove
   it on the PC (§4 steps 1–2). Then install stock KlipPocket on the phone, load the §1.1 config,
   and run a multi-hour print, watching `srtt` and retransmits. Go or no-go.
2. **Aquila profile.** Commit the firmware profile and `printer.cfg`. Calibrate MPC, pressure
   advance and the mesh. Offer the profile upstream.
3. **WebRTC camera** (§5). Offer it upstream.
4. **DWIN screen** (§6). The MCU passthrough proof first, then the UI.
5. **Later.** A USB accelerometer board through multi-MCU, to re-measure input shaping.
