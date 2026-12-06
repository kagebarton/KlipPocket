#!/usr/bin/env bash
#
# Build the Aquila firmware with the DWIN screen passthrough.
#
# Runs in the klippocket-firmware image (docker compose -f
# firmware/docker-compose.yml build). It copies the image's pinned Kalico
# checkout, adds firmware/kalico-dwin/ (one new file and a Kconfig/Makefile
# patch), and runs the normal scripts/build_firmware.sh against that tree, so
# the profile's asserts and the size check all still apply.
#
#   ./scripts/build_aquila_dwin_firmware.sh
#
# Output: firmware/output/voxelab-aquila-gd32f103-dwin-kalico.{bin,dict,...}
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PROFILE=voxelab-aquila-gd32f103-dwin
IMAGE="${FW_IMAGE:-klippocket-firmware}"

docker image inspect "$IMAGE" >/dev/null 2>&1 \
    || { echo "No $IMAGE image. Build it: docker compose -f firmware/docker-compose.yml build" >&2; exit 1; }

docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp \
    -v "$REPO_ROOT/firmware/configs:/configs:ro" \
    -v "$REPO_ROOT/firmware/output:/out" \
    -v "$REPO_ROOT/firmware/kalico-dwin:/overlay:ro" \
    --entrypoint bash "$IMAGE" -c '
set -euo pipefail
. /opt/engines.env
SRC=/tmp/kalico-dwin
cp -a /opt/kalico "$SRC"
cp -r /overlay/src/. "$SRC/src/"
patch -d "$SRC" -p1 --forward < /overlay/kalico-dwin.patch
FW_KLIPPER_SRC="$SRC" FW_ENGINE=kalico FW_ENGINE_TAG="$KALICO_TAG+dwin" \
    FW_OUT_BASE='"$PROFILE"'-kalico \
    /opt/build_firmware.sh /configs/'"$PROFILE"'.config
'
