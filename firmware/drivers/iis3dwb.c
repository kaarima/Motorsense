#include "iis3dwb.h"

#include "spi.h"

/* Addresses and fields from ST iis3dwb-pid, iis3dwb_reg.h (see Decision 008). */
#define IIS3DWB_FIFO_CTRL1 0x07U
#define IIS3DWB_FIFO_CTRL2 0x08U
#define IIS3DWB_FIFO_CTRL3 0x09U
#define IIS3DWB_FIFO_CTRL4 0x0AU
#define IIS3DWB_INT1_CTRL 0x0DU
#define IIS3DWB_WHO_AM_I 0x0FU
#define IIS3DWB_CTRL1_XL 0x10U
#define IIS3DWB_CTRL3_C 0x12U
#define IIS3DWB_FIFO_STATUS1 0x3AU
#define IIS3DWB_FIFO_STATUS2 0x3BU

#define IIS3DWB_ID 0x7BU
#define CTRL3_C_BDU_IF_INC 0x44U     /* BDU (bit 6) + IF_INC (bit 2) */
#define CTRL1_XL_26K7_16G 0xA4U      /* XL_EN = 101b, FS_XL = 01b (±16 g) */
#define FIFO_CTRL3_BDR_XL_26K7 0x0AU /* BDR_XL = 1010b */
#define FIFO_CTRL4_STREAM 0x06U      /* FIFO_MODE = 110b, continuous */
#define INT1_CTRL_FIFO_TH 0x08U      /* INT1_FIFO_TH, bit 3 */
#define FIFO_STATUS2_OVERRUN 0x48U   /* FIFO_OVR_IA (bit 6) | FIFO_OVR_LATCHED (bit 3) */
#define FIFO_STATUS2_DIFF_FIFO_HIGH 0x03U

static uint8_t read_register(uint8_t address)
{
    spi2_select();
    (void)spi2_transfer((uint8_t)(address | IIS3DWB_READ));
    const uint8_t value = spi2_transfer(0xFFU);
    spi2_deselect();
    return value;
}

static void write_register(uint8_t address, uint8_t value)
{
    spi2_select();
    (void)spi2_transfer(address);
    (void)spi2_transfer(value);
    spi2_deselect();
}

uint32_t iis3dwb_init(uint16_t watermark_words)
{
    spi2_init();
    if (read_register(IIS3DWB_WHO_AM_I) != IIS3DWB_ID) {
        return 0U;
    }

    write_register(IIS3DWB_CTRL3_C, CTRL3_C_BDU_IF_INC);
    write_register(IIS3DWB_FIFO_CTRL1, (uint8_t)(watermark_words & 0xFFU));
    write_register(IIS3DWB_FIFO_CTRL2, (uint8_t)((watermark_words >> 8) & 0x01U));
    write_register(IIS3DWB_FIFO_CTRL3, FIFO_CTRL3_BDR_XL_26K7);
    write_register(IIS3DWB_INT1_CTRL, INT1_CTRL_FIFO_TH);
    write_register(IIS3DWB_FIFO_CTRL4, FIFO_CTRL4_STREAM);
    return 1U;
}

void iis3dwb_start(void)
{
    write_register(IIS3DWB_CTRL1_XL, CTRL1_XL_26K7_16G);
}

uint16_t iis3dwb_fifo_status(uint32_t *overrun)
{
    /* Two-byte read with auto-increment: FIFO_STATUS1 then FIFO_STATUS2. */
    spi2_select();
    (void)spi2_transfer((uint8_t)(IIS3DWB_FIFO_STATUS1 | IIS3DWB_READ));
    const uint16_t low = spi2_transfer(0xFFU);
    const uint8_t status2 = spi2_transfer(0xFFU);
    spi2_deselect();

    *overrun = (status2 & FIFO_STATUS2_OVERRUN) != 0U ? 1U : 0U;
    return (uint16_t)(low | ((uint16_t)(status2 & FIFO_STATUS2_DIFF_FIFO_HIGH) << 8));
}

uint32_t iis3dwb_read_word_polled(int16_t *x)
{
    uint8_t word[IIS3DWB_WORD_BYTES];
    spi2_select();
    (void)spi2_transfer(IIS3DWB_FIFO_READ_COMMAND);
    for (uint32_t index = 0U; index < IIS3DWB_WORD_BYTES; ++index) {
        word[index] = spi2_transfer(0xFFU);
    }
    spi2_deselect();

    if (!IIS3DWB_WORD_IS_ACCEL(word[0])) {
        return 0U;
    }
    *x = (int16_t)((uint16_t)word[1] | ((uint16_t)word[2] << 8));
    return 1U;
}
