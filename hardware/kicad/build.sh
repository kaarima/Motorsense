#!/usr/bin/env bash
# Regenerates the schematic and runs every hardware check in the KiCad 9 image:
# generator up to date, ERC (0 errors and 0 warnings), pin map vs firmware/.repl,
# footprints and power nets, PCB pads vs schematic, PDF + netlist + BOM exports. From the repository root:
#   hardware/kicad/build.sh            # check only (fails if outputs are stale)
#   hardware/kicad/build.sh --update   # regenerate and rewrite the committed outputs
set -euo pipefail
IMAGE="${KICAD_IMAGE:-kicad/kicad:9.0}"
if [[ "${MOTORSENSE_IN_KICAD:-0}" != "1" ]]; then
    exec docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp -e MOTORSENSE_IN_KICAD=1 \
        -v "$PWD:/workspace" -w /workspace "$IMAGE" hardware/kicad/build.sh "$@"
fi

# Default global library tables, so ERC can compare symbols with their libraries.
mkdir -p "$HOME/.config/kicad/9.0"
cp /usr/share/kicad/template/sym-lib-table /usr/share/kicad/template/fp-lib-table "$HOME/.config/kicad/9.0/"

SCH=hardware/kicad/motorsense.kicad_sch
OUT=hardware/docs
TMP=$(mktemp -d)
cp "$SCH" "$TMP/committed.kicad_sch"
python3 hardware/kicad/gen_schematic.py >/dev/null
if [[ "${1:-}" != "--update" ]] && ! cmp -s "$SCH" "$TMP/committed.kicad_sch"; then
    echo "schematic is out of date: run hardware/kicad/build.sh --update"
    exit 1
fi

kicad-cli sch erc --severity-all --exit-code-violations --format report -o "$TMP/erc.rpt" "$SCH" >/dev/null 2>&1 \
    || { cat "$TMP/erc.rpt"; echo "ERC failed"; exit 1; }
grep -E "ERC messages" "$TMP/erc.rpt"

kicad-cli sch export netlist --format kicadsexpr -o "$TMP/motorsense.net" "$SCH" >/dev/null
python3 hardware/kicad/check_pinmap.py "$TMP/motorsense.net"

# Update PCB from Schematic: create the board file once; afterwards layout work in
# KiCad owns it (use KiCad's own "Update PCB from Schematic" after schematic edits).
PCB=hardware/kicad/motorsense.kicad_pcb
if [[ "${1:-}" == "--update" && ! -f "$PCB" ]]; then
    python3 hardware/kicad/update_pcb.py "$TMP/motorsense.net" "$PCB"
fi
python3 hardware/kicad/check_netlist.py "$TMP/motorsense.net" "$PCB"

if [[ "${1:-}" == "--update" ]]; then
    kicad-cli sch export pdf -o "$OUT/motorsense_schematic.pdf" "$SCH" >/dev/null
    kicad-cli sch export bom --fields "Reference,Value,Footprint,MPN,\${QUANTITY}" \
        --group-by "Value,Footprint,MPN" --sort-field Reference --exclude-dnp \
        -o "$OUT/bom.csv" "$SCH" >/dev/null
    cp "$TMP/erc.rpt" "$OUT/erc_report.txt"
    echo "updated $OUT/motorsense_schematic.pdf, bom.csv, erc_report.txt"
fi
rm -rf "$TMP"
