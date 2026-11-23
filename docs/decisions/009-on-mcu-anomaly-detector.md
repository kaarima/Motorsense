# Decision 009: On-MCU anomaly detector and its parity gate

## Context

Decision 004 froze the first MCU target: 10 scale-invariant features from each
0.5 s, 12 kHz window (kurtosis, crest factor, four fault-order envelope energy
ratios, four peak-to-neighbor ratios in dB), an 8,192-point Q15 CMSIS-DSP real
FFT, and a per-motor median/MAD baseline with a 95th-percentile threshold. It
also defined a release gate for the C port: each energy ratio within
`max(1e-4, 5 % of the float64 value)` on real CWRU windows. This decision
records how the detector was ported, what the gate compares against and why,
and the measured cost.

## Algorithm on the MCU

| Stage | Where | Implementation |
|---|---|---|
| 26.667 kHz -> 12 kHz | DMA interrupt | 9-tap FIR + 9/20 phase accumulator (Decision 007), float32 |
| Kurtosis, crest factor | DMA interrupt | Online mean/M2/M3/M4 (Terriberry), max abs; float32 |
| 2.5-3.5 kHz bandpass | DMA interrupt | 4th-order Butterworth, 4 DF2T biquads, float32, causal |
| Envelope | DMA interrupt | 63-tap Kaiser (beta 8) Hilbert FIR; the band is centred on fs/4, so it is half-band: 16 distinct taps. `sqrt(I^2 + Q^2)` with I delayed 31 samples |
| Window freeze | DMA interrupt, once per window | Subtract mean, symmetric Hann, scale to Q15 full scale, zero-pad to 8,192 |
| Spectrum | main loop | `arm_rfft_q15`, 8,192 points (CMSIS-DSP v1.16.2) |
| 8 spectral features, score, state | main loop | float32 from Q15 bins 1-341 (0-500 Hz) |

- **Why the per-block work moved into the DMA interrupt** (it was in the main
  loop in Decision 008): the window FFT takes about 2.7 M cycles (16 ms). Run
  in the main loop between blocks, it would hold up a 9.6 ms block deadline.
  Streaming now runs at interrupt priority and the FFT runs in thread mode,
  with a whole window period (0.5 s) to finish. A window that completes while
  the previous one is still pending is skipped and counted (`overruns=`).
- **Numeric formats:** only the FFT is Q15, as in Decision 004's table. The
  bandpass and Hilbert FIR are float32 on the FPU (Decision 004's text also
  mentions a Q15 Hilbert FIR; float32 avoids a second quantization step and fits
  the budget).
- **Block floating point:** the windowed envelope is scaled so its largest
  value is 32,700 before conversion to Q15. Every feature is a ratio or a dB
  difference, so this scale and the FFT's fixed 2^-13 output scale cancel.
- **State:** FAULT when the median of the last five window scores is above the
  threshold, WARNING when only the current window is, otherwise HEALTHY.
- **Memory:** the float envelope window (24,000 bytes) is in CCM SRAM: only the
  CPU touches it, never DMA. The Q15 FFT input (16 KiB) and output (32 KiB) are
  in SRAM1.

## What the parity gate compares

Decision 004's gate compares the C port with "the current float64 Python
reference computed from the same samples". Taken literally, no implementation of
the frozen spec can pass it. Measured on 123 CWRU windows (7 recordings), the
MCU algorithm in float64 differs from the Phase 1 reference by a median of
14-23 % per ratio, and fewer than a quarter of windows are within 5 %:

| Cause (each alone, float64) | Median relative ratio error |
|---|---|
| 8,192-point zero-padded grid (1.465 Hz bins) vs 6,000 points (2 Hz bins), as frozen in Decision 004 | 12-19 % |
| Causal bandpass + FIR Hilbert vs `sosfiltfilt` + FFT Hilbert | 4-8 % |

A two-pass causal bandpass (magnitude equal to `sosfiltfilt`) did not close the
gap. Decision 004 anticipated this: "Q15 parity and baseline recalibration are
required before deployment". So:

1. `ml/src/motorsense_ml/mcu_detector.py` is a float64 port of exactly the MCU
   algorithm (causal filters, FIR Hilbert, 8,192-point grid, same windowing).
2. **The release gate compares the C/Q15 firmware with that float64 port**, with
   Decision 004's tolerance. This isolates quantization and implementation
   errors, which is what the gate is for.
3. The baseline is recalibrated on the MCU algorithm
   (`tools/make_detector_baseline.py`), so the stored medians, scales and
   threshold describe the features the firmware actually computes.

## Baseline (recalibrated)

Protocol, as Decision 004's leave-one-load-out: fit on healthy recordings 98,
99 and 100 (1-3 HP, 57 windows, first window of each stream excluded as filter
start-up); threshold = 95th percentile of leave-one-recording-out healthy
scores = **1.994**; evaluate on the held-out 0 HP recordings. Result (float64
MCU reference, `build/detector_baseline.json`):

| Recording (0 HP) | Windows flagged |
|---|---|
| 97 healthy (held-out load) | 0 / 9 |
| 105, 169, 209 inner race 0.007 / 0.014 / 0.021 in | 19/19, 19/19, 19/19 |
| 118, 185, 222 ball | 0/19, 19/19, 19/19 |
| 130, 197, 234 outer race | 19/19, 1/19, 19/19 |

7 of 9 fault recordings are detected; ball 0.007 in and outer race 0.014 in are
missed, in line with Decision 004's 73.9 % window sensitivity. This is one CWRU
motor and four healthy files: an initial result, not a product claim.

The 84-byte baseline is generated into `firmware/app/detector_baseline.h`
(committed: it is the deployed model, and CI has no CWRU data to regenerate it).
Filter and window coefficients are generated into `detector_tables.h` from the
same Python module; a unit test fails if that header is stale.

## Results

Host gate (`ml/tests/test_detector_parity.py`): the firmware's `detector.c` and
`vibration.c` compiled for the host with the pinned CMSIS-DSP sources, fed int16
sensor counts from 6 recordings (healthy 97 and 100, faults 105, 118, 130, 209),
8 windows each.

| Check | Bound | Result |
|---|---|---|
| Four energy ratios (Decision 004 gate) | `max(1e-4, 5 %)` | pass, all 48 windows |
| Kurtosis, crest factor | 1e-4 relative | pass |
| Peak-to-neighbor dB (no Decision 004 tolerance) | 2 dB, set here | pass; worst 1.61 dB, median 0.05-0.22 dB |
| Healthy/anomalous decision per window | identical | pass; scores within 5 % |

On target (Renode, `detector.robot`), firmware `-O2`:

| Check | Result |
|---|---|
| Healthy replay (97) | HEALTHY in windows 0-4 |
| Inner-race replay (105) | FAULT from window 1 |
| On-target parity, 5 windows each of 97 and 105 | worst ratio error 0.33 x tolerance (1.65 %), worst dB error 0.56, time features within 4e-6 |
| Window DSP (FFT + features + score), DWT | **2.73 M cycles, 16 % of the 17 M budget** |
| Stack high-water | 648 bytes of 8 KiB (budget: <= 6 KiB) |
| Polling vs DMA, instructions per window | polling 85.0 M (100 %, acquisition only); DMA + detector 7.85 M (9.2 %) |

Memory (`motorsense.elf`, from the linker sections):

| Region | Used | Decision 004 budget |
|---|---|---|
| Flash | 86,308 / 524,288 bytes (FFT tables ~51.9 KiB) | ~63.8 KiB constants + code |
| SRAM1+SRAM2 | 65,320 / 98,304 bytes (56,008 bss incl. 48 KiB FFT buffers, 8 KiB stack, 1 KiB heap) | 89.8 KiB of 128 KiB, 32 KiB reserve |
| CCM SRAM | 24,000 / 32,768 bytes (envelope window) | - |

Total RAM 89,320 of 131,072 bytes: 41.7 KiB free, more than the 32 KiB reserve.

The DWT "cycles" are Renode's emulated time at 170 MHz with
`PerformanceInMips: 170`, i.e. one count per instruction. Flash wait states and
pipeline effects are not modeled, so real cycle counts will be higher; the
6x margin is what makes this budget credible.

## Other changes made with this decision

- **EXTI race fixed** (found by this work): INT1 can rise while the DMA TX
  complete handler is running. That handler then drains the FIFO, and the EXTI
  handler runs afterwards on a stale pending bit and started a burst on an
  almost empty FIFO: 57 empty words per window. The EXTI handler now reads the
  FIFO level before starting a burst (`start_burst_if_ready`). It only appeared
  once the window freeze made one interrupt long.
- `-O2 -g` is now explicit in the firmware build (it was `-O0` by default).
- The size report reads section sizes (`size -A`); the old Berkeley format
  counted CCM `.ccm_bss` as SRAM.
- Stack raised from 2 KiB to 8 KiB (Decision 004 budget); the high-water mark is
  measured by painting the stack and reported on every HEALTH line.
- Renode `DWT` peripheral added to the platform for cycle measurement.
- CMSIS-DSP v1.16.2 and CMSIS 6.1.0 are fetched by CMake from the release
  tarballs and verified by SHA-256 (`firmware/cmake/cmsis.cmake`); only the
  8,192-point Q15 RFFT sources are compiled.

## Review these

1. The gate re-interpretation above (C vs float64 port of the same algorithm,
   not vs the Phase 1 reference).
2. The 2 dB bound for peak-to-neighbor features, which Decision 004 left open.
3. Float32 (not Q15) bandpass and Hilbert FIR.
4. The HEALTHY/WARNING/FAULT rule (median of 5 scores).
5. The fixed shaft speed (1797 rpm, `DETECTOR_SHAFT_RPM`): a real install
   needs a speed input.

## Limitations

- Renode is not cycle-accurate; the cycle numbers are instruction counts.
- The host gate uses CMSIS-DSP's C fallbacks for the DSP instructions
  (`__GNUC_PYTHON__`); the Renode test covers the target build.
- One motor, CWRU data only; the baseline excludes the first window of each
  stream (filter start-up), which the firmware still scores.
- The streaming code computes two `%` per Hilbert tap; a mirrored delay line
  would remove them (about 5 M of the 7.85 M instructions per window are
  streaming, not the FFT).

## How to explain this in an interview

"The detector has two halves. In the DMA interrupt, every sample is resampled,
bandpassed and turned into an envelope, so nothing piles up. Once per window,
the main loop runs an 8,192-point fixed-point FFT and computes ten features
and a distance from this motor's healthy baseline. To trust the C code I wrote
the same algorithm in Python in float64 and compared every window: the energy
ratios agree within 1.7 %, and not one healthy/fault decision changes. I also
found the original spec's gate could not be met as written, because the frozen
FFT size itself moves the features by 12-19 %, so I documented that and
recalibrated the baseline on the MCU algorithm instead of loosening the
tolerance. It uses 16 % of the cycle budget and 2.7 M cycles per half-second
window."
