/*
 * Polling vibration acquisition: the baseline for Decision 008's CPU-time
 * comparison. The CPU busy-waits on the FIFO level and reads every word with
 * its own SPI transaction. Same interface and output as acquisition_dma.c.
 */
#include "acquisition.h"

#include "iis3dwb.h"

#define BLOCK_SAMPLES 256U

static acquisition_stats_t stats;

uint32_t acquisition_start(void)
{
    if (iis3dwb_init(ACQ_WATERMARK_WORDS) == 0U) {
        return 0U;
    }
    iis3dwb_start();
    return 1U;
}

uint32_t acquisition_process_next_block(vibration_window_t *window)
{
    uint32_t completed = 0U;
    uint32_t samples = 0U;
    while (samples < BLOCK_SAMPLES) {
        uint32_t overrun;
        uint16_t level = iis3dwb_fifo_status(&overrun);
        if (overrun != 0U) {
            ++stats.fifo_overruns;
        }
        for (; level > 0U && samples < BLOCK_SAMPLES; --level, ++samples) {
            int16_t x;
            if (iis3dwb_read_word_polled(&x) == 0U) {
                ++stats.bad_words;
                continue;
            }
            completed |= vibration_push(x, window);
        }
    }
    ++stats.blocks;
    return completed;
}

uint32_t acquisition_dropped(void)
{
    return stats.fifo_overruns + stats.bad_words;
}

const acquisition_stats_t *acquisition_stats(void)
{
    return &stats;
}
