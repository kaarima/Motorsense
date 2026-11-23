#!/usr/bin/env python3
"""MotorSense PC viewer: live health state, envelope spectrum and features.

Reads the CAN health frames (protocol v1, docs/protocol.md) that the Renode
FDCAN model writes to its frame log, and shows one window per update:

- state banner and anomaly-score history against the alarm threshold;
- z-score of each of the 10 features against the stored healthy baseline;
- the 0-500 Hz envelope spectrum with the bearing fault orders marked.

Usage (repository root):
    python tools/dashboard/dashboard.py --log build/demo_can.log --follow   # live window
    python tools/dashboard/dashboard.py --log build/demo_can.log --gif build/demo.gif
    python tools/dashboard/dashboard.py --log build/demo_can.log --png build/dashboard.png

Needs only numpy and matplotlib; tools/demo.sh runs the whole demo.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import matplotlib

if "--follow" not in sys.argv:
    matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.animation import FuncAnimation, PillowWriter  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protocol  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
BASELINE_HEADER = ROOT / "firmware" / "app" / "detector_baseline.h"
FAULT_ORDERS = {"BPFI": 5.4152, "BPFO": 3.5848, "BSF": 4.7135, "FTF": 0.39828}
ORDER_COLORS = {"BPFI": "#d62728", "BPFO": "#1f77b4", "BSF": "#2ca02c", "FTF": "#9467bd"}
STATE_COLORS = {"HEALTHY": "#2ca02c", "WARNING": "#ff7f0e", "FAULT": "#d62728"}
SHORT_NAMES = (
    "kurtosis",
    "crest",
    "BPFI ratio",
    "BPFO ratio",
    "BSF ratio",
    "FTF ratio",
    "BPFI dB",
    "BPFO dB",
    "BSF dB",
    "FTF dB",
)


@dataclass
class Baseline:
    center: np.ndarray
    scale: np.ndarray
    threshold: float
    shaft_hz: float


def load_baseline(header: Path = BASELINE_HEADER) -> Baseline:
    """Read the medians, scales, threshold and shaft speed the firmware uses."""
    text = header.read_text(encoding="ascii")

    def array(name: str) -> np.ndarray:
        body = re.search(rf"{name}\[DETECTOR_FEATURE_COUNT\] = \{{([^}}]*)\}}", text).group(1)
        return np.asarray([float(value.strip().rstrip("F")) for value in body.split(",")])

    def scalar(name: str) -> float:
        return float(re.search(rf"#define {name} ([0-9.eE+-]+)F", text).group(1))

    return Baseline(
        array("detector_center"),
        array("detector_scale"),
        scalar("DETECTOR_THRESHOLD"),
        scalar("DETECTOR_SHAFT_RPM") / 60.0,
    )


class Dashboard:
    def __init__(self, baseline: Baseline) -> None:
        self.baseline = baseline
        self.history: list[protocol.HealthWindow] = []
        self.figure = plt.figure(figsize=(11, 7.2), constrained_layout=True)
        grid = self.figure.add_gridspec(2, 2, height_ratios=[1, 1.1])
        self.status_axis = self.figure.add_subplot(grid[0, 0])
        self.feature_axis = self.figure.add_subplot(grid[0, 1])
        self.spectrum_axis = self.figure.add_subplot(grid[1, :])
        self.figure.suptitle("MotorSense: STM32G474 in Renode, CAN health frames", fontsize=13)

    def add(self, window: protocol.HealthWindow) -> None:
        self.history.append(window)
        self.draw()

    def draw(self) -> None:
        if not self.history:
            return
        window = self.history[-1]
        self._draw_status(window)
        self._draw_features(window)
        self._draw_spectrum(window)

    def _draw_status(self, window: protocol.HealthWindow) -> None:
        axis = self.status_axis
        axis.clear()
        indices = [w.window for w in self.history]
        scores = [max(w.score, 0.01) for w in self.history]
        colors = [STATE_COLORS[w.state] for w in self.history]
        axis.plot(indices, scores, color="#555555", linewidth=1)
        axis.scatter(indices, scores, c=colors, s=28, zorder=3)
        axis.axhline(window.threshold, color="black", linestyle="--", linewidth=1)
        axis.text(indices[0], window.threshold * 1.15, f"threshold {window.threshold:.2f}",
                  fontsize=8)  # fmt: skip
        axis.set_yscale("log")
        axis.set_ylim(0.3, max(100.0, max(scores) * 2))
        axis.set_xlabel("window (0.5 s each)")
        axis.set_ylabel("anomaly score")
        axis.set_title(
            f"{window.state}   window {window.window}   score {window.score:.2f}",
            color=STATE_COLORS[window.state],
            fontsize=14,
            fontweight="bold",
        )
        flags = []
        if window.flags & protocol.FLAG_SAMPLES_DROPPED:
            flags.append("samples dropped")
        if window.flags & protocol.FLAG_DETECTOR_OVERRUN:
            flags.append("window skipped")
        info = f"RMS {window.rms_counts:.0f} counts | DSP {window.dsp_cycles / 1e6:.2f} M cycles"
        if flags:
            info += " | " + ", ".join(flags)
        axis.text(0.01, 0.02, info, transform=axis.transAxes, fontsize=8)

    def _draw_features(self, window: protocol.HealthWindow) -> None:
        axis = self.feature_axis
        axis.clear()
        values = np.asarray([window.features[name] for name in protocol.FEATURE_NAMES])
        z = (values - self.baseline.center) / self.baseline.scale
        shown = np.clip(z, -30, 30)
        colors = ["#d62728" if abs(value) > 3 else "#7f7f7f" for value in z]
        positions = np.arange(len(z))
        axis.barh(positions, shown, color=colors)
        labels = [f"{name}  {raw:.3g}" for name, raw in zip(SHORT_NAMES, values, strict=True)]
        axis.set_yticks(positions, labels, fontsize=8)
        axis.invert_yaxis()
        axis.axvline(0, color="black", linewidth=0.8)
        for limit in (-3, 3):
            axis.axvline(limit, color="#bbbbbb", linestyle=":", linewidth=1)
        axis.set_xlim(-30, 30)
        axis.set_xlabel("z = (feature - healthy median) / scale  (clipped at +-30)")
        axis.set_title("features (value) vs this motor's healthy baseline", fontsize=10)
        for position, value in enumerate(z):
            if abs(value) > 30:
                axis.text(np.sign(value) * 26, position, f"{value:+.0f}", va="center",
                          ha="center", fontsize=7, color="white")  # fmt: skip

    def _draw_spectrum(self, window: protocol.HealthWindow) -> None:
        axis = self.spectrum_axis
        axis.clear()
        axis.plot(window.spectrum_hz, window.spectrum_db, color="#333333", linewidth=1.2)
        for name, order in FAULT_ORDERS.items():
            for harmonic in (1, 2, 3):
                frequency = order * self.baseline.shaft_hz * harmonic
                if frequency <= protocol.SPECTRUM_MAX_HZ:
                    axis.axvline(frequency, color=ORDER_COLORS[name], alpha=0.8 / harmonic,
                                 linewidth=1.2, label=name if harmonic == 1 else None)  # fmt: skip
        axis.set_xlim(0, protocol.SPECTRUM_MAX_HZ)
        axis.set_ylim(-60, 3)
        axis.set_xlabel("envelope frequency (Hz)   [2.5-3.5 kHz band, 8,192-point Q15 FFT]")
        axis.set_ylabel("dB below strongest bin")
        axis.set_title(
            f"envelope spectrum; fault orders at shaft {self.baseline.shaft_hz:.2f} Hz "
            "(fundamental and 2 harmonics)",
            fontsize=10,
        )
        axis.legend(loc="upper right", fontsize=8, ncols=4)


def follow(path: Path, dashboard: Dashboard) -> None:
    """Redraw whenever new complete windows appear in a growing log file."""
    assembler = protocol.WindowAssembler()
    state = {"offset": 0, "partial": ""}

    def poll(_frame_number: int) -> None:
        if not path.exists():
            return
        with path.open(encoding="ascii") as handle:
            handle.seek(state["offset"])
            chunk = handle.read()
            state["offset"] = handle.tell()
        text = state["partial"] + chunk
        lines = text.split("\n")
        state["partial"] = lines.pop()
        for line in lines:
            frame = protocol.parse_log_line(line)
            if frame is None:
                continue
            window = assembler.push(frame)
            if window is not None:
                dashboard.add(window)

    animation = FuncAnimation(dashboard.figure, poll, interval=300, cache_frame_data=False)
    dashboard.figure._motorsense_animation = animation  # keep a reference
    plt.show()


def render_gif(
    windows: list[protocol.HealthWindow], dashboard: Dashboard, path: Path, dpi: int = 80
) -> None:
    writer = PillowWriter(fps=2)
    with writer.saving(dashboard.figure, str(path), dpi=dpi):
        for window in windows:
            dashboard.add(window)
            writer.grab_frame()


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--log", type=Path, default=ROOT / "build" / "demo_can.log")
    parser.add_argument("--baseline", type=Path, default=BASELINE_HEADER)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--follow", action="store_true", help="live window, tail the log")
    mode.add_argument("--gif", type=Path, help="render every window into an animated GIF")
    mode.add_argument("--png", type=Path, help="render the last window to a PNG")
    parser.add_argument("--dpi", type=int, default=80, help="resolution of GIF/PNG output")
    args = parser.parse_args()

    dashboard = Dashboard(load_baseline(args.baseline))
    if args.follow:
        follow(args.log, dashboard)
        return
    windows = protocol.windows_from_log(str(args.log))
    if not windows:
        raise SystemExit(f"no complete windows in {args.log}")
    if args.gif:
        render_gif(windows, dashboard, args.gif, args.dpi)
        print(f"wrote {args.gif} ({len(windows)} windows)")
    else:
        for window in windows:
            dashboard.history.append(window)
        dashboard.draw()
        output = args.png or ROOT / "build" / "dashboard.png"
        dashboard.figure.savefig(output, dpi=args.dpi)
        print(f"wrote {output} ({len(windows)} windows)")


if __name__ == "__main__":
    main()
