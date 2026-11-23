#!/usr/bin/env python3
"""Check that the schematic's MCU pin map matches the firmware and Renode platform.

Reads the KiCad netlist (kicad-cli sch export netlist) and, for every signal the
firmware uses, checks (1) the STM32 pin is on the expected net, (2) the device
pin on the other end is on the same net, and (3) the firmware / .repl source
still uses that pin. Run by hardware/kicad/build.sh.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kisym  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]

# net: (MCU pin number, pin name, [(device ref, device pin)], [(file, regex), ...])
SIGNALS = {
    "ACC_CS": (
        "34",
        "PB12",
        [("U3", "12")],
        [
            ("firmware/drivers/spi.c", r"GPIOB_CS_PIN 12U"),
            ("firmware/renode/motorsense_g474.repl", r"12 -> iis3dwb@0"),
        ],
    ),
    "ACC_SCK": ("35", "PB13", [("U3", "13")], [("firmware/drivers/spi.c", r"5UL << 20")]),
    "ACC_MISO": ("36", "PB14", [("U3", "1")], [("firmware/drivers/spi.c", r"5UL << 24")]),
    "ACC_MOSI": ("37", "PB15", [("U3", "14")], [("firmware/drivers/spi.c", r"5UL << 28")]),
    "ACC_INT1": (
        "33",
        "PB11",
        [("U3", "4")],
        [
            ("firmware/app/acquisition_dma.c", r"#define INT1_PIN 11U"),
            ("firmware/renode/motorsense_g474.repl", r"INT1 -> gpioPortB@11"),
        ],
    ),
    "UART_TX": ("14", "PA2", [("J3", "1")], [("firmware/drivers/uart.c", r"0xCUL << 8")]),
    "UART_RX": ("17", "PA3", [("J3", "2")], [("firmware/drivers/uart.c", r"0xCUL << 12")]),
    "LED": (
        "19",
        "PA5",
        [("R7", "1")],
        [
            ("firmware/app/main.c", r"#define LED_PIN 5U"),
            ("firmware/renode/motorsense_g474.repl", r"5 -> led@0"),
        ],
    ),
    "CAN_RX": (
        "61",
        "PB8",
        [("U6", "4")],
        [("firmware/drivers/fdcan.c", r"#define CAN_RX_PIN 8U")],
    ),
    "CAN_TX": (
        "62",
        "PB9",
        [("U6", "1")],
        [("firmware/drivers/fdcan.c", r"#define CAN_TX_PIN 9U")],
    ),
    "I2C1_SCL": ("51", "PA15", [("U4", "1")], []),
    "I2C1_SDA": ("60", "PB7", [("U4", "6")], []),
    "I_SENSE": ("12", "PA0", [("C26", "1")], []),
    "USB_DM": ("45", "PA11", [("U7", "6")], []),
    "USB_DP": ("46", "PA12", [("U7", "4")], []),
    "SWDIO": ("49", "PA13", [("J2", "2")], []),
    "SWCLK": ("50", "PA14", [("J2", "4")], []),
    "SWO": ("56", "PB3", [("J2", "6")], []),
    "NRST": ("7", "PG10", [("J2", "10")], []),
}


def pin_nets(netlist: Path) -> dict[tuple[str, str], str]:
    tree = kisym.parse(netlist.read_text(encoding="utf-8"))
    nets = kisym.first(tree, "nets")
    result = {}
    for net in kisym.find(nets, "net"):
        name = kisym.first(net, "name")[1].lstrip("/")
        for node in kisym.find(net, "node"):
            result[(kisym.first(node, "ref")[1], kisym.first(node, "pin")[1])] = name
    return result


def main() -> int:
    nets = pin_nets(Path(sys.argv[1]))
    errors = []
    for net, (mcu_pin, pin_name, devices, sources) in SIGNALS.items():
        got = nets.get(("U2", mcu_pin))
        if got != net:
            errors.append(f"U2 pin {mcu_pin} ({pin_name}) is on {got!r}, expected {net!r}")
        for ref, pin in devices:
            if nets.get((ref, pin)) != net:
                errors.append(f"{ref} pin {pin} is on {nets.get((ref, pin))!r}, expected {net!r}")
        for path, pattern in sources:
            if not re.search(pattern, (ROOT / path).read_text(encoding="utf-8")):
                errors.append(f"{path} no longer matches {pattern!r} ({pin_name} {net})")
    if errors:
        print("pin map check FAILED:\n  " + "\n  ".join(errors))
        return 1
    print(f"pin map check passed: {len(SIGNALS)} MCU signals match netlist, firmware and .repl")
    return 0


if __name__ == "__main__":
    sys.exit(main())
