#!/usr/bin/env bash
# One-command demo: a healthy CWRU replay (97, 0 HP) followed by an inner-race
# fault (105) runs through the firmware in Renode; the PC viewer shows the CAN
# health frames. From the repository root:
#   tools/demo.sh          live dashboard window on the host (Python 3 with numpy
#                          and matplotlib, and a display); Renode runs in Docker
#   tools/demo.sh --gif    fully in Docker: renders build/demo.gif
# Needs the CWRU files 97.mat and 105.mat in ml/data.
set -euo pipefail

IMAGE="${MOTORSENSE_IMAGE:-motorsense-dev:latest}"
MODE="live"
if [[ "${1:-}" == "--gif" ]]; then
    MODE="gif"
fi

in_docker() {
    docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp -e PYTHONPATH=/workspace/ml/src \
        -v "$PWD:/workspace" -w /workspace "$IMAGE" bash -lc "$1"
}

echo "== replays and firmware"
in_docker '
    python tools/generate_iis3dwb_playback.py ml/data/97.mat --name 097 >/dev/null &&
    python tools/generate_iis3dwb_playback.py ml/data/105.mat --name 105 >/dev/null &&
    cat build/replay_097.bin build/replay_105.bin > build/replay_demo.bin &&
    cmake -S . -B build -DCMAKE_TOOLCHAIN_FILE=firmware/cmake/arm-none-eabi.cmake -Wno-dev >/dev/null &&
    cmake --build build --parallel 4 >/dev/null'
rm -f build/demo_can.log build/demo_uart.log

RENODE='renode --disable-xwt --console -e "include @firmware/renode/demo.resc" >/dev/null 2>&1'
if [[ "$MODE" == "gif" ]]; then
    echo "== Renode: 15 s of emulated time (a few minutes of wall time)"
    in_docker "$RENODE"
    echo "== dashboard -> build/demo.gif"
    in_docker "python tools/dashboard/dashboard.py --log build/demo_can.log --gif build/demo.gif"
    exit 0
fi

echo "== Renode in the background; the dashboard updates every window (close it to stop)"
CONTAINER="motorsense-demo-$$"
docker run -d --rm --name "$CONTAINER" --user "$(id -u):$(id -g)" -e HOME=/tmp \
    -v "$PWD:/workspace" -w /workspace "$IMAGE" bash -lc "$RENODE" >/dev/null
trap 'docker stop "$CONTAINER" >/dev/null 2>&1 || true' EXIT
python3 tools/dashboard/dashboard.py --log build/demo_can.log --follow
