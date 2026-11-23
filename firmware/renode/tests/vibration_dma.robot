*** Settings ***
Documentation     Decision 008: EXTI-triggered SPI DMA acquisition, the G4 DMA/DMAMUX models,
...               and the CPU cost of DMA versus polling. Needs build/cwru_iis3dwb.bin and
...               build/cwru_iis3dwb_rms.txt from tools/generate_iis3dwb_playback.py.
Suite Setup       Setup
Suite Teardown    Teardown
Test Teardown     Reset Emulation
Resource          /opt/renode/tests/renode-keywords.robot

*** Variables ***
${SPI2_CR1}       0x40003800
${SPI2_CR2}       0x40003804
${SPI2_DR}        0x4000380C
${DMA1_ISR}       0x40020000
${DMA1_IFCR}      0x40020004
${DMA1_CCR1}      0x40020008
${DMA1_CNDTR1}    0x4002000C
${DMA1_CPAR1}     0x40020010
${DMA1_CMAR1}     0x40020014
${DMAMUX1_C0CR}   0x40020800
${GPIOB_BSRR}     0x48000418
${CPU_REPORT}     ${CURDIR}/../../../build/renode_cpu_per_window.txt
# Bits from stm32g474xx.h: ISR GIF1=bit0, TCIF1=bit1, HTIF1=bit2.
${GIF_TC}         3
${GIF_HT}         5
${GIF_HT_TC}      7

*** Test Cases ***
RX DMA half-transfer flag is set once per half
    Create Machine Without Firmware
    Configure SPI2 RX DMA Ring    request_id=12    length=8
    Send SPI Bytes    4
    Register Should Be    ${DMA1_ISR}       ${GIF_HT}
    Register Should Be    ${DMA1_CNDTR1}    4
    Execute Command    sysbus WriteDoubleWord ${DMA1_IFCR} 0x4
    # Bug A in STM32G0DMA re-set HTIF on every transfer of the second half.
    Send SPI Bytes    1
    Register Should Be    ${DMA1_ISR}       0
    Send SPI Bytes    3
    Register Should Be    ${DMA1_ISR}       ${GIF_TC}
    Register Should Be    ${DMA1_CNDTR1}    8
    # Circular reload, second lap: HT again while TC is still pending.
    Send SPI Bytes    4
    Register Should Be    ${DMA1_ISR}       ${GIF_HT_TC}
    # Bug B in STM32G0DMA: clearing TC also cleared HT.
    Execute Command    sysbus WriteDoubleWord ${DMA1_IFCR} 0x2
    Register Should Be    ${DMA1_ISR}       ${GIF_HT}

Re-enabling a DMA channel restarts at CMAR
    Create Machine Without Firmware
    Configure SPI2 RX DMA Ring    request_id=12    length=8
    Send SPI Bytes    3
    Register Should Be    ${DMA1_CNDTR1}    5
    Execute Command    sysbus WriteDoubleWord ${DMA1_CCR1} 0
    Execute Command    sysbus WriteDoubleWord ${DMA1_CNDTR1} 8
    Execute Command    sysbus WriteDoubleWord ${DMA1_CCR1} 0xA7
    # New sensor transaction (PB12 high then low): read WHO_AM_I = 0x7B.
    Execute Command    sysbus WriteDoubleWord ${GPIOB_BSRR} 0x1000
    Execute Command    sysbus WriteDoubleWord ${GPIOB_BSRR} 0x10000000
    Send SPI Bytes    1    value=0x8F
    Send SPI Bytes    1    value=0xFF
    # Bug E in STM32G0DMA: the reply landed at 0x20000004, after the old block.
    ${reply}=    Execute Command    sysbus ReadByte 0x20000001
    Should Be Equal As Integers    ${reply.strip()}    0x7B
    Register Should Be    ${DMA1_CNDTR1}    6

Wrong DMAMUX request ID moves no data
    Create Machine Without Firmware
    # 10 is SPI1_RX; SPI2 raises request 12.
    Configure SPI2 RX DMA Ring    request_id=10    length=8
    Send SPI Bytes    4
    Register Should Be    ${DMA1_CNDTR1}    8
    Register Should Be    ${DMA1_ISR}       0
    # Correcting the ID routes the still-pending request: the 4 buffered bytes move.
    Execute Command    sysbus WriteDoubleWord ${DMAMUX1_C0CR} 12
    Register Should Be    ${DMA1_CNDTR1}    4
    Register Should Be    ${DMA1_ISR}       ${GIF_HT}

DMA firmware window RMS matches the Python reference without drops
    ${expected_rms}=    Expected RMS
    Create Machine And Load ELF    motorsense.elf
    Create Terminal Tester         sysbus.lpuart1
    Start Emulation
    Wait For Line On Uart          ACQ mode=dma
    Wait For Line On Uart          VIBRATION samples=6000 rms=${expected_rms} counts dropped=0
    ${line}=    Wait For Line On Uart    ACQ window=1 bursts=(\\d+) ht=(\\d+) tc=(\\d+) blocks=(\\d+) overruns=0/0    treatAsRegex=true
    ${bursts}=    Convert To Integer    ${line.groups[0]}
    ${ht}=        Convert To Integer    ${line.groups[1]}
    ${tc}=        Convert To Integer    ${line.groups[2]}
    ${blocks}=    Convert To Integer    ${line.groups[3]}
    # HT and TC alternate: one HT per first half, one TC per second half.
    ${ht_minus_tc}=    Evaluate    ${ht} - ${tc}
    Should Be True    0 <= ${ht_minus_tc} <= 1
    # Every half-buffer event is 4 bursts, and each was processed (at most one pending).
    Should Be True    ${ht} + ${tc} == ${bursts} // 4
    Should Be True    ${blocks} <= ${ht} + ${tc} <= ${blocks} + 1
    Wait For Line On Uart          VIBRATION samples=6000 rms=[0-9.]+ counts dropped=0    treatAsRegex=true
    Wait For Line On Uart          ACQ window=2 .* overruns=0/0    treatAsRegex=true

Polling firmware window RMS matches the Python reference without drops
    ${expected_rms}=    Expected RMS
    Create Machine And Load ELF    motorsense_polling.elf
    Create Terminal Tester         sysbus.lpuart1
    Start Emulation
    Wait For Line On Uart          ACQ mode=polling
    Wait For Line On Uart          VIBRATION samples=6000 rms=${expected_rms} counts dropped=0
    Wait For Line On Uart          VIBRATION samples=6000 rms=[0-9.]+ counts dropped=0    treatAsRegex=true

Instructions per window, polling versus DMA
    ${polling}=    Instructions Per Window    motorsense_polling.elf
    Reset Emulation
    ${dma}=        Instructions Per Window    motorsense.elf
    # Budget: 0.5 s window x 170 MIPS (PerformanceInMips in the .repl).
    ${budget}=     Evaluate    170000000 // 2
    ${report}=     Catenate    SEPARATOR=\n
    ...    window_seconds=0.5
    ...    budget_instructions=${budget}
    ...    polling_instructions=${polling}
    ...    dma_instructions=${dma}
    ...    polling_percent=${{ round(100.0 * ${polling} / ${budget}, 2) }}
    ...    dma_percent=${{ round(100.0 * ${dma} / ${budget}, 2) }}
    Create File    ${CPU_REPORT}    ${report}\n
    Log To Console    \n${report}
    Should Be True    ${dma} * 5 < ${polling}

*** Keywords ***
Create Machine Without Firmware
    Execute Command    mach create
    Execute Command    include @${CURDIR}/../models/include_all.resc
    Execute Command    machine LoadPlatformDescription @${CURDIR}/../motorsense_g474.repl

Create Machine And Load ELF
    [Arguments]    ${elf}
    Create Machine Without Firmware
    Execute Command    sysbus LoadELF @${CURDIR}/../../../build/firmware/${elf}

Expected RMS
    ${expected_rms}=    Get File    ${CURDIR}/../../../build/cwru_iis3dwb_rms.txt
    ${expected_rms}=    Strip String    ${expected_rms}
    RETURN    ${expected_rms}

Configure SPI2 RX DMA Ring
    [Arguments]    ${request_id}    ${length}
    # SPI2 master, SSM/SSI, enabled; 8-bit frames, FRXTH, RXDMAEN.
    Execute Command    sysbus WriteDoubleWord ${SPI2_CR1} 0x344
    Execute Command    sysbus WriteDoubleWord ${SPI2_CR2} 0x1701
    Execute Command    sysbus WriteDoubleWord ${DMAMUX1_C0CR} ${request_id}
    Execute Command    sysbus WriteDoubleWord ${DMA1_CPAR1} ${SPI2_DR}
    Execute Command    sysbus WriteDoubleWord ${DMA1_CMAR1} 0x20000000
    Execute Command    sysbus WriteDoubleWord ${DMA1_CNDTR1} ${length}
    # MINC | CIRC | HTIE | TCIE | EN, 8-bit peripheral and memory.
    Execute Command    sysbus WriteDoubleWord ${DMA1_CCR1} 0xA7

Send SPI Bytes
    [Arguments]    ${count}    ${value}=0x0F
    FOR    ${index}    IN RANGE    ${count}
        Execute Command    sysbus WriteByte ${SPI2_DR} ${value}
    END

Register Should Be
    [Arguments]    ${address}    ${expected}
    ${value}=    Execute Command    sysbus ReadDoubleWord ${address}
    ${value}=    Convert To Integer    ${value.strip()}
    Should Be Equal As Integers    ${value}    ${expected}

Instructions Per Window
    [Arguments]    ${elf}
    Create Machine And Load ELF    ${elf}
    Create Terminal Tester         sysbus.lpuart1
    Start Emulation
    Wait For Line On Uart          ACQ window=1    pauseEmulation=true
    ${start}=    Execute Command    sysbus.cpu ExecutedInstructions
    Start Emulation
    Wait For Line On Uart          ACQ window=2    pauseEmulation=true
    ${end}=      Execute Command    sysbus.cpu ExecutedInstructions
    ${count}=    Evaluate    int("""${end}""".strip(), 0) - int("""${start}""".strip(), 0)
    RETURN    ${count}
