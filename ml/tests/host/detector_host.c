/*
 * Host harness for the firmware detector (Decision 009 parity test).
 * Feeds int16 sensor counts through the firmware resampler (vibration.c) and
 * detector (detector.c), exactly as the DMA interrupt does, and returns the
 * features of every completed window. Built by ml/tests/test_detector_parity.py.
 */
#include "detector.h"
#include "vibration.h"

#include <stdint.h>
#include <string.h>

int detector_host_run(const int16_t *counts, int count, float shaft_hz, float *features,
                      float *scores, int max_windows)
{
    vibration_reset();
    detector_reset(shaft_hz);
    int windows = 0;
    for (int index = 0; index < count && windows < max_windows; ++index) {
        float sample;
        if (vibration_resample(counts[index], &sample) == 0U) {
            continue;
        }
        vibration_window_t unused;
        (void)vibration_accumulate(sample, &unused);
        if (detector_push(sample) != 0U) {
            detector_result_t result;
            detector_process(&result);
            memcpy(&features[windows * DETECTOR_FEATURE_COUNT], result.features,
                   sizeof(result.features));
            scores[windows] = result.score;
            ++windows;
        }
    }
    return windows;
}
