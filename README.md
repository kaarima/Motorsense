# motorsense

**a little box that listens to a motor shake and tells you when it's about to break. except the box doesn't exist yet.**

it reads a motor's vibration (IIS3DWB accelerometer, 26.7 kHz), runs an anomaly detector on an STM32G474
every half second, and says HEALTHY / WARNING / FAULT over CAN.

there's no real board. the firmware runs, unchanged, inside a Renode digital twin that gets fed real bearing data (CWRU).
the board itself is a KiCad schematic and some SPICE sims. hardware is expensive, emulators are free.

![demo: healthy recording, then an inner-race fault](docs/media/demo.gif)

*the PC viewer: 5 s of a healthy motor (CWRU 97), then a broken one (105, inner-race fault). the firmware goes
HEALTHY, then WARNING for two windows, then FAULT. the spectrum peaks right at the inner-race frequency (BPFI, 162 Hz).
it works. i was also surprised.*

## run it (3 commands)

```sh
docker build -t motorsense-dev .   # toolchain, Renode 1.15.3, Python
tools/fetch_cwru.sh                # 6 CWRU recordings, SHA-256 checked
tools/demo.sh                      # build, emulate, live viewer (or --gif)
```

`tools/check_all.sh` runs everything CI runs: hardware checks, firmware build, 16 Renode tests, 44 pytest tests and pre-commit.

## how it fits together

```mermaid
flowchart LR
    subgraph twin["Renode digital twin (firmware runs unmodified)"]
        direction LR
        cwru[("CWRU recording<br/>resampled to 26.7 kHz")] --> acc["IIS3DWB model<br/>FIFO, INT1"]
        acc -- "INT1 -> EXTI11" --> mcu
        acc -- "SPI2 burst read<br/>DMA1 + DMAMUX" --> mcu
        subgraph mcu["STM32G474 firmware"]
            direction TB
            isr["DMA interrupt, per sample:<br/>9/20 resampler, moments,<br/>bandpass, Hilbert envelope"]
            main["main loop, per 0.5 s window:<br/>Q15 8192-pt FFT, 10 features,<br/>median/MAD score, state"]
            isr --> main
        end
        mcu -- "FDCAN1, 24 frames/window" --> can["FDCAN model<br/>(CAN hub / frame log)"]
        mcu -- "LPUART1" --> uart["UART log"]
    end
    can --> viewer["PC viewer<br/>state, features, spectrum"]
    py["Python float64 reference<br/>(same algorithm)"] -. "parity gate" .-> mcu
    hw["KiCad schematic + SPICE<br/>same pin map as the .repl"] -. "pin-map check" .-> mcu
```

in words: fake sensor → DMA → per-sample filtering in the interrupt → FFT and scoring every 0.5 s → CAN → a viewer on the PC.
a Python version of the same math checks the MCU isn't lying.

## numbers

| what | result | where it's explained |
|---|---|---|
| fault classifier, load it never saw | 0.990 per window / 1.000 per recording (balanced acc.) | decision 003 |
| same, fault size it never saw | 0.558 / 0.750. yeah | decision 003 |
| anomaly detector, load it never saw | 73.9% of fault windows caught, 2.5% false alarms (1/40) | decision 004 |
| anomaly detector, fault size it never saw | 11/12 recordings caught | decision 004 |
| on the MCU, recalibrated, 0 HP | healthy: 0/9 false alarms; faults: 7/9 recordings caught | decision 009 |
| C/Q15 vs Python float64 (48 windows) | within 1.7% (allowed: 5%), same decision every time | decision 009 |
| DSP per window on the MCU | 2.73 M cycles, 16% of the budget | decision 009 |
| CPU per window: polling vs DMA | 100% vs 9.2%. DMA is love | decisions 008, 009 |
| memory | flash 86 / 512 KiB; SRAM 64 / 96 KiB (incl. 8 KiB stack); CCM 23 / 32 KiB; stack peak 1.1 KiB | decision 009 |
| CAN | 24 frames per window, ~1% of 500 kbit/s; same values as UART | decision 010 |
| schematic | 0 ERC errors / 0 warnings; 19 MCU signals checked against firmware and `.repl` | decision 013 |
| buck converter (SPICE, 12-36 V) | 257-310 kHz, 3.36 V, ≤ 13 mV ripple, 26 mV dip for a 0.1 → 0.5 A step | decision 013 |
| current anti-alias filter (SPICE) | -3 dB at 1.92 kHz, -24.6 dB at 12 kHz | decision 013 |

all the decisions are in `docs/decisions/`.

## read this before quoting any number

- **no real hardware.** it's all Renode and ngspice. Renode isn't cycle-accurate: "cycles" are instruction counts at 170 MIPS, no flash wait states, no bus fights.
- **i wrote the Renode models myself** (G4 DMA, DMAMUX, SPI, FDCAN transmit only, IIS3DWB) from ST's headers, HAL source and datasheets. some sensor details i couldn't check against ST's PDFs (listed in decision 008).
- **one motor, public data.** all ML results are from the CWRU test rig, baseline fitted on three healthy recordings. it misses 2 of 9 faults at 0 HP. a real motor would need its own calibration data.
- **i changed the rules of the decision 004 parity check**: the C code is compared to a float64 copy of the MCU algorithm, because the fixed 8192-point FFT alone moves the features 12-19% from the Phase 1 version (decision 009).
- **not in the firmware yet:** current and temperature sensing, USB, CAN receive and config, HSE clock, a speed input (shaft speed is stuck at 1797 rpm).
- **the board is a schematic only.** seven review items to fix before layout (`hardware/docs/design_review.md`), no PCB yet.
- **CI is set up but never ran on GitHub** (Actions billing, don't ask). the same script passes locally on a fresh clone.

## where stuff is

```
firmware/
  app/          main loop, acquisition (DMA / polling), detector, CAN frames
  drivers/      register-level clock, UART, SPI, IIS3DWB, FDCAN (no HAL, raw registers)
  renode/       platform (.repl), custom models (C#), Robot tests, debug/demo scripts
  cmake/        toolchain, pinned CMSIS-DSP, size report
ml/
  src/          features, envelope, baseline, float64 MCU reference
  tests/        unit tests, C/Q15 parity, CAN protocol, viewer
  notebooks/    Phase 1 analysis
tools/          demo, check_all, CWRU fetch, replay generator, baseline, dashboard
hardware/
  kicad/        schematic generator, pin-map check, the schematic
  sim/          ngspice decks and runner
  docs/         schematic PDF, BOM, pin map, design review, sim results
docs/
  PLAN.md       roadmap and progress
  decisions/    001-013: what i decided, why, and what came out
  protocol.md   CAN health protocol v1
.vscode/        Cortex-Debug configs for GDB in Renode
```

made by Karima Boussetta, Industrial Computing & Automation, INSAT
