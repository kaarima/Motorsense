#include "spi.h"

#define RCC_AHB2ENR (*(volatile uint32_t *)0x4002104CUL)
#define RCC_APB1ENR1 (*(volatile uint32_t *)0x40021058UL)
#define GPIOB_MODER (*(volatile uint32_t *)0x48000400UL)
#define GPIOB_AFRH (*(volatile uint32_t *)0x48000424UL)
#define GPIOB_BSRR (*(volatile uint32_t *)0x48000418UL)
#define SPI2_BASE 0x40003800UL
#define SPI2_CR1 (*(volatile uint32_t *)(SPI2_BASE + 0x00UL))
#define SPI2_CR2 (*(volatile uint32_t *)(SPI2_BASE + 0x04UL))
#define SPI2_SR (*(volatile uint32_t *)(SPI2_BASE + 0x08UL))
#define SPI2_DR (*(volatile uint8_t *)(SPI2_BASE + 0x0CUL))

#define GPIOB_CS_PIN 12U
#define SPI_SR_RXNE (1UL << 0)
#define SPI_SR_TXE (1UL << 1)
#define SPI_SR_BSY (1UL << 7)
#define SPI_CR1_MSTR (1UL << 2)
#define SPI_CR1_BR_DIV32 (4UL << 3)
#define SPI_CR1_SPE (1UL << 6)
#define SPI_CR1_SSI (1UL << 8)
#define SPI_CR1_SSM (1UL << 9)
#define SPI_CR2_RXDMAEN (1UL << 0)
#define SPI_CR2_TXDMAEN (1UL << 1)
#define SPI_CR2_FRXTH (1UL << 12)
#define SPI_SR_FRLVL (3UL << 9)
#define SPI_SR_FTLVL (3UL << 11)
#define SPI_CR2_DS_8BIT (7UL << 8)

void spi2_init(void)
{
    RCC_AHB2ENR |= 1UL << 1;
    RCC_APB1ENR1 |= 1UL << 14;
    (void)RCC_APB1ENR1;

    const uint32_t pins_mode = (3UL << 24) | (3UL << 26) | (3UL << 28) | (3UL << 30);
    GPIOB_MODER =
        (GPIOB_MODER & ~pins_mode) | (1UL << 24) | (2UL << 26) | (2UL << 28) | (2UL << 30);
    const uint32_t af_mask = (0xFUL << 20) | (0xFUL << 24) | (0xFUL << 28);
    GPIOB_AFRH = (GPIOB_AFRH & ~af_mask) | (5UL << 20) | (5UL << 24) | (5UL << 28);

    GPIOB_BSRR = 1UL << GPIOB_CS_PIN;
    SPI2_CR1 = 0U;
    SPI2_CR2 = SPI_CR2_DS_8BIT | SPI_CR2_FRXTH;
    SPI2_CR1 = SPI_CR1_MSTR | SPI_CR1_BR_DIV32 | SPI_CR1_SSI | SPI_CR1_SSM | SPI_CR1_SPE;
}

void spi2_select(void)
{
    GPIOB_BSRR = 1UL << (GPIOB_CS_PIN + 16U);
}

void spi2_deselect(void)
{
    while ((SPI2_SR & SPI_SR_BSY) != 0U) {
    }
    GPIOB_BSRR = 1UL << GPIOB_CS_PIN;
}

uint8_t spi2_transfer(uint8_t value)
{
    while ((SPI2_SR & SPI_SR_TXE) == 0U) {
    }
    SPI2_DR = value;
    while ((SPI2_SR & SPI_SR_RXNE) == 0U) {
    }
    return SPI2_DR;
}

void spi2_dma_enable(uint32_t rx, uint32_t tx)
{
    uint32_t cr2 = SPI2_CR2 & ~(SPI_CR2_RXDMAEN | SPI_CR2_TXDMAEN);
    cr2 |= rx != 0U ? SPI_CR2_RXDMAEN : 0U;
    cr2 |= tx != 0U ? SPI_CR2_TXDMAEN : 0U;
    SPI2_CR2 = cr2;
}

void spi2_wait_idle(void)
{
    /* End of a DMA transfer: TX FIFO empty, not busy, RX FIFO drained by DMA. */
    while ((SPI2_SR & (SPI_SR_FTLVL | SPI_SR_BSY | SPI_SR_FRLVL)) != 0U) {
    }
}
