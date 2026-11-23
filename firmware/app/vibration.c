#include "vibration.h"

#define RATIO_UP 9U
#define RATIO_DOWN 20U
#define FIR_TAPS 9U

/* firwin(9, 0.45, window=("kaiser", 5.0)); same values as the Python reference. */
static const float resample_fir[FIR_TAPS] = {
    -0.0017117425F, -0.0217269554F, 0.0271047786F,  0.2720401644F,  0.4485875100F,
    0.2720401644F,  0.0271047786F,  -0.0217269554F, -0.0017117425F,
};

static float history[FIR_TAPS];
static uint32_t phase;
static float square_sum;
static uint32_t outputs;

void vibration_reset(void)
{
    for (uint32_t tap = 0U; tap < FIR_TAPS; ++tap) {
        history[tap] = 0.0F;
    }
    phase = 0U;
    square_sum = 0.0F;
    outputs = 0U;
}

uint32_t vibration_resample(int16_t x, float *out)
{
    for (uint32_t tap = FIR_TAPS - 1U; tap > 0U; --tap) {
        history[tap] = history[tap - 1U];
    }
    history[0] = (float)x;

    phase += RATIO_UP;
    if (phase < RATIO_DOWN) {
        return 0U;
    }
    phase -= RATIO_DOWN;

    float filtered = 0.0F;
    for (uint32_t tap = 0U; tap < FIR_TAPS; ++tap) {
        filtered += history[tap] * resample_fir[tap];
    }
    *out = filtered;
    return 1U;
}

uint32_t vibration_accumulate(float sample, vibration_window_t *done)
{
    square_sum += sample * sample;
    if (++outputs < VIBRATION_WINDOW_SAMPLES) {
        return 0U;
    }
    done->rms_counts = __builtin_sqrtf(square_sum / (float)outputs);
    done->samples = outputs;
    square_sum = 0.0F;
    outputs = 0U;
    return 1U;
}
