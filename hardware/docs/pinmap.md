# STM32G474RET6 (LQFP64) pin map

Pin numbers and alternate functions from ST's open pin data
(`STM32_open_pin_data`, `STM32G474R(B-C-E)Tx.xml` and `GPIO-STM32G47x_gpio_v1_0_Modes.xml`,
commit `45c0459`). `hardware/kicad/check_pinmap.py` checks the signals marked
"firmware" against the netlist and the firmware / Renode sources on every build.

| Pin | Port | Function | AF | Net | Connected to | Firmware / Renode |
|---:|---|---|---:|---|---|---|
| 12 | PA0 | ADC1_IN1 | analog | I_SENSE | ACS725 via RC filter | not yet used |
| 14 | PA2 | LPUART1_TX | 12 | UART_TX | J3 debug UART | `uart.c`, `.repl` lpuart1 |
| 17 | PA3 | LPUART1_RX | 12 | UART_RX | J3 | `uart.c` |
| 19 | PA5 | GPIO out | - | LED | R7, D3 | `main.c` LED_PIN, `.repl` led |
| 45 | PA11 | USB_DM | - | USB_DM | USBLC6 -> USB-C | not yet used |
| 46 | PA12 | USB_DP | - | USB_DP | USBLC6 -> USB-C | not yet used |
| 49 | PA13 | SWDIO | 0 | SWDIO | J2 SWD | debug |
| 50 | PA14 | SWCLK | 0 | SWCLK | J2 SWD | debug |
| 51 | PA15 | I2C1_SCL | 4 | I2C1_SCL | TMP117 | not yet used |
| 56 | PB3 | TRACESWO | 0 | SWO | J2 SWD | debug |
| 60 | PB7 | I2C1_SDA | 4 | I2C1_SDA | TMP117 | not yet used |
| 61 | PB8 (BOOT0) | FDCAN1_RX | 9 | CAN_RX | SN65HVD230 R | `fdcan.c` (see Decision 010: option bytes) |
| 62 | PB9 | FDCAN1_TX | 9 | CAN_TX | SN65HVD230 D | `fdcan.c` |
| 33 | PB11 | GPIO in / EXTI11 | - | ACC_INT1 | IIS3DWB INT1 | `acquisition_dma.c`, `.repl` INT1 |
| 34 | PB12 | GPIO out (CS) | - | ACC_CS | IIS3DWB CS | `spi.c`, `.repl` |
| 35 | PB13 | SPI2_SCK | 5 | ACC_SCK | IIS3DWB SPC | `spi.c` |
| 36 | PB14 | SPI2_MISO | 5 | ACC_MISO | IIS3DWB SDO | `spi.c` |
| 37 | PB15 | SPI2_MOSI | 5 | ACC_MOSI | IIS3DWB SDI | `spi.c` |
| 5 | PF0 | RCC_OSC_IN | - | HSE_IN | Y1 24 MHz | firmware still uses HSI16 |
| 6 | PF1 | RCC_OSC_OUT | - | HSE_OUT | Y1 | |
| 7 | PG10 | NRST | - | NRST | C17, J2 | |

All other GPIOs are unconnected (no-connect flags in the schematic).
