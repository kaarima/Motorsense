# Decision 013: Hardware schematic and SPICE simulation

## Scope

Schematic for the sensor board: STM32G474 core, 12-24 V input with protection
and a buck to 3.3 V, IIS3DWB, current sensor, TMP117, CAN transceiver and
termination, USB-C and SWD. The pin map must match the firmware and the Renode
platform. ERC clean, PDF exported, then SPICE for the buck and the analog
anti-alias filter. PCB layout was not started (next steps below).

## How the schematic is made

- **Generated from code** (`hardware/kicad/gen_schematic.py`): each part is a
  line with library symbol, value, footprint, manufacturer part number and a
  pin-to-net map. The script copies the symbols from the KiCad 9 standard
  libraries, places parts in labelled blocks on one A2 sheet and connects pins
  with net labels and power symbols; adjacent pins on the same net share one
  stub. Reviewing the circuit means reading a short table, and every change
  is a diff.
- **Checked on every build** (`hardware/kicad/build.sh`, KiCad 9.0.9 image):
  the committed schematic must equal the generator output; ERC must report
  0 errors and 0 warnings; `check_pinmap.py` exports the netlist and checks 19
  MCU signals against the netlist, the device pins at the other end, and the
  firmware / `.repl` source lines that use them (for example
  `#define INT1_PIN 11U` and `INT1 -> gpioPortB@11`).
- KiCad and ngspice run from the official `kicad/kicad:9.0` image (it includes
  ngspice 39 with XSPICE); nothing is installed on the host.

## Main choices

| Block | Choice | Why |
|---|---|---|
| MCU | STM32G474RET6, LQFP64 | Same part as the firmware and NUCLEO-G474RE; hand-solderable |
| Buck | TI LM5164 (6-100 V, 1 A, COT), 300 kHz, 47 uH, 2 x 22 uF | Survives 24 V industrial surges with a 33 V TVS; 32 V parts (AP6320x) do not leave margin |
| Input protection | Polyfuse, SMAJ33CA TVS, B1100 100 V Schottky | Reverse polarity and surge; diode loss is small at ~40 mA input |
| Vibration | IIS3DWB on SPI2, INT1 -> PB11 | As modelled in Renode (Decisions 007, 008) |
| Current | ACS725LLCTR-20AB (3.3 V, 66 mV/A) + RC -> PA0 | Hall sensor with isolation; 3.3 V part avoids a 5 V rail and output divider |
| Temperature | TMP117 on I2C1 (PA15/PB7), address 0x48 | +-0.1 C digital sensor, no calibration |
| CAN | SN65HVD230 (3.3 V), NUP2105L ESD, switchable split termination | No 5 V rail needed; classic CAN at 500 kbit/s as in Decision 010 |
| USB | USB-C, USB 2.0 FS device on PA11/PA12, USBLC6-2SC6, CC 5.1 k | Debug/data; not a power input (LM5164 minimum 6 V) |
| Debug | 10-pin 1.27 mm Cortex header with SWO | Standard probes |

Datasheets read for this decision: LM5164 (SNVSAU4D), SN65HVD230 (SLOS346O),
TMP117, ACS725 (ACS725-DS Rev. 21). ST documents could not be downloaded here;
ST pin data came from ST's open pin data repository on GitHub.

## Simulation results (ngspice 39, `hardware/sim/run_sims.sh`)

Buck: the power stage and feedback use the schematic values; the controller is
a behavioural constant-on-time model of the datasheet (tON = RON / (2.5 VIN),
50 ns minimum off-time, diode emulation, 3 ms soft start). Not modelled:
current limit, dead time, switching losses. Per-case values are in
`hardware/docs/sim/results.json`.

| Case | fsw | VOUT | VOUT ripple | Inductor ripple |
|---|---:|---:|---:|---:|
| 12 V, 0.1 A | 310 kHz | 3.358 V | 2.7 mV | 168 mA |
| 24 V, 0.1 A | 277 kHz | 3.359 V | 11.8 mV | 226 mA |
| 36 V, 0.1 A | 257 kHz | 3.359 V | 13.0 mV | 239 mA |
| 24 V, 0.01 A (pulse skipping) | 30 kHz | 3.342 V | 11.5 mV | 203 mA |
| 24 V, step 0.1 -> 0.5 A | - | 3.362 V after | 25.6 mV undershoot | stays within 1 % |

VOUT sits 0.7 % above the divider value (3.335 V) because of the
ripple-injection offset the datasheet describes. The first run showed 600 kHz
with half the expected ripple: a single 0.5 V threshold model was used for the
1 V timing comparators in my controller model. Fixed in the model; the design
values did not change.

Anti-alias filter (ACS725 internal 1.8 kOhm with CF 33 nF, then 1 kOhm / 47 nF):
-3 dB at 1.92 kHz, -3.2 dB at 2 kHz, -24.6 dB at 12 kHz, -34.7 dB at 22 kHz;
0.002 dB at 50 Hz. A 10 A 50 Hz current reaches the ADC pin undistorted with
the sampling switch connected every 41.7 us.

## Review

`hardware/docs/design_review.md` lists 18 points, seven marked "must change or
confirm" (polyfuse voltage rating, PB8/BOOT0, USB not powering the board,
inductor saturation current, ripple-injection values, ACS725 isolation class,
motor-current copper). It also holds the power budget: about 65 mA typical,
130 mA worst case on 3.3 V.

## Next steps

1. Resolve the "must change" items in the review list.
2. PCB layout (Phase 5): 4 layers, buck loop and SW node per the LM5164
   layout guidance, IIS3DWB rigidly mounted, isolation distance around the
   ACS725 primary, DRC, 3D check, Gerbers.
3. Switch the firmware clock to HSE before relying on CAN timing on hardware.

## How to explain this in an interview

"I wrote the schematic as data in Python and generate the KiCad file, so a
script can check it: ERC is clean, and every MCU pin the firmware uses is
checked against the netlist and against the firmware and emulator source, so
the board and the Renode model cannot drift apart. I picked a 100 V buck
because 24 V industrial supplies have surges, simulated it in ngspice with a
constant-on-time controller model, and caught a bug in my own model because
the switching frequency came out at twice the design value. The design review
list says what I could not verify without a board."
