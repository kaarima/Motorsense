#ifndef MOTORSENSE_ACQUISITION_H
#define MOTORSENSE_ACQUISITION_H

#include "vibration.h"

#include <stdint.h>

/* Counters exposed over UART so Renode tests can check the DMA behaviour. */
typedef struct {
    uint32_t bursts;         /* SPI DMA bursts of ACQ_WATERMARK_WORDS FIFO words */
    uint32_t ht_irqs;        /* RX DMA half-transfer interrupts */
    uint32_t tc_irqs;        /* RX DMA transfer-complete interrupts */
    uint32_t blocks;         /* blocks handed to processing */
    uint32_t block_overruns; /* a block was overwritten before it was processed */
    uint32_t fifo_overruns;  /* sensor FIFO overflowed (FIFO_OVR flags) */
    uint32_t bad_words;      /* FIFO words without an accelerometer tag */
} acquisition_stats_t;

/* FIFO watermark: one SPI burst reads this many words (2.4 ms at 26.667 kHz). */
#define ACQ_WATERMARK_WORDS 64U

/* Configures the sensor and the acquisition path, then starts the sensor.
 * Returns 0 if the sensor does not answer WHO_AM_I. */
uint32_t acquisition_start(void);

/* Sleeps until the next block of samples is available, feeds it to
 * vibration_push, and returns 1 if a window completed (written to *window). */
uint32_t acquisition_process_next_block(vibration_window_t *window);

/* Samples lost so far for any reason (block overruns, FIFO overruns, bad words). */
uint32_t acquisition_dropped(void);

const acquisition_stats_t *acquisition_stats(void);

#endif
