#!/usr/bin/env bash
# Runs the SPICE simulations (ngspice in the KiCad image) and writes metrics and
# plots to hardware/docs/sim/ (numpy/matplotlib in the project image).
# From the repository root:
#   hardware/sim/run_sims.sh
set -euo pipefail
USER_ARGS=(--rm --user "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD:/workspace" -w /workspace)
docker run "${USER_ARGS[@]}" "${KICAD_IMAGE:-kicad/kicad:9.0}" python3 hardware/sim/run_sims.py simulate
docker run "${USER_ARGS[@]}" "${MOTORSENSE_IMAGE:-motorsense-dev:latest}" python hardware/sim/run_sims.py report
