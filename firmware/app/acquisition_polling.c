/*
 * Polling vibration acquisition: the baseline for Decision 008's CPU-time
 * comparison. The CPU busy-waits on the FIFO level and reads every word with
 * its own SPI transaction. Same interface and output as acquisition_dma.c.
 */
#include "acquisition.h"

#include "iis3dwb.h"
#include "vibration.h"

static acquisition_stats_t stats;

uint32_t acquisition_start(void)
{
    if (iis3dwb_init(ACQ_WATERMARK_WORDS) == 0U) {
        return 0U;
    }
    iis3dwb_start();
    return 1U;
}

void acquisition_wait(volatile const uint32_t *flag)
{
    while (*flag == 0U) {
        uint32_t overrun;
        uint16_t level = iis3dwb_fifo_status(&overrun);
        if (overrun != 0U) {
            ++stats.fifo_overruns;
        }
        for (; level > 0U && *flag == 0U; --level) {
            int16_t x;
            if (iis3dwb_read_word_polled(&x) == 0U) {
                ++stats.bad_words;
                continue;
            }
            float sample;
            if (vibration_resample(x, &sample) != 0U) {
                acquisition_on_sample(sample);
            }
        }
        ++stats.blocks;
    }
}

uint32_t acquisition_dropped(void)
{
    return stats.fifo_overruns + stats.bad_words;
}

const acquisition_stats_t *acquisition_stats(void)
{
    return &stats;
}
