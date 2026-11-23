# MotorSense

**A virtual-first edge-AI motor condition monitor: bare-metal STM32G474 firmware
verified in Renode, an on-device anomaly detector checked against Python, CAN
output with a PC viewer, and a KiCad schematic with SPICE simulations.**

The sensor reads a motor's vibration (IIS3DWB, 26.7 kHz), runs a fixed-point
envelope-spectrum anomaly detector on the MCU every half second, and reports
HEALTHY / WARNING / FAULT over CAN. There is no physical board yet: the firmware
runs unmodified in a Renode digital twin fed with real bearing data (CWRU), and
the board exists as a schematic and simulations.

![Demo: healthy recording, then an inner-race fault](docs/media/demo.gif)

*The PC viewer during the demo: CWRU 97 (healthy) for 5 s, then 105 (inner-race
fault). The firmware in Renode reports HEALTHY, then WARNING for two windows,
then FAULT; the envelope spectrum peaks at the inner-race frequency (BPFI, 162 Hz).*

## Run it (3 commands)

```sh
docker build -t motorsense-dev .   # toolchain, Renode 1.15.3, Python
tools/fetch_cwru.sh                # 6 CWRU recordings, SHA-256 checked
tools/demo.sh                      # build, emulate, live viewer (or --gif)
```

`tools/check_all.sh` runs everything CI runs: hardware checks (KiCad image),
firmware build, 16 Renode tests, 44 pytest tests and pre-commit.

## How it fits together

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

## Results

| What | Result | Source |
|---|---|---|
| Fault classifier, held-out load (Phase 1) | 0.990 window / 1.000 recording balanced accuracy | Decision 003 |
| Same classifier, unseen fault size | 0.558 window / 0.750 recording | Decision 003 |
| Anomaly detector, held-out load (Phase 1) | 73.9 % fault windows flagged, 2.5 % false alarms (1/40) | Decision 004 |
| Anomaly detector, unseen fault size | 11/12 recordings flagged | Decision 004 |
| MCU detector, recalibrated, held-out 0 HP | healthy 0/9 windows flagged; 7/9 fault recordings detected | Decision 009 |
| C/Q15 vs float64 parity (48 windows, host) | energy ratios within 1.7 % (gate: 5 %); same decision on every window | Decision 009 |
| Window DSP on the MCU | 2.73 M cycles, 16 % of the 17 M budget | Decision 009 |
| CPU per window: polling vs DMA + detector | 100 % vs 9.2 % of 85 M instructions | Decisions 008, 009 |
| Memory (`motorsense.elf`) | flash 86 KiB / 512; SRAM 64 KiB / 96 (incl. 8 KiB stack); CCM 23 KiB / 32; stack high-water 1.1 KiB | Decision 009 |
| CAN output | 24 classic frames per window, about 1 % of 500 kbit/s; CAN = UART values | Decision 010 |
| Schematic | ERC 0 errors / 0 warnings; 19 MCU signals checked against firmware and `.repl` | Decision 013 |
| Buck (SPICE, 12-36 V) | 257-310 kHz, 3.36 V, <= 13 mV ripple, 26 mV undershoot for 0.1 -> 0.5 A | Decision 013 |
| Current anti-alias filter (SPICE) | -3 dB at 1.92 kHz, -24.6 dB at 12 kHz | Decision 013 |

## Limitations (read before quoting the numbers)

- **No physical hardware.** Everything runs in Renode and ngspice. Renode is
  not cycle-accurate: "cycles" are instruction counts at 170 MIPS, without
  flash wait states or bus contention.
- **Custom Renode models.** The G4 DMA, DMAMUX, SPI, FDCAN (transmit only) and
  IIS3DWB models were written for this project from ST's headers, HAL source
  and datasheets; several sensor details could not be checked against ST's
  PDFs (listed in Decision 008).
- **One motor, public data.** All ML results come from the CWRU test rig; the
  baseline is fitted on three healthy recordings. Two of nine 0 HP fault
  recordings are missed. A real install needs commissioning data from its
  own motor.
- **The Decision 004 parity gate was reinterpreted**: the C port is compared
  with a float64 port of the MCU algorithm, because the frozen 8192-point FFT
  itself moves the features 12-19 % away from the Phase 1 reference (Decision 009).
- **Not yet in firmware:** current and temperature sensing, USB, CAN reception
  and configuration, HSE clock, a speed input (shaft speed is fixed at 1797 rpm).
- **Board:** schematic only; seven review items must be resolved before layout
  (`hardware/docs/design_review.md`), and there is no PCB layout yet.
- **CI** is configured but has not run on GitHub yet (Actions billing); the
  same script passes locally on a fresh clone.

## Repository

```
firmware/
  app/          main loop, acquisition (DMA / polling), detector, CAN health frames
  drivers/      register-level clock, UART, SPI, IIS3DWB, FDCAN (no HAL)
  renode/       platform (.repl), custom models (C#), Robot tests, debug/demo scripts
  cmake/        toolchain, pinned CMSIS-DSP fetch, size report
ml/
  src/          features, envelope, baseline, float64 MCU reference
  tests/        unit tests, C/Q15 parity gate, CAN protocol, viewer
  notebooks/    Phase 1 analysis
tools/          demo, check_all, CWRU fetch, replay generator, baseline, dashboard
hardware/
  kicad/        schematic generator, pin-map check, generated schematic
  sim/          ngspice decks and runner
  docs/         schematic PDF, BOM, pin map, design review, simulation results
docs/
  PLAN.md       roadmap and progress
  decisions/    001-013: what was decided, why, results, and how to explain it
  protocol.md   CAN health protocol v1
.vscode/        Cortex-Debug configs for GDB in Renode
```

## Author

Karima Boussetta — Industrial Computing & Automation, INSAT
