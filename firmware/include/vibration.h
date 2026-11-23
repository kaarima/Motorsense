#ifndef MOTORSENSE_VIBRATION_H
#define MOTORSENSE_VIBRATION_H

#include <stdint.h>

/* 0.5 s at the 12 kHz DSP rate (Decision 004). */
#define VIBRATION_WINDOW_SAMPLES 6000U

typedef struct {
    float rms_counts;
    uint32_t samples;
} vibration_window_t;

/* Streams 26.667 kHz sensor samples through the 9-tap anti-alias FIR and the
 * 9/20 phase accumulator (Decision 007). Returns 1 when a 6,000-sample window
 * completes and writes its result to *done; the filter state carries over. */
uint32_t vibration_push(int16_t x, vibration_window_t *done);

#endif
