/*
 * FDCAN1 transmit driver, classic CAN 2.0, 500 kbit/s (Decision 010).
 * Register offsets/fields: stm32g474xx.h. Message RAM layout and TX element
 * format: stm32g4xx_hal_fdcan.c (SRAMCAN_TFQSA, FDCAN_CopyMessageToRAM).
 */
#include "fdcan.h"

#define RCC_AHB2ENR (*(volatile uint32_t *)0x4002104CUL)
#define RCC_APB1ENR1 (*(volatile uint32_t *)0x40021058UL)
#define RCC_CCIPR (*(volatile uint32_t *)0x40021088UL)
#define RCC_AHB2ENR_GPIOBEN (1UL << 1)
#define RCC_APB1ENR1_FDCANEN (1UL << 25)
#define RCC_CCIPR_FDCANSEL_Pos 24U
#define RCC_FDCANCLKSOURCE_PCLK1 2UL

#define GPIOB_MODER (*(volatile uint32_t *)0x48000400UL)
#define GPIOB_AFRH (*(volatile uint32_t *)0x48000424UL)
#define CAN_RX_PIN 8U /* PB8 is also BOOT0: see Decision 010 */
#define CAN_TX_PIN 9U
#define GPIO_AF9 9UL

#define FDCAN1_BASE 0x40006400UL
#define FDCAN1_CCCR (*(volatile uint32_t *)(FDCAN1_BASE + 0x18UL))
#define FDCAN1_NBTP (*(volatile uint32_t *)(FDCAN1_BASE + 0x1CUL))
#define FDCAN1_RXGFC (*(volatile uint32_t *)(FDCAN1_BASE + 0x80UL))
#define FDCAN1_TXBC (*(volatile uint32_t *)(FDCAN1_BASE + 0xC0UL))
#define FDCAN1_TXFQS (*(volatile uint32_t *)(FDCAN1_BASE + 0xC4UL))
#define FDCAN1_TXBAR (*(volatile uint32_t *)(FDCAN1_BASE + 0xCCUL))
#define FDCAN_CCCR_INIT (1UL << 0)
#define FDCAN_CCCR_CCE (1UL << 1)
#define FDCAN_TXFQS_TFFL_Msk 0x7UL
#define FDCAN_TXFQS_TFQPI_Pos 16U
#define FDCAN_TXFQS_TFQPI_Msk (0x3UL << FDCAN_TXFQS_TFQPI_Pos)
#define FDCAN_TXFQS_TFQF (1UL << 21)
/* Reject all non-matching standard and extended frames: this node only sends. */
#define FDCAN_RXGFC_REJECT_ALL ((2UL << 4) | (2UL << 2))

#define SRAMCAN_BASE 0x4000A400UL
#define SRAMCAN_TFQSA 0x278UL
#define SRAMCAN_TFQ_SIZE 72UL

/* fdcan_ker_ck = PCLK1 = 170 MHz. Prescaler 20 -> 8.5 MHz time quanta;
 * 1 + 13 + 3 = 17 tq per bit -> 500 kbit/s, sample point 82.4 %. */
#define NBTP_NSJW 2UL
#define NBTP_NBRP (20UL - 1UL)
#define NBTP_NTSEG1 (13UL - 1UL)
#define NBTP_NTSEG2 (3UL - 1UL)

#define SEND_TIMEOUT_POLLS 200000UL

void fdcan1_init(void)
{
    RCC_AHB2ENR |= RCC_AHB2ENR_GPIOBEN;
    RCC_CCIPR = (RCC_CCIPR & ~(3UL << RCC_CCIPR_FDCANSEL_Pos)) |
                (RCC_FDCANCLKSOURCE_PCLK1 << RCC_CCIPR_FDCANSEL_Pos);
    RCC_APB1ENR1 |= RCC_APB1ENR1_FDCANEN;
    (void)RCC_APB1ENR1;

    const uint32_t mode_mask = (3UL << (CAN_RX_PIN * 2U)) | (3UL << (CAN_TX_PIN * 2U));
    GPIOB_MODER =
        (GPIOB_MODER & ~mode_mask) | (2UL << (CAN_RX_PIN * 2U)) | (2UL << (CAN_TX_PIN * 2U));
    const uint32_t af_mask =
        (0xFUL << ((CAN_RX_PIN - 8U) * 4U)) | (0xFUL << ((CAN_TX_PIN - 8U) * 4U));
    GPIOB_AFRH = (GPIOB_AFRH & ~af_mask) | (GPIO_AF9 << ((CAN_RX_PIN - 8U) * 4U)) |
                 (GPIO_AF9 << ((CAN_TX_PIN - 8U) * 4U));

    FDCAN1_CCCR |= FDCAN_CCCR_INIT;
    while ((FDCAN1_CCCR & FDCAN_CCCR_INIT) == 0U) {
    }
    FDCAN1_CCCR |= FDCAN_CCCR_CCE;
    FDCAN1_NBTP = (NBTP_NSJW << 25) | (NBTP_NBRP << 16) | (NBTP_NTSEG1 << 8) | NBTP_NTSEG2;
    FDCAN1_RXGFC = FDCAN_RXGFC_REJECT_ALL;
    FDCAN1_TXBC = 0U;                /* TFQM = 0: TX FIFO mode */
    FDCAN1_CCCR &= ~FDCAN_CCCR_INIT; /* classic CAN: FDOE and BRSE stay 0 */
    while ((FDCAN1_CCCR & FDCAN_CCCR_INIT) != 0U) {
    }
}

uint32_t fdcan1_send(const can_frame_t *frame)
{
    uint32_t polls = 0U;
    while ((FDCAN1_TXFQS & FDCAN_TXFQS_TFQF) != 0U) {
        if (++polls > SEND_TIMEOUT_POLLS) {
            return 0U;
        }
    }
    const uint32_t index = (FDCAN1_TXFQS & FDCAN_TXFQS_TFQPI_Msk) >> FDCAN_TXFQS_TFQPI_Pos;
    volatile uint32_t *element =
        (volatile uint32_t *)(SRAMCAN_BASE + SRAMCAN_TFQSA + index * SRAMCAN_TFQ_SIZE);
    element[0] = (uint32_t)(frame->id & 0x7FFU) << 18;   /* standard ID, data frame */
    element[1] = (uint32_t)(frame->length & 0xFU) << 16; /* DLC; classic CAN, no TX event */
    for (uint32_t word = 0U; word < 2U; ++word) {
        const uint8_t *bytes = &frame->data[word * 4U];
        element[2U + word] = (uint32_t)bytes[0] | ((uint32_t)bytes[1] << 8) |
                             ((uint32_t)bytes[2] << 16) | ((uint32_t)bytes[3] << 24);
    }
    FDCAN1_TXBAR = 1UL << index;
    return 1U;
}
