#!/usr/bin/env bash
# Pre-push gate: hardware checks (KiCad), firmware build, all Renode suites,
# pytest, pre-commit.
# Runs inside the project image as the calling user:
#   tools/check_all.sh            # from the repository root, on the host
# Needs the CWRU files in ml/data (105.mat, 97.mat and the parity recordings).
set -euo pipefail

IMAGE="${MOTORSENSE_IMAGE:-motorsense-dev:latest}"
if [[ "${MOTORSENSE_IN_CONTAINER:-0}" != "1" ]]; then
    echo "== hardware: schematic up to date, ERC, pin map (KiCad image)"
    hardware/kicad/build.sh
    exec docker run --rm --user "$(id -u):$(id -g)" \
        -e HOME=/tmp -e MOTORSENSE_IN_CONTAINER=1 \
        -e PRE_COMMIT_HOME=/workspace/build/.pre-commit-cache \
        -v "$PWD:/workspace" -w /workspace "$IMAGE" tools/check_all.sh "$@"
fi

git config --global --add safe.directory /workspace

echo "== replays (inner race 105, healthy 97)"
export PYTHONPATH="/workspace/ml/src${PYTHONPATH:+:$PYTHONPATH}"
python tools/generate_iis3dwb_playback.py ml/data/105.mat >/dev/null
python tools/generate_iis3dwb_playback.py ml/data/97.mat --name 097 >/dev/null

echo "== firmware build"
cmake -S . -B build -DCMAKE_TOOLCHAIN_FILE=firmware/cmake/arm-none-eabi.cmake >/dev/null
cmake --build build --parallel 4 2>&1 | grep -E "Flash:|SRAM1|error" || true
test -f build/firmware/motorsense.elf

echo "== renode tests"
renode-test firmware/renode/tests/*.robot

echo "== pytest"
pytest -q

echo "== pre-commit"
pre-commit run --all-files

echo "== all checks passed"
