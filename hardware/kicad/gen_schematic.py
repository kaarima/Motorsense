#!/usr/bin/env python3
"""Generate the MotorSense KiCad schematic (Decision 013).

The circuit is defined below as data: every part with its library symbol, value,
footprint, manufacturer part number and pin-to-net map. The script places the
parts in labelled blocks on one A2 sheet and connects pins with net labels and
power symbols (no drawn wires), so the netlist is easy to review in code and in
the PDF. Symbols are copied from the KiCad 9 standard libraries.

Run inside the KiCad image from the repository root:
    docker run --rm -v "$PWD:/workspace" -w /workspace kicad/kicad:9.0 \
        python3 hardware/kicad/gen_schematic.py
"""

from __future__ import annotations

import math
import sys
import uuid
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kisym  # noqa: E402
from kisym import Sym  # noqa: E402

OUT = Path(__file__).resolve().parent / "motorsense.kicad_sch"
NAMESPACE = uuid.UUID("6d6f746f-7273-656e-7365-000000000000")
ROOT_UUID = str(uuid.uuid5(NAMESPACE, "root"))
POWER_NETS = {"GND": "power:GND", "+3V3": "power:+3V3"}

R0603 = "Resistor_SMD:R_0603_1608Metric"
C0603 = "Capacitor_SMD:C_0603_1608Metric"
C0805 = "Capacitor_SMD:C_0805_2012Metric"
C1206 = "Capacitor_SMD:C_1206_3216Metric"


@dataclass
class Part:
    ref: str
    lib_id: str
    value: str
    footprint: str
    mpn: str
    nets: dict[str, str]  # pin number -> net name ("NC" for no-connect)
    x: float
    y: float
    rotation: float = 0.0
    notes: str = ""


@dataclass
class Sheet:
    parts: list[Part] = field(default_factory=list)
    texts: list[tuple[str, float, float, float]] = field(default_factory=list)

    def add(self, *parts: Part) -> None:
        self.parts.extend(parts)


def r(ref, value, a, b, x, y, rot=90.0, mpn="", fp=R0603):
    return Part(ref, "Device:R", value, fp, mpn or f"{value} 1% 0603", {"1": a, "2": b}, x, y, rot)


def c(ref, value, a, b, x, y, rot=0.0, mpn="", fp=C0603):
    return Part(ref, "Device:C", value, fp, mpn or f"{value} X7R", {"1": a, "2": b}, x, y, rot)


def build() -> Sheet:
    s = Sheet()

    # ---------------- Power input: 12-24 V, protection, buck to 3.3 V -----------------
    s.texts.append(
        ("POWER INPUT 12-24 V -> PROTECTION -> LM5164 BUCK 3.3 V / 1 A max", 25, 22, 2.5)
    )
    s.add(
        Part(
            "J1",
            "Connector:Screw_Terminal_01x02",
            "PWR 12-24V",
            "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal",
            "Phoenix 1729128",
            {"1": "VIN_RAW", "2": "GND"},
            30.48,
            45.72,
        ),
        Part(
            "F1",
            "Device:Polyfuse",
            "0.5A hold",
            "Fuse:Fuse_1206_3216Metric",
            "Bourns MF-NSMF050-2 (check: 30 V rating vs 33 V TVS)",
            {"1": "VIN_RAW", "2": "VIN_FUSED"},
            48.26,
            45.72,
            90,
        ),
        Part(
            "D1",
            "Diode:SMAJ33CA",
            "SMAJ33CA",
            "Diode_SMD:D_SMA",
            "Littelfuse SMAJ33CA",
            {"1": "VIN_FUSED", "2": "GND"},
            60.96,
            55.88,
            90,
        ),
        Part(
            "D2",
            "Device:D_Schottky",
            "B1100",
            "Diode_SMD:D_SMA",
            "Diodes Inc. B1100-13-F (100 V 1 A)",
            {"1": "VIN", "2": "VIN_FUSED"},
            73.66,
            45.72,
        ),
        c("C1", "2.2u 50V", "VIN", "GND", 86.36, 55.88, mpn="2.2uF 50V X7R 1206", fp=C1206),
        c("C2", "2.2u 50V", "VIN", "GND", 96.52, 55.88, mpn="2.2uF 50V X7R 1206", fp=C1206),
        c("C3", "100n 50V", "VIN", "GND", 106.68, 55.88, mpn="100nF 50V X7R 0603"),
        r("R1", "100k", "VIN", "BUCK_EN", 119.38, 76.2, rot=0),
        r("R2", "23.2k", "BUCK_EN", "GND", 119.38, 91.44, rot=0),
        Part(
            "U1",
            "Regulator_Switching:LM5164DDA",
            "LM5164DDA",
            "Package_SO:HSOP-8-1EP_3.9x4.9mm_P1.27mm_EP2.41x3.1mm_ThermalVias",
            "TI LM5164DDAR",
            {
                "2": "VIN",
                "3": "BUCK_EN",
                "4": "BUCK_RON",
                "1": "GND",
                "9": "GND",
                "7": "BUCK_BST",
                "8": "BUCK_SW",
                "5": "BUCK_FB",
                "6": "NC",
            },
            152.4,
            63.5,
        ),
        r("R3", "27.4k", "BUCK_RON", "GND", 129.54, 91.44, rot=0),
        c("C4", "2.2n 50V", "BUCK_BST", "BUCK_SW", 175.26, 50.8, rot=90, mpn="2.2nF 50V X7R 0603"),
        Part(
            "L1",
            "Device:L",
            "47u",
            "Inductor_SMD:L_Bourns_SRN6045TA",
            "Bourns SRN6045TA-470M (check Isat >= 2 A)",
            {"1": "BUCK_SW", "2": "+3V3"},
            193.04,
            60.96,
            90,
        ),
        c("C5", "22u 10V", "+3V3", "GND", 210.82, 71.12, mpn="22uF 10V X7R 1206", fp=C1206),
        c("C6", "22u 10V", "+3V3", "GND", 220.98, 71.12, mpn="22uF 10V X7R 1206", fp=C1206),
        r("R4", "100k", "+3V3", "BUCK_FB", 180.34, 81.28, rot=0),
        r("R5", "56.2k", "BUCK_FB", "GND", 180.34, 96.52, rot=0),
        r("R6", "143k", "BUCK_SW", "BUCK_RA", 203.2, 45.72),
        c("C7", "3.3n", "BUCK_RA", "+3V3", 233.68, 45.72, rot=90, mpn="3.3nF 50V X7R 0603"),
        c("C8", "56p", "BUCK_RA", "BUCK_FB", 200.66, 88.9, rot=90, mpn="56pF 50V C0G 0603"),
    )

    # ---------------- MCU core ----------------
    s.texts.append(("STM32G474RET6 (LQFP64): DECOUPLING, HSE 24 MHz, RESET, SWD", 25, 125, 2.5))
    mcu_nets = {
        "1": "+3V3",
        "16": "+3V3",
        "32": "+3V3",
        "48": "+3V3",
        "64": "+3V3",  # VBAT, VDD
        "29": "VDDA",
        "28": "VDDA",  # VDDA, VREF+
        "15": "GND",
        "31": "GND",
        "47": "GND",
        "63": "GND",
        "27": "GND",
        "7": "NRST",
        "5": "HSE_IN",
        "6": "HSE_OUT",
        "12": "I_SENSE",  # PA0 ADC1_IN1
        "14": "UART_TX",
        "17": "UART_RX",  # PA2/PA3 LPUART1 AF12
        "19": "LED",  # PA5
        "45": "USB_DM",
        "46": "USB_DP",  # PA11/PA12
        "49": "SWDIO",
        "50": "SWCLK",
        "56": "SWO",  # PA13/PA14/PB3
        "51": "I2C1_SCL",
        "60": "I2C1_SDA",  # PA15/PB7 AF4
        "61": "CAN_RX",
        "62": "CAN_TX",  # PB8/PB9 FDCAN1 AF9 (PB8 = BOOT0)
        "33": "ACC_INT1",
        "34": "ACC_CS",
        "35": "ACC_SCK",
        "36": "ACC_MISO",
        "37": "ACC_MOSI",
    }
    s.add(
        Part(
            "U2",
            "MCU_ST_STM32G4:STM32G474RETx",
            "STM32G474RET6",
            "Package_QFP:LQFP-64_10x10mm_P0.5mm",
            "ST STM32G474RET6",
            mcu_nets,
            76.2,
            190.5,
        )
    )
    decoupling = [
        ("C10", "100n"),
        ("C11", "100n"),
        ("C12", "100n"),
        ("C13", "100n"),
        ("C14", "4.7u"),
    ]
    for index, (ref, value) in enumerate(decoupling):
        s.add(
            c(
                ref,
                value,
                "+3V3",
                "GND",
                25.4 + 10.16 * index,
                142.24,
                mpn="4.7uF 10V X7R 0805" if value == "4.7u" else "100nF 25V X7R 0603",
                fp=C0805 if value == "4.7u" else C0603,
            )
        )
    s.add(
        Part(
            "FB1",
            "Device:FerriteBead",
            "600R@100MHz",
            "Inductor_SMD:L_0603_1608Metric",
            "Murata BLM18PG601SN1D",
            {"1": "+3V3", "2": "VDDA"},
            129.54,
            142.24,
            90,
        ),
        c("C15", "1u", "VDDA", "GND", 142.24, 149.86, mpn="1uF 10V X7R 0603"),
        c("C16", "100n", "VDDA", "GND", 152.4, 149.86, mpn="100nF 25V X7R 0603"),
        c("C17", "100n", "NRST", "GND", 22.86, 220.98, mpn="100nF 25V X7R 0603"),
        Part(
            "Y1",
            "Device:Crystal_GND24",
            "24MHz",
            "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm",
            "Abracon ABM8-24.000MHZ-B2-T (CL 18 pF: check load caps)",
            {"1": "HSE_IN", "3": "HSE_OUT", "2": "GND", "4": "GND"},
            30.48,
            251.46,
        ),
        c("C18", "20p", "HSE_IN", "GND", 20.32, 264.16, mpn="20pF 50V C0G 0603"),
        c("C19", "20p", "HSE_OUT", "GND", 40.64, 264.16, mpn="20pF 50V C0G 0603"),
        Part(
            "J2",
            "Connector:Conn_ARM_JTAG_SWD_10",
            "SWD",
            "Connector_PinHeader_1.27mm:PinHeader_2x05_P1.27mm_Vertical_SMD",
            "Samtec FTSH-105-01-L-DV-K",
            {
                "1": "+3V3",
                "2": "SWDIO",
                "4": "SWCLK",
                "6": "SWO",
                "8": "NC",
                "10": "NRST",
                "3": "GND",
                "5": "GND",
                "9": "GND",
            },
            152.4,
            195.58,
        ),
        r("R7", "1k", "LED", "LED_A", 152.4, 236.22),
        Part(
            "D3",
            "Device:LED",
            "green",
            "LED_SMD:LED_0603_1608Metric",
            "green LED 0603",
            {"1": "GND", "2": "LED_A"},
            167.64,
            236.22,
            180,
        ),
        Part(
            "J3",
            "Connector_Generic:Conn_01x03",
            "UART",
            "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical",
            "2.54 mm header",
            {"1": "UART_TX", "2": "UART_RX", "3": "GND"},
            152.4,
            259.08,
        ),
    )

    # ---------------- Vibration: IIS3DWB on SPI2 ----------------
    s.texts.append(("VIBRATION: IIS3DWB (SPI2, INT1 -> PB11 / EXTI11)", 250, 125, 2.5))
    s.add(
        Part(
            "U3",
            "Sensor_Motion:IIS3DWB",
            "IIS3DWB",
            "Package_LGA:LGA-14_3x2.5mm_P0.5mm_LayoutBorder3x4y",
            "ST IIS3DWBTR",
            {
                "12": "ACC_CS",
                "14": "ACC_MOSI",
                "1": "ACC_MISO",
                "13": "ACC_SCK",
                "2": "GND",
                "3": "GND",
                "6": "GND",
                "7": "GND",
                "4": "ACC_INT1",
                "9": "NC",
                "8": "+3V3",
                "5": "+3V3",
            },
            276.86,
            154.94,
        ),
        c("C20", "100n", "+3V3", "GND", 307.34, 142.24, mpn="100nF 25V X7R 0603"),
        c("C21", "100n", "+3V3", "GND", 317.5, 142.24, mpn="100nF 25V X7R 0603"),
        c("C22", "1u", "+3V3", "GND", 327.66, 142.24, mpn="1uF 10V X7R 0603"),
    )

    # ---------------- Temperature: TMP117 on I2C1 ----------------
    s.texts.append(("TEMPERATURE: TMP117 (I2C1 PA15/PB7, address 0x48)", 250, 190, 2.5))
    s.add(
        Part(
            "U4",
            "Sensor_Temperature:TMP117xxDRV",
            "TMP117AIDRVR",
            "Package_SON:WSON-6-1EP_2x2mm_P0.65mm_EP1x1.6mm",
            "TI TMP117AIDRVR",
            {"6": "I2C1_SDA", "1": "I2C1_SCL", "4": "GND", "2": "GND", "3": "NC", "5": "+3V3"},
            276.86,
            215.9,
        ),
        r("R8", "4.7k", "+3V3", "I2C1_SDA", 304.8, 210.82, rot=0),
        r("R9", "4.7k", "+3V3", "I2C1_SCL", 314.96, 210.82, rot=0),
        c("C23", "100n", "+3V3", "GND", 325.12, 210.82, mpn="100nF 25V X7R 0603"),
    )

    # ---------------- Current: ACS725 + anti-alias filter -> PA0 ----------------
    s.texts.append(
        (
            "MOTOR CURRENT: ACS725LLCTR-20AB (66 mV/A), RC anti-alias -> PA0 (ADC1_IN1)",
            250,
            245,
            2.5,
        )
    )
    s.add(
        Part(
            "J4",
            "Connector:Screw_Terminal_01x02",
            "MOTOR PHASE",
            "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal",
            "Phoenix 1729128 (check current rating)",
            {"1": "IP_P", "2": "IP_N"},
            256.54,
            279.4,
        ),
        Part(
            "U5",
            "Sensor_Current:ACS725xLCTR-20AB",
            "ACS725LLCTR-20AB-T",
            "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
            "Allegro ACS725LLCTR-20AB-T",
            {
                "1": "IP_P",
                "2": "IP_P",
                "3": "IP_N",
                "4": "IP_N",
                "5": "GND",
                "8": "+3V3",
                "7": "I_RAW",
                "6": "I_FILTER",
            },
            287.02,
            279.4,
        ),
        c("C24", "100n", "+3V3", "GND", 287.02, 259.08, mpn="100nF 25V X7R 0603"),
        c("C25", "33n", "I_FILTER", "GND", 309.88, 294.64, mpn="33nF 25V X7R 0603"),
        r("R10", "1k", "I_RAW", "I_SENSE", 320.04, 279.4),
        c("C26", "47n", "I_SENSE", "GND", 335.28, 289.56, mpn="47nF 25V C0G 0805", fp=C0805),
    )

    # ---------------- CAN: SN65HVD230, ESD, switchable termination ----------------
    s.texts.append(
        ("CAN: SN65HVD230 (FDCAN1 PB9 TX / PB8 RX), NUP2105L ESD, split termination", 250, 22, 2.5)
    )
    s.add(
        Part(
            "U6",
            "Interface_CAN_LIN:SN65HVD230",
            "SN65HVD230DR",
            "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
            "TI SN65HVD230DR",
            {
                "1": "CAN_TX",
                "4": "CAN_RX",
                "5": "NC",
                "8": "GND",
                "2": "GND",
                "3": "+3V3",
                "7": "CANH",
                "6": "CANL",
            },
            276.86,
            55.88,
        ),
        c("C27", "100n", "+3V3", "GND", 276.86, 38.1, rot=90, mpn="100nF 25V X7R 0603"),
        Part(
            "D4",
            "Power_Protection:NUP2105L",
            "NUP2105L",
            "Package_TO_SOT_SMD:SOT-23",
            "onsemi NUP2105LT1G",
            {"1": "CANH", "2": "CANL", "3": "GND"},
            309.88,
            71.12,
        ),
        # Split termination, both legs switched so an open jumper pair leaves both lines unloaded.
        Part(
            "JP1",
            "Jumper:SolderJumper_2_Open",
            "TERM_H",
            "Jumper:SolderJumper-2_P1.3mm_Open_RoundedPad1.0x1.5mm",
            "solder jumper: close both JP1 and JP2 on bus end nodes",
            {"1": "CANH", "2": "CAN_TERM_H"},
            327.66,
            38.1,
        ),
        r(
            "R11",
            "60.4",
            "CAN_TERM_H",
            "CAN_SPLIT",
            342.9,
            45.72,
            rot=0,
            mpn="60.4R 1% 0805",
            fp="Resistor_SMD:R_0805_2012Metric",
        ),
        r(
            "R12",
            "60.4",
            "CAN_SPLIT",
            "CAN_TERM_L",
            342.9,
            71.12,
            rot=0,
            mpn="60.4R 1% 0805",
            fp="Resistor_SMD:R_0805_2012Metric",
        ),
        Part(
            "JP2",
            "Jumper:SolderJumper_2_Open",
            "TERM_L",
            "Jumper:SolderJumper-2_P1.3mm_Open_RoundedPad1.0x1.5mm",
            "solder jumper: close both JP1 and JP2 on bus end nodes",
            {"1": "CAN_TERM_L", "2": "CANL"},
            327.66,
            83.82,
        ),
        c("C28", "4.7n", "CAN_SPLIT", "GND", 360.68, 58.42, mpn="4.7nF 50V X7R 0603"),
        Part(
            "J5",
            "Connector:Screw_Terminal_01x03",
            "CAN",
            "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-3-5.08_1x03_P5.08mm_Horizontal",
            "Phoenix 1729131",
            {"1": "CANH", "2": "CANL", "3": "GND"},
            381.0,
            58.42,
        ),
    )

    # ---------------- USB-C (device, USB 2.0 full speed, data only) ----------------
    s.texts.append(
        (
            "USB-C: USB 2.0 FS device on PA11/PA12, data only (board powered from 12-24 V)",
            410,
            125,
            2.5,
        )
    )
    s.add(
        Part(
            "J6",
            "Connector:USB_C_Receptacle_USB2.0_16P",
            "USB-C",
            "Connector_USB:USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal",
            "GCT USB4105-GF-A",
            {
                "A4": "VBUS",
                "A9": "VBUS",
                "B4": "VBUS",
                "B9": "VBUS",
                "A5": "USB_CC1",
                "B5": "USB_CC2",
                "A7": "USB_CONN_DM",
                "B7": "USB_CONN_DM",
                "A6": "USB_CONN_DP",
                "B6": "USB_CONN_DP",
                "A8": "NC",
                "B8": "NC",
                "A1": "GND",
                "A12": "GND",
                "B1": "GND",
                "B12": "GND",
                "S1": "GND",
            },
            431.8,
            172.72,
        ),
        r("R13", "5.1k", "USB_CC1", "GND", 464.82, 195.58, rot=0),
        r("R14", "5.1k", "USB_CC2", "GND", 474.98, 195.58, rot=0),
        Part(
            "U7",
            "Power_Protection:USBLC6-2SC6",
            "USBLC6-2SC6",
            "Package_TO_SOT_SMD:SOT-23-6",
            "ST USBLC6-2SC6",
            {
                "1": "USB_CONN_DM",
                "6": "USB_DM",
                "3": "USB_CONN_DP",
                "4": "USB_DP",
                "2": "GND",
                "5": "VBUS",
            },
            492.76,
            170.18,
        ),
        c("C29", "100n", "VBUS", "GND", 492.76, 149.86, rot=90, mpn="100nF 25V X7R 0603"),
    )
    return s


# --------------------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------------------


def uid(*parts: str) -> str:
    return str(uuid.uuid5(NAMESPACE, "/".join(parts)))


def rotate(x: float, y: float, degrees: float) -> tuple[float, float]:
    radians = math.radians(degrees)
    rx = round(x * math.cos(radians) - y * math.sin(radians), 4) + 0.0
    ry = round(x * math.sin(radians) + y * math.cos(radians), 4) + 0.0
    return (0.0 if rx == 0 else rx, 0.0 if ry == 0 else ry)


def effects(size=1.27, justify=None, hide=False):
    node = [Sym("effects"), [Sym("font"), [Sym("size"), size, size]]]
    if justify:
        node.append([Sym("justify"), *[Sym(j) for j in justify]])
    if hide:
        node.append([Sym("hide"), Sym("yes")])
    return node


def prop(name, value, x, y, hide=False, angle=0):
    return [Sym("property"), name, value, [Sym("at"), x, y, angle], effects(hide=hide)]


def instances(ref):
    return [
        Sym("instances"),
        [
            Sym("project"),
            "motorsense",
            [Sym("path"), f"/{ROOT_UUID}", [Sym("reference"), ref], [Sym("unit"), 1]],
        ],
    ]


def library_property_positions(definition, x, y, rotation):
    """Reference/Value positions and justification from the library, rotated with the part."""
    positions = {}
    for item in kisym.find(definition, "property"):
        at = kisym.first(item, "at")
        px, py = rotate(float(at[1]), float(at[2]), rotation)
        angle = (float(at[3]) + rotation) % 180
        justify = None
        eff = kisym.first(item, "effects")
        if eff is not None and kisym.first(eff, "justify") is not None and rotation in (0, 180):
            justify = [str(j) for j in kisym.first(eff, "justify")[1:]]
        positions[item[1]] = (round(x + px, 2), round(y - py, 2), angle, justify)
    return positions


def symbol_instance(
    lib_id,
    ref,
    value,
    footprint,
    x,
    y,
    rotation,
    extra_props,
    pin_numbers,
    definition,
    hide_ref=False,
    hide_value=False,
):
    places = library_property_positions(definition, x, y, rotation)

    def placed(name, text, hide=False):
        px, py, angle, justify = places.get(name, (x, y, 0, None))
        node = [
            Sym("property"),
            name,
            text,
            [Sym("at"), px, py, angle],
            effects(justify=justify, hide=hide),
        ]
        return node

    node = [
        Sym("symbol"),
        [Sym("lib_id"), lib_id],
        [Sym("at"), x, y, rotation],
        [Sym("unit"), 1],
        [Sym("exclude_from_sim"), Sym("no")],
        [Sym("in_bom"), Sym("no" if ref.startswith("#") else "yes")],
        [Sym("on_board"), Sym("no" if ref.startswith("#") else "yes")],
        [Sym("dnp"), Sym("no")],
        [Sym("uuid"), uid("sym", ref)],
        placed("Reference", ref, hide=hide_ref),
        placed("Value", value, hide=hide_value),
        prop("Footprint", footprint, x, y, hide=True),
        prop("Datasheet", "", x, y, hide=True),
    ]
    for name, text in extra_props.items():
        node.append(prop(name, text, x, y, hide=True))
    for number in pin_numbers:
        node.append([Sym("pin"), number, [Sym("uuid"), uid("pin", ref, number)]])
    node.append(instances(ref))
    return node


def render(sheet: Sheet) -> str:
    used_libs: dict[str, list] = {}
    body: list = []
    power_index = 0
    flags_needed = {"GND", "+3V3", "VIN", "VDDA"}
    flagged: set[str] = set()
    nets_seen: dict[str, int] = {}

    def library_symbol(lib_id):
        if lib_id not in used_libs:
            lib, name = lib_id.split(":")
            used_libs[lib_id] = kisym.flattened(lib, name)
        return used_libs[lib_id]

    def place_power(net, x, y, outward):
        nonlocal power_index
        power_index += 1
        lib_id = POWER_NETS[net]
        default = 270 if net == "GND" else 90
        ref = f"#PWR{power_index:03d}"
        body.append(
            symbol_instance(
                lib_id,
                ref,
                net,
                "",
                x,
                y,
                (outward - default) % 360,
                {},
                ["1"],
                library_symbol(lib_id),
                hide_ref=True,
            )
        )

    def place_flag(x, y, outward):
        nonlocal power_index
        power_index += 1
        ref = f"#FLG{power_index:03d}"
        body.append(
            symbol_instance(
                "power:PWR_FLAG",
                ref,
                "PWR_FLAG",
                "",
                x,
                y,
                (outward - 90) % 360,
                {},
                ["1"],
                library_symbol("power:PWR_FLAG"),
                hide_ref=True,
                hide_value=True,
            )
        )

    def place_label(net, x, y, outward, key):
        angle, justify = {
            0: (0, "left"),
            90: (90, "left"),
            180: (180, "right"),
            270: (270, "right"),
        }[int(outward)]
        body.append(
            [
                Sym("label"),
                net,
                [Sym("at"), x, y, angle],
                effects(justify=[justify, "bottom"]),
                [Sym("uuid"), uid("label", key)],
            ]
        )

    def wire(x1, y1, x2, y2):
        body.append(
            [
                Sym("wire"),
                [Sym("pts"), [Sym("xy"), x1, y1], [Sym("xy"), x2, y2]],
                [Sym("stroke"), [Sym("width"), 0], [Sym("type"), Sym("default")]],
                [Sym("uuid"), uid("wire", f"{x1},{y1},{x2},{y2}")],
            ]
        )

    def attach(net, x, y, outward, key):
        nets_seen[net] = nets_seen.get(net, 0) + 1
        if net in POWER_NETS:
            place_power(net, x, y, outward)
        else:
            place_label(net, x, y, outward, key)
        if net in flags_needed and net not in flagged:
            flagged.add(net)
            place_flag(x, y, outward)

    for part in sheet.parts:
        definition = library_symbol(part.lib_id)
        pins = kisym.pins(definition)
        numbers = sorted({pin.number for pin in pins}, key=str)
        missing = set(part.nets) - set(numbers)
        if missing:
            raise KeyError(f"{part.ref}: pins {missing} not in {part.lib_id}")
        body.append(
            symbol_instance(
                part.lib_id,
                part.ref,
                part.value,
                part.footprint,
                part.x,
                part.y,
                part.rotation,
                {"MPN": part.mpn},
                numbers,
                definition,
            )
        )
        # Connection points: (x, y, outward direction, net, pin number), stacked pins merged.
        points: dict[tuple[float, float], tuple[float, str, str]] = {}
        for pin in pins:
            if pin.kind == "no_connect":
                continue
            px, py = rotate(pin.x, pin.y, part.rotation)
            ax, ay = round(part.x + px, 2), round(part.y - py, 2)
            if (ax, ay) in points:
                continue
            # Unused MCU GPIOs are marked no-connect; every other part must list each pin.
            default = "NC" if part.lib_id.startswith("MCU_") else None
            net = part.nets.get(pin.number, default)
            if net is None:
                raise KeyError(f"{part.ref} pin {pin.number} ({pin.name}) has no net")
            points[(ax, ay)] = ((pin.angle + part.rotation + 180) % 360, net, pin.number)

        # Group neighbouring pins (2.54 mm apart, same side, same net) so the group
        # gets one stub wire and one label or power symbol instead of one each.
        handled: set[tuple[float, float]] = set()
        for (ax, ay), (outward, net, number) in sorted(points.items()):
            if (ax, ay) in handled:
                continue
            if net == "NC":
                body.append(
                    [
                        Sym("no_connect"),
                        [Sym("at"), ax, ay],
                        [Sym("uuid"), uid("nc", part.ref, number)],
                    ]
                )
                handled.add((ax, ay))
                continue
            step = (2.54, 0.0) if outward in (90, 270) else (0.0, 2.54)
            group = [(ax, ay)]
            while True:
                nx, ny = round(group[-1][0] + step[0], 2), round(group[-1][1] + step[1], 2)
                if points.get((nx, ny), (None, None))[:2] == (outward, net):
                    group.append((nx, ny))
                else:
                    break
            handled.update(group)
            if len(group) == 1:
                attach(net, ax, ay, outward, f"{part.ref}/{number}")
                continue
            dx, dy = {0: (2.54, 0), 90: (0, -2.54), 180: (-2.54, 0), 270: (0, 2.54)}[int(outward)]
            ends = []
            for gx, gy in group:
                ex, ey = round(gx + dx, 2), round(gy + dy, 2)
                wire(gx, gy, ex, ey)
                ends.append((ex, ey))
            for start, stop in zip(ends, ends[1:], strict=False):
                wire(*start, *stop)
            for jx, jy in ends[1:-1]:
                body.append(
                    [
                        Sym("junction"),
                        [Sym("at"), jx, jy],
                        [Sym("diameter"), 0],
                        [Sym("color"), 0, 0, 0, 0],
                        [Sym("uuid"), uid("junction", f"{jx},{jy}")],
                    ]
                )
            for _ in group[1:]:
                nets_seen[net] = nets_seen.get(net, 0) + 1
            attach(net, *ends[0], outward, f"{part.ref}/{number}")

    for net, count in nets_seen.items():
        if count < 2 and net not in POWER_NETS:
            raise ValueError(f"net {net} has only one connection")

    for text, x, y, size in sheet.texts:
        body.append(
            [
                Sym("text"),
                text,
                [Sym("exclude_from_sim"), Sym("no")],
                [Sym("at"), x, y, 0],
                effects(size=size, justify=["left", "bottom"]),
                [Sym("uuid"), uid("text", text)],
            ]
        )

    document = [
        Sym("kicad_sch"),
        [Sym("version"), 20250114],
        [Sym("generator"), "eeschema"],
        [Sym("generator_version"), "9.0"],
        [Sym("uuid"), ROOT_UUID],
        [Sym("paper"), "A2"],
        [
            Sym("title_block"),
            [Sym("title"), "MotorSense: STM32G474 motor condition sensor"],
            [Sym("rev"), "0.1"],
            [Sym("company"), "Generated by hardware/kicad/gen_schematic.py"],
            [
                Sym("comment"),
                1,
                "Pin map matches firmware/renode/motorsense_g474.repl (check_pinmap.py)",
            ],
            [Sym("comment"), 2, "Review list: hardware/docs/design_review.md"],
        ],
        [Sym("lib_symbols"), *used_libs.values()],
        *body,
        [Sym("sheet_instances"), [Sym("path"), "/", [Sym("page"), "1"]]],
        [Sym("embedded_fonts"), Sym("no")],
    ]
    return kisym.dump(document) + "\n"


def main() -> None:
    OUT.write_text(render(build()), encoding="utf-8")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
