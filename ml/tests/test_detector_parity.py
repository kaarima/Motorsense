"""Decision 004/009 parity gate: firmware detector (C, Q15 FFT) vs float64 reference.

Compiles firmware/app/detector.c and vibration.c with the host C compiler and the
pinned CMSIS-DSP sources (fetched by the firmware CMake configure into
build/_deps), feeds real CWRU replays through them, and compares every window's
features with motorsense_ml.mcu_detector. Skips when CWRU data or the CMSIS
sources are not present (for example in the ML-only CI job).
"""

from __future__ import annotations

import ctypes
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
from scipy.io import loadmat

from motorsense_ml import mcu_detector as mcu

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "ml" / "data"
DEPS = ROOT / "build" / "_deps"
FIRMWARE = ROOT / "firmware"
LIBRARY = ROOT / "build" / "host" / "libdetector_host.so"
SHAFT_HZ = float(np.float32(1797.0) / np.float32(60.0))  # firmware DETECTOR_SHAFT_RPM / 60
# Healthy (weak ratios) and fault recordings; 97 is 48 kHz, the others 12 kHz.
RECORDINGS = {97: 48_000, 100: 48_000, 105: 12_000, 118: 12_000, 130: 12_000, 209: 12_000}
WINDOWS_PER_RECORDING = 8
CMSIS_SOURCES = [
    "Source/TransformFunctions/arm_rfft_q15.c",
    "Source/TransformFunctions/arm_rfft_init_q15.c",
    "Source/TransformFunctions/arm_cfft_q15.c",
    "Source/TransformFunctions/arm_cfft_init_q15.c",
    "Source/TransformFunctions/arm_cfft_radix4_q15.c",
    "Source/TransformFunctions/arm_bitreversal2.c",
    "Source/TransformFunctions/arm_bitreversal.c",  # legacy radix-4 entry point, host only
    "Source/BasicMathFunctions/arm_shift_q15.c",
    "Source/CommonTables/arm_common_tables.c",
    "Source/CommonTables/arm_const_structs.c",
]


def build_library() -> ctypes.CDLL:
    dsp = DEPS / "cmsis_dsp-src"
    core = DEPS / "cmsis_core-src"
    compiler = shutil.which("cc") or shutil.which("gcc")
    if not dsp.is_dir() or not core.is_dir() or compiler is None:
        pytest.skip("CMSIS sources (run the firmware CMake configure) or a C compiler missing")
    sources = [
        ROOT / "ml/tests/host/detector_host.c",
        FIRMWARE / "app/detector.c",
        FIRMWARE / "app/vibration.c",
        *[dsp / source for source in CMSIS_SOURCES],
    ]
    inputs = sources + [FIRMWARE / "app/detector_baseline.h", Path(__file__)]
    newest = max(path.stat().st_mtime for path in inputs)
    if not LIBRARY.exists() or LIBRARY.stat().st_mtime < newest:
        LIBRARY.parent.mkdir(parents=True, exist_ok=True)
        command = [
            compiler, "-O2", "-shared", "-fPIC", "-ffp-contract=off", "-D__GNUC_PYTHON__",
            f"-I{FIRMWARE / 'include'}", f"-I{FIRMWARE / 'app'}",
            f"-I{dsp / 'Include'}", f"-I{dsp / 'PrivateInclude'}",
            f"-I{core / 'CMSIS/Core/Include'}",
            *map(str, sources), "-lm", "-o", str(LIBRARY),
        ]  # fmt: skip
        subprocess.run(command, check=True, capture_output=True, text=True)
    library = ctypes.CDLL(str(LIBRARY))
    library.detector_host_run.restype = ctypes.c_int
    library.detector_host_run.argtypes = [
        np.ctypeslib.ndpointer(np.int16, flags="C"),
        ctypes.c_int,
        ctypes.c_float,
        np.ctypeslib.ndpointer(np.float32, flags="C"),
        np.ctypeslib.ndpointer(np.float32, flags="C"),
        ctypes.c_int,
    ]
    return library


def run_firmware(library: ctypes.CDLL, counts: np.ndarray, windows: int) -> np.ndarray:
    features = np.zeros((windows, len(mcu.FEATURE_NAMES)), dtype=np.float32)
    scores = np.zeros(windows, dtype=np.float32)
    counts = np.ascontiguousarray(counts, dtype=np.int16)
    done = library.detector_host_run(counts, counts.size, SHAFT_HZ, features, scores, windows)
    return features[:done].astype(np.float64)


@pytest.fixture(scope="module")
def parity_rows():
    if not all((DATA / f"{file_id}.mat").exists() for file_id in RECORDINGS):
        pytest.skip("CWRU recordings not present in ml/data")
    library = build_library()
    rows = []
    for file_id, source_fs in RECORDINGS.items():
        signal = np.asarray(loadmat(DATA / f"{file_id}.mat")[f"X{file_id:03d}_DE_time"]).ravel()
        counts = mcu.sensor_counts(signal, source_fs)
        reference = mcu.stream_features(mcu.mcu_resample(counts), SHAFT_HZ).features
        firmware = run_firmware(library, counts, WINDOWS_PER_RECORDING)
        assert firmware.shape[0] == WINDOWS_PER_RECORDING
        rows.append((file_id, firmware, reference[:WINDOWS_PER_RECORDING]))
    return rows


def test_energy_ratios_meet_decision_004_gate(parity_rows):
    """|q15 - float64| <= max(1e-4, 5 % of float64) for each of the four ratios."""
    for file_id, firmware, reference in parity_rows:
        got, ref = firmware[:, 2:6], reference[:, 2:6]
        limit = np.maximum(1e-4, 0.05 * np.abs(ref))
        worst = np.max(np.abs(got - ref) / limit)
        assert worst <= 1.0, f"recording {file_id}: worst ratio error {worst:.2f} x tolerance"


def test_time_features_match_in_float32(parity_rows):
    for file_id, firmware, reference in parity_rows:
        relative = np.abs(firmware[:, :2] - reference[:, :2]) / np.abs(reference[:, :2])
        assert np.max(relative) < 1e-4, f"recording {file_id}: kurtosis/crest {relative.max()}"


def test_peak_neighbor_db_within_report_bound(parity_rows):
    """Decision 004 sets no dB tolerance. Decision 009 uses 2 dB: the worst errors
    (about 1.6 dB) occur where the fault peak is 16-26 dB below its neighbours and
    Q15 rounding dominates; the median error is 0.05-0.22 dB."""
    for file_id, firmware, reference in parity_rows:
        error = np.max(np.abs(firmware[:, 6:] - reference[:, 6:]))
        assert error < 2.0, f"recording {file_id}: peak/neighbor error {error:.2f} dB"


def stored_baseline() -> tuple[np.ndarray, np.ndarray, float]:
    text = (FIRMWARE / "app/detector_baseline.h").read_text(encoding="ascii")

    def floats(name: str) -> np.ndarray:
        body = re.search(rf"{name}\[DETECTOR_FEATURE_COUNT\] = \{{([^}}]*)\}}", text).group(1)
        return np.asarray([float(value.rstrip("F")) for value in body.split(",")])

    threshold = float(re.search(r"#define DETECTOR_THRESHOLD ([0-9.eE+-]+)F", text).group(1))
    return floats("detector_center"), floats("detector_scale"), threshold


def test_anomaly_decisions_match_float64(parity_rows):
    """Quantization must not change a single window's healthy/anomalous decision."""
    center, scale, threshold = stored_baseline()
    for file_id, firmware, reference in parity_rows:
        got = mcu.anomaly_score(firmware, center, scale)
        ref = mcu.anomaly_score(reference, center, scale)
        assert np.array_equal(got > threshold, ref > threshold), f"recording {file_id}"
        assert np.max(np.abs(got - ref) / ref) < 0.05, f"recording {file_id}: score error"
