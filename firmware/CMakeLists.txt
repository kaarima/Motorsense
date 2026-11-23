include(${CMAKE_CURRENT_SOURCE_DIR}/cmake/cmsis.cmake)

set(FIRMWARE_SOURCES
    app/main.c
    app/vibration.c
    drivers/clock.c
    drivers/iis3dwb.c
    drivers/spi.c
    drivers/uart.c
    startup/startup.c
)

set(VERSION_HEADER "${CMAKE_CURRENT_BINARY_DIR}/generated/fw_version.h")
add_custom_target(firmware-version
    COMMAND ${CMAKE_COMMAND}
        -DREPOSITORY=${CMAKE_SOURCE_DIR}
        -DOUTPUT=${VERSION_HEADER}
        -P ${CMAKE_SOURCE_DIR}/firmware/cmake/write_version.cmake
    BYPRODUCTS "${VERSION_HEADER}"
    VERBATIM
)

# acq_source selects the acquisition path (DMA or the polling baseline);
# detector is 1 to link the on-MCU anomaly detector (Decision 009).
function(add_firmware_image target_name output_name acq_source acq_mode detector)
    set(sources ${FIRMWARE_SOURCES} ${acq_source})
    if(detector)
        list(APPEND sources app/detector.c app/health_frames.c drivers/fdcan.c ${CMSIS_DSP_SOURCES})
    endif()
    add_executable(${target_name} ${sources})
    target_compile_definitions(${target_name} PRIVATE
        MOTORSENSE_ACQ_MODE="${acq_mode}"
        MOTORSENSE_DETECTOR=${detector}
    )
    add_dependencies(${target_name} firmware-version)
    target_include_directories(${target_name} PRIVATE
        "${CMAKE_CURRENT_SOURCE_DIR}/include"
        "${CMAKE_CURRENT_BINARY_DIR}/generated"
    )
    target_include_directories(${target_name} SYSTEM PRIVATE ${CMSIS_DSP_INCLUDE_DIRS})

    target_compile_options(${target_name} PRIVATE
        -mcpu=cortex-m4
        -mthumb
        -mfpu=fpv4-sp-d16
        -mfloat-abi=hard
        -O2
        -g
        -ffreestanding
        -fdata-sections
        -ffunction-sections
        -fno-common
        -Wall
        -Wextra
        -Werror
    )

    target_link_options(${target_name} PRIVATE
        -mcpu=cortex-m4
        -mthumb
        -mfpu=fpv4-sp-d16
        -mfloat-abi=hard
        -nostartfiles
        --specs=nano.specs
        --specs=nosys.specs
        -Wl,--gc-sections
        -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/${output_name}.map
        -T${CMAKE_CURRENT_SOURCE_DIR}/linker/stm32g474.ld
    )
    target_link_libraries(${target_name} PRIVATE m)

    set_target_properties(${target_name} PROPERTIES
        OUTPUT_NAME ${output_name}
        SUFFIX .elf
    )
endfunction()

add_firmware_image(motorsense motorsense app/acquisition_dma.c dma 1)
add_firmware_image(motorsense_polling motorsense_polling app/acquisition_polling.c polling 0)
add_firmware_image(motorsense_fault_test motorsense_fault_test app/acquisition_dma.c dma 0)
target_compile_definitions(motorsense_fault_test PRIVATE MOTORSENSE_TEST_HARDFAULT=1)

add_custom_target(size-report ALL
    COMMAND ${CMAKE_COMMAND}
        -DELF=$<TARGET_FILE:motorsense>
        -DSIZE=${CMAKE_SIZE}
        -P ${CMAKE_SOURCE_DIR}/firmware/cmake/report_size.cmake
    COMMAND ${CMAKE_COMMAND}
        -DELF=$<TARGET_FILE:motorsense_polling>
        -DSIZE=${CMAKE_SIZE}
        -P ${CMAKE_SOURCE_DIR}/firmware/cmake/report_size.cmake
    COMMAND ${CMAKE_COMMAND}
        -DELF=$<TARGET_FILE:motorsense_fault_test>
        -DSIZE=${CMAKE_SIZE}
        -P ${CMAKE_SOURCE_DIR}/firmware/cmake/report_size.cmake
    DEPENDS motorsense motorsense_polling motorsense_fault_test
    VERBATIM
)
