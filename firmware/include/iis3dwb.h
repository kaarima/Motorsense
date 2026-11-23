#ifndef MOTORSENSE_IIS3DWB_H
#define MOTORSENSE_IIS3DWB_H

#include <stdint.h>

/* Register addresses and fields: ST iis3dwb-pid driver, iis3dwb_reg.h. */
#define IIS3DWB_FIFO_DATA_OUT_TAG 0x78U
#define IIS3DWB_READ 0x80U
#define IIS3DWB_FIFO_READ_COMMAND (IIS3DWB_FIFO_DATA_OUT_TAG | IIS3DWB_READ)
#define IIS3DWB_WORD_BYTES 7U /* tag + X/Y/Z, 16 bit each */
#define IIS3DWB_TAG_ACCEL 0x02U
#define IIS3DWB_WORD_IS_ACCEL(tag_byte) ((((tag_byte) >> 3) & 0x1FU) == IIS3DWB_TAG_ACCEL)

/* Configures FIFO stream mode, 26.7 kHz batching, the watermark and INT1 on
 * FIFO threshold, with the accelerometer still off. Returns 0 if WHO_AM_I fails. */
uint32_t iis3dwb_init(uint16_t watermark_words);

/* Turns the accelerometer on at its fixed 26.667 kHz ODR; the FIFO starts filling. */
void iis3dwb_start(void);

/* Unread FIFO words. *overrun is set if FIFO_OVR_IA or FIFO_OVR_LATCHED is set. */
uint16_t iis3dwb_fifo_status(uint32_t *overrun);

/* Reads one FIFO word with a polled 8-byte transaction. Returns 0 if its tag is
 * not an accelerometer word. */
uint32_t iis3dwb_read_word_polled(int16_t *x);

#endif
