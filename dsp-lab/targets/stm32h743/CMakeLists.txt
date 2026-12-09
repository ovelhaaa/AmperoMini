cmake_minimum_required(VERSION 3.20)

project(ampero_stm32h743 LANGUAGES C ASM)

# ---------------------------------------------------------------------------
# Paths and local asset generation
# ---------------------------------------------------------------------------
get_filename_component(REPO_ROOT "${CMAKE_CURRENT_SOURCE_DIR}/../../.." REALPATH)
set(LAB_ROOT "${REPO_ROOT}/dsp-lab")
set(ASSET_TOOL "${LAB_ROOT}/tools/prepare_firmware_assets.py")
set(LINKER_SCRIPT "${CMAKE_CURRENT_SOURCE_DIR}/linker/stm32h743vit6.ld")
set(BUILD_GEN_DIR "${CMAKE_CURRENT_BINARY_DIR}/generated")
# Generated assets live inside the build directory, so two profiles (for
# example a complete and a test-only build) can coexist without racing on the
# source tree.  The tracked tree never contains payloads.
set(ASSETS_DIR "${BUILD_GEN_DIR}/assets")
file(MAKE_DIRECTORY "${BUILD_GEN_DIR}")
file(MAKE_DIRECTORY "${ASSETS_DIR}")

find_package(Python3 COMPONENTS Interpreter REQUIRED)
find_program(SYNTHETIC_OBJCOPY arm-none-eabi-objcopy REQUIRED)
find_program(AMP_ARM_GCC arm-none-eabi-gcc REQUIRED)

# Asset profiles.  A missing required asset is a configure-time error, never a
# silently non-functional firmware image.  "dev" is the explicit opt-in for an
# image whose allow-list may be empty.
set(AMP_ASSET_PROFILE "priority" CACHE STRING
    "Asset profile: complete, priority, local, dev or test")
set_property(CACHE AMP_ASSET_PROFILE PROPERTY STRINGS
    complete priority local dev test)
set(AMP_ASSET_MODELS "" CACHE STRING
    "Comma-separated AMP ids for AMP_ASSET_PROFILE=local")

set(ASSET_ARGS --root "${REPO_ROOT}")
if(AMP_ASSET_PROFILE STREQUAL "complete")
    list(APPEND ASSET_ARGS --models all --require-count 55)
elseif(AMP_ASSET_PROFILE STREQUAL "priority")
    list(APPEND ASSET_ARGS --models priority --require-count 6)
elseif(AMP_ASSET_PROFILE STREQUAL "local")
    if(AMP_ASSET_MODELS STREQUAL "")
        message(FATAL_ERROR
            "AMP_ASSET_PROFILE=local requires -DAMP_ASSET_MODELS=0,2,25,...")
    endif()
    list(APPEND ASSET_ARGS --models "${AMP_ASSET_MODELS}")
elseif(AMP_ASSET_PROFILE STREQUAL "dev")
    list(APPEND ASSET_ARGS --models all --allow-empty)
elseif(AMP_ASSET_PROFILE STREQUAL "test")
    set(SYNTHETIC_JSON "${BUILD_GEN_DIR}/synthetic_overlay.json")
    execute_process(
        COMMAND "${Python3_EXECUTABLE}" -B
                "${LAB_ROOT}/tools/build_synthetic_overlay.py"
                --cc "${AMP_ARM_GCC}"
                --objcopy "${SYNTHETIC_OBJCOPY}"
                --out "${BUILD_GEN_DIR}/synthetic_overlay.bin"
                --json-out "${SYNTHETIC_JSON}"
        RESULT_VARIABLE SYNTHETIC_RESULT
        OUTPUT_VARIABLE SYNTHETIC_STDOUT
        ERROR_VARIABLE SYNTHETIC_STDERR
    )
    if(NOT SYNTHETIC_RESULT EQUAL 0)
        message(FATAL_ERROR
            "build_synthetic_overlay.py failed (${SYNTHETIC_RESULT}):\n"
            "${SYNTHETIC_STDERR}")
    endif()
    message(STATUS "synthetic asset: ${SYNTHETIC_STDOUT}")
    list(APPEND ASSET_ARGS --models none --synthetic-json "${SYNTHETIC_JSON}"
         --require-count 1)
else()
    message(FATAL_ERROR
        "unknown AMP_ASSET_PROFILE=${AMP_ASSET_PROFILE}; use complete, priority, "
        "local, dev or test")
endif()
list(APPEND ASSET_ARGS --profile "${AMP_ASSET_PROFILE}"
     --target-dir "${ASSETS_DIR}")

# Re-run CMake when local payloads, manifests or the synthetic-fixture inputs
# change.  Without these entries a plain `cmake --build` can keep flashing an
# old fixture while the host tools use the edited one.
file(GLOB LOCAL_PAYLOADS CONFIGURE_DEPENDS
    "${LAB_ROOT}/build/overlays/AMP_*_itcm.bin")
file(GLOB LOCAL_MANIFESTS CONFIGURE_DEPENDS
    "${LAB_ROOT}/reports/relocation/manifests/AMP_*.json")
set(SYNTHETIC_INPUTS
    "${LAB_ROOT}/tools/build_synthetic_overlay.py"
    "${CMAKE_CURRENT_SOURCE_DIR}/test_assets/synthetic_overlay.c"
    "${CMAKE_CURRENT_SOURCE_DIR}/test_assets/synthetic_link.ld")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS
    ${ASSET_TOOL} ${LOCAL_PAYLOADS} ${LOCAL_MANIFESTS} ${SYNTHETIC_INPUTS})

execute_process(
    COMMAND "${Python3_EXECUTABLE}" -B "${ASSET_TOOL}" ${ASSET_ARGS}
    RESULT_VARIABLE ASSET_RESULT
    OUTPUT_VARIABLE ASSET_STDOUT
    ERROR_VARIABLE ASSET_STDERR
)
if(NOT ASSET_RESULT EQUAL 0)
    message(FATAL_ERROR
        "prepare_firmware_assets.py failed for profile ${AMP_ASSET_PROFILE} "
        "(${ASSET_RESULT}):\n${ASSET_STDERR}")
endif()
message(STATUS "assets[${AMP_ASSET_PROFILE}]: ${ASSET_STDOUT}")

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
    src/param_bank.c
    src/bench.c
    src/fault.c
    src/selftest.c
    src/protocol.c
    src/util.c
    src/main.c
    ${LAB_ROOT}/cab/portable_cab.c
    "${ASSETS_DIR}/amp_assets.c"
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
    "${LAB_ROOT}/cab"
)

option(AMP_CLOCK_FORCE_CONSERVATIVE
    "Force the 400 MHz VOS1 clock plan even when 480 MHz is requested" OFF)
option(AMP_CLOCK_ALLOW_480
    "Opt in to the 480 MHz VOS0 plan (revision-V only; still validated at run time)" OFF)
option(AMP_ENABLE_IWDG
    "Enable the independent watchdog (diagnostic firmware)" OFF)

if(AMP_CLOCK_FORCE_CONSERVATIVE)
    target_compile_definitions(firmware PRIVATE AMP_CLOCK_FORCE_CONSERVATIVE=1)
endif()
if(AMP_CLOCK_ALLOW_480)
    target_compile_definitions(firmware PRIVATE AMP_CLOCK_ALLOW_480=1)
endif()
if(AMP_ENABLE_IWDG)
    target_compile_definitions(firmware PRIVATE AMP_ENABLE_IWDG=1)
endif()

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
