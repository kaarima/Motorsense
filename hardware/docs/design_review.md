# Design review list (schematic rev 0.1)

Every choice below was made without a board in hand and needs your review
before PCB layout. "Verified" means checked against the cited datasheet or ST
data; "not verified" means from memory or an assumption.

## Must change or confirm before layout

1. **F1 polyfuse voltage rating.** `MF-NSMF050-2` is a placeholder; many 1206
   PTCs are rated well below 30 V. Choose a PTC rated above the TVS clamping
   voltage (SMAJ33CA clamps about 53 V at its peak pulse current), or replace
   it with a fuse. Not verified.
2. **PB8 = BOOT0 = FDCAN1_RX.** The board only boots from flash with the CAN
   transceiver connected after option bytes `nSWBOOT0 = 0`, `nBOOT0 = 1` are
   programmed (Decision 010). Alternative: FDCAN1 on PA11/PA12 and give up USB.
3. **USB-C is data only.** The LM5164 needs at least 6 V, so USB VBUS does not
   power the board; a debug session over USB needs the 12-24 V supply too. If
   USB power is wanted, add a 5 V -> 3.3 V LDO and an OR-ing stage.
4. **L1 saturation current.** The LM5164 peak current limit is 1.25-1.75 A
   (datasheet SNVSAU4D, verified); `SRN6045TA-470M` must have Isat >= 2 A or be
   replaced. Its Isat was not checked.
5. **Ripple injection values (R6 143 k, C7 3.3 nF, C8 56 pF).** Computed with
   datasheet Equations 24-26 for 20 mV FB ripple at 24 V (CB taken from TI's
   example). In simulation VOUT shows about 10 mV of slow wander on top of the
   switching ripple; check against TI WEBENCH or on the bench.
6. **ACS725 isolation.** Basic isolation, 297 Vrms working voltage (datasheet
   ACS725-DS Rev. 21, verified). Fine for low-voltage motors and 230 V single
   phase; not for 400 V three-phase line-to-line without a different sensor
   (split-core CT or an isolated amplifier).
7. **Motor current path.** J4 and the PCB copper must carry the motor current
   (ACS725LLCTR-20AB: +-20 A sensing range). Terminal and trace ratings not
   checked.

## Check values

8. **LM5164 setpoints** (datasheet verified): RRON 27.4 k -> ~300 kHz; RFB1/RFB2
   100 k / 56.2 k -> 3.335 V nominal (3.358 V simulated, ripple-injection
   offset); EN/UVLO 100 k / 23.2 k -> turn-on at 7.97 V. Simulated
   257-310 kHz across 12-36 V.
9. **Input**: D2 B1100 (100 V Schottky) for reverse polarity, D1 SMAJ33CA
   bidirectional TVS. Part numbers from memory: check availability.
10. **HSE crystal Y1 24 MHz, C18/C19 20 pF**: load caps assume CL 18 pF and
    ~4 pF stray; set from the chosen crystal's CL. Firmware still runs on HSI16
    (CAN bit timing tolerance is better with HSE: switch the firmware later).
11. **Anti-alias filter**: ACS725 CF = 33 nF (with its 1.8 kOhm internal
    resistor) and R10/C26 1 kOhm / 47 nF: -3 dB at 1.92 kHz, -24.6 dB at 12 kHz
    (simulated). Enough for 24 kHz sampling of a 50/60 Hz motor current and its
    low harmonics; sample faster or add a pole if content up to 5 kHz matters.
    The ADC sample-and-hold values in the simulation (5 pF, 1 kOhm) are
    assumptions.
12. **CAN**: SN65HVD230 (3.3 V only, classic CAN up to 1 Mbit/s; not rated for
    CAN FD data rates) with Rs to GND (high speed). Split termination 2 x 60.4 Ohm
    + 4.7 nF, both legs switched by JP1/JP2 (close both on end nodes). ESD
    NUP2105L. Connector has no bus power.
13. **TMP117 placement**: it measures board temperature; for motor temperature
    it must be thermally coupled to the motor housing (layout / mechanical).
14. **IIS3DWB mounting**: the sensor must be rigidly coupled to the motor; the
    PCB mounting and stiffness define the usable bandwidth. LGA footprint
    `LayoutBorder3x4y` from the KiCad library.
15. **Decoupling**: 4 x 100 nF + 4.7 uF on VDD, ferrite + 1 uF + 100 nF on
    VDDA/VREF+ (VREF+ tied to VDDA, internal reference not used). STM32G4
    datasheet recommendations not verified (st.com unreachable from here).
16. **TMP117 thermal pad (U4 pad 7)** is left unconnected on purpose: TI
    recommends leaving it unsoldered for best accuracy ("not connected to the
    device ground"; floating or grounded if soldered). Datasheet verified.
17. **SWD**: 10-pin 1.27 mm Cortex debug header with SWO on PB3; NC/TDI not
    connected (PA15 is used for I2C1).

## Power budget (3.3 V rail)

| Load | Typical | Max | Source |
|---|---:|---:|---|
| STM32G474 at 170 MHz | 40 mA | 60 mA | estimate, not verified |
| ACS725 | 10 mA | 14 mA | ACS725 datasheet |
| SN65HVD230, no bus load | 10 mA | 17 mA | SN65HVD230 datasheet |
| SN65HVD230 driving dominant into 60 Ohm | +~33 mA x duty | | estimate |
| IIS3DWB | ~1.1 mA | | not verified |
| TMP117 converting | 0.135 mA | 0.22 mA | TMP117 datasheet |
| LED | 2 mA | 2 mA | |
| **Total** | **~65 mA** | **~130 mA** | |

At 0.43 W worst case and ~85 % efficiency, the input draws about 21 mA at 24 V
and 42 mA at 12 V. The LM5164 (1 A) and the inductor are oversized for this,
which keeps them cool and leaves margin for later loads.

## Cosmetic

18. The schematic is generated with net labels instead of drawn wires; some
    labels on vertical resistors crowd their reference text. Fine for review,
    worth tidying once the circuit is final.
