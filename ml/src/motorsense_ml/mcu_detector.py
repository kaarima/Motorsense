"""Float64 reference of the on-MCU anomaly detector (Decision 009).

This mirrors the firmware algorithm step by step, so the C/Q15 port can be checked
against it sample for sample, and it is the model used to calibrate the baseline
that the firmware stores. It differs from the Phase 1 reference in
``motorsense_ml.features`` only where a streaming MCU must differ:

- causal bandpass (``sosfilt``) instead of zero-phase ``sosfiltfilt``;
- 63-tap FIR Hilbert transformer instead of the FFT ``hilbert``;
- 8,192-point zero-padded spectrum (1.465 Hz bins) instead of 6,000 points (2 Hz);
- windows cut from one continuous stream, with filter state carried between them.

Input is the 12 kHz stream the firmware sees: CWRU data resampled to the IIS3DWB
rate, quantised to int16 counts, then the 9-tap FIR and 9/20 phase accumulator.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import gcd

import numpy as np
from scipy.signal import butter, firwin, resample_poly, sosfilt

FS_HZ = 12_000
SENSOR_RATE_UP = 20  # 12 kHz -> 26.667 kHz is 20/9
SENSOR_RATE_DOWN = 9
SENSOR_FULL_SCALE_COUNTS = 24_000.0
WINDOW_SAMPLES = 6_000
FFT_POINTS = 8_192
CARRIER_BAND_HZ = (2_500.0, 3_500.0)
BANDPASS_ORDER = 4
HILBERT_TAPS = 63
HILBERT_KAISER_BETA = 8.0
BAND_HALF_WIDTH_HZ = 2.0
HARMONICS = 3
TOTAL_BAND_HZ = 500.0
NEIGHBOR_OFFSET_HZ = 6.0
FAULT_ORDERS = {"bpfi": 5.4152, "bpfo": 3.5848, "bsf": 4.7135, "ftf": 0.39828}
FEATURE_NAMES = (
    "kurtosis",
    "crest_factor",
    "bpfi_energy_ratio",
    "bpfo_energy_ratio",
    "bsf_energy_ratio",
    "ftf_energy_ratio",
    "bpfi_peak_neighbor_db",
    "bpfo_peak_neighbor_db",
    "bsf_peak_neighbor_db",
    "ftf_peak_neighbor_db",
)
RESAMPLER_TAPS = 9


def resampler_coefficients() -> np.ndarray:
    """9-tap anti-alias FIR of the 26.667 kHz -> 12 kHz resampler (Decision 007)."""
    return firwin(RESAMPLER_TAPS, 0.45, window=("kaiser", 5.0))


def bandpass_sos() -> np.ndarray:
    """4th-order Butterworth 2.5-3.5 kHz bandpass: four biquad sections."""
    return butter(BANDPASS_ORDER, CARRIER_BAND_HZ, btype="bandpass", fs=FS_HZ, output="sos")


def hilbert_coefficients() -> np.ndarray:
    """63-tap Kaiser-windowed ideal Hilbert transformer.

    The carrier band is centred on fs/4, so a half-band design fits: every
    even-offset tap is exactly zero and only 32 taps need multiplies.
    """
    half = HILBERT_TAPS // 2
    offsets = np.arange(-half, half + 1)
    ideal = np.zeros(HILBERT_TAPS)
    odd = offsets % 2 != 0
    ideal[odd] = 2.0 / (np.pi * offsets[odd])
    return ideal * np.kaiser(HILBERT_TAPS, HILBERT_KAISER_BETA)


def hann_window() -> np.ndarray:
    """Symmetric Hann window, as ``np.hanning`` in the Phase 1 reference."""
    return np.hanning(WINDOW_SAMPLES)


def sensor_counts(signal: np.ndarray, source_fs: int) -> np.ndarray:
    """CWRU drive-end signal -> int16 IIS3DWB counts at 26.667 kHz (peak 24,000)."""
    samples = np.asarray(signal, dtype=float).reshape(-1)
    if source_fs != FS_HZ:
        divisor = gcd(source_fs, FS_HZ)
        samples = resample_poly(samples, FS_HZ // divisor, source_fs // divisor)
    stream = resample_poly(samples, SENSOR_RATE_UP, SENSOR_RATE_DOWN)
    scale = SENSOR_FULL_SCALE_COUNTS / max(float(np.max(np.abs(stream))), np.finfo(float).eps)
    return np.clip(np.rint(stream * scale), -32768, 32767).astype(np.int16)


def mcu_resample(counts: np.ndarray) -> np.ndarray:
    """Firmware resampler: causal 9-tap FIR, keep one output each time phase >= 20."""
    filtered = np.convolve(counts.astype(float), resampler_coefficients())[: counts.size]
    phase = np.cumsum(np.full(counts.size, 9)) % 20
    # vibration_push emits when (phase_before + 9) >= 20, i.e. when the running
    # phase wrapped; phase_after = (k + 1) * 9 mod 20 is then < 9.
    emitted = phase < 9
    return filtered[emitted]


def envelope_stream(stream: np.ndarray) -> np.ndarray:
    """Causal bandpass, then |analytic signal| with the FIR Hilbert transformer.

    Sample i of the result is the envelope of bandpassed sample i - 31 (the FIR
    group delay), which is what the firmware stores when it receives sample i.
    """
    bandpassed = sosfilt(bandpass_sos(), np.asarray(stream, dtype=float))
    quadrature = np.convolve(bandpassed, hilbert_coefficients())[: bandpassed.size]
    delay = HILBERT_TAPS // 2
    in_phase = np.concatenate([np.zeros(delay), bandpassed[:-delay]])
    return np.sqrt(in_phase**2 + quadrature**2)


def time_features(window: np.ndarray) -> tuple[float, float]:
    """Pearson kurtosis and crest factor (peak / RMS) of one raw window."""
    x = np.asarray(window, dtype=float)
    centered = x - x.mean()
    variance = np.mean(centered**2)
    kurt = float(np.mean(centered**4) / variance**2) if variance > 0 else 0.0
    rms = float(np.sqrt(np.mean(x**2)))
    crest = float(np.max(np.abs(x)) / rms) if rms > 0 else 0.0
    return kurt, crest


def envelope_spectrum(envelope_window: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Frequencies and magnitudes of the Hann-windowed, zero-padded envelope."""
    env = np.asarray(envelope_window, dtype=float)
    window = hann_window()
    spectrum = np.fft.rfft((env - env.mean()) * window, n=FFT_POINTS)
    magnitude = np.abs(spectrum) * 2.0 / window.sum()
    return np.fft.rfftfreq(FFT_POINTS, d=1.0 / FS_HZ), magnitude


def band_bins(center_hz: float) -> np.ndarray:
    """Bin indices k with |k * fs / N - center| <= 2 Hz (same rule as the firmware)."""
    resolution = FS_HZ / FFT_POINTS
    low = int(np.ceil((center_hz - BAND_HALF_WIDTH_HZ) / resolution))
    high = int(np.floor((center_hz + BAND_HALF_WIDTH_HZ) / resolution))
    return np.arange(max(low, 1), high + 1)


def spectral_features(frequencies: np.ndarray, magnitude: np.ndarray, shaft_hz: float) -> list:
    """Four fault-order energy ratios, then four peak-to-neighbor ratios in dB."""
    tiny = np.finfo(float).tiny
    total_mask = (frequencies > 0) & (frequencies <= TOTAL_BAND_HZ)
    total_energy = max(float(np.sum(magnitude[total_mask] ** 2)), tiny)
    ratios, peaks = [], []
    for order in FAULT_ORDERS.values():
        fault_hz = order * shaft_hz
        harmonic_bins = np.unique(
            np.concatenate([band_bins(fault_hz * h) for h in range(1, HARMONICS + 1)])
        )
        ratios.append(float(np.sum(magnitude[harmonic_bins] ** 2) / total_energy))
        target = magnitude[band_bins(fault_hz)]
        neighbor_bins = np.unique(
            np.concatenate(
                [
                    band_bins(fault_hz - NEIGHBOR_OFFSET_HZ),
                    band_bins(fault_hz + NEIGHBOR_OFFSET_HZ),
                ]
            )
        )
        peak = float(np.max(target, initial=0.0))
        neighbor = float(np.mean(magnitude[neighbor_bins])) if neighbor_bins.size else 0.0
        peaks.append(20.0 * np.log10((peak + tiny) / (neighbor + tiny)))
    return ratios + peaks


@dataclass
class StreamWindows:
    """Per-window features computed from one continuous 12 kHz stream."""

    features: np.ndarray  # (windows, 10)
    raw: np.ndarray  # (windows, 6000) raw 12 kHz samples
    envelope: np.ndarray  # (windows, 6000) envelope samples


def stream_features(stream: np.ndarray, shaft_hz: float) -> StreamWindows:
    """Cut a 12 kHz stream into consecutive windows and compute the 10 features."""
    samples = np.asarray(stream, dtype=float)
    count = samples.size // WINDOW_SAMPLES
    env = envelope_stream(samples)
    raw_windows = samples[: count * WINDOW_SAMPLES].reshape(count, WINDOW_SAMPLES)
    env_windows = env[: count * WINDOW_SAMPLES].reshape(count, WINDOW_SAMPLES)
    rows = []
    for raw, envelope in zip(raw_windows, env_windows, strict=True):
        frequencies, magnitude = envelope_spectrum(envelope)
        rows.append([*time_features(raw), *spectral_features(frequencies, magnitude, shaft_hz)])
    return StreamWindows(np.asarray(rows), raw_windows, env_windows)


def anomaly_score(features: np.ndarray, center: np.ndarray, scale: np.ndarray) -> np.ndarray:
    """Robust standardized RMS distance, as HealthyBaselineDetector.decision_function."""
    standardized = (np.atleast_2d(features) - center) / scale
    return np.sqrt(np.mean(standardized**2, axis=1))
