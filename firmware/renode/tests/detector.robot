*** Settings ***
Documentation     Decision 009: on-MCU anomaly detector in Renode. Healthy and inner-race
...               CWRU replays, on-target parity against the float64 MCU reference, and the
...               DSP cycle budget. Needs the replays from tools/generate_iis3dwb_playback.py:
...               build/cwru_iis3dwb.{bin,json} (105.mat) and build/replay_097.{bin,json}.
Suite Setup       Setup
Suite Teardown    Teardown
Test Teardown     Reset Emulation
Resource          /opt/renode/tests/renode-keywords.robot
Library           ${CURDIR}/parity_check.py

*** Variables ***
${BUILD}          ${CURDIR}/../../../build
${INNER_RACE}     ${BUILD}/cwru_iis3dwb
${HEALTHY}        ${BUILD}/replay_097
${DSP_REPORT}     ${BUILD}/renode_dsp_per_window.txt
# Decision 004: finish the window DSP within 17 M cycles (100 ms at 170 MHz).
${DSP_BUDGET}     17000000
${WINDOWS}        5

*** Test Cases ***
Healthy replay reports HEALTHY
    Start Replay    ${HEALTHY}
    FOR    ${window}    IN RANGE    ${WINDOWS}
        Wait For Line On Uart    HEALTH window=${window} state=HEALTHY
    END

Inner-race replay reports FAULT
    Start Replay    ${INNER_RACE}
    # Window 0 alone is WARNING or FAULT; from window 2 the median of the scores is above threshold.
    Wait For Line On Uart    HEALTH window=0 state=(WARNING|FAULT)    treatAsRegex=true
    Wait For Line On Uart    HEALTH window=1 state=FAULT
    Wait For Line On Uart    HEALTH window=2 state=FAULT

On-target features match the float64 reference
    FOR    ${replay}    IN    ${HEALTHY}    ${INNER_RACE}
        Start Replay    ${replay}
        FOR    ${window}    IN RANGE    ${WINDOWS}
            ${line}=    Wait For Line On Uart    FEATURES window=${window} .*    treatAsRegex=true
            ${summary}=    Features Should Match Reference    ${line.line}    ${replay}.json
            Log To Console    \n${summary}
        END
        Reset Emulation
    END

Window DSP fits the cycle budget
    Start Replay    ${INNER_RACE}
    ${worst}=    Set Variable    0
    FOR    ${window}    IN RANGE    ${WINDOWS}
        ${line}=    Wait For Line On Uart    HEALTH window=${window} .* dsp_cycles=(\\d+) overruns=0 stack=(\\d+)    treatAsRegex=true
        ${cycles}=    Convert To Integer    ${line.groups[0]}
        ${stack}=     Convert To Integer    ${line.groups[1]}
        ${worst}=     Evaluate    max(${worst}, ${cycles})
    END
    ${report}=    Catenate    SEPARATOR=\n
    ...    budget_cycles=${DSP_BUDGET}
    ...    worst_dsp_cycles=${worst}
    ...    budget_percent=${{ round(100.0 * ${worst} / ${DSP_BUDGET}, 1) }}
    ...    stack_high_water_bytes=${stack}
    Create File    ${DSP_REPORT}    ${report}\n
    Log To Console    \n${report}
    Should Be True    ${worst} < ${DSP_BUDGET}
    # Decision 004: stack high-water <= 6 KiB of the 8 KiB allocation.
    Should Be True    ${stack} <= 6144

*** Keywords ***
Start Replay
    [Arguments]    ${replay}
    Execute Command    mach create
    Execute Command    include @${CURDIR}/../models/include_all.resc
    Execute Command    machine LoadPlatformDescription @${CURDIR}/../motorsense_g474.repl
    Execute Command    sysbus.spi2.iis3dwb PlaybackFile "${replay}.bin"
    Execute Command    sysbus LoadELF @${BUILD}/firmware/motorsense.elf
    Create Terminal Tester    sysbus.lpuart1    timeout=20
    Start Emulation
