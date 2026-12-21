#!/usr/bin/env bash
# Build the PC harness (aquila-plan.md section 4): the vendored Kalico klippy, patched to run on a desktop.
# Usage: setup.sh <dest-dir>      Then: <dest>/venv/bin/python <dest>/klippy/klippy.py <cfg> -l <log> -a <sock>
# Re-run it after changing the dwin_display module; it recopies the module into klippy/extras.
set -euo pipefail

dest=$(realpath -m "${1:?usage: setup.sh <dest-dir>}")
here=$(dirname "$(realpath "$0")")
repo=$(realpath "$here/../../..")
src=$repo/app/src/main/kalico/klippy
serial_dir=/dev/serial/by-id

mkdir -p "$dest"
pkgs="pyserial cffi greenlet jinja2 markupsafe numpy"
if [ ! -d "$dest/venv" ]; then
  if command -v uv >/dev/null; then
    uv venv -q "$dest/venv"
    # shellcheck disable=SC2086
    uv pip install -q --python "$dest/venv/bin/python" $pkgs
  else # no uv on this machine
    python3 -m venv "$dest/venv"
    # shellcheck disable=SC2086
    "$dest/venv/bin/python" -m pip install -q $pkgs
  fi
fi

rm -rf "$dest/klippy"
cp -r "$src" "$dest/klippy"
# Drop copied bytecode: the repo copy may be newer than the cache.
find "$dest/klippy" -name __pycache__ -prune -exec rm -rf {} +

# The app fills these placeholders at build time; here they point at the desktop.
sed -i "s#\"\${DEST_LIB}\"#\"$dest/c_helper.so\"#" "$dest/klippy/chelper/__init__.py"
sed -i "s#\${TTY_PATH}#\"$serial_dir\"#g" "$dest/klippy/mcu.py"
# The app's mcu.py opens a pipe with no baud; a real USB serial port needs one.
sed -i '/^        self._baud = 0$/s/0/250000/' "$dest/klippy/mcu.py"

# c_helper.so, with chelper's own source list and flags.
cd "$dest/klippy/chelper"
srcfiles=$(python3 -c 'import re; print(*re.findall(r"\"(\w+\.c)\"", re.search(r"SOURCE_FILES = \[(.*?)\]", open("__init__.py").read(), re.S).group(1)))')
# shellcheck disable=SC2086
gcc -Wall -g -O2 -shared -fPIC -flto -fwhole-program -fno-use-linker-plugin -o "$dest/c_helper.so" $srcfiles

cp -r "$repo/app/src/main/klipper_dwin_display/dwin_display" "$dest/klippy/extras/"
cp "$here/mcu_reset.py" "$here/gcode.py" "$dest/"
echo "harness ready in $dest"
