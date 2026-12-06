cmake_minimum_required(VERSION 3.20)

project(ampero_stm32h743 LANGUAGES C ASM)

# ---------------------------------------------------------------------------
# Paths and local asset generation
# ---------------------------------------------------------------------------
get_filename_component(REPO_ROOT "${CMAKE_CURRENT_SOURCE_DIR}/../../.." REALPATH)
set(LAB_ROOT "${REPO_ROOT}/dsp-lab")
set(ASSET_TOOL "${LAB_ROOT}/tools/prepare_firmware_assets.py")
set(ASSETS_DIR "${CMAKE_CURRENT_SOURCE_DIR}/assets")
set(LINKER_SCRIPT "${CMAKE_CURRENT_SOURCE_DIR}/linker/stm32h743vit6.ld")
set(BUILD_GEN_DIR "${CMAKE_CURRENT_BINARY_DIR}/generated")
file(MAKE_DIRECTORY "${BUILD_GEN_DIR}")

find_package(Python3 COMPONENTS Interpreter REQUIRED)

# Re-run CMake when local payloads or manifests change.
file(GLOB LOCAL_PAYLOADS CONFIGURE_DEPENDS
    "${LAB_ROOT}/build/overlays/AMP_*_itcm.bin")
file(GLOB LOCAL_MANIFESTS CONFIGURE_DEPENDS
    "${LAB_ROOT}/reports/relocation/manifests/AMP_*.json")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS
    ${ASSET_TOOL} ${LOCAL_PAYLOADS} ${LOCAL_MANIFESTS})

execute_process(
    COMMAND "${Python3_EXECUTABLE}" -B "${ASSET_TOOL}"
            --root "${REPO_ROOT}"
            --models priority
            --allow-empty
            --target-dir "${ASSETS_DIR}"
    RESULT_VARIABLE ASSET_RESULT
    OUTPUT_VARIABLE ASSET_STDOUT
    ERROR_VARIABLE ASSET_STDERR
)
if(NOT ASSET_RESULT EQUAL 0)
    message(FATAL_ERROR
        "prepare_firmware_assets.py failed (${ASSET_RESULT}):\n${ASSET_STDERR}")
endif()
message(STATUS "assets: ${ASSET_STDOUT}")

# Build id: short git revision, or "local" outside a git checkout.
execute_process(
    COMMAND git rev-parse --short=12 HEAD
    WORKING_DIRECTORY "${REPO_ROOT}"
    RESULT_VARIABLE GIT_RESULT
    OUTPUT_VARIABLE GIT_REVISION
    ERROR_QUIET
    OUTPUT_STRIP_TRAILING_WHITESPACE
)
if(NOT GIT_RESULT EQUAL 0 OR GIT_REVISION STREQUAL "")
    set(AMP_BUILD_ID "local:unknown")
else()
    set(AMP_BUILD_ID "git:${GIT_REVISION}")
endif()
set(BUILD_ID_HEADER "${BUILD_GEN_DIR}/amp_build_id.h")
string(CONCAT BUILD_ID_CONTENT
    "/* Generated at configure time. */\n"
    "#ifndef AMP_BUILD_ID_H\n#define AMP_BUILD_ID_H\n"
    "#define AMP_BUILD_ID \"${AMP_BUILD_ID}\"\n"
    "#endif\n")
if(EXISTS "${BUILD_ID_HEADER}")
    file(READ "${BUILD_ID_HEADER}" BUILD_ID_EXISTING)
else()
    set(BUILD_ID_EXISTING "")
endif()
if(NOT BUILD_ID_EXISTING STREQUAL BUILD_ID_CONTENT)
    file(WRITE "${BUILD_ID_HEADER}" "${BUILD_ID_CONTENT}")
endif()
message(STATUS "build id: ${AMP_BUILD_ID}")

# ---------------------------------------------------------------------------
# Firmware target
# ---------------------------------------------------------------------------
add_executable(firmware
    src/startup_stm32h743.S
    src/system.c
    src/uart.c
    src/crc32.c
    src/sha256.c
    src/overlay.c
    src/bench.c
    src/fault.c
    src/protocol.c
    src/util.c
    src/main.c
    assets/amp_assets.c
)

set_target_properties(firmware PROPERTIES
    OUTPUT_NAME firmware
    SUFFIX ".elf"
    LINK_DEPENDS "${LINKER_SCRIPT}"
)

target_include_directories(firmware PRIVATE
    "${CMAKE_CURRENT_SOURCE_DIR}/include"
    "${ASSETS_DIR}"
    "${BUILD_GEN_DIR}"
)

target_compile_options(firmware PRIVATE
    $<$<COMPILE_LANGUAGE:C>:
        -mcpu=cortex-m7
        -mthumb
        -mfpu=fpv5-d16
        -mfloat-abi=hard
        -O2
        -ffunction-sections
        -fdata-sections
        -ffreestanding
        -fno-common
        -Wall
        -Wextra
        -std=gnu11>
    $<$<COMPILE_LANGUAGE:ASM>:
        -mcpu=cortex-m7
        -mthumb
        -mfpu=fpv5-d16
        -mfloat-abi=hard>
)

set_source_files_properties(src/startup_stm32h743.S PROPERTIES LANGUAGE ASM)

target_link_options(firmware PRIVATE
    -mcpu=cortex-m7
    -mthumb
    -mfpu=fpv5-d16
    -mfloat-abi=hard
    -nostdlib
    -T${LINKER_SCRIPT}
    -Wl,--gc-sections
    -Wl,--cref
    -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/firmware.map
    -Wl,--print-memory-usage
)
target_link_libraries(firmware PRIVATE gcc)

find_program(ARM_OBJCOPY arm-none-eabi-objcopy REQUIRED)
find_program(ARM_SIZE arm-none-eabi-size REQUIRED)
find_program(ARM_READELF arm-none-eabi-readelf REQUIRED)
find_program(ARM_NM arm-none-eabi-nm REQUIRED)

set(FIRMWARE_ELF "${CMAKE_CURRENT_BINARY_DIR}/firmware.elf")
set(FIRMWARE_BIN "${CMAKE_CURRENT_BINARY_DIR}/firmware.bin")
set(FIRMWARE_HEX "${CMAKE_CURRENT_BINARY_DIR}/firmware.hex")
set(FIRMWARE_MAP "${CMAKE_CURRENT_BINARY_DIR}/firmware.map")

add_custom_command(TARGET firmware POST_BUILD
    COMMAND "${ARM_OBJCOPY}" -O binary "${FIRMWARE_ELF}" "${FIRMWARE_BIN}"
    COMMAND "${ARM_OBJCOPY}" -O ihex "${FIRMWARE_ELF}" "${FIRMWARE_HEX}"
    COMMAND "${ARM_SIZE}" --format=berkeley "${FIRMWARE_ELF}"
    COMMAND "${Python3_EXECUTABLE}" -B
            "${CMAKE_CURRENT_SOURCE_DIR}/tools/check_map.py"
            --elf "${FIRMWARE_ELF}"
            --map "${FIRMWARE_MAP}"
            --readelf "${ARM_READELF}"
            --nm "${ARM_NM}"
    COMMENT "Producing .bin/.hex and checking the memory map"
)

# Convenience target for a standalone layout check.
add_custom_target(check_map
    COMMAND "${Python3_EXECUTABLE}" -B
            "${CMAKE_CURRENT_SOURCE_DIR}/tools/check_map.py"
            --elf "${FIRMWARE_ELF}"
            --map "${FIRMWARE_MAP}"
            --readelf "${ARM_READELF}"
            --nm "${ARM_NM}"
    DEPENDS firmware
    COMMENT "Checking .amp_state, overlay window and memory regions"
)
