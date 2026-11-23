#!/usr/bin/env bash
# Builds the firmware and runs Renode in the project container with the GDB
# server on port 3333 published to the host. The firmware is halted at
# Reset_Handler until a debugger continues. Ctrl+C stops it. From the
# repository root:
#   tools/debug_server.sh
# Then attach: VS Code "Renode in Docker: debug firmware (host)", or
#   gdb-multiarch build/firmware/motorsense.elf \
#     -ex "set substitute-path /workspace $PWD" -ex "target remote :3333"
set -euo pipefail
IMAGE="${MOTORSENSE_IMAGE:-motorsense-dev:latest}"
echo "== building"
docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp -e PYTHONPATH=/workspace/ml/src \
    -v "$PWD:/workspace" -w /workspace "$IMAGE" bash -lc '
    [[ -f build/cwru_iis3dwb.bin ]] || python tools/generate_iis3dwb_playback.py ml/data/105.mat >/dev/null
    cmake -S . -B build -DCMAKE_TOOLCHAIN_FILE=firmware/cmake/arm-none-eabi.cmake -Wno-dev >/dev/null
    cmake --build build --parallel 4 >/dev/null'
echo "== Renode with GDB server on localhost:3333"
exec docker run --rm -it --user "$(id -u):$(id -g)" -e HOME=/tmp -p 3333:3333 \
    -v "$PWD:/workspace" -w /workspace "$IMAGE" \
    renode --disable-xwt --console -e "include @firmware/renode/debug.resc"
