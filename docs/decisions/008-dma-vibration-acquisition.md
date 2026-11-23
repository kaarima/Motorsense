# Decision 008: Interrupt + DMA vibration acquisition

## Context

Decision 007 fixed the acquisition contract: the IIS3DWB streams 26.667 kHz
FIFO words and the MCU resamples them to 12 kHz windows of 6,000 samples. The
first firmware polled the FIFO over SPI from the main loop. That keeps the CPU
busy all the time, and on hardware it would leave no CPU time for the DSP in
Phase 4. This decision replaces polling with an interrupt- and DMA-driven path
and adds the Renode models needed to verify it.

## What Renode 1.15.3 provides (checked in source)

Source read: `renode-infrastructure` commit `9736cf5` (the one Renode v1.15.3 pins).

| Need | Renode 1.15.3 | Consequence |
|---|---|---|
| SPI DMA requests | `STM32SPI` pulses an RX request per received byte; `TXDMAEN` is a tagged, non-functional bit | TX DMA cannot be paced by SPI |
| G4 DMA | No G4 model. `STM32G0DMA` has the same register map (ISR, IFCR, channels at 0x08 + 0x14 * n) | Usable as a base, with the bugs below |
| DMAMUX | No model in the tree | Request IDs written by firmware would be ignored |
| EXTI, SYSCFG | `STM32F4_EXTI` and `STM32_SYSCFG` match the G4 layout for lines 0-15 (IMR1..PR1 at 0x00-0x14; EXTICR1-4 at 0x08-0x14) | Reused unchanged |
| Sensor timing | The first IIS3DWB model made the whole replay available instantly | No real interrupt timing, no idle time to measure |

Bugs found in `STM32G0DMA`, the base for the G4 model:

| | Bug | Effect if left in |
|---|---|---|
| A | HTIF recomputed on every transfer as "count <= half" | After the HT handler clears it, every byte of the second half sets it again: interrupt storm |
| B | Clearing TCIF also clears HTIF, and the reverse | A pending half-buffer event can be lost |
| C | CCR.EN always reads 0 | A read-modify-write of CCR turns the channel off. Kept as a quirk; firmware writes CCR whole |
| D | Channel offset check uses `>` instead of `>=` | Index out of range on a bad offset |
| E | Internal address pointers load only on CPAR/CMAR writes, not on EN | A re-enabled channel continues past the end of the last block. Found by the firmware test: the second SPI burst sent unrelated RAM to the sensor and switched it off |

## Choice

### Renode models (`firmware/renode/models/`)

- `STM32G4DMA.cs`: copy of `STM32G0DMA`, bugs A, B, D and E fixed. Peripheral
  requests are levels and are served one data unit at a time while high, in
  both directions. The G0 model copied a whole memory-to-peripheral block as
  soon as EN was set.
- `STM32G4DMAMUX.cs`: request routing only. Input n is request ID n; DMAMUX
  channels 0-7 drive DMA1 channels 1-8. A wrong `DMAREQ_ID` means no transfer.
- `STM32G4SPI.cs`: copy of `STM32SPI` with level RX and TX DMA requests
  (RX = RXDMAEN and RXNE, TX = TXDMAEN and SPE and TXE), stored G4 CR2 fields,
  FRLVL in SR, and a 4-byte RX FIFO.
- `IIS3DWB.cs`: output data rate from a virtual-time timer (80 kHz / 3 =
  26,666.7 Hz), a 438-word FIFO with stream-mode overwrite and overrun flags,
  INT1 as a level on FIFO threshold, chip select from PB12, and address wrap
  7Eh to 78h for multi-word FIFO reads. The replay cursor advances only when a
  sample is batched, so the first FIFO word is replay sample 0.
- The `.repl` sets `PerformanceInMips: 170`, so one emulated second is 170 M
  instructions, the same scale as the 170 MHz core.

### Firmware (`firmware/app/acquisition_dma.c`)

```
IIS3DWB INT1 (FIFO >= 64 words) -> PB11 -> SYSCFG -> EXTI11 -> EXTI15_10 IRQ (40)
  -> CS low; TX DMA (DMA1 ch2, DMAMUX SPI2_TX = 13) clocks out 449 bytes:
     read command 0xF8 + 64 words x 7 dummy bytes
  -> RX DMA (DMA1 ch1, DMAMUX SPI2_RX = 12, circular) stores the 449 replies
DMA1 ch2 TC (IRQ 12) -> wait SPI idle, CS high, read FIFO level and overrun flags,
                        start another burst if the level is still >= 64
DMA1 ch1 HT / TC (IRQ 11) -> half 0 / half 1 of the ring is ready
main loop -> WFI until the expected half is ready, then resample and accumulate it
```

- Ring: 2 halves x 4 bursts x 449 bytes = 3,592 bytes. One half is 256
  samples, i.e. 9.6 ms of data, which is the processing deadline per block.
  The ring does not hold a whole window (93 KB per window); blocks stream into
  the resampler, which forms the 6,000-sample windows.
- After each burst the firmware re-reads the FIFO level instead of trusting
  INT1 edges. If the level is still at or above the watermark, INT1 never
  falls, so no new rising edge would come. This also makes the firmware
  correct whether INT1 is a level or a pulse (see "Not verified").
- FIFO status reads are polled SPI transactions with RXDMAEN off, so their
  bytes never enter the ring and every burst occupies exactly 449 bytes.
- The sleep loop masks interrupts while checking the ready flag, then runs WFI,
  then unmasks. An interrupt that arrives between the check and WFI still
  wakes the core.
- `dropped` counts lost blocks (in samples), FIFO overrun events and words
  without an accelerometer tag. 0 means nothing was lost.
- Fixed while porting: the old overrun mask `0x50` tested `COUNTER_BDR_IA`
  (bit 4). Overrun is `FIFO_OVR_IA` (bit 6) and `FIFO_OVR_LATCHED` (bit 3): `0x48`.
- The sensor is configured first and the accelerometer enabled last
  (`iis3dwb_start`), so the FIFO starts filling only once DMA and EXTI are ready.
- `motorsense_polling.elf` keeps the polling path with the same interface and
  output, as the baseline for the CPU-time comparison.

## Results (Renode 1.15.3, `-O0`, one 0.5 s window)

| Check | Result |
|---|---|
| HT set once per half; TC clear leaves HT (bugs A, B) | pass (register test) |
| Re-enabled channel restarts at CMAR (bug E) | pass (register test) |
| Wrong DMAMUX ID: no transfer; correct ID: pending request served | pass (register test) |
| DMA firmware: window RMS = Python reference 3606.56 counts, dropped = 0 | pass |
| DMA firmware: HT - TC in {0, 1}; HT + TC = bursts / 4; second window dropped = 0 | pass |
| Polling firmware: same RMS, dropped = 0 | pass |

| Path | Instructions per window | Share of 85 M budget (0.5 s x 170 MIPS) |
|---|---|---|
| Polling | 84,864,439 | 99.8 % |
| DMA + EXTI | 4,102,750 | 4.8 % |

DMA frees about 95 % of the CPU. The numbers come from
`vibration_dma.robot` (written to `build/renode_cpu_per_window.txt`) and
count instructions between the first and second window reports. Renode is
not cycle-accurate: one instruction is not one cycle, and flash wait states,
bus contention and SPI clock time are not modeled. Both images are built
without optimisation (`-O0`, the current CMake default), so the comparison is
fair but the absolute DMA figure will fall with `-O2`. On hardware, the DWT
cycle counter (`DWT_CYCCNT`) is the real measure.

RAM: the DMA image uses 7,896 bytes of SRAM1+SRAM2 (polling: 3,840); the
difference is the 3,592-byte ring and the 449-byte TX buffer.

## Later changes (Decision 009)

- Per-block processing moved from the main loop into the DMA1 channel 1
  interrupt, so the window FFT in the main loop cannot delay block handling.
- The EXTI handler now checks the FIFO level before starting a burst. A stale
  EXTI pending bit (INT1 rose while the TX-complete handler was already draining
  the FIFO) started bursts on an almost empty FIFO once interrupts got longer.
- The firmware is now built with `-O2`. With the detector linked, the DMA image
  uses 7.85 M instructions per window (9.2 %); polling stays at 100 %.

## Sources

Register addresses, bit positions, IRQ numbers and request IDs:

- `stm32g474xx.h`, STMicroelectronics `cmsis_device_g4` commit `626ee41`:
  DMA1/DMA2/DMAMUX1 bases, `DMA_CCR_*`, `DMAMUX_CxCR_DMAREQ_ID`, `SPI_CR2_*`,
  `SPI_SR_*`, `EXTI_TypeDef`, `SYSCFG_TypeDef`, `RCC_*ENR_*`, and IRQ numbers
  (DMA1_Channel1 = 11, DMA1_Channel2 = 12, EXTI15_10 = 40, DMA1_Channel8 = 96).
- `stm32g4xx_hal_dma.h` / `.c`, `stm32g4xx_hal_driver` commit `a600128`:
  `DMA_REQUEST_SPI2_RX = 12`, `DMA_REQUEST_SPI2_TX = 13`; DMA1 channel n uses
  DMAMUX channel n - 1 on the G474 (`DMA_CalcDMAMUXChannelBaseAndMask`); the
  IRQ handler clears HT and TC with separate IFCR bits.
- `stm32g4xx_hal_spi.c`, same commit: `HAL_SPI_TransmitReceive_DMA` starts the
  RX channel, sets RXDMAEN, starts the TX channel, then sets TXDMAEN.
- `iis3dwb_reg.h` / `.c`, STMicroelectronics `iis3dwb-pid` commit `dbaee0f`:
  register addresses, `CTRL1_XL`, `CTRL3_C`, `FIFO_CTRL1-4`, `INT1_CTRL`,
  `FIFO_STATUS2` bit layout, `IIS3DWB_XL_TAG = 2`, and
  `iis3dwb_fifo_out_multi_raw_get`, which reads many FIFO words "in a single
  read" from 78h (this is the basis for the 7Eh-to-78h wrap in the model).

### Not verified (review these)

The ST datasheet and RM0440 PDFs could not be downloaded from this machine
(st.com resets the connection), so these points rest on secondary sources:

1. **FIFO depth 438 words**: from "3 KB FIFO" in Decision 007 (DS12569 p. 2).
2. **INT1 FIFO-threshold behaviour**: modeled as a level. The firmware does not
   depend on it, since it re-reads the FIFO level after each burst.
3. **FIFO_OVR_IA / FIFO_OVR_LATCHED clearing**: modeled as "cleared by the next
   word read" and "cleared by reading FIFO_STATUS2".
4. **CTRL3_C reset value with IF_INC = 1**: the firmware writes CTRL3_C anyway.
5. **DMA behaviour behind fixes A, B, E** (HT set once at half, flag clears are
   independent, EN restarts from CPAR/CMAR): standard RM0440 DMA behaviour and
   consistent with the HAL, but not checked against the PDF text.

## Limitations

- SPI transfers take zero emulated time, so a burst finishes inside the
  register write that starts it. On hardware a 449-byte burst at 5.3 MHz takes
  about 0.7 ms; the 9.6 ms block deadline leaves a wide margin, but this is
  not tested.
- On hardware, the CS-high step after TX TC relies on `spi2_wait_idle`
  (FTLVL = 0, BSY = 0, FRLVL = 0); in the model these are always idle.
- DMAMUX synchronisation, request generators and overrun flags are not modeled.

## How to explain this in an interview

"The sensor fills a FIFO at 26.7 kHz. When it holds 64 samples it raises an
interrupt; the handler only starts a DMA transfer, and the CPU goes back to
sleep. DMA moves the SPI data into a double buffer and interrupts at each
half, so the CPU processes one half while DMA fills the other. Polling used
the whole CPU; with DMA it uses about 5 % of the instruction budget in the
simulator. Renode had no G4 DMA or DMAMUX model, so I adapted the G0 one,
found five problems and fixed four, including one that only showed up when the second SPI burst
sent garbage to the sensor, and wrote register-level tests that pin each fix."
