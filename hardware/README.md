# MotorSense hardware

Schematic (KiCad 9) and SPICE simulations for the STM32G474 motor condition
sensor. PCB layout has not started (see "Next steps" in
`docs/decisions/013-hardware-schematic-and-simulation.md`).

| Path | What |
|---|---|
| `kicad/gen_schematic.py` | The circuit as data (parts, values, MPNs, pin-to-net maps); generates `motorsense.kicad_sch` |
| `kicad/motorsense.kicad_sch` | Generated schematic, opens in KiCad 9 |
| `kicad/check_pinmap.py` | Checks the MCU pin map against the netlist, the firmware and the Renode `.repl` |
| `kicad/build.sh` | Regenerate + ERC + pin-map check + PDF/BOM export, in the `kicad/kicad:9.0` image |
| `docs/motorsense_schematic.pdf` | Schematic PDF |
| `docs/bom.csv` | Bill of materials grouped by value/footprint/MPN |
| `docs/erc_report.txt` | Last ERC report (0 errors, 0 warnings) |
| `docs/pinmap.md` | MCU pin assignment and where the firmware uses each pin |
| `docs/design_review.md` | **Every design choice to review before layout** |
| `sim/buck_lm5164.cir.in`, `sim/aa_filter.cir` | SPICE decks (ngspice 39) |
| `sim/run_sims.sh` | Runs the simulations, writes `docs/sim/results.json` and plots |

```sh
hardware/kicad/build.sh            # check: schematic up to date, ERC clean, pin map
hardware/kicad/build.sh --update   # after editing gen_schematic.py: regenerate and re-export
hardware/sim/run_sims.sh           # SPICE: buck (4 cases) and current front end
```

Edit the circuit in `gen_schematic.py`, not in the KiCad editor: the generator
overwrites the schematic, and `build.sh` fails if the two disagree. Once layout
starts, the schematic can be taken over in KiCad and the generator retired.
