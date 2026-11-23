*** Settings ***
Suite Setup       Setup
Suite Teardown    Teardown
Resource          /opt/renode/tests/renode-keywords.robot

*** Test Cases ***
G474 SPI2 reads IIS3DWB and streams the CWRU window
    Create Machine And Load ELF    motorsense.elf
    Create Terminal Tester         sysbus.lpuart1
    ${expected_rms}=    Get File    ${CURDIR}/../../../build/cwru_iis3dwb_rms.txt
    ${expected_rms}=    Strip String    ${expected_rms}
    Start Emulation
    Wait For Line On Uart          IIS3DWB WHO_AM_I=0x7B ODR=26667
    Wait For Line On Uart          VIBRATION samples=6000 rms=${expected_rms} counts dropped=0

*** Keywords ***
Create Machine And Load ELF
    [Arguments]    ${elf}
    Execute Command    mach create
    Execute Command    include @${CURDIR}/../models/include_all.resc
    Execute Command    machine LoadPlatformDescription @${CURDIR}/../motorsense_g474.repl
    Execute Command    sysbus LoadELF @${CURDIR}/../../../build/firmware/${elf}
