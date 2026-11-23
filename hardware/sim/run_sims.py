#!/usr/bin/env python3
"""Run the MotorSense SPICE simulations and write results (Decision 013).

Two steps, because ngspice lives in the KiCad image and numpy/matplotlib in the
project image (hardware/sim/run_sims.sh runs both):
    python3 hardware/sim/run_sims.py simulate   # ngspice runs -> build/sim/
    python3 hardware/sim/run_sims.py report     # metrics + plots -> hardware/docs/sim/
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "hardware" / "sim"
BUILD = ROOT / "build" / "sim"
DOCS = ROOT / "hardware" / "docs" / "sim"

# name: VIN (V), load before/after the step (A), step time (s), stop time (s)
BUCK_CASES = {
    "vin24_step": (24.0, 0.1, 0.5, 5e-3, 7e-3),
    "vin12": (12.0, 0.1, 0.1, 4e-3, 4.5e-3),
    "vin36": (36.0, 0.1, 0.1, 4e-3, 4.5e-3),
    "vin24_light": (24.0, 0.01, 0.01, 4e-3, 4.5e-3),
}
VOUT_IDEAL = 1.2 * (1 + 100 / 56.2)


def simulate() -> None:
    BUILD.mkdir(parents=True, exist_ok=True)
    template = (SIM / "buck_lm5164.cir.in").read_text(encoding="ascii")
    for name, (vin, load1, load2, tstep, tstop) in BUCK_CASES.items():
        deck = (
            template.replace("{VIN}", f"{vin:g}")
            .replace("{ILOAD1}", f"{load1:g}")
            .replace("{ILOAD2}", f"{load2:g}")
            .replace("{TSTEP}+1u", f"{tstep + 1e-6:.7g}")
            .replace("{TSTEP}", f"{tstep:.7g}")
            .replace("{TSTOP}", f"{tstop:.7g}")
            .replace("{RAW}", str(BUILD / f"buck_{name}.raw"))
        )
        path = BUILD / f"buck_{name}.cir"
        path.write_text(deck, encoding="ascii")
        result = subprocess.run(["ngspice", "-b", str(path)], capture_output=True, text=True)
        output = (result.stdout + result.stderr).lower()
        if (
            result.returncode != 0
            or "error" in output
            or "timestep too small" in output
            or "interrupted" in output
        ):
            print(result.stdout[-2000:], result.stderr[-2000:])
            raise SystemExit(f"ngspice failed for {name}")
        print(f"simulated buck {name}")
    result = subprocess.run(["ngspice", "-b", str(SIM / "aa_filter.cir")], cwd=BUILD,
                            capture_output=True, text=True)  # fmt: skip
    if result.returncode != 0:
        print(result.stdout[-2000:], result.stderr[-2000:])
        raise SystemExit("ngspice failed for the anti-alias filter")
    print("simulated anti-alias filter")


def read_raw(path: Path):
    import numpy as np

    data = path.read_bytes()
    marker = b"Binary:\n"
    header, binary = data.split(marker, 1)
    lines = header.decode("ascii").splitlines()
    variables = int(next(line for line in lines if line.startswith("No. Variables")).split(":")[1])
    points = int(next(line for line in lines if line.startswith("No. Points")).split(":")[1])
    start = lines.index("Variables:") + 1
    names = [lines[start + i].split()[1] for i in range(variables)]
    array = np.frombuffer(binary[: points * variables * 8], dtype="<f8").reshape(points, variables)
    return {name: array[:, i] for i, name in enumerate(names)}


def buck_metrics(name: str, waves) -> dict:
    import numpy as np

    vin, load1, load2, tstep, tstop = BUCK_CASES[name]
    t, vout, isw, vsw = waves["time"], waves["v(out)"], waves["i(v_il)"], waves["v(sw)"]
    steady = (t > tstep - 0.8e-3) & (t < tstep - 0.05e-3)
    rising = np.flatnonzero((vsw[:-1] < vin / 2) & (vsw[1:] >= vin / 2))
    edges = t[rising]
    edges = edges[(edges > tstep - 0.8e-3) & (edges < tstep - 0.05e-3)]
    metrics = {
        "vin_v": vin,
        "load_a": load1,
        "vout_mean_v": float(np.mean(vout[steady])),
        "vout_ripple_mv": float(1e3 * (vout[steady].max() - vout[steady].min())),
        "il_ripple_ma": float(1e3 * (isw[steady].max() - isw[steady].min())),
        "il_peak_ma": float(1e3 * isw[t < tstep].max()),
        "fsw_khz": float(1e-3 * (len(edges) - 1) / (edges[-1] - edges[0]))
        if len(edges) > 2
        else 0.0,
        "startup_overshoot_mv": float(1e3 * (vout[t < tstep].max() - np.mean(vout[steady]))),
    }
    if load2 != load1:
        after = t > tstep
        final = t > tstop - 0.5e-3
        settled_mean = float(np.mean(vout[final]))
        error = np.abs(vout - settled_mean)
        outside = np.flatnonzero(after & (error > 0.01 * settled_mean))
        metrics.update(
            {
                "step_load_a": load2,
                "step_undershoot_mv": float(1e3 * (np.mean(vout[steady]) - vout[after].min())),
                "step_settle_us": float(1e6 * (t[outside[-1]] - tstep)) if outside.size else 0.0,
                "vout_after_step_v": settled_mean,
            }
        )
    return metrics


def report() -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    DOCS.mkdir(parents=True, exist_ok=True)
    results = {"vout_ideal_v": VOUT_IDEAL, "buck": {}, "aa_filter": {}}
    for name in BUCK_CASES:
        waves = read_raw(BUILD / f"buck_{name}.raw")
        results["buck"][name] = buck_metrics(name, waves)
        if name == "vin24_step":
            t = waves["time"] * 1e3
            figure, axes = plt.subplots(3, 1, figsize=(9, 8), constrained_layout=True)
            axes[0].plot(t, waves["v(out)"], linewidth=0.8)
            axes[0].set_ylabel("VOUT (V)")
            axes[0].set_title("LM5164 3.3 V buck, VIN 24 V: soft start, then 0.1 -> 0.5 A at 5 ms")
            axes[1].plot(t, waves["i(v_il)"], linewidth=0.5)
            axes[1].set_ylabel("inductor current (A)")
            zoom = (t > 4.9) & (t < 4.92)
            axes[2].plot(t[zoom] * 1e3, waves["v(out)"][zoom] * 1e3, label="VOUT (mV)")
            ax2 = axes[2].twinx()
            ax2.plot(t[zoom] * 1e3, waves["v(sw)"][zoom], color="#999999", linewidth=0.6)
            ax2.set_ylabel("SW (V)")
            axes[2].set_ylabel("VOUT (mV)")
            axes[2].set_xlabel("time (us), steady state at 0.1 A")
            for axis in axes[:2]:
                axis.set_xlabel("time (ms)")
                axis.grid(alpha=0.3)
            figure.savefig(DOCS / "buck_vin24_step.png", dpi=90)
            plt.close(figure)

    measures = dict(
        line.split()[:2]
        for line in (BUILD / "aa_meas.txt").read_text().splitlines()
        if line.strip()
    )
    results["aa_filter"] = {key: float(value) for key, value in measures.items()}
    ac = np.loadtxt(BUILD / "aa_ac.txt")
    tran = np.loadtxt(BUILD / "aa_tran.txt")
    figure, axes = plt.subplots(2, 1, figsize=(9, 7), constrained_layout=True)
    axes[0].semilogx(ac[:, 0], ac[:, 1])
    for frequency, label in ((50, "50 Hz"), (2e3, "2 kHz"), (12e3, "fs/2 = 12 kHz")):
        axes[0].axvline(frequency, color="#999999", linestyle=":")
        axes[0].text(frequency, 1, label, rotation=90, fontsize=8, va="top")
    axes[0].set_ylim(-80, 5)
    axes[0].set_xlabel("frequency (Hz)")
    axes[0].set_ylabel("gain re. 66 mV/A (dB)")
    axes[0].set_title("Motor current front end: ACS725 CF 33 nF + RC 1 kOhm / 47 nF -> ADC")
    axes[0].grid(alpha=0.3, which="both")
    window = (tran[:, 0] > 0.010) & (tran[:, 0] < 0.030)
    axes[1].plot(tran[window, 0] * 1e3, tran[window, 1], label="ADC pin (PA0)")
    axes[1].plot(tran[window, 0] * 1e3, tran[window, 5], label="sensor amplifier", alpha=0.6)
    axes[1].set_xlabel("time (ms), 10 A 50 Hz motor current")
    axes[1].set_ylabel("V")
    axes[1].legend()
    axes[1].grid(alpha=0.3)
    figure.savefig(DOCS / "aa_filter.png", dpi=90)
    plt.close(figure)

    (DOCS / "results.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    {"simulate": simulate, "report": report}[sys.argv[1]]()
