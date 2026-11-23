#ifndef MOTORSENSE_FDCAN_H
#define MOTORSENSE_FDCAN_H

#include <stdint.h>

typedef struct {
    uint16_t id; /* 11-bit standard identifier */
    uint8_t length;
    uint8_t data[8];
} can_frame_t;

/* FDCAN1 on PB8 (RX) / PB9 (TX), AF9, classic CAN at 500 kbit/s from PCLK1. */
void fdcan1_init(void);

/* Queues one classic CAN data frame; waits while the 3-element TX FIFO is full.
 * Returns 0 if the FIFO stayed full for too long (bus off or no ACK). */
uint32_t fdcan1_send(const can_frame_t *frame);

#endif
