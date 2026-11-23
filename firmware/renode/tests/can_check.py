"""Robot Framework keywords: CAN health frames vs the UART HEALTH lines (Decision 010)."""

import importlib.util
import re
import sys
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "protocol", Path(__file__).resolve().parents[3] / "tools" / "dashboard" / "protocol.py"
)
protocol = importlib.util.module_from_spec(_spec)
sys.modules["protocol"] = protocol  # dataclasses look the module up by name
_spec.loader.exec_module(protocol)

_HEALTH = re.compile(
    r"HEALTH window=(\d+) state=(\w+) score=([0-9.]+) threshold=([0-9.]+) dsp_cycles=(\d+)"
)


def health_frames_should_match_uart(log_path: str, health_line: str) -> str:
    """The CAN window with the same index must carry the UART line's values."""
    match = _HEALTH.search(health_line)
    if match is None:
        raise AssertionError(f"not a HEALTH line: {health_line}")
    index, state, score, threshold, cycles = match.groups()
    windows = {window.window: window for window in protocol.windows_from_log(log_path)}
    if int(index) not in windows:
        raise AssertionError(f"no complete CAN window {index}; have {sorted(windows)}")
    window = windows[int(index)]
    expected = (state, round(float(score), 2), round(float(threshold), 2), int(cycles))
    got = (window.state, window.score, window.threshold, window.dsp_cycles)
    if got[0] != expected[0] or abs(got[1] - expected[1]) > 0.011 or got[2:] != expected[2:]:
        raise AssertionError(f"window {index}: CAN {got} != UART {expected}")
    return f"window {index}: {window.state} score {window.score} top {window.top_features}"
