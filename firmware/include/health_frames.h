#ifndef MOTORSENSE_HEALTH_FRAMES_H
#define MOTORSENSE_HEALTH_FRAMES_H

#include "detector.h"
#include "fdcan.h"

#include <stdint.h>

/* CAN health protocol v1 (docs/protocol.md). Classic CAN, 11-bit IDs, 8 bytes. */
#define HEALTH_ID_STATUS 0x181U
#define HEALTH_ID_TOP_FEATURES 0x182U
#define HEALTH_ID_META 0x183U
#define HEALTH_ID_FEATURES_FIRST 0x190U /* 0x190-0x194: two float32 features each */
#define HEALTH_ID_SPECTRUM_FIRST 0x1A0U /* 0x1A0-0x1AF: eight spectrum bins each */
#define HEALTH_SPECTRUM_BINS 128U
#define HEALTH_FRAMES_PER_WINDOW (3U + DETECTOR_FEATURE_COUNT / 2U + HEALTH_SPECTRUM_BINS / 8U)

#define HEALTH_FLAG_ANOMALOUS 0x01U        /* this window's score > threshold */
#define HEALTH_FLAG_DETECTOR_OVERRUN 0x02U /* a window was skipped since the last report */
#define HEALTH_FLAG_SAMPLES_DROPPED 0x04U  /* acquisition lost samples in this window */

typedef struct {
    float rms_counts;
    uint32_t dsp_cycles;
    uint32_t flags;
} health_meta_t;

/* Encodes one window into HEALTH_FRAMES_PER_WINDOW frames. */
uint32_t health_frames_build(const detector_result_t *result, float threshold,
                             const uint8_t spectrum[HEALTH_SPECTRUM_BINS],
                             const health_meta_t *meta, can_frame_t *frames);

#endif
