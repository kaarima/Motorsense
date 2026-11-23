#ifndef MOTORSENSE_SPI_H
#define MOTORSENSE_SPI_H

#include <stdint.h>

void spi2_init(void);
uint8_t spi2_transfer(uint8_t value);
void spi2_select(void);
void spi2_deselect(void);
void spi2_dma_enable(uint32_t rx, uint32_t tx);
void spi2_wait_idle(void);

/* SPI2 data register, the DMA peripheral address. */
#define SPI2_DR_ADDRESS 0x4000380CUL

#endif
