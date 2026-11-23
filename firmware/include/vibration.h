#ifndef MOTORSENSE_VIBRATION_H
#define MOTORSENSE_VIBRATION_H

#include <stdint.h>

/* 0.5 s at the 12 kHz DSP rate (Decision 004). */
#define VIBRATION_WINDOW_SAMPLES 6000U

typedef struct {
    float rms_counts;
    uint32_t samples;
} vibration_window_t;

/* Clears the resampler and window state (start of a new stream). */
void vibration_reset(void);

/* Feeds one 26.667 kHz sensor sample through the 9-tap anti-alias FIR and the
 * 9/20 phase accumulator (Decision 007). Returns 1 and writes *out when a
 * 12 kHz output sample is due. */
uint32_t vibration_resample(int16_t x, float *out);

/* Accumulates 12 kHz samples into 6,000-sample windows. Returns 1 and writes
 * *done when a window completes. */
uint32_t vibration_accumulate(float sample, vibration_window_t *done);

#endif
