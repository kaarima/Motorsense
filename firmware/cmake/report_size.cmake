# Prints Flash, SRAM1+SRAM2 and CCM SRAM use per memory region, from
# `arm-none-eabi-size -A` (section sizes). The Berkeley format used before
# counted the CCM .ccm_bss section as SRAM bss.
execute_process(
    COMMAND "${SIZE}" -A "${ELF}"
    RESULT_VARIABLE size_result
    OUTPUT_VARIABLE size_output
    ERROR_VARIABLE size_error
    OUTPUT_STRIP_TRAILING_WHITESPACE
)
if(NOT size_result EQUAL 0)
    message(FATAL_ERROR "arm-none-eabi-size failed: ${size_error}")
endif()

function(section_size name out_var)
    string(REGEX MATCH "\n${name}[ \t]+([0-9]+)" match "${size_output}")
    if(match)
        set(${out_var} "${CMAKE_MATCH_1}" PARENT_SCOPE)
    else()
        set(${out_var} 0 PARENT_SCOPE)
    endif()
endfunction()

foreach(section isr_vector text ARM.exidx data bss heap stack ccmram ccm_bss)
    string(REPLACE "." "_" var "${section}")
    section_size("\\.${section}" "size_${var}")
endforeach()

math(EXPR flash_used "${size_isr_vector} + ${size_text} + ${size_ARM_exidx} + ${size_data} + ${size_ccmram}")
math(EXPR sram_used "${size_data} + ${size_bss} + ${size_heap} + ${size_stack}")
math(EXPR ccm_used "${size_ccmram} + ${size_ccm_bss}")

get_filename_component(elf_name "${ELF}" NAME)
message(STATUS "MotorSense size report: ${elf_name}")
message(STATUS "  Flash: ${flash_used} / 524288 bytes (vectors ${size_isr_vector} + text ${size_text} + data ${size_data})")
message(STATUS "  SRAM1+SRAM2: ${sram_used} / 98304 bytes (data ${size_data} + bss ${size_bss} + heap ${size_heap} + stack ${size_stack})")
message(STATUS "  CCM SRAM: ${ccm_used} / 32768 bytes (ccmram ${size_ccmram} + ccm_bss ${size_ccm_bss})")
