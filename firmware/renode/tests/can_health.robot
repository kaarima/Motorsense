*** Settings ***
Documentation     Decision 010: FDCAN1 health frames (protocol v1, docs/protocol.md) carry
...               the same state, score, threshold and DSP cycles as the UART HEALTH lines.
Suite Setup       Setup
Suite Teardown    Teardown
Test Teardown     Reset Emulation
Resource          /opt/renode/tests/renode-keywords.robot
Library           ${CURDIR}/can_check.py

*** Variables ***
${BUILD}          ${CURDIR}/../../../build
${CAN_LOG}        ${BUILD}/renode_can_frames.log

*** Test Cases ***
Inner-race health frames match the UART report
    Execute Command    mach create
    Execute Command    include @${CURDIR}/../models/include_all.resc
    Execute Command    machine LoadPlatformDescription @${CURDIR}/../motorsense_g474.repl
    Execute Command    sysbus.spi2.iis3dwb PlaybackFile "${BUILD}/cwru_iis3dwb.bin"
    Execute Command    sysbus.fdcan1 FrameLogFile "${CAN_LOG}"
    Execute Command    sysbus LoadELF @${BUILD}/firmware/motorsense.elf
    Create Terminal Tester    sysbus.lpuart1    timeout=20
    Start Emulation
    @{lines}=    Create List
    FOR    ${window}    IN RANGE    3
        ${line}=    Wait For Line On Uart    HEALTH window=${window} .* can_failed=0    treatAsRegex=true
        Append To List    ${lines}    ${line.line}
    END
    # Frames of a window are queued right after its HEALTH line: wait for the next one.
    Wait For Line On Uart    HEALTH window=3    pauseEmulation=true
    FOR    ${line}    IN    @{lines}
        ${summary}=    Health Frames Should Match Uart    ${CAN_LOG}    ${line}
        Log To Console    \n${summary}
    END
    ${sent}=    Execute Command    sysbus.fdcan1 FramesSent
    Should Be True    ${sent.strip()} >= 3 * 24
