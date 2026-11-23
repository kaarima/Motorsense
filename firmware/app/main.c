#include "acquisition.h"
#if MOTORSENSE_DETECTOR
#include "detector.h"
#include "detector_baseline.h"
#include "fdcan.h"
#include "health_frames.h"
#endif
#include "clock.h"
#include "uart.h"

#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "fw_version.h"

#define RCC_AHB2ENR (*(volatile uint32_t *)0x4002104CUL)
#define GPIOA_MODER (*(volatile uint32_t *)0x48000000UL)
#define GPIOA_BSRR (*(volatile uint32_t *)0x48000018UL)
#define SYST_CSR (*(volatile uint32_t *)0xE000E010UL)
#define SYST_RVR (*(volatile uint32_t *)0xE000E014UL)
#define SYST_CVR (*(volatile uint32_t *)0xE000E018UL)

#define LED_PIN 5U
#define SYSTICK_RELOAD (MOTORSENSE_SYSCLK_HZ / 1000UL - 1UL)

static volatile uint32_t tick_ms;
static uint32_t led_is_on;

/* 1 ms tick; the LED heartbeat toggles every 500 ms independently of acquisition. */
void SysTick_Handler(void)
{
    ++tick_ms;
    if ((tick_ms % 500U) == 0U) {
        led_is_on ^= 1U;
        GPIOA_BSRR = led_is_on != 0U ? (1UL << LED_PIN) : (1UL << (LED_PIN + 16U));
    }
}

static void systick_init(void)
{
    SYST_CSR = 0U;
    SYST_RVR = SYSTICK_RELOAD;
    SYST_CVR = 0U;
    SYST_CSR = 0x7U;
}

static void gpio_init(void)
{
    RCC_AHB2ENR |= 1UL;
    (void)RCC_AHB2ENR;
    GPIOA_MODER = (GPIOA_MODER & ~(3UL << (LED_PIN * 2U))) | (1UL << (LED_PIN * 2U));
    GPIOA_BSRR = 1UL << (LED_PIN + 16U);
}

static void halt(void)
{
    for (;;) {
        __asm volatile("wfi");
    }
}

extern uint32_t _stack_limit;
#define STACK_PAINT 0xA5A5A5A5UL

/* Paints the unused stack so stack_high_water() can find the deepest use. */
static void stack_paint(void)
{
    /* Stop 64 bytes below the current frame so live data is not touched. */
    const uintptr_t stop = (uintptr_t)__builtin_frame_address(0) - 64U;
    for (uint32_t *word = &_stack_limit; (uintptr_t)word < stop; ++word) {
        *word = STACK_PAINT;
    }
}

static __attribute__((unused)) uint32_t stack_high_water(void)
{
    const uint32_t *word = &_stack_limit;
    while (*word == STACK_PAINT) {
        ++word;
    }
    extern uint32_t _stack_top;
    return (uint32_t)((uintptr_t)&_stack_top - (uintptr_t)word);
}

static volatile uint32_t report_ready;
static vibration_window_t report_window;

/* Called for every 12 kHz sample (from the DMA interrupt in the DMA build). */
void acquisition_on_sample(float sample)
{
    vibration_window_t window;
    if (vibration_accumulate(sample, &window) != 0U) {
        report_window = window;
        report_ready = 1U;
    }
#if MOTORSENSE_DETECTOR
    (void)detector_push(sample);
#endif
}

#if MOTORSENSE_DETECTOR
#define DEMCR (*(volatile uint32_t *)0xE000EDFCUL)
#define DWT_CTRL (*(volatile uint32_t *)0xE0001000UL)
#define DWT_CYCCNT (*(volatile uint32_t *)0xE0001004UL)
#define DEMCR_TRCENA (1UL << 24)
#define DWT_CTRL_CYCCNTENA (1UL << 0)

static void dwt_init(void)
{
    DEMCR |= DEMCR_TRCENA;
    DWT_CYCCNT = 0U;
    DWT_CTRL |= DWT_CTRL_CYCCNTENA;
}

/* Signed fixed-point print: newlib-nano printf has no %f. */
static void print_fixed(float value, uint32_t decimals)
{
    uint32_t scale = 1U;
    for (uint32_t i = 0U; i < decimals; ++i) {
        scale *= 10U;
    }
    const char *sign = value < 0.0F ? "-" : "";
    const float magnitude = value < 0.0F ? -value : value;
    const uint32_t scaled = (uint32_t)(magnitude * (float)scale + 0.5F);
    (void)printf("%s%lu.%0*lu", sign, (unsigned long)(scaled / scale), (int)decimals,
                 (unsigned long)(scaled % scale));
}

static uint32_t can_frames_failed;

/* Sends the window's CAN health frames (protocol v1, docs/protocol.md). */
static void send_health_frames(const detector_result_t *result, uint32_t cycles, float rms,
                               uint32_t flags)
{
    uint8_t spectrum[HEALTH_SPECTRUM_BINS];
    detector_spectrum(spectrum, HEALTH_SPECTRUM_BINS);
    const health_meta_t meta = {.rms_counts = rms, .dsp_cycles = cycles, .flags = flags};
    can_frame_t frames[HEALTH_FRAMES_PER_WINDOW];
    const uint32_t count = health_frames_build(result, DETECTOR_THRESHOLD, spectrum, &meta, frames);
    for (uint32_t index = 0U; index < count; ++index) {
        if (fdcan1_send(&frames[index]) == 0U) {
            ++can_frames_failed;
        }
    }
}

static void report_health(const detector_result_t *result, uint32_t cycles)
{
    static const char *const states[] = {"HEALTHY", "WARNING", "FAULT"};
    (void)printf("HEALTH window=%lu state=%s score=", (unsigned long)result->window_index,
                 states[result->state]);
    print_fixed(result->score, 3U);
    (void)printf(" threshold=");
    print_fixed(DETECTOR_THRESHOLD, 3U);
    (void)printf(" dsp_cycles=%lu overruns=%lu stack=%lu can_failed=%lu\n", (unsigned long)cycles,
                 (unsigned long)detector_overruns(), (unsigned long)stack_high_water(),
                 (unsigned long)can_frames_failed);
    /* Exact float32 bits for the Renode parity test. */
    (void)printf("FEATURES window=%lu", (unsigned long)result->window_index);
    for (uint32_t index = 0U; index < DETECTOR_FEATURE_COUNT; ++index) {
        uint32_t bits;
        memcpy(&bits, &result->features[index], sizeof(bits));
        (void)printf(" %08lx", (unsigned long)bits);
    }
    (void)printf("\n");
}
#endif

int main(void)
{
    stack_paint();
    if (clock_init() == 0U) {
        halt();
    }

    systick_init();
    gpio_init();
    uart_init();
    __asm volatile("cpsie i" ::: "memory");

    (void)printf("MotorSense fw %s boot, SYSCLK=%lu\n", MOTORSENSE_FW_VERSION,
                 (unsigned long)MOTORSENSE_SYSCLK_HZ);
    uart_flush();

#if defined(MOTORSENSE_TEST_HARDFAULT)
    __asm volatile("udf #0");
#endif

    if (acquisition_start() == 0U) {
        (void)printf("IIS3DWB WHO_AM_I check failed\n");
        uart_flush();
        halt();
    }
    (void)printf("IIS3DWB WHO_AM_I=0x%02X ODR=26667\n", 0x7BU);
    (void)printf("ACQ mode=%s\n", MOTORSENSE_ACQ_MODE);

#if MOTORSENSE_DETECTOR
    dwt_init();
    fdcan1_init();
    detector_reset(DETECTOR_SHAFT_RPM / 60.0F);
    uint32_t overruns_reported = 0U;
#endif

    uint32_t window_index = 0U;
    uint32_t dropped_before = 0U;
    for (;;) {
        acquisition_wait(&report_ready);
        __asm volatile("cpsid i" ::: "memory");
        const vibration_window_t window = report_window;
        report_ready = 0U;
        __asm volatile("cpsie i" ::: "memory");

        const uint32_t dropped_total = acquisition_dropped();
        const uint32_t rms_hundredths = (uint32_t)(window.rms_counts * 100.0F + 0.5F);
        (void)printf("VIBRATION samples=%lu rms=%lu.%02lu counts dropped=%lu\n",
                     (unsigned long)window.samples, (unsigned long)(rms_hundredths / 100U),
                     (unsigned long)(rms_hundredths % 100U),
                     (unsigned long)(dropped_total - dropped_before));
        const acquisition_stats_t *stats = acquisition_stats();
        (void)printf(
            "ACQ window=%lu bursts=%lu ht=%lu tc=%lu blocks=%lu overruns=%lu/%lu bad=%lu\n",
            (unsigned long)++window_index, (unsigned long)stats->bursts,
            (unsigned long)stats->ht_irqs, (unsigned long)stats->tc_irqs,
            (unsigned long)stats->blocks, (unsigned long)stats->block_overruns,
            (unsigned long)stats->fifo_overruns, (unsigned long)stats->bad_words);

#if MOTORSENSE_DETECTOR
        if (detector_pending() != 0U) {
            detector_result_t result;
            const uint32_t start = DWT_CYCCNT;
            detector_process(&result);
            const uint32_t cycles = DWT_CYCCNT - start;
            report_health(&result, cycles);
            uint32_t flags = 0U;
            if (detector_overruns() != overruns_reported) {
                flags |= HEALTH_FLAG_DETECTOR_OVERRUN;
                overruns_reported = detector_overruns();
            }
            if (dropped_total != dropped_before) {
                flags |= HEALTH_FLAG_SAMPLES_DROPPED;
            }
            send_health_frames(&result, cycles, window.rms_counts, flags);
        }
#endif
        dropped_before = dropped_total;
    }
}
