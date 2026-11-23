/*
 * On-MCU anomaly detector (Decision 009). Mirrors motorsense_ml.mcu_detector.
 *
 * Interrupt side, per 12 kHz sample (detector_push):
 *   - running mean / M2 / M3 / M4 (Terriberry's update) and max |x|, float32,
 *     for kurtosis and crest factor;
 *   - 4 biquad sections (DF2T, float32): 2.5-3.5 kHz bandpass;
 *   - 63-tap FIR Hilbert transformer (16 distinct nonzero taps), float32;
 *   - envelope = sqrt(I^2 + Q^2), stored in a float window in CCM SRAM.
 * At the end of a window (still in the interrupt): subtract the mean, apply the
 * Hann window, scale to Q15 full scale, zero-pad to 8,192 and hand over.
 *
 * Main-loop side (detector_process): arm_rfft_q15 (8,192 points), magnitudes of
 * bins up to 500 Hz in float32, the 8 spectral features, the score and state.
 */
#include "detector.h"

#include "arm_math.h"
#include "detector_baseline.h"
#include "detector_tables.h"

#include <float.h>
#include <math.h>
#include <stddef.h>
#include <string.h>

#if defined(__arm__)
#define CCM_BSS __attribute__((section(".ccm_bss")))
#else
#define CCM_BSS
#endif

#define FS_HZ 12000.0
#define BIN_HZ (FS_HZ / (double)DETECTOR_FFT_POINTS)
#define BAND_HALF_WIDTH_HZ 2.0
#define NEIGHBOR_OFFSET_HZ 6.0
#define TOTAL_BAND_HZ 500.0
#define HARMONICS 3U
#define ORDER_COUNT 4U
#define MAX_BIN 342U /* floor(500 Hz / 1.465 Hz) = 341, plus one */
#define MASK_WORDS ((MAX_BIN + 31U) / 32U)
#define HILBERT_LENGTH (2U * DETECTOR_HILBERT_DELAY + 1U)
#define STATE_HISTORY 5U
#define Q15_TARGET 32700.0F

static const double fault_orders[ORDER_COUNT] = {5.4152, 3.5848, 4.7135, 0.39828};

typedef struct {
    uint32_t harmonic[MASK_WORDS]; /* first three harmonic bands */
    uint32_t neighbor[MASK_WORDS]; /* bands at fundamental +- 6 Hz */
    uint16_t target_low;           /* fundamental band */
    uint16_t target_high;
} order_bins_t;

/* Interrupt-side state. */
static float mean;
static float m2;
static float m3;
static float m4;
static float peak_abs;
static uint32_t count;
static float biquad_state[DETECTOR_BANDPASS_SECTIONS][2];
static float hilbert_history[HILBERT_LENGTH];
static uint32_t hilbert_head;
static float envelope_sum;
static CCM_BSS float envelope_window[DETECTOR_WINDOW_SAMPLES];

/* Handed from the interrupt to the main loop. */
static q15_t fft_input[DETECTOR_FFT_POINTS];
static q15_t fft_output[2U * DETECTOR_FFT_POINTS];
static float pending_kurtosis;
static float pending_crest;
static volatile uint32_t window_pending;
static volatile uint32_t window_overruns;

/* Main-loop state. */
static arm_rfft_instance_q15 rfft;
static order_bins_t order_bins[ORDER_COUNT];
static uint32_t total_high;
static float magnitude[MAX_BIN];
static float score_history[STATE_HISTORY];
static uint32_t windows_done;

static void mask_set_band(uint32_t *mask, double center_hz)
{
    long low = (long)ceil((center_hz - BAND_HALF_WIDTH_HZ) / BIN_HZ);
    long high = (long)floor((center_hz + BAND_HALF_WIDTH_HZ) / BIN_HZ);
    if (low < 1) {
        low = 1;
    }
    for (long bin = low; bin <= high && bin < (long)MAX_BIN; ++bin) {
        mask[bin / 32] |= 1UL << (bin % 32);
    }
}

void detector_reset(float shaft_hz)
{
    mean = m2 = m3 = m4 = peak_abs = 0.0F;
    count = 0U;
    memset(biquad_state, 0, sizeof(biquad_state));
    memset(hilbert_history, 0, sizeof(hilbert_history));
    hilbert_head = 0U;
    envelope_sum = 0.0F;
    window_pending = 0U;
    window_overruns = 0U;
    windows_done = 0U;
    memset(score_history, 0, sizeof(score_history));

    (void)arm_rfft_init_8192_q15(&rfft, 0U, 1U);

    /* Bin rule identical to mcu_detector.band_bins, evaluated in double. */
    total_high = (uint32_t)floor(TOTAL_BAND_HZ / BIN_HZ);
    memset(order_bins, 0, sizeof(order_bins));
    for (uint32_t order = 0U; order < ORDER_COUNT; ++order) {
        const double fault_hz = fault_orders[order] * (double)shaft_hz;
        order_bins_t *bins = &order_bins[order];
        for (uint32_t harmonic = 1U; harmonic <= HARMONICS; ++harmonic) {
            mask_set_band(bins->harmonic, fault_hz * (double)harmonic);
        }
        mask_set_band(bins->neighbor, fault_hz - NEIGHBOR_OFFSET_HZ);
        mask_set_band(bins->neighbor, fault_hz + NEIGHBOR_OFFSET_HZ);
        long low = (long)ceil((fault_hz - BAND_HALF_WIDTH_HZ) / BIN_HZ);
        bins->target_low = (uint16_t)(low < 1 ? 1 : low);
        bins->target_high = (uint16_t)floor((fault_hz + BAND_HALF_WIDTH_HZ) / BIN_HZ);
    }
}

static float bandpass(float x)
{
    for (uint32_t section = 0U; section < DETECTOR_BANDPASS_SECTIONS; ++section) {
        const float *c = detector_bandpass[section];
        float *z = biquad_state[section];
        const float y = c[0] * x + z[0];
        z[0] = c[1] * x - c[3] * y + z[1];
        z[1] = c[2] * x - c[4] * y;
        x = y;
    }
    return x;
}

static float envelope(float bandpassed)
{
    hilbert_history[hilbert_head] = bandpassed;
    /* history[(head - k) mod L] is the sample k steps ago; the FIR output at
     * the newest sample uses h[k - 31] for k = 0..62, i.e. odd offsets only. */
    float quadrature = 0.0F;
    for (uint32_t tap = 0U; tap < DETECTOR_HILBERT_ODD_TAPS; ++tap) {
        const uint32_t offset = 2U * tap + 1U; /* +1, +3, ... */
        const uint32_t newer =
            (hilbert_head + HILBERT_LENGTH - (DETECTOR_HILBERT_DELAY - offset)) % HILBERT_LENGTH;
        const uint32_t older =
            (hilbert_head + HILBERT_LENGTH - (DETECTOR_HILBERT_DELAY + offset)) % HILBERT_LENGTH;
        /* h[-offset] = -h[+offset]: newer samples pair with negative offsets. */
        quadrature += detector_hilbert_odd[tap] * (hilbert_history[older] - hilbert_history[newer]);
    }
    const float in_phase =
        hilbert_history[(hilbert_head + HILBERT_LENGTH - DETECTOR_HILBERT_DELAY) % HILBERT_LENGTH];
    hilbert_head = (hilbert_head + 1U) % HILBERT_LENGTH;
    return sqrtf(in_phase * in_phase + quadrature * quadrature);
}

static void freeze_window(void)
{
    const float n = (float)count;
    pending_kurtosis = m2 > 0.0F ? n * m4 / (m2 * m2) : 0.0F;
    const float mean_square = m2 / n + mean * mean;
    pending_crest = mean_square > 0.0F ? peak_abs / sqrtf(mean_square) : 0.0F;

    const float envelope_mean = envelope_sum / n;
    float largest = 0.0F;
    for (uint32_t index = 0U; index < DETECTOR_WINDOW_SAMPLES; ++index) {
        const uint32_t mirror =
            index < DETECTOR_HANN_HALF ? index : DETECTOR_WINDOW_SAMPLES - 1U - index;
        const float value = (envelope_window[index] - envelope_mean) * detector_hann_half[mirror];
        envelope_window[index] = value;
        const float magnitude_value = fabsf(value);
        if (magnitude_value > largest) {
            largest = magnitude_value;
        }
    }
    /* Block floating point: the scale cancels in every ratio and dB feature. */
    const float gain = largest > 0.0F ? Q15_TARGET / largest : 0.0F;
    for (uint32_t index = 0U; index < DETECTOR_WINDOW_SAMPLES; ++index) {
        fft_input[index] = (q15_t)lrintf(envelope_window[index] * gain);
    }
    memset(&fft_input[DETECTOR_WINDOW_SAMPLES], 0,
           (DETECTOR_FFT_POINTS - DETECTOR_WINDOW_SAMPLES) * sizeof(q15_t));
    window_pending = 1U;
}

uint32_t detector_push(float sample)
{
    /* Terriberry's online central moments (n = count after this sample). */
    const float n1 = (float)count;
    ++count;
    const float n = (float)count;
    const float delta = sample - mean;
    const float delta_n = delta / n;
    const float delta_n2 = delta_n * delta_n;
    const float term1 = delta * delta_n * n1;
    mean += delta_n;
    m4 += term1 * delta_n2 * (n * n - 3.0F * n + 3.0F) + 6.0F * delta_n2 * m2 - 4.0F * delta_n * m3;
    m3 += term1 * delta_n * (n - 2.0F) - 3.0F * delta_n * m2;
    m2 += term1;
    const float magnitude_value = fabsf(sample);
    if (magnitude_value > peak_abs) {
        peak_abs = magnitude_value;
    }

    const float env = envelope(bandpass(sample));
    envelope_window[count - 1U] = env;
    envelope_sum += env;

    if (count < DETECTOR_WINDOW_SAMPLES) {
        return 0U;
    }
    uint32_t frozen = 0U;
    if (window_pending != 0U) {
        ++window_overruns; /* main loop still busy: drop this window */
    } else {
        freeze_window();
        frozen = 1U;
    }
    mean = m2 = m3 = m4 = peak_abs = 0.0F;
    count = 0U;
    envelope_sum = 0.0F;
    return frozen;
}

uint32_t detector_pending(void)
{
    return window_pending;
}

uint32_t detector_overruns(void)
{
    return window_overruns;
}

static uint32_t mask_has(const uint32_t *mask, uint32_t bin)
{
    return (mask[bin / 32U] >> (bin % 32U)) & 1UL;
}

float detector_score(const float features[DETECTOR_FEATURE_COUNT],
                     const float center[DETECTOR_FEATURE_COUNT],
                     const float scale[DETECTOR_FEATURE_COUNT])
{
    float sum = 0.0F;
    for (uint32_t index = 0U; index < DETECTOR_FEATURE_COUNT; ++index) {
        const float z = (features[index] - center[index]) / scale[index];
        sum += z * z;
    }
    return sqrtf(sum / (float)DETECTOR_FEATURE_COUNT);
}

static float median_of(const float *values, uint32_t length)
{
    float sorted[STATE_HISTORY];
    memcpy(sorted, values, length * sizeof(float));
    for (uint32_t i = 1U; i < length; ++i) {
        const float key = sorted[i];
        uint32_t j = i;
        while (j > 0U && sorted[j - 1U] > key) {
            sorted[j] = sorted[j - 1U];
            --j;
        }
        sorted[j] = key;
    }
    return (length % 2U) != 0U ? sorted[length / 2U]
                               : 0.5F * (sorted[length / 2U - 1U] + sorted[length / 2U]);
}

void detector_process(detector_result_t *result)
{
    arm_rfft_q15(&rfft, fft_input, fft_output);

    /* Squared magnitudes in float32; the Q15 output scale (2^-13) cancels. */
    float total_energy = 0.0F;
    for (uint32_t bin = 1U; bin < MAX_BIN; ++bin) {
        const float re = (float)fft_output[2U * bin];
        const float im = (float)fft_output[2U * bin + 1U];
        const float energy = re * re + im * im;
        magnitude[bin] = energy;
        if (bin <= total_high) {
            total_energy += energy;
        }
    }
    if (total_energy < FLT_MIN) {
        total_energy = FLT_MIN;
    }

    float *features = result->features;
    features[0] = pending_kurtosis;
    features[1] = pending_crest;
    for (uint32_t order = 0U; order < ORDER_COUNT; ++order) {
        const order_bins_t *bins = &order_bins[order];
        float fault_energy = 0.0F;
        float neighbor_sum = 0.0F;
        uint32_t neighbor_count = 0U;
        for (uint32_t bin = 1U; bin < MAX_BIN; ++bin) {
            if (mask_has(bins->harmonic, bin) != 0U) {
                fault_energy += magnitude[bin];
            }
            if (mask_has(bins->neighbor, bin) != 0U) {
                neighbor_sum += sqrtf(magnitude[bin]);
                ++neighbor_count;
            }
        }
        float target_peak = 0.0F;
        for (uint32_t bin = bins->target_low; bin <= bins->target_high; ++bin) {
            const float value = sqrtf(magnitude[bin]);
            if (value > target_peak) {
                target_peak = value;
            }
        }
        const float neighbor_mean =
            neighbor_count != 0U ? neighbor_sum / (float)neighbor_count : 0.0F;
        features[2U + order] = fault_energy / total_energy;
        features[6U + order] = 20.0F * log10f((target_peak + FLT_MIN) / (neighbor_mean + FLT_MIN));
    }

    for (uint32_t index = 0U; index < DETECTOR_FEATURE_COUNT; ++index) {
        result->z[index] = (features[index] - detector_center[index]) / detector_scale[index];
    }
    result->score = detector_score(features, detector_center, detector_scale);
    result->anomalous = result->score > DETECTOR_THRESHOLD ? 1U : 0U;

    /* State: FAULT when the median of the last five scores exceeds the
     * threshold, WARNING when only this window does, otherwise HEALTHY. */
    score_history[windows_done % STATE_HISTORY] = result->score;
    const uint32_t history = windows_done + 1U < STATE_HISTORY ? windows_done + 1U : STATE_HISTORY;
    const float median_score = median_of(score_history, history);
    if (median_score > DETECTOR_THRESHOLD) {
        result->state = DETECTOR_FAULT;
    } else if (result->anomalous != 0U) {
        result->state = DETECTOR_WARNING;
    } else {
        result->state = DETECTOR_HEALTHY;
    }
    result->window_index = windows_done++;
    window_pending = 0U;
}

void detector_spectrum(uint8_t *out, uint32_t bins)
{
    /* magnitude[] holds squared magnitudes of bins 1..total_high. */
    float strongest = FLT_MIN;
    for (uint32_t bin = 1U; bin <= total_high; ++bin) {
        if (magnitude[bin] > strongest) {
            strongest = magnitude[bin];
        }
    }
    for (uint32_t out_bin = 0U; out_bin < bins; ++out_bin) {
        const uint32_t first = 1U + (out_bin * total_high) / bins;
        uint32_t last = (out_bin + 1U) * total_high / bins;
        if (last < first) {
            last = first;
        }
        float peak = 0.0F;
        for (uint32_t bin = first; bin <= last; ++bin) {
            if (magnitude[bin] > peak) {
                peak = magnitude[bin];
            }
        }
        const float below_db = -10.0F * log10f((peak + FLT_MIN) / strongest);
        const float code = 2.0F * below_db + 0.5F;
        out[out_bin] = code >= 255.0F ? 255U : (code <= 0.0F ? 0U : (uint8_t)code);
    }
}
