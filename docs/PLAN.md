# MotorSense — Project Plan

Tracks run in parallel: **ML (Python)**, **Firmware and digital twin (Renode)**, **Hardware design and analog simulation (KiCad/ngspice)**.
Rough pace: part-time, ~16 weeks. No physical hardware is required for the initial project acceptance.

## Initial end-to-end acceptance

Replay CWRU vibration through a Renode IIS3DWB-over-SPI model, run the bare-metal acquisition and frozen anomaly detector, send health over Renode CAN, and display it in the PC viewer. Verify analog and power circuits with SPICE and deliver a fab-ready KiCad design with clean ERC/DRC. A NUCLEO-G474RE hardware run is optional future work.

---

## Phase 0 — Setup (week 1)
- [ ] Create GitHub repo, push this skeleton
- [ ] Install: arm-none-eabi-gcc, CMake, Renode, KiCad/ngspice, Python (numpy, scipy, matplotlib, scikit-learn); OpenOCD/GDB is optional for later hardware work
- [ ] Download STM32G474 reference manual (RM0440) + datasheet
- [x] Download CWRU bearing dataset

## Phase 1 — Signals & ML basics (weeks 1–4) · Python
- [x] Load CWRU data, plot raw vibration (healthy vs faulty)
- [x] FFT + windowing; compare shaft harmonics to verify the 97.mat sample rate
- [x] Identify bearing fault frequencies from RPM + bearing geometry
- [x] Envelope analysis for bearing faults
- [x] Features: RMS, peak, crest factor, kurtosis
- [x] Band energies around drive-end bearing defect orders in the envelope spectrum
- [x] First classifier with a load-held-out test set
- [x] Write results in `docs/decisions/` (which features work and why)
- [x] Compare scale-invariant fault features and per-motor healthy-baseline anomaly detection
- [x] Freeze Phase 1 anomaly features and model as the initial firmware spec

## Phase 2 — Bare-metal firmware in Renode (weeks 1–6)
Phase 2 acquisition is done (Decision 008); the on-MCU detector is Decision 009.
- [x] Linker script, startup code, vector table
- [x] Blink a GPIO in Renode (via registers only)
- [x] Clock: HSI16 PLL to 170 MHz, flash wait states, SysTick
- [x] UART: interrupt-driven, ring buffer, printf
- [x] HardFault handler that dumps registers
- [x] FIFO-threshold (EXTI) triggered SPI DMA bursts into a double buffer with half/full interrupts; CPU sleeps in WFI (Decision 008: 4.8 % vs 99.8 % of the instruction budget for polling)
- [x] SPI register driver and Renode IIS3DWB register/FIFO replay shim fed with CWRU data (mock SPI window; not connected to a modeled STM32 SPI controller)
- [x] Robot Framework Renode test checks CWRU window RMS against Python reference and checks the overrun counter
- [x] Replace mock SPI window with a connected SPI slave model (C# IIS3DWB, timed at 26.667 kHz, on a G4 SPI model)
- [x] Renode G4 DMA (G0 model with bugs A/B/D/E fixed) and minimal DMAMUX, with register-level Robot tests
- [x] GDB debugging in Renode from VS Code (Cortex-Debug, dev container or host; Decision 012)
- [x] Run the Renode suites in GitHub Actions CI (`firmware-renode` job: `tools/fetch_cwru.sh` + `tools/check_all.sh`; not yet run on GitHub: billing)

## Phase 3 — Schematic and analog simulation (weeks 3–8) · KiCad/ngspice
Done in Decision 013 (`hardware/`); open points in `hardware/docs/design_review.md`.
- [x] Power budget (block diagram: README, milestone 8)
- [x] MCU core: decoupling, HSE crystal, NRST, BOOT0 (PB8, option bytes), SWD with SWO
- [x] Power: 12–24 V input, polyfuse + TVS + reverse-polarity Schottky, LM5164 buck → 3.3 V
- [x] Accelerometer (IIS3DWB), current sensor (ACS725 + RC), temperature sensor (TMP117)
- [x] CAN transceiver (SN65HVD230, classic CAN) + switchable split termination; USB-C (data only)
- [x] SPICE: buck (COT behavioural controller, 4 cases) and current-sense anti-aliasing filter
- [x] ERC clean (0 errors, 0 warnings); schematic PDF and BOM exported; pin map checked against firmware/.repl
- [ ] Resolve the 7 "must change or confirm" items before layout
Scope: schematic and SPICE verification only; stop at design and simulation.

## Phase 4 — DSP + anomaly detection on the MCU (weeks 7–11)
Done in Decision 009 (`fw/on-mcu-detector`).
- [x] Port features to C with CMSIS-DSP (Q15 8,192-point RFFT, float32 filters and features; CMSIS-DSP v1.16.2 pinned by SHA-256)
- [x] Check C results match Python: host gate and on-target Renode test against the float64 MCU reference (ratios within 1.7 %, Decision 004 tolerance 5 %; no decision changes)
- [x] Store per-motor robust healthy baseline (feature medians, scales, threshold) and score on-device (recalibrated on the MCU algorithm)
- [x] Measure RAM, flash, inference time: 2.73 M cycles per window (16 % of 17 M), 65.3 KiB SRAM + 24 KiB CCM, 86 KiB flash, 648 B stack
- [x] Health state output: healthy / warning / fault (Renode: healthy replay HEALTHY, inner-race replay FAULT)
- [ ] Replace the fixed shaft speed with a speed input; validate the baseline on more than one motor

## Phase 5 — PCB layout (weeks 8–12)
- [ ] Stackup (4-layer), placement, routing
- [ ] DRC clean; 3D render
- [ ] BOM with real part numbers; Gerbers generated
- [ ] Design review (r/PrintedCircuitBoard + Claude); log fixes in `hardware/docs/`
Deliverable: fab-ready KiCad project. Fabrication and physical bring-up are outside the current scope.

## Phase 6 — Renode CAN & PC viewer (weeks 11–14)
- [x] CAN protocol v1: message IDs and health frames (`docs/protocol.md`, Decision 010); config frames not yet defined
- [x] Renode FDCAN model (TX path, Renode CAN framework) sends health and spectrum frames; frame log for the PC viewer
- [ ] Config frames (shaft speed, baseline upload) and FDCAN reception
- [x] PC viewer reads the Renode CAN frame log and displays live health + spectrum + features (`tools/dashboard`, Decision 011)
- [x] One-command demo, healthy -> inner-race replay (`tools/demo.sh`)
- [x] Robot/host integration test covers CWRU replay through to viewer-visible health output (`can_health.robot`, `test_dashboard.py`)

## Phase 7 — Virtual demo & polish (weeks 14–16)
- [x] README: block diagram (Mermaid), results table, limitations, 3-command quick start
- [x] Demo GIF: CWRU replay in Renode → fault detected → PC viewer alert (`docs/media/demo.gif`); a narrated video is still open
- [x] "How to explain this in an interview" section in every decision record
- [ ] LinkedIn post + add to CV
- [ ] Optional follow-up: run the hardware-ready firmware on a NUCLEO-G474RE

---

## Decisions log
Record each important choice in `docs/decisions/NNN-title.md`: problem, options, choice, reason,
results, and a short "how to explain this in an interview" section.
