#!/usr/bin/env bash
# The PC kit for the step C walk-through (dwin-ui-plan.md): setup.sh's harness plus a printer.cfg with the
# knob and beeper, test prints that move nothing, and the reset/start scripts.
# Usage: step-c-kit.sh <dest-dir>      Then: <dest>/run_reset.sh, <dest>/run_klippy.sh
set -euo pipefail

here=$(dirname "$(realpath "$0")")
dest=$(realpath -m "${1:?usage: step-c-kit.sh <dest-dir>}")
repo=$(realpath "$here/../../..")

"$here/setup.sh" "$dest"

# The firmware config with the PC's serial port, then what the app writes on the phone.
sed 's#^serial: .*#serial: /dev/serial/by-id/usb-1a86_USB_Serial-if00-port0#' \
  "$repo/firmware/printer-configs/voxelab-aquila-kalico.cfg" >"$dest/printer.cfg"
cat >>"$dest/printer.cfg" <<CFG

# Added for the step C walk-through.
[virtual_sdcard]
path: $dest/gcodes

# Klipper's 600 s default clears homing and powers the motors off during a long pause (step B3 lost a
# resume that way).
[idle_timeout]
timeout: 3600

[respond]

[dwin_display]
encoder_pins: ^PB12, ^PB15
click_pin: ^!PB14
encoder_steps_per_detent: 4
beeper_pin: PB13
CFG

# Test prints: dwells and M73 only, so a print needs no homing and moves nothing.
mkdir -p "$dest/gcodes/sub"
dwells() { # <steps> <seconds per step>
  local p
  for ((p = 0; p < 100; p += 100 / $1)); do printf 'M73 P%d\nG4 P%d\n' "$p" "$(($2 * 1000))"; done
  echo 'M73 P100'
}
{ echo '; 2 min, no motion'; dwells 6 20; } >"$dest/gcodes/dwell-test.gcode"
{ echo '; 1 min, no motion, in a folder'; dwells 3 20; } >"$dest/gcodes/sub/second.gcode"
{ echo '; name is cut at 24 characters on the list'; dwells 3 20; } \
  >"$dest/gcodes/a_really_long_file_name_for_the_cutting_test.gcode"
{ echo '; the screen refuses names with ;'; dwells 3 20; } >"$dest/gcodes/odd;name.gcode"

cat >"$dest/run_reset.sh" <<'SH'
#!/usr/bin/env bash
# Reset the MCU: it may still be configured from the phone or an earlier run.
cd "$(dirname "$(realpath "$0")")"
if pgrep -f '^[^ ]*python.* klippy/klippy.py' >/dev/null; then echo "klippy is still running: stop it first"; exit 1; fi
venv/bin/python mcu_reset.py "$PWD"
SH
cat >"$dest/run_klippy.sh" <<'SH'
#!/usr/bin/env bash
# Start klippy on printer.cfg with debug logging (-v shows the per-tick update lines).
cd "$(dirname "$(realpath "$0")")"
exec venv/bin/python klippy/klippy.py printer.cfg -v -l klippy.log -a klippy.sock
SH
chmod +x "$dest/run_reset.sh" "$dest/run_klippy.sh"
echo "step C kit ready in $dest"
