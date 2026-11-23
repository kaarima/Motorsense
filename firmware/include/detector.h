#ifndef MOTORSENSE_DETECTOR_H
#define MOTORSENSE_DETECTOR_H

#include <stdint.h>

/* On-MCU anomaly detector (Decisions 004 and 009).
 *
 * detector_push() runs per 12 kHz sample in the acquisition interrupt: time
 * moments, bandpass, FIR Hilbert envelope. At each 6,000-sample window it
 * freezes the window into the Q15 FFT input. detector_process() runs in the
 * main loop: 8,192-point Q15 real FFT, the 10 features and the anomaly score. */

#define DETECTOR_FEATURE_COUNT 10U
#define DETECTOR_WINDOW_SAMPLES 6000U
#define DETECTOR_FFT_POINTS 8192U

typedef enum {
    DETECTOR_HEALTHY = 0,
    DETECTOR_WARNING = 1,
    DETECTOR_FAULT = 2,
} detector_state_t;

typedef struct {
    float features[DETECTOR_FEATURE_COUNT]; /* order: see detector_baseline.h */
    float z[DETECTOR_FEATURE_COUNT];        /* (feature - median) / scale */
    float score;
    uint32_t anomalous; /* score > threshold for this window */
    detector_state_t state;
    uint32_t window_index; /* 0 = first window after reset */
} detector_result_t;

/* Clears all state and sets the shaft frequency used for the fault orders. */
void detector_reset(float shaft_hz);

/* Feeds one 12 kHz sample. Returns 1 when a window was frozen for processing. */
uint32_t detector_push(float sample);

/* 1 if a frozen window is waiting for detector_process(). */
uint32_t detector_pending(void);

/* Windows that completed while the previous one was still waiting (skipped). */
uint32_t detector_overruns(void);

/* Computes features, score and state for the pending window. */
void detector_process(detector_result_t *result);

/* Envelope spectrum of the last processed window, 0-500 Hz in `bins` bins:
 * each value is -2 x (dB below the strongest bin), clamped to 0..255
 * (0 = strongest, 255 = 127.5 dB or more below). */
void detector_spectrum(uint8_t *out, uint32_t bins);

/* Score with explicit baseline values, for host tests. */
float detector_score(const float features[DETECTOR_FEATURE_COUNT],
                     const float center[DETECTOR_FEATURE_COUNT],
                     const float scale[DETECTOR_FEATURE_COUNT]);

#endif
