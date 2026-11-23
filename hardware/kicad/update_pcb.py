#!/usr/bin/env python3
"""Update PCB from Schematic, scripted: netlist -> motorsense.kicad_pcb.

Equivalent of KiCad's "Update PCB from Schematic" (kicad-cli has no such
command): for every component in the netlist it loads the assigned footprint
from the KiCad 9 libraries, sets reference and value, and puts each pad on the
net of the matching schematic pin. Footprints are laid out in a grid by block,
outside any board outline; placement and routing are layout work.

Run in the KiCad image (hardware/kicad/build.sh does this):
    python3 hardware/kicad/update_pcb.py build/motorsense.net hardware/kicad/motorsense.kicad_pcb
"""

from __future__ import annotations

import sys
from pathlib import Path

import pcbnew

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kisym  # noqa: E402

FOOTPRINT_DIR = Path("/usr/share/kicad/footprints")
# Grid columns by reference prefix, so each kind of part starts a new row.
ROW_ORDER = ["U", "J", "Y", "L", "FB", "D", "F", "JP", "R", "C"]
PITCH_MM = 12.0


def netlist_components(path: Path):
    tree = kisym.parse(path.read_text(encoding="utf-8"))
    components = {}
    for comp in kisym.find(kisym.first(tree, "components"), "comp"):
        ref = kisym.first(comp, "ref")[1]
        footprint = kisym.first(comp, "footprint")
        components[ref] = {
            "value": kisym.first(comp, "value")[1],
            "footprint": footprint[1] if footprint else "",
        }
    pins: dict[str, dict[str, str]] = {}
    for net in kisym.find(kisym.first(tree, "nets"), "net"):
        name = kisym.first(net, "name")[1]
        for node in kisym.find(net, "node"):
            ref = kisym.first(node, "ref")[1]
            pins.setdefault(ref, {})[kisym.first(node, "pin")[1]] = name
    return components, pins


def prefix(ref: str) -> str:
    return "".join(ch for ch in ref if ch.isalpha())


def main() -> int:
    netlist, output = Path(sys.argv[1]), Path(sys.argv[2])
    components, pins = netlist_components(netlist)
    board = pcbnew.BOARD()
    nets: dict[str, pcbnew.NETINFO_ITEM] = {}
    problems: list[str] = []
    unconnected_pads: list[str] = []

    def net_item(name: str) -> pcbnew.NETINFO_ITEM:
        if name not in nets:
            nets[name] = pcbnew.NETINFO_ITEM(board, name)
            board.Add(nets[name])
        return nets[name]

    rows: dict[str, int] = {}
    for ref in sorted(
        components,
        key=lambda r: (
            ROW_ORDER.index(prefix(r)) if prefix(r) in ROW_ORDER else 99,
            int("".join(c for c in r if c.isdigit()) or 0),
        ),
    ):
        info = components[ref]
        if ":" not in info["footprint"]:
            problems.append(f"{ref}: no footprint assigned")
            continue
        library, name = info["footprint"].split(":", 1)
        footprint = pcbnew.FootprintLoad(str(FOOTPRINT_DIR / f"{library}.pretty"), name)
        if footprint is None:
            problems.append(
                f"{ref}: footprint {info['footprint']} not found in the KiCad libraries"
            )
            continue
        footprint.SetFPID(pcbnew.LIB_ID(library, name))
        footprint.SetReference(ref)
        footprint.SetValue(info["value"])
        row = ROW_ORDER.index(prefix(ref)) if prefix(ref) in ROW_ORDER else len(ROW_ORDER)
        column = rows.get(prefix(ref), 0)
        rows[prefix(ref)] = column + 1
        footprint.SetPosition(
            pcbnew.VECTOR2I(
                pcbnew.FromMM(10 + PITCH_MM * column), pcbnew.FromMM(10 + 1.5 * PITCH_MM * row)
            )
        )
        board.Add(footprint)

        pad_numbers = {pad.GetNumber() for pad in footprint.Pads()}
        for pin, net in pins.get(ref, {}).items():
            if pin not in pad_numbers:
                problems.append(
                    f"{ref}: schematic pin {pin} ({net}) has no pad in {info['footprint']}"
                )
        for pad in footprint.Pads():
            net = pins.get(ref, {}).get(pad.GetNumber())
            if net is not None and not net.startswith("unconnected-"):
                pad.SetNet(net_item(net))
            elif pad.GetNumber() and pad.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH:
                unconnected_pads.append(f"{ref}.{pad.GetNumber()}")

    if problems:
        print("update PCB FAILED:\n  " + "\n  ".join(problems))
        return 1
    board.Save(str(output))
    print(f"wrote {output}: {len(board.GetFootprints())} footprints, {len(nets)} nets")
    if unconnected_pads:
        print(f"pads with no schematic net (review): {', '.join(sorted(set(unconnected_pads)))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
