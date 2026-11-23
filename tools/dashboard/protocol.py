"""MotorSense CAN health protocol v1: decoder (docs/protocol.md, Decision 010).

Used by the dashboard, the Renode CAN test and the host round-trip test. A
window is sent as 24 classic CAN frames with 11-bit IDs; ``WindowAssembler``
collects them and yields one ``HealthWindow`` when the last spectrum frame of a
window arrives.
"""

from __future__ import annotations

import struct
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field

ID_STATUS = 0x181
ID_TOP_FEATURES = 0x182
ID_META = 0x183
ID_FEATURES_FIRST = 0x190
FEATURE_FRAMES = 5
ID_SPECTRUM_FIRST = 0x1A0
SPECTRUM_FRAMES = 16
SPECTRUM_BINS = 8 * SPECTRUM_FRAMES
SPECTRUM_MAX_HZ = 341 * 12_000 / 8_192  # last envelope bin used by the firmware

STATES = ("HEALTHY", "WARNING", "FAULT")
FLAG_ANOMALOUS = 0x01
FLAG_DETECTOR_OVERRUN = 0x02
FLAG_SAMPLES_DROPPED = 0x04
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


@dataclass
class Frame:
    timestamp: float
    can_id: int
    data: bytes


@dataclass
class HealthWindow:
    window: int
    state: str
    flags: int
    score: float
    threshold: float
    top_features: list[tuple[str, float]]  # (name, z-score), largest |z| first
    rms_counts: float
    dsp_cycles: int
    features: dict[str, float]
    spectrum_db: list[float]  # 0 dB = strongest bin, 0-500 Hz
    timestamp: float = 0.0
    spectrum_hz: list[float] = field(default_factory=list)


def parse_log_line(line: str) -> Frame | None:
    """Parse one line of the Renode FDCAN frame log: '<s> <hex id> <dlc> <hex data>'."""
    parts = line.split()
    if len(parts) < 3:
        return None
    data = bytes.fromhex(parts[3]) if len(parts) > 3 else b""
    if len(data) != int(parts[2]):
        raise ValueError(f"DLC does not match data length: {line!r}")
    return Frame(float(parts[0]), int(parts[1], 16), data)


def decode_status(data: bytes) -> tuple[str, int, float, int]:
    state, flags, score, window = struct.unpack("<BBHI", data)
    return STATES[state], flags, score / 100.0, window


def decode_top_features(data: bytes) -> tuple[list[tuple[str, float]], float]:
    top = []
    for rank in range(3):
        index = data[2 * rank]
        z = struct.unpack("<b", data[2 * rank + 1 : 2 * rank + 2])[0] / 10.0
        top.append((FEATURE_NAMES[index], z))
    threshold = struct.unpack("<H", data[6:8])[0] / 100.0
    return top, threshold


def decode_meta(data: bytes) -> tuple[float, int]:
    rms, cycles = struct.unpack("<II", data)
    return rms / 100.0, cycles


class WindowAssembler:
    """Collects the frames of one window and returns it once complete."""

    def __init__(self) -> None:
        self._frames: dict[int, Frame] = {}

    def push(self, frame: Frame) -> HealthWindow | None:
        if frame.can_id == ID_STATUS:
            self._frames = {}
        self._frames[frame.can_id] = frame
        last = ID_SPECTRUM_FIRST + SPECTRUM_FRAMES - 1
        if frame.can_id != last:
            return None
        needed = [ID_STATUS, ID_TOP_FEATURES, ID_META]
        needed += [ID_FEATURES_FIRST + i for i in range(FEATURE_FRAMES)]
        needed += [ID_SPECTRUM_FIRST + i for i in range(SPECTRUM_FRAMES)]
        if any(can_id not in self._frames for can_id in needed):
            self._frames = {}
            return None
        window = self._decode()
        self._frames = {}
        return window

    def _decode(self) -> HealthWindow:
        f = self._frames
        state, flags, score, index = decode_status(f[ID_STATUS].data)
        top, threshold = decode_top_features(f[ID_TOP_FEATURES].data)
        rms, cycles = decode_meta(f[ID_META].data)
        values: list[float] = []
        for i in range(FEATURE_FRAMES):
            values += struct.unpack("<ff", f[ID_FEATURES_FIRST + i].data)
        codes = b"".join(f[ID_SPECTRUM_FIRST + i].data for i in range(SPECTRUM_FRAMES))
        bin_hz = SPECTRUM_MAX_HZ / SPECTRUM_BINS
        return HealthWindow(
            window=index,
            state=state,
            flags=flags,
            score=score,
            threshold=threshold,
            top_features=top,
            rms_counts=rms,
            dsp_cycles=cycles,
            features=dict(zip(FEATURE_NAMES, values, strict=True)),
            spectrum_db=[-code / 2.0 for code in codes],
            timestamp=f[ID_STATUS].timestamp,
            spectrum_hz=[(i + 0.5) * bin_hz for i in range(SPECTRUM_BINS)],
        )


def windows_from_frames(frames: Iterable[Frame]) -> Iterator[HealthWindow]:
    assembler = WindowAssembler()
    for frame in frames:
        window = assembler.push(frame)
        if window is not None:
            yield window


def windows_from_log(path: str) -> list[HealthWindow]:
    with open(path, encoding="ascii") as handle:
        frames = [frame for line in handle if (frame := parse_log_line(line)) is not None]
    return list(windows_from_frames(frames))
