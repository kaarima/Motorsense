# Decision 010: CAN health output on FDCAN1

## Context

The sensor's product output is the motor health state over CAN (README). After
Decision 009 the firmware reports health on the UART only. This decision adds
the FDCAN1 output, the frame format the PC viewer reads, and the Renode model
needed to verify it.

## Renode CAN support (checked in source, v1.15.3)

Renode has a CAN framework (`ICAN`, `CANMessageFrame`, CAN hub, SocketCAN
bridge) and a Bosch `MCAN` model. The STM32G4 FDCAN is built on the same IP,
but ST rearranged the registers from 0x80 on and fixed the message RAM
layout. `stm32g474xx.h` puts RXGFC at 0x80, RXF0S at 0x90 and TXBC/TXFQS/TXBAR
at 0xC0/0xC4/0xCC, where Bosch M_CAN has GFC/SIDFC/XIDFC, RXF0C... So `MCAN`
cannot be used, and there is no G4 FDCAN model.

**Choice:** use Renode's CAN framework with a new, minimal
`STM32G4FDCAN.cs` (transmit path only), instead of falling back to UART frames.
It implements `ICAN`, so the frames can go to a Renode CAN hub or, on a Linux
host with a `vcan` interface, to SocketCAN. For the tests and the dashboard it
also writes every frame to a text log (`FrameLogFile`).

Modeled: CCCR INIT/CCE, the 3-element TX FIFO in SRAMCAN, TXFQS indices and
free level, TXBAR to immediate transmission, TXBRP/TXBTO, IR.TC/TFE and
interrupt line 0. Not modeled: reception and filters, CAN FD, bit timing (stored
only), error handling and bus-off, the TX event FIFO.

## Firmware

- FDCAN1, classic CAN 2.0, 500 kbit/s: `fdcan_ker_ck` = PCLK1 = 170 MHz
  (`RCC_CCIPR.FDCANSEL = 10b`), prescaler 20 (8.5 MHz time quanta),
  1 + 13 + 3 = 17 tq per bit, sample point 82.4 %, SJW 2.
- TX FIFO mode, standard IDs, no TX event FIFO, all received frames rejected
  (`RXGFC`: this node only sends).
- `fdcan1_send` waits while the FIFO is full (bounded by a poll count) and
  counts failures (`can_failed=` on the HEALTH line).
- Frames are sent from the main loop right after the UART HEALTH line, 24 per
  window. Protocol: `docs/protocol.md`.
- **Pins: PB8 = FDCAN1_RX, PB9 = FDCAN1_TX, AF9** (ST open pin data,
  `STM32G474R(B-C-E)Tx.xml`, LQFP64 pins 61/62). The only other FDCAN1 pins on
  LQFP64, PA11/PA12, are the USB D-/D+ pins, which the board needs for USB-C.

### PB8 is also BOOT0 (review this)

On the STM32G474, PB8 is the BOOT0 pin unless the option byte `nSWBOOT0` is
cleared. A CAN transceiver holds RXD high (recessive) at reset, which would
select the system bootloader. Before the board can boot from flash with CAN
connected, the option bytes must be programmed once: `nSWBOOT0 = 0` (take
BOOT0 from the option bit) and `nBOOT0 = 1` (boot from flash). The bits are
`FLASH_OPTR` bits 26 and 27 in `stm32g474xx.h`; their boot behaviour is from
RM0440 and was not checked against the PDF here. The schematic
must also make sure nothing else drives PB8 at power-up. Not exercised in Renode.

## Protocol choices

- **Classic CAN, 8-byte frames** rather than CAN FD: any CAN 2.0 tool can read
  them, and 24 frames per 0.5 s is about 1 % of a 500 kbit/s bus.
- **One frame type per meaning, fixed IDs 0x181-0x1AF**: a receiver that only
  needs the state reads 0x181 and ignores the rest.
- **Scaled integers** for score, threshold, z and RMS (exact enough to display);
  **float32** for the 10 features so the dashboard shows the values the
  detector used.
- **Spectrum as 128 bytes of relative dB** (0.5 dB steps): enough for a live
  plot, 16 frames instead of 341 x 4 bytes.

## Verification

| Check | Result |
|---|---|
| C encoder -> Python decoder round trip (pytest, host build of `health_frames.c`) | pass: all fields, z saturation at 12.7, flags, incomplete windows dropped |
| Renode `can_health.robot`: CAN windows 0-2 vs UART HEALTH lines (inner-race replay) | pass: same state, score, threshold, DSP cycles |
| Frames per window | 24; `can_failed=0` |

Stack high-water rose from 648 to 1,120 bytes (the 24-frame buffer and the
128-byte spectrum live on the stack while sending).

## Limitations

- Transmission is instantaneous in the model: no arbitration, no ACK, no
  bus-off. On a bus without another node, real hardware would never complete
  a transmission; `fdcan1_send` then times out and counts the failure.
- The SocketCAN path (`emulation CreateSocketCANBridge`) needs a `vcan`
  interface on the host and was not tested here.

## How to explain this in an interview

"After each half-second window the sensor sends 24 standard CAN frames: one
with the state and score, one with the three features that moved most, one
with RMS and timing, then the ten feature values and a compressed spectrum.
Renode had a CAN framework but only Bosch's register map, and ST moved the
FDCAN registers, so I wrote a small transmit-only FDCAN model from the CMSIS
header and the HAL's message-RAM layout. A Robot test checks that the CAN
frames carry exactly what the UART reports. One hardware catch I documented:
the only FDCAN1 pins that don't clash with USB are on PB8, which is also BOOT0,
so the option bytes must be set before deployment."
