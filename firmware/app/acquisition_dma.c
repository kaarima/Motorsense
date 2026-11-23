/*
 * Interrupt + DMA vibration acquisition (Decision 008).
 *
 *   IIS3DWB INT1 (FIFO >= 64 words) -> PB11 -> EXTI11 -> EXTI15_10_IRQHandler
 *     -> CS low, SPI2 TX DMA (DMA1 ch2, DMAMUX SPI2_TX) clocks out one 449-byte
 *        burst: read command 0xF8 + 64 x 7 dummy bytes
 *     -> SPI2 RX DMA (DMA1 ch1, DMAMUX SPI2_RX, circular) stores the 449 replies
 *        in a ring of 2 halves x 4 bursts
 *   DMA1 ch2 TC -> CS high, re-read FIFO level, start another burst if still >= 64
 *   DMA1 ch1 HT/TC -> one half (4 bursts = 256 samples, 9.6 ms) is ready and is
 *        resampled in the interrupt; each 12 kHz sample goes to
 *        acquisition_on_sample (Decision 009 moved this out of the main loop so
 *        the per-window FFT there cannot delay block handling).
 *   main loop: WFI until the application flag is set.
 */
#include "acquisition.h"

#include "iis3dwb.h"
#include "spi.h"
#include "vibration.h"

#include <stddef.h>

/* Addresses and bit positions: ST stm32g474xx.h (cmsis_device_g4). */
#define RCC_AHB1ENR (*(volatile uint32_t *)0x40021048UL)
#define RCC_AHB2ENR (*(volatile uint32_t *)0x4002104CUL)
#define RCC_APB2ENR (*(volatile uint32_t *)0x40021060UL)
#define RCC_AHB1ENR_DMA1EN (1UL << 0)
#define RCC_AHB1ENR_DMAMUX1EN (1UL << 2)
#define RCC_AHB2ENR_GPIOBEN (1UL << 1)
#define RCC_APB2ENR_SYSCFGEN (1UL << 0)

#define GPIOB_MODER (*(volatile uint32_t *)0x48000400UL)
#define GPIOB_PUPDR (*(volatile uint32_t *)0x4800040CUL)
#define INT1_PIN 11U

#define SYSCFG_EXTICR3 (*(volatile uint32_t *)0x40010010UL)
#define SYSCFG_EXTICR3_EXTI11_Pos 12U
#define SYSCFG_EXTICR_PORTB 1UL

#define EXTI_IMR1 (*(volatile uint32_t *)0x40010400UL)
#define EXTI_RTSR1 (*(volatile uint32_t *)0x40010408UL)
#define EXTI_PR1 (*(volatile uint32_t *)0x40010414UL)

#define DMA1_ISR (*(volatile uint32_t *)0x40020000UL)
#define DMA1_IFCR (*(volatile uint32_t *)0x40020004UL)
#define DMA1_CCR(ch) (*(volatile uint32_t *)(0x40020008UL + 0x14UL * ((ch) - 1U)))
#define DMA1_CNDTR(ch) (*(volatile uint32_t *)(0x4002000CUL + 0x14UL * ((ch) - 1U)))
#define DMA1_CPAR(ch) (*(volatile uint32_t *)(0x40020010UL + 0x14UL * ((ch) - 1U)))
#define DMA1_CMAR(ch) (*(volatile uint32_t *)(0x40020014UL + 0x14UL * ((ch) - 1U)))
#define DMA_CCR_EN (1UL << 0)
#define DMA_CCR_TCIE (1UL << 1)
#define DMA_CCR_HTIE (1UL << 2)
#define DMA_CCR_DIR (1UL << 4)
#define DMA_CCR_CIRC (1UL << 5)
#define DMA_CCR_MINC (1UL << 7)
#define DMA_ISR_TCIF(ch) (1UL << (4U * ((ch) - 1U) + 1U))
#define DMA_ISR_HTIF(ch) (1UL << (4U * ((ch) - 1U) + 2U))

/* DMAMUX1 channel x drives DMA1 channel x + 1. Request IDs: stm32g4xx_hal_dma.h. */
#define DMAMUX1_CCR(mux) (*(volatile uint32_t *)(0x40020800UL + 4UL * (mux)))
#define DMA_REQUEST_SPI2_RX 12U
#define DMA_REQUEST_SPI2_TX 13U

#define NVIC_ISER(n) (*(volatile uint32_t *)(0xE000E100UL + 4UL * (n)))
#define DMA1_CHANNEL1_IRQN 11U
#define DMA1_CHANNEL2_IRQN 12U
#define EXTI15_10_IRQN 40U

#define RX_CHANNEL 1U
#define TX_CHANNEL 2U
#define BURST_BYTES (1U + ACQ_WATERMARK_WORDS * IIS3DWB_WORD_BYTES)
#define BURSTS_PER_HALF 4U
#define HALF_BYTES (BURSTS_PER_HALF * BURST_BYTES)

static uint8_t rx_ring[2U * HALF_BYTES];
static uint8_t tx_burst[BURST_BYTES];

static volatile uint32_t burst_active;
static acquisition_stats_t stats;

static void nvic_enable(uint32_t irqn)
{
    NVIC_ISER(irqn / 32U) = 1UL << (irqn % 32U);
}

static void start_burst(void)
{
    burst_active = 1U;
    spi2_select();
    spi2_dma_enable(1U, 0U);
    /* Quirk C (Decision 008): CCR is always written as a whole value. */
    DMA1_CCR(TX_CHANNEL) = 0U;
    DMA1_CNDTR(TX_CHANNEL) = BURST_BYTES;
    DMA1_CCR(TX_CHANNEL) = DMA_CCR_DIR | DMA_CCR_MINC | DMA_CCR_TCIE | DMA_CCR_EN;
    spi2_dma_enable(1U, 1U); /* order as HAL_SPI_TransmitReceive_DMA: RX first, TXDMAEN last */
}

/* Starts a burst only if the FIFO really holds a full burst. The EXTI pending
 * bit can be stale: INT1 may rise while finish_burst is running, which then
 * drains the FIFO itself, and the EXTI handler runs afterwards (Decision 009). */
static void start_burst_if_ready(void)
{
    uint32_t overrun;
    const uint16_t level = iis3dwb_fifo_status(&overrun);
    if (overrun != 0U) {
        ++stats.fifo_overruns;
    }
    if (level >= ACQ_WATERMARK_WORDS) {
        start_burst();
    } else {
        burst_active = 0U;
    }
}

static void finish_burst(void)
{
    spi2_wait_idle();
    spi2_dma_enable(0U, 0U);
    spi2_deselect();
    ++stats.bursts;

    /* Re-read the level rather than trusting INT1 edges: if the FIFO is still
     * at or above the watermark, no new rising edge would come. */
    start_burst_if_ready();
}

void EXTI15_10_IRQHandler(void)
{
    if ((EXTI_PR1 & (1UL << INT1_PIN)) != 0U) {
        EXTI_PR1 = 1UL << INT1_PIN; /* write 1 to clear */
        if (burst_active == 0U) {
            start_burst_if_ready();
        }
    }
}

void DMA1_Channel2_IRQHandler(void)
{
    if ((DMA1_ISR & DMA_ISR_TCIF(TX_CHANNEL)) != 0U) {
        DMA1_IFCR = DMA_ISR_TCIF(TX_CHANNEL);
        finish_burst();
    }
}

static void process_half(uint32_t half_index)
{
    const uint8_t *half = &rx_ring[half_index * HALF_BYTES];
    for (uint32_t burst = 0U; burst < BURSTS_PER_HALF; ++burst) {
        const uint8_t *word = &half[burst * BURST_BYTES + 1U]; /* skip command echo */
        for (uint32_t index = 0U; index < ACQ_WATERMARK_WORDS; ++index) {
            if (!IIS3DWB_WORD_IS_ACCEL(word[0])) {
                ++stats.bad_words;
            } else {
                const int16_t x = (int16_t)((uint16_t)word[1] | ((uint16_t)word[2] << 8));
                float sample;
                if (vibration_resample(x, &sample) != 0U) {
                    acquisition_on_sample(sample);
                }
            }
            word += IIS3DWB_WORD_BYTES;
        }
    }
    ++stats.blocks;
}

void DMA1_Channel1_IRQHandler(void)
{
    const uint32_t isr = DMA1_ISR;
    const uint32_t half_done = (isr & DMA_ISR_HTIF(RX_CHANNEL)) != 0U;
    const uint32_t full_done = (isr & DMA_ISR_TCIF(RX_CHANNEL)) != 0U;
    if (half_done != 0U && full_done != 0U) {
        ++stats.block_overruns; /* one half was not handled before the next one filled */
    }
    if (half_done != 0U) {
        DMA1_IFCR = DMA_ISR_HTIF(RX_CHANNEL);
        ++stats.ht_irqs;
        process_half(0U);
    }
    if (full_done != 0U) {
        DMA1_IFCR = DMA_ISR_TCIF(RX_CHANNEL);
        ++stats.tc_irqs;
        process_half(1U);
    }
}

uint32_t acquisition_start(void)
{
    if (iis3dwb_init(ACQ_WATERMARK_WORDS) == 0U) {
        return 0U;
    }

    RCC_AHB1ENR |= RCC_AHB1ENR_DMA1EN | RCC_AHB1ENR_DMAMUX1EN;
    RCC_AHB2ENR |= RCC_AHB2ENR_GPIOBEN;
    RCC_APB2ENR |= RCC_APB2ENR_SYSCFGEN;
    (void)RCC_APB2ENR;

    /* PB11 resets to analog mode on the G4; make it a floating input for EXTI. */
    GPIOB_MODER &= ~(3UL << (INT1_PIN * 2U));
    GPIOB_PUPDR &= ~(3UL << (INT1_PIN * 2U));

    tx_burst[0] = IIS3DWB_FIFO_READ_COMMAND;
    for (uint32_t index = 1U; index < BURST_BYTES; ++index) {
        tx_burst[index] = 0xFFU;
    }

    DMAMUX1_CCR(RX_CHANNEL - 1U) = DMA_REQUEST_SPI2_RX;
    DMAMUX1_CCR(TX_CHANNEL - 1U) = DMA_REQUEST_SPI2_TX;

    DMA1_CCR(RX_CHANNEL) = 0U;
    DMA1_CPAR(RX_CHANNEL) = SPI2_DR_ADDRESS;
    DMA1_CMAR(RX_CHANNEL) = (uint32_t)(uintptr_t)rx_ring;
    DMA1_CNDTR(RX_CHANNEL) = sizeof(rx_ring);
    DMA1_CCR(RX_CHANNEL) = DMA_CCR_MINC | DMA_CCR_CIRC | DMA_CCR_HTIE | DMA_CCR_TCIE | DMA_CCR_EN;

    DMA1_CCR(TX_CHANNEL) = 0U;
    DMA1_CPAR(TX_CHANNEL) = SPI2_DR_ADDRESS;
    DMA1_CMAR(TX_CHANNEL) = (uint32_t)(uintptr_t)tx_burst;

    SYSCFG_EXTICR3 = (SYSCFG_EXTICR3 & ~(0xFUL << SYSCFG_EXTICR3_EXTI11_Pos)) |
                     (SYSCFG_EXTICR_PORTB << SYSCFG_EXTICR3_EXTI11_Pos);
    EXTI_RTSR1 |= 1UL << INT1_PIN;
    EXTI_PR1 = 1UL << INT1_PIN;
    EXTI_IMR1 |= 1UL << INT1_PIN;

    nvic_enable(DMA1_CHANNEL1_IRQN);
    nvic_enable(DMA1_CHANNEL2_IRQN);
    nvic_enable(EXTI15_10_IRQN);

    iis3dwb_start();
    return 1U;
}

void acquisition_wait(volatile const uint32_t *flag)
{
    /* Interrupts are masked while checking so one cannot slip in between the
     * check and WFI; WFI still wakes on a pending interrupt, which runs after
     * cpsie. */
    for (;;) {
        __asm volatile("cpsid i" ::: "memory");
        if (*flag != 0U) {
            __asm volatile("cpsie i" ::: "memory");
            return;
        }
        __asm volatile("wfi");
        __asm volatile("cpsie i" ::: "memory");
    }
}

uint32_t acquisition_dropped(void)
{
    return stats.block_overruns * BURSTS_PER_HALF * ACQ_WATERMARK_WORDS + stats.fifo_overruns +
           stats.bad_words;
}

const acquisition_stats_t *acquisition_stats(void)
{
    return &stats;
}
