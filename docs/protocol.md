# MotorSense CAN health protocol, version 1

The sensor sends one report per 0.5 s analysis window on FDCAN1 as **classic
CAN 2.0 data frames**: 11-bit identifiers, 8 data bytes, 500 kbit/s.
A report is 24 frames, about 2,700 bits on the bus, so it uses about 1 % of the
bus at one report every 0.5 s.

All multi-byte fields are **little-endian**. Frames of one window are sent in
the order of the table, STATUS first and spectrum block 0x1AF last; a receiver
can treat 0x181 as "start of window" and 0x1AF as "window complete".

Encoder: `firmware/app/health_frames.c`. Decoder: `tools/dashboard/protocol.py`.
Round-trip test: `ml/tests/test_can_protocol.py`.

## Frames

| ID | Name | Bytes | Content |
|---|---|---|---|
| 0x181 | STATUS | 0 | state: 0 = HEALTHY, 1 = WARNING, 2 = FAULT |
| | | 1 | flags: bit 0 anomalous window, bit 1 detector skipped a window since the last report, bit 2 samples dropped in this window |
| | | 2-3 | anomaly score x 100, uint16 (saturates at 655.35) |
| | | 4-7 | window counter, uint32 (0 = first window after reset) |
| 0x182 | TOP_FEATURES | 0, 2, 4 | index (0-9, see below) of the features with the largest \|z\|, largest first |
| | | 1, 3, 5 | that feature's z-score x 10, int8 (saturates at +-12.7) |
| | | 6-7 | alarm threshold x 100, uint16 |
| 0x183 | META | 0-3 | vibration RMS of the window x 100, uint32, in sensor counts |
| | | 4-7 | DSP cycles for this window (FFT, features, score), uint32 |
| 0x190-0x194 | FEATURES | 0-3, 4-7 | features 2k and 2k + 1 as IEEE-754 float32, k = ID - 0x190 |
| 0x1A0-0x1AF | SPECTRUM | 0-7 | envelope spectrum bins 8k to 8k + 7, k = ID - 0x1A0 |

**z-score**: `(feature - baseline median) / baseline scale`. The anomaly score
is `sqrt(mean(z^2))` over the 10 features; a window is anomalous when the score
is above the threshold.

**State**: FAULT when the median of the last five scores is above the
threshold, WARNING when only this window's score is, otherwise HEALTHY.

**Spectrum**: 128 bins covering the envelope spectrum from 1.46 Hz to 499.5 Hz
(FFT bins 1-341 of the 8,192-point transform at 12 kHz, about 3.9 Hz per output
bin; each output bin is the maximum of the FFT bins it covers). Each byte is
`round(2 x dB below the strongest bin)`, clamped to 0-255: 0 is the strongest
bin, 255 is 127.5 dB or more below it. The spectrum shows shape only; absolute
level is not transmitted.

## Feature index

| Index | Feature | Unit |
|---|---|---|
| 0 | kurtosis | - |
| 1 | crest_factor | - |
| 2 | bpfi_energy_ratio | fraction of 0-500 Hz envelope energy |
| 3 | bpfo_energy_ratio | " |
| 4 | bsf_energy_ratio | " |
| 5 | ftf_energy_ratio | " |
| 6 | bpfi_peak_neighbor_db | dB |
| 7 | bpfo_peak_neighbor_db | dB |
| 8 | bsf_peak_neighbor_db | dB |
| 9 | ftf_peak_neighbor_db | dB |

## Example (inner-race replay, window 0)

```
181  02 01 37 05 00 00 00 00   FAULT, anomalous, score 13.35, window 0
182  02 7F 00 7F 07 C7 C7 00   bpfi_energy_ratio z >= 12.7, kurtosis z >= 12.7,
                               bpfo_peak_neighbor_db z = -5.7, threshold 1.99
183  D0 80 05 00 A4 87 29 00   RMS 3606.56 counts, 2,721,700 DSP cycles
```

## Versioning

Version 1 has no version field; a future version that changes a layout will
move to new identifiers rather than reuse these.
