#!/usr/bin/env python3
"""Footprint, power-net and schematic-to-PCB checks (run by hardware/kicad/build.sh).

1. Every component in the netlist has a footprint that exists in the KiCad 9
   footprint libraries.
2. +3V3 and GND are two separate nets, each with its expected supply pins, no
   pin is on both, and no net is named after PWR_FLAG.
3. The committed motorsense.kicad_pcb has a footprint for every component, with
   the same footprint, and every pad is on the net of its schematic pin.

    python3 hardware/kicad/check_netlist.py <netlist> <kicad_pcb>
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kisym  # noqa: E402

FOOTPRINT_DIR = Path("/usr/share/kicad/footprints")
EXPECTED = {
    "+3V3": {("U2", "1"), ("U2", "16"), ("U2", "32"), ("U2", "48"), ("U2", "64"), ("L1", "2"),
             ("U3", "8"), ("U3", "5"), ("U4", "5"), ("U5", "8"), ("U6", "3"), ("J2", "1")},
    "GND": {("U2", "15"), ("U2", "31"), ("U2", "47"), ("U2", "63"), ("U2", "27"), ("U1", "1"),
            ("U1", "9"), ("U3", "6"), ("U4", "2"), ("U5", "5"), ("U6", "2"), ("J1", "2"),
            ("J5", "3"), ("J6", "A1")},
}  # fmt: skip


def main() -> int:
    netlist, pcb_path = Path(sys.argv[1]), Path(sys.argv[2])
    tree = kisym.parse(netlist.read_text(encoding="utf-8"))
    errors: list[str] = []

    footprints = {}
    for comp in kisym.find(kisym.first(tree, "components"), "comp"):
        ref = kisym.first(comp, "ref")[1]
        node = kisym.first(comp, "footprint")
        footprint = node[1] if node else ""
        footprints[ref] = footprint
        if ":" not in footprint:
            errors.append(f"{ref}: no footprint")
            continue
        library, name = footprint.split(":", 1)
        if not (FOOTPRINT_DIR / f"{library}.pretty" / f"{name}.kicad_mod").exists():
            errors.append(f"{ref}: footprint {footprint} not in the KiCad libraries")

    pin_net: dict[tuple[str, str], str] = {}
    members: dict[str, set] = {}
    for net in kisym.find(kisym.first(tree, "nets"), "net"):
        name = kisym.first(net, "name")[1]
        if "PWR_FLAG" in name.upper():
            errors.append(f"net named {name!r}: PWR_FLAG must only flag nets, not name them")
        for node in kisym.find(net, "node"):
            key = (kisym.first(node, "ref")[1], kisym.first(node, "pin")[1])
            pin_net[key] = name
            members.setdefault(name, set()).add(key)
    for net, pins in EXPECTED.items():
        missing = pins - members.get(net, set())
        if missing:
            found_on = [pin_net.get(pin) for pin in sorted(missing)]
            errors.append(f"{net} is missing {sorted(missing)} (found on {found_on})")
    if members.get("+3V3", set()) & members.get("GND", set()):
        errors.append("a pin is on both +3V3 and GND")

    board = kisym.parse(pcb_path.read_text(encoding="utf-8"))
    placed = {}
    for footprint in kisym.find(board, "footprint"):
        ref = next(p[2] for p in kisym.find(footprint, "property") if p[1] == "Reference")
        placed[ref] = footprint
        if footprints.get(ref) != footprint[1]:
            errors.append(f"PCB {ref}: footprint {footprint[1]} != schematic {footprints.get(ref)}")
        for pad in kisym.find(footprint, "pad"):
            net = kisym.first(pad, "net")
            pad_net = net[2] if net else None
            expected = pin_net.get((ref, pad[1]))
            if expected is not None and expected.startswith("unconnected-"):
                expected = None
            if pad_net != expected and pad[1]:
                errors.append(f"PCB {ref}.{pad[1]}: net {pad_net!r}, schematic {expected!r}")
    for ref in sorted(set(footprints) - set(placed)):
        errors.append(f"PCB is missing {ref}: run Update PCB from Schematic")

    if errors:
        print("netlist/PCB check FAILED:\n  " + "\n  ".join(errors))
        return 1
    print(
        f"netlist/PCB check passed: {len(footprints)} footprints in the KiCad libraries, "
        f"+3V3 ({len(members['+3V3'])} pins) and GND ({len(members['GND'])} pins) separate, "
        f"PCB pads match the schematic"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
