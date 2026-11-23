# Pinned CMSIS dependencies (Decision 009). Release tarballs, verified by SHA-256.
include(FetchContent)

FetchContent_Declare(cmsis_dsp
    URL https://github.com/ARM-software/CMSIS-DSP/archive/refs/tags/v1.16.2.tar.gz
    URL_HASH SHA256=725c006d9120a71c462124c3becdae2600fa318d0a86b07150e236a6fc757fa6
    SOURCE_SUBDIR do-not-add)
FetchContent_Declare(cmsis_core
    URL https://github.com/ARM-software/CMSIS_6/archive/refs/tags/v6.1.0.tar.gz
    URL_HASH SHA256=d8a044e4b50b7112476d6855a12c729ae2b70b3f77a2a038c23890e9a3515973
    SOURCE_SUBDIR do-not-add)
FetchContent_MakeAvailable(cmsis_dsp cmsis_core)

# Only the 8,192-point Q15 real FFT path is compiled; --gc-sections drops the
# tables of every other size.
set(CMSIS_DSP_SOURCES
    ${cmsis_dsp_SOURCE_DIR}/Source/TransformFunctions/arm_rfft_q15.c
    ${cmsis_dsp_SOURCE_DIR}/Source/TransformFunctions/arm_rfft_init_q15.c
    ${cmsis_dsp_SOURCE_DIR}/Source/TransformFunctions/arm_cfft_q15.c
    ${cmsis_dsp_SOURCE_DIR}/Source/TransformFunctions/arm_cfft_init_q15.c
    ${cmsis_dsp_SOURCE_DIR}/Source/TransformFunctions/arm_cfft_radix4_q15.c
    ${cmsis_dsp_SOURCE_DIR}/Source/TransformFunctions/arm_bitreversal2.c
    ${cmsis_dsp_SOURCE_DIR}/Source/BasicMathFunctions/arm_shift_q15.c
    ${cmsis_dsp_SOURCE_DIR}/Source/CommonTables/arm_common_tables.c
    ${cmsis_dsp_SOURCE_DIR}/Source/CommonTables/arm_const_structs.c
)
set(CMSIS_DSP_INCLUDE_DIRS
    ${cmsis_dsp_SOURCE_DIR}/Include
    ${cmsis_dsp_SOURCE_DIR}/PrivateInclude
    ${cmsis_core_SOURCE_DIR}/CMSIS/Core/Include
)
