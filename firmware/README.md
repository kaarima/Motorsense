# Clock and UART boot slice

This Phase 2 slice builds a standalone STM32G474 image with register-only
startup, a 170 MHz HSI16-PLL clock, 1 ms SysTick, PA5 blink, and LPUART1 at
115200 baud. `printf` uses an interrupt-driven TX ring buffer. A separate test
image deliberately faults to exercise the polled HardFault register dump.
Renode is the current verification target; a NUCLEO-G474RE is an optional later
target.

## Configure and build

From the repository root, with `arm-none-eabi-gcc` and CMake installed:

```sh
cmake -S . -B build -DCMAKE_TOOLCHAIN_FILE=firmware/cmake/arm-none-eabi.cmake
cmake --build build
```

The ELF and map file are written to `build/firmware/`. Every build prints flash
usage (`text + data`) and SRAM1+SRAM2 usage (`data + bss`) for both firmware
images. CCM SRAM has a separate linker region and can be used with `.ccmram` or
`.ccm_bss` section attributes. Firmware version comes from `git describe
--always --dirty --tags` at build time.

## Run in Renode

From the repository root, with Renode and its Robot test runner installed:

```sh
renode --console -e 'include @firmware/renode/motorsense_g474.resc'
renode-test firmware/renode/tests/clock_uart.robot
```

The Robot suite checks PA5 toggling, the boot UART line, and the register dump
from the deliberate HardFault image. Renode 1.15.3 models the G4 LPUART
registers with its `STM32F7_USART` peripheral in low-power mode. The platform
is intentionally a boot-test digital twin, not a complete STM32G4 model.

## Vibration replay milestone

Decision 007 keeps the existing 12 kHz DSP input contract. The IIS3DWB runs at
its fixed 26.667 kHz ODR, so acquisition must anti-alias and resample at 9/20
before producing 6,000-sample windows. The Renode test replays the 12 kHz
drive-end channel from CWRU `105.mat`, checks reported window RMS against the
Python reference, and checks the overrun counter.

Generate the ignored replay file, build, and run every check (all Robot
suites, pytest, pre-commit) in the project Docker image:

```sh
tools/check_all.sh
```

Acquisition (Decision 008): the IIS3DWB FIFO-threshold interrupt on PB11
(EXTI11) starts a 449-byte SPI2 burst. TX and RX use DMA1 channels 2 and 1
through DMAMUX, and the RX ring is a double buffer whose half and full
interrupts hand 256-sample blocks to the resampler while the CPU sleeps in
WFI. `motorsense_polling.elf` keeps the polling path as a baseline.

| Image | Purpose |
|---|---|
| `motorsense.elf` | DMA acquisition + on-MCU anomaly detector (default) |
| `motorsense_polling.elf` | Polling baseline for the CPU-time comparison |
| `motorsense_fault_test.elf` | Deliberate HardFault for the register dump test |

The custom Renode models live in `renode/models/` (IIS3DWB, G4 SPI, G4 DMA,
DMAMUX) and are compiled by `renode/models/include_all.resc`, which must be
included before the `.repl` is loaded. `renode/measure_fifo.resc` prints how
many FIFO samples were read and dropped after fixed emulated times.

## On-MCU anomaly detector (Decision 009)

`app/detector.c` streams every 12 kHz sample through moments, a 2.5-3.5 kHz
bandpass and a FIR Hilbert envelope in the DMA interrupt. Once per window, the
main loop runs the 8,192-point Q15 RFFT (CMSIS-DSP v1.16.2, fetched and
verified by CMake), computes the 10 features and scores them against the
baseline in `app/detector_baseline.h`. Each window prints:

```
HEALTH window=3 state=FAULT score=12.403 threshold=1.994 dsp_cycles=2727361 overruns=0 stack=648
FEATURES window=3 40a0f8d2 ... (10 float32 values as hex, for the parity test)
```

Regenerate the generated headers from the repository root (needs the CWRU
files for the baseline):

```sh
PYTHONPATH=ml/src python tools/gen_detector_tables.py
PYTHONPATH=ml/src python tools/make_detector_baseline.py
```

## Debugging with GDB in Renode (Decision 012)

`renode/debug.resc` loads the firmware with the CPU held at `Reset_Handler`
(`ExecutionMode SingleStep`) and a GDB server on port 3333.

**VS Code, dev container (recommended).** "Reopen in Container", then F5 on
**Renode: debug firmware (dev container)**. The pre-launch task builds the
firmware and starts Renode; Cortex-Debug attaches with `gdb-multiarch` and
runs to `main`. Paths match because the container mounts the repository at
`/workspace`, the path stored in the ELF's debug information.

**VS Code on the host.** Install `gdb-multiarch` and `arm-none-eabi-objdump`
(`binutils-arm-none-eabi`) on the host, then F5 on **Renode in Docker: debug
firmware (host)**: Renode runs in the project container with port 3333
published (`tools/debug_server.sh`) and GDB maps `/workspace` to the local
checkout (`set substitute-path`).

**Command line.**

```sh
tools/debug_server.sh                      # terminal 1: Renode + GDB server
gdb-multiarch build/firmware/motorsense.elf \
  -ex "set substitute-path /workspace $PWD" -ex "target remote :3333"
(gdb) break detector_process
(gdb) continue
(gdb) monitor sysbus.spi2.iis3dwb SamplesRead   # any Renode monitor command
```

Known limits: to restart, stop and start the session (a `machine Reset` from
GDB leaves stale registers); GDB cannot unwind through exception frames, so a
backtrace inside an interrupt handler stops at the handler.
