#!/usr/bin/env python3
"""Generate an IIS3DWB-rate CWRU replay plus the references the Renode tests check.

Outputs (all ignored by git):
- <binary>:    int16 X/Y/Z words at 26.667 kHz, read by renode/models/IIS3DWB.cs;
- <reference>: RMS of the first 12 kHz window, in counts (VIBRATION line);
- <metadata>:  JSON with rates, the resampler FIR and, per window, the 10
               features of the float64 MCU reference (Decision 009).

12 kHz sources (fault recordings) and 48 kHz sources (normal 97-100) are both
accepted. Examples, from the repository root:
    python tools/generate_iis3dwb_playback.py ml/data/105.mat
    python tools/generate_iis3dwb_playback.py ml/data/97.mat --name 097
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.io import loadmat

from motorsense_ml import mcu_detector as mcu

SENSOR_RATE_NUMERATOR = 80_000
SENSOR_RATE_DENOMINATOR = 3
NORMAL_RECORDINGS_48K = (97, 98, 99, 100)
# Firmware configuration: DETECTOR_SHAFT_RPM / 60, evaluated in float32 as on the MCU.
FIRMWARE_SHAFT_HZ = float(np.float32(1797.0) / np.float32(60.0))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mat_file", type=Path)
    parser.add_argument("--name", help="write build/replay_<name>.{bin,rms.txt,json}")
    parser.add_argument("--binary", type=Path, default=Path("build/cwru_iis3dwb.bin"))
    parser.add_argument("--reference", type=Path, default=Path("build/cwru_iis3dwb_rms.txt"))
    parser.add_argument("--metadata", type=Path, default=Path("build/cwru_iis3dwb.json"))
    args = parser.parse_args()
    if args.name:
        stem = Path("build") / f"replay_{args.name}"
        args.binary = stem.with_suffix(".bin")
        args.reference = Path(f"{stem}_rms.txt")
        args.metadata = stem.with_suffix(".json")

    file_id = int(args.mat_file.stem)
    channel = f"X{file_id:03d}_DE_time"
    source_fs = 48_000 if file_id in NORMAL_RECORDINGS_48K else 12_000
    source = np.asarray(loadmat(args.mat_file)[channel], dtype=np.float64).reshape(-1)

    x = mcu.sensor_counts(source, source_fs)
    stream = mcu.mcu_resample(x)
    if stream.size < mcu.WINDOW_SAMPLES:
        raise ValueError(f"Need {mcu.WINDOW_SAMPLES} output samples; got {stream.size}")
    rms = float(np.sqrt(np.mean(np.square(stream[: mcu.WINDOW_SAMPLES]))))
    windows = mcu.stream_features(stream, FIRMWARE_SHAFT_HZ)

    xyz = np.zeros((x.size, 3), dtype="<i2")
    xyz[:, 0] = x
    args.binary.parent.mkdir(parents=True, exist_ok=True)
    xyz.tofile(args.binary)
    args.reference.write_text(f"{rms:.2f}\n", encoding="ascii")
    args.metadata.write_text(
        json.dumps(
            {
                "channel": channel,
                "source_rate_hz": source_fs,
                "sensor_rate_hz": SENSOR_RATE_NUMERATOR / SENSOR_RATE_DENOMINATOR,
                "resample_ratio": "20/9 to sensor, 9/20 on MCU",
                "sensor_samples": int(xyz.shape[0]),
                "window_samples": mcu.WINDOW_SAMPLES,
                "window_rms_counts": rms,
                "fir_coefficients": mcu.resampler_coefficients().tolist(),
                "shaft_hz": FIRMWARE_SHAFT_HZ,
                "feature_names": list(mcu.FEATURE_NAMES),
                "window_features": windows.features.tolist(),
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {xyz.shape[0]} sensor samples to {args.binary}")
    print(f"12 kHz Python reference RMS: {rms:.2f} counts ({mcu.WINDOW_SAMPLES} samples)")
    print(f"{len(windows.features)} windows of MCU-reference features in {args.metadata}")


if __name__ == "__main__":
    main()
