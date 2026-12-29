#!/usr/bin/env bash
#
# Copy the DWIN screen from kagebarton/klipper-dwin-display, its master copy,
# into this tree. Change the screen there, push it, then run this.
#
#   scripts/sync_dwin.sh <ref>
#
# Any commit will do for a test; aquila takes only tags. The APK unpacks a
# changed module only if app/src/main/assets/klipper/addons_version changes too.
set -euo pipefail

REF="${1:?usage: $0 <ref>}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MODULE="$ROOT/app/src/main/klipper_dwin_display"

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
git clone -q https://github.com/kagebarton/klipper-dwin-display.git "$work"
git -C "$work" -c advice.detachedHead=false checkout -q "$REF"

# Removed first, so a file dropped there is dropped here.
rm -rf "$MODULE/dwin_display"
cp -r "$work/dwin_display" "$MODULE/"
cp "$work/firmware/src/stm32/dwin_uart.c" "$ROOT/firmware/kalico-dwin/src/stm32/"
cp "$work/firmware/kalico-dwin.patch" "$ROOT/firmware/kalico-dwin/"
cp "$work/firmware/configs/voxelab-aquila-gd32f103-dwin.config" "$ROOT/firmware/configs/"
echo "$(git -C "$work" rev-parse HEAD) $(git -C "$work" describe --tags --always)" > "$MODULE/SOURCE"
cat "$MODULE/SOURCE"
