"""CAN health protocol v1: firmware encoder (C) round-trips through the Python decoder."""

from __future__ import annotations

import ctypes
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FIRMWARE = ROOT / "firmware"
LIBRARY = ROOT / "build" / "host" / "libhealth_frames.so"
SOURCE = FIRMWARE / "app" / "health_frames.c"
FEATURES = 10
BINS = 128
FRAMES = 24


class DetectorResult(ctypes.Structure):
    _fields_ = [
        ("features", ctypes.c_float * FEATURES),
        ("z", ctypes.c_float * FEATURES),
        ("score", ctypes.c_float),
        ("anomalous", ctypes.c_uint32),
        ("state", ctypes.c_int),
        ("window_index", ctypes.c_uint32),
    ]


class HealthMeta(ctypes.Structure):
    _fields_ = [("rms_counts", ctypes.c_float), ("dsp_cycles", ctypes.c_uint32),
                ("flags", ctypes.c_uint32)]  # fmt: skip


class CanFrame(ctypes.Structure):
    _fields_ = [("id", ctypes.c_uint16), ("length", ctypes.c_uint8), ("data", ctypes.c_uint8 * 8)]


def load_protocol():
    spec = importlib.util.spec_from_file_location("protocol", ROOT / "tools/dashboard/protocol.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["protocol"] = module  # dataclasses look the module up by name
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def encoder():
    compiler = shutil.which("cc") or shutil.which("gcc")
    if compiler is None:
        pytest.skip("no C compiler")
    newest = max(SOURCE.stat().st_mtime, (FIRMWARE / "include/health_frames.h").stat().st_mtime)
    if not LIBRARY.exists() or LIBRARY.stat().st_mtime < newest:
        LIBRARY.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                compiler,
                "-O2",
                "-shared",
                "-fPIC",
                f"-I{FIRMWARE / 'include'}",
                str(SOURCE),
                "-o",
                str(LIBRARY),
            ],  # fmt: skip
            check=True,
        )
    library = ctypes.CDLL(str(LIBRARY))
    library.health_frames_build.restype = ctypes.c_uint32
    return library


def test_window_round_trip(encoder):
    protocol = load_protocol()
    result = DetectorResult()
    for index in range(FEATURES):
        result.features[index] = 0.5 + index
        result.z[index] = [0.1, -3.2, 25.0, 0.0, 1.0, -0.4, 2.2, -7.75, 0.3, 0.2][index]
    result.score, result.anomalous, result.state, result.window_index = 13.349, 1, 2, 70000
    meta = HealthMeta(rms_counts=3606.56, dsp_cycles=2721700, flags=protocol.FLAG_SAMPLES_DROPPED)
    spectrum = (ctypes.c_uint8 * BINS)(*[(3 * i) % 256 for i in range(BINS)])
    frames = (CanFrame * FRAMES)()
    count = encoder.health_frames_build(
        ctypes.byref(result), ctypes.c_float(1.994), spectrum, ctypes.byref(meta), frames
    )
    assert count == FRAMES

    decoded = list(
        protocol.windows_from_frames(
            protocol.Frame(0.0, frame.id, bytes(frame.data[: frame.length])) for frame in frames
        )
    )
    assert len(decoded) == 1
    window = decoded[0]
    assert (window.window, window.state, window.score) == (70000, "FAULT", 13.35)
    assert window.flags == protocol.FLAG_ANOMALOUS | protocol.FLAG_SAMPLES_DROPPED
    assert window.threshold == 1.99
    # Largest |z| first; +25.0 saturates at the int8 limit of 12.7.
    assert window.top_features == [
        ("bpfi_energy_ratio", 12.7),
        ("bpfo_peak_neighbor_db", -7.8),
        ("crest_factor", -3.2),
    ]
    assert window.rms_counts == 3606.56 and window.dsp_cycles == 2721700
    assert window.features["kurtosis"] == 0.5 and window.features["ftf_peak_neighbor_db"] == 9.5
    assert window.spectrum_db[:3] == [0.0, -1.5, -3.0]
    assert len(window.spectrum_hz) == BINS


def test_incomplete_window_is_dropped():
    protocol = load_protocol()
    assembler = protocol.WindowAssembler()
    assert assembler.push(protocol.Frame(0.0, protocol.ID_STATUS, bytes(8))) is None
    last = protocol.ID_SPECTRUM_FIRST + protocol.SPECTRUM_FRAMES - 1
    assert assembler.push(protocol.Frame(0.0, last, bytes(8))) is None
