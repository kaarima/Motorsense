"""Robot Framework keywords for the on-target detector parity test (Decision 009)."""

import json
import struct

FEATURE_COUNT = 10


def _features_from_line(line: str) -> tuple[int, list[float]]:
    parts = line.split()
    window = int(parts[1].split("=")[1])
    values = [struct.unpack("<f", struct.pack("<I", int(word, 16)))[0] for word in parts[2:]]
    if len(values) != FEATURE_COUNT:
        raise AssertionError(f"expected {FEATURE_COUNT} features, got {len(values)}: {line}")
    return window, values


def features_should_match_reference(line: str, metadata_path: str) -> str:
    """Check one FEATURES line against the float64 MCU reference.

    Gate (Decision 004): each energy ratio within max(1e-4, 5 %). Report bounds
    (Decision 009): kurtosis/crest within 1e-4 relative, dB features within 2 dB.
    Returns a one-line summary of the worst errors for the test log.
    """
    with open(metadata_path, encoding="utf-8") as handle:
        reference_rows = json.load(handle)["window_features"]
    window, got = _features_from_line(line)
    ref = reference_rows[window]
    ratio_worst = 0.0
    for index in range(2, 6):
        limit = max(1e-4, 0.05 * abs(ref[index]))
        ratio_worst = max(ratio_worst, abs(got[index] - ref[index]) / limit)
    time_worst = max(abs(got[i] - ref[i]) / abs(ref[i]) for i in range(2))
    db_worst = max(abs(got[i] - ref[i]) for i in range(6, 10))
    summary = (
        f"window {window}: ratio error {ratio_worst:.3f} x tolerance, "
        f"time rel {time_worst:.2e}, dB {db_worst:.3f}"
    )
    if ratio_worst > 1.0 or time_worst > 1e-4 or db_worst > 2.0:
        raise AssertionError("parity failed: " + summary)
    return summary
