#!/usr/bin/env bash
# Build the MPC lag harness (mpc-lag-plan.md section 3.2): fetch the tuning kit and make a venv for it.
# Usage: setup.sh [dest-dir]     (default: <repo>/.local/mpc)
# Then:  <dest>/venv/bin/python -I <dest>/mpc-tuning/validate.py fits/p6_L3.0.npy
# The kit is mpc-tuning/ on kagebarton/MriscocProUI, branch KT-Sep-2026-MPC-side. It is pinned to the commit
# below so the baseline can't move under us; set KIT_REV to try another. Fetched over SSH (no HTTPS credentials).
set -euo pipefail

here=$(dirname "$(realpath "$0")")
repo=$(realpath "$here/../../../..")
dest=$(realpath -m "${1:-$repo/.local/mpc}")
remote=${KIT_REMOTE:-git@github.com:kagebarton/MriscocProUI.git}
branch=KT-Sep-2026-MPC-side
rev=${KIT_REV:-0fa1a6e69}

mkdir -p "$dest"
if [ ! -f "$dest/.kit-rev" ] || [ "$(cat "$dest/.kit-rev")" != "$rev" ]; then
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  git clone -q --filter=blob:none --no-checkout --single-branch -b "$branch" "$remote" "$tmp/kit"
  git -C "$tmp/kit" checkout -q "$rev" -- mpc-tuning
  rm -rf "$dest/mpc-tuning"
  cp -r "$tmp/kit/mpc-tuning" "$dest/mpc-tuning"
  git -C "$tmp/kit" rev-parse "$rev" > "$dest/.kit-rev.full"
  echo "$rev" > "$dest/.kit-rev"
fi

# numba: the kit's closedloop.py needs it. pytest and jinja2: for test_mpc_lag.py (jinja2 is for Kalico's configfile). requests and websockets are only for
# the kit's OctoPrint scripts, which this harness doesn't run.
pkgs="numpy scipy numba pytest jinja2"
if [ ! -d "$dest/venv" ]; then
  if command -v uv >/dev/null; then
    uv venv -q "$dest/venv"
    # shellcheck disable=SC2086
    uv pip install -q --python "$dest/venv/bin/python" $pkgs
  else
    python3 -m venv "$dest/venv"
    # shellcheck disable=SC2086
    "$dest/venv/bin/python" -m pip install -q $pkgs
  fi
fi
echo "mpc harness ready in $dest (kit $(cat "$dest/.kit-rev.full"))"
