"""PC viewer: decodes a frame log written per docs/protocol.md and renders it."""

from __future__ import annotations

import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def window_frames(window: int, state: int, score: float) -> list[tuple[int, bytes]]:
    """Encode one window by hand from the protocol table (independent of the C encoder)."""
    frames = [
        (0x181, struct.pack("<BBHI", state, 1 if state else 0, round(score * 100), window)),
        (0x182, bytes([2, 120, 0, 50, 7, 0xC7]) + struct.pack("<H", 199)),
        (0x183, struct.pack("<II", 360656, 2721700)),
    ]
    features = [3.0, 4.0, 0.5, 0.03, 0.02, 0.04, 20.0, -10.0, 2.0, 3.0]
    frames += [(0x190 + k, struct.pack("<ff", *features[2 * k : 2 * k + 2])) for k in range(5)]
    spectrum = bytes((7 * i) % 120 for i in range(128))
    frames += [(0x1A0 + k, spectrum[8 * k : 8 * k + 8]) for k in range(16)]
    return frames


def test_dashboard_renders_a_frame_log(tmp_path):
    log = tmp_path / "can.log"
    lines = []
    for window, (state, score) in enumerate([(0, 0.9), (1, 4.2), (2, 13.35)]):
        for can_id, data in window_frames(window, state, score):
            lines.append(f"{0.5 * window:.6f} {can_id:03X} {len(data)} {data.hex().upper()}")
    log.write_text("\n".join(lines) + "\n", encoding="ascii")
    png = tmp_path / "dashboard.png"
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools/dashboard/dashboard.py"),
            "--log",
            str(log),
            "--png",
            str(png),
        ],  # fmt: skip
        capture_output=True,
        text=True,
        check=True,
    )
    assert "3 windows" in result.stdout
    assert png.stat().st_size > 10_000

    sys.path.insert(0, str(ROOT / "tools/dashboard"))
    import protocol

    windows = protocol.windows_from_log(str(log))
    assert [w.state for w in windows] == ["HEALTHY", "WARNING", "FAULT"]
    assert windows[2].score == 13.35 and windows[2].top_features[0] == ("bpfi_energy_ratio", 12.0)
