/* CAN health protocol v1 encoder (docs/protocol.md, Decision 010). */
#include "health_frames.h"

#include <string.h>

static void put_u16(uint8_t *out, uint32_t value)
{
    out[0] = (uint8_t)(value & 0xFFU);
    out[1] = (uint8_t)((value >> 8) & 0xFFU);
}

static void put_u32(uint8_t *out, uint32_t value)
{
    put_u16(out, value & 0xFFFFU);
    put_u16(&out[2], value >> 16);
}

/* Non-negative value * 100, rounded, saturated to 0..65535. */
static uint32_t centi_u16(float value)
{
    const float scaled = value * 100.0F + 0.5F;
    if (!(scaled > 0.0F)) {
        return 0U;
    }
    return scaled >= 65535.0F ? 65535U : (uint32_t)scaled;
}

/* z * 10, rounded half away from zero, saturated to -127..127. */
static uint8_t deci_i8(float z)
{
    float scaled = z * 10.0F;
    scaled = scaled >= 0.0F ? scaled + 0.5F : scaled - 0.5F;
    if (scaled > 127.0F) {
        scaled = 127.0F;
    }
    if (scaled < -127.0F) {
        scaled = -127.0F;
    }
    return (uint8_t)(int8_t)scaled;
}

static float absolute(float value)
{
    return value < 0.0F ? -value : value;
}

uint32_t health_frames_build(const detector_result_t *result, float threshold,
                             const uint8_t spectrum[HEALTH_SPECTRUM_BINS],
                             const health_meta_t *meta, can_frame_t *frames)
{
    uint32_t count = 0U;
    can_frame_t *frame = &frames[count++];
    frame->id = HEALTH_ID_STATUS;
    frame->length = 8U;
    frame->data[0] = (uint8_t)result->state;
    frame->data[1] =
        (uint8_t)(meta->flags | (result->anomalous != 0U ? HEALTH_FLAG_ANOMALOUS : 0U));
    put_u16(&frame->data[2], centi_u16(result->score));
    put_u32(&frame->data[4], result->window_index);

    /* Three features with the largest |z|, ties broken by the lower index. */
    uint8_t top[3] = {0U, 0U, 0U};
    uint32_t used = 0U;
    for (uint32_t rank = 0U; rank < 3U; ++rank) {
        uint32_t best = 0U;
        float best_z = -1.0F;
        for (uint32_t index = 0U; index < DETECTOR_FEATURE_COUNT; ++index) {
            const float z = absolute(result->z[index]);
            if ((used & (1UL << index)) == 0U && z > best_z) {
                best = index;
                best_z = z;
            }
        }
        used |= 1UL << best;
        top[rank] = (uint8_t)best;
    }
    frame = &frames[count++];
    frame->id = HEALTH_ID_TOP_FEATURES;
    frame->length = 8U;
    for (uint32_t rank = 0U; rank < 3U; ++rank) {
        frame->data[2U * rank] = top[rank];
        frame->data[2U * rank + 1U] = deci_i8(result->z[top[rank]]);
    }
    put_u16(&frame->data[6], centi_u16(threshold));

    frame = &frames[count++];
    frame->id = HEALTH_ID_META;
    frame->length = 8U;
    /* RMS <= 32,768 counts, so RMS * 100 always fits in 32 bits. */
    const float rms = meta->rms_counts > 0.0F ? meta->rms_counts : 0.0F;
    put_u32(&frame->data[0], (uint32_t)(rms * 100.0F + 0.5F));
    put_u32(&frame->data[4], meta->dsp_cycles);

    for (uint32_t pair = 0U; pair < DETECTOR_FEATURE_COUNT / 2U; ++pair) {
        frame = &frames[count++];
        frame->id = (uint16_t)(HEALTH_ID_FEATURES_FIRST + pair);
        frame->length = 8U;
        memcpy(&frame->data[0], &result->features[2U * pair], 4U);
        memcpy(&frame->data[4], &result->features[2U * pair + 1U], 4U);
    }

    for (uint32_t block = 0U; block < HEALTH_SPECTRUM_BINS / 8U; ++block) {
        frame = &frames[count++];
        frame->id = (uint16_t)(HEALTH_ID_SPECTRUM_FIRST + block);
        frame->length = 8U;
        memcpy(frame->data, &spectrum[8U * block], 8U);
    }
    return count;
}
