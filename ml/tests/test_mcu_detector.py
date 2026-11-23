"""Unit tests for the float64 MCU detector reference (no CWRU data needed)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
from scipy.signal import freqz

from motorsense_ml import mcu_detector as mcu

ROOT = Path(__file__).resolve().parents[2]


def test_hilbert_is_half_band_and_flat_in_carrier_band():
    taps = mcu.hilbert_coefficients()
    half = mcu.HILBERT_TAPS // 2
    even_offsets = taps[half::2]
    assert np.all(even_offsets == 0.0)
    np.testing.assert_allclose(taps, -taps[::-1])
    frequencies, response = freqz(taps, worN=8192, fs=mcu.FS_HZ)
    band = (frequencies >= 2_400) & (frequencies <= 3_600)
    np.testing.assert_allclose(np.abs(response[band]), 1.0, atol=1e-4)


def test_resampler_keeps_nine_of_every_twenty_samples():
    counts = np.arange(20 * 50, dtype=np.int16)
    assert mcu.mcu_resample(counts).size == 9 * 50


def test_band_bins_follow_the_two_hertz_rule():
    bins = mcu.band_bins(100.0)
    resolution = mcu.FS_HZ / mcu.FFT_POINTS
    assert np.all(np.abs(bins * resolution - 100.0) <= mcu.BAND_HALF_WIDTH_HZ)
    assert not np.any(np.abs((bins[[0, -1]] + [-1, 1]) * resolution - 100.0) <= 2.0)


def test_modulated_carrier_shows_its_fault_order():
    shaft_hz = 29.95
    bpfi_hz = mcu.FAULT_ORDERS["bpfi"] * shaft_hz
    t = np.arange(4 * mcu.WINDOW_SAMPLES) / mcu.FS_HZ
    rng = np.random.default_rng(0)
    carrier = np.sin(2 * np.pi * 3_000 * t) * (1 + 0.8 * np.cos(2 * np.pi * bpfi_hz * t))
    stream = 1_000 * carrier + 50 * rng.standard_normal(t.size)
    features = mcu.stream_features(stream, shaft_hz).features[-1]
    ratios = dict(zip(mcu.FEATURE_NAMES, features, strict=True))
    assert ratios["bpfi_energy_ratio"] > 0.5
    assert ratios["bpfi_energy_ratio"] > 10 * ratios["bpfo_energy_ratio"]
    assert ratios["bpfi_peak_neighbor_db"] > 20


def test_generated_tables_header_is_up_to_date():
    spec = importlib.util.spec_from_file_location(
        "gen_detector_tables", ROOT / "tools" / "gen_detector_tables.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    committed = (ROOT / "firmware" / "app" / "detector_tables.h").read_text(encoding="ascii")
    assert module.render() == committed, "run python tools/gen_detector_tables.py"
