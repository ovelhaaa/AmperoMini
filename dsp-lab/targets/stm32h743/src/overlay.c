#include "overlay.h"

#include <stddef.h>

#include "amp_assets.h"
#include "bench.h"
#include "crc32.h"
#include "fault.h"
#include "registers.h"
#include "sha256.h"
#include "system.h"
#include "util.h"

/* Reserved by the linker script at 0x2001B400, exactly 6 KiB. */
uint8_t amp_state[AMP_STATE_SIZE]
    __attribute__((section(".amp_state"), aligned(8), used));

/* Reserved by the linker script at 0x00008000, exactly 32 KiB. */
uint8_t amp_overlay_window[AMP_OVERLAY_SIZE]
    __attribute__((section(".overlay_window"), aligned(8), used));

_Static_assert(sizeof(amp_state) == AMP_STATE_SIZE, "amp_state size mismatch");
_Static_assert(sizeof(amp_overlay_window) == AMP_OVERLAY_SIZE,
               "overlay window size mismatch");

typedef void (*amp_init_fn)(volatile uint16_t *knobs, uint16_t *tap_tempo);
typedef void (*amp_process_fn)(float *data, uint16_t scalar_count,
                               volatile uint16_t *knobs, uint8_t *bypass,
                               uint8_t *module_switch, uint16_t *tap_tempo,
                               uint16_t *ext_param);

typedef struct {
    const char *name;
    amp_init_fn init;
    amp_process_fn process;
    uint32_t magic;
    uint32_t next;
} amp_descriptor;

static const amp_asset *s_asset;
static const amp_descriptor *volatile s_descriptor;
static uint16_t s_params[AMP_PARAM_COUNT];
static uint16_t s_ext_param[AMP_PARAM_COUNT];
static uint16_t s_tempo = 500u;
static uint8_t s_enable = 1u;
static uint8_t s_bypass = 0u;
static bool s_loaded;
static bool s_initialized;
static uint32_t s_last_init_cycles;
static uint32_t s_last_process_cycles;

static const amp_asset *find_asset(uint16_t model_id)
{
    uint32_t index;

    for (index = 0u; index < amp_asset_count; ++index) {
        if (amp_assets[index].model_id == model_id) {
            return &amp_assets[index];
        }
    }
    return NULL;
}

static void zero_state(void)
{
    volatile uint32_t *words = (volatile uint32_t *)amp_state;
    uint32_t index;

    for (index = 0u; index < (AMP_STATE_SIZE / 4u); ++index) {
        words[index] = 0u;
    }
    dsb();
}

void amp_unload(void)
{
    fault_set_phase(AMP_PHASE_UNLOAD);
    zero_state();
    s_descriptor = NULL;
    s_asset = NULL;
    s_loaded = false;
    s_initialized = false;
    fault_set_model(0xFFFFFFFFu);
    fault_set_phase(AMP_PHASE_IDLE);
}

bool amp_load(uint16_t model_id)
{
    const amp_asset *asset;
    const amp_descriptor *descriptor;
    uint32_t base = (uint32_t)(uintptr_t)amp_overlay_window;
    uint32_t end;
    uint32_t init_raw;
    uint32_t process_raw;
    uint8_t digest[SHA256_DIGEST_SIZE];

    fault_set_phase(AMP_PHASE_LOAD);
    if (g_fault.valid != 0u) {
        fault_set_phase(AMP_PHASE_IDLE);
        return false;
    }

    asset = find_asset(model_id);
    if (asset == NULL) {
        fault_set_phase(AMP_PHASE_IDLE);
        return false;
    }
    if (asset->payload == NULL || asset->size < AMP_DESCRIPTOR_WORDS * 4u ||
        asset->size > AMP_OVERLAY_SIZE || (asset->size & 3u) != 0u) {
        fault_set_phase(AMP_PHASE_IDLE);
        return false;
    }
    if (amp_asset_count == 0u || base != AMP_OVERLAY_BASE ||
        base + asset->size > AMP_OVERLAY_BASE + AMP_OVERLAY_SIZE ||
        (uint32_t)(uintptr_t)amp_state != AMP_STATE_BASE) {
        fault_set_phase(AMP_PHASE_IDLE);
        return false;
    }

    /* A model change starts from a clean state slot. */
    zero_state();
    s_loaded = false;
    s_initialized = false;
    s_descriptor = NULL;

    memcpy(amp_overlay_window, asset->payload, asset->size);
    dcache_clean_range(amp_overlay_window, asset->size);
    icache_invalidate_all();
    dsb();
    isb();

    if (crc32(amp_overlay_window, asset->size) != asset->crc32) {
        fault_set_phase(AMP_PHASE_IDLE);
        return false;
    }
    sha256(amp_overlay_window, asset->size, digest);
    if (memcmp(digest, asset->sha256, SHA256_DIGEST_SIZE) != 0) {
        fault_set_phase(AMP_PHASE_IDLE);
        return false;
    }

    descriptor = (const amp_descriptor *)amp_overlay_window;
    end = base + asset->size;
    if (descriptor->magic != AMP_DESCRIPTOR_MAGIC || descriptor->next != 0u) {
        fault_set_phase(AMP_PHASE_IDLE);
        return false;
    }
    if ((uint32_t)(uintptr_t)descriptor->name < base ||
        (uint32_t)(uintptr_t)descriptor->name >= end) {
        fault_set_phase(AMP_PHASE_IDLE);
        return false;
    }
    init_raw = (uint32_t)(uintptr_t)descriptor->init;
    process_raw = (uint32_t)(uintptr_t)descriptor->process;
    if ((init_raw & 1u) == 0u || (process_raw & 1u) == 0u) {
        fault_set_phase(AMP_PHASE_IDLE);
        return false;
    }
    init_raw &= ~1u;
    process_raw &= ~1u;
    if (init_raw < base || init_raw >= end ||
        process_raw < base || process_raw >= end) {
        fault_set_phase(AMP_PHASE_IDLE);
        return false;
    }

    s_asset = asset;
    s_descriptor = descriptor;
    s_loaded = true;
    s_initialized = false;
    if (asset->parameter_count != 0u && asset->defaults != NULL) {
        uint32_t count = asset->parameter_count;
        uint32_t index;
        if (count > AMP_PARAM_COUNT) {
            count = AMP_PARAM_COUNT;
        }
        for (index = 0u; index < count; ++index) {
            s_params[index] = asset->defaults[index];
        }
        for (; index < AMP_PARAM_COUNT; ++index) {
            s_params[index] = 0u;
        }
    }
    fault_set_model(model_id);
    fault_set_phase(AMP_PHASE_IDLE);
    return true;
}

static bool amp_init_with_phase(const uint16_t *params, uint32_t phase)
{
    amp_init_fn entry;
    uint32_t start;

    fault_set_phase(phase);
    if (!s_loaded || s_descriptor == NULL) {
        fault_set_phase(AMP_PHASE_IDLE);
        return false;
    }
    if (params != NULL) {
        uint32_t index;
        for (index = 0u; index < AMP_PARAM_COUNT; ++index) {
            s_params[index] = params[index];
        }
    }

    zero_state();
    dsb();
    isb();
    __asm volatile("vmsr fpscr, %0" ::"r"(0u) : "memory");
    dsb();
    isb();

    entry = (amp_init_fn)(uintptr_t)s_descriptor->init;
    start = bench_now();
    entry((volatile uint16_t *)s_params, &s_tempo);
    s_last_init_cycles = (uint32_t)(bench_now() - start);
    bench_record_init(s_last_init_cycles);

    s_initialized = true;
    fault_set_phase(AMP_PHASE_IDLE);
    return true;
}

bool amp_init(const uint16_t *params)
{
    return amp_init_with_phase(params, AMP_PHASE_INIT);
}

bool amp_process(float *interleaved, uint16_t frames)
{
    amp_process_fn entry;
    uint32_t start;

    fault_set_phase(AMP_PHASE_PROCESS);
    if (!s_loaded || !s_initialized || s_descriptor == NULL) {
        fault_set_phase(AMP_PHASE_IDLE);
        return false;
    }
    if (interleaved == NULL || frames != AMP_FRAMES_PER_BLOCK ||
        (((uintptr_t)interleaved & 3u) != 0u)) {
        fault_set_phase(AMP_PHASE_IDLE);
        return false;
    }

    __asm volatile("vmsr fpscr, %0" ::"r"(0u) : "memory");
    dsb();
    isb();

    entry = (amp_process_fn)(uintptr_t)s_descriptor->process;
    start = bench_now();
    /*
     * The original ABI takes four register arguments and three stack
     * arguments: module_switch, tap_tempo and ext_param.  GCC passes the
     * stack arguments in ascending order and keeps SP 8-byte aligned.
     */
    entry(interleaved, (uint16_t)AMP_SCALARS_PER_BLOCK,
          (volatile uint16_t *)s_params, &s_bypass, &s_enable, &s_tempo,
          s_ext_param);
    s_last_process_cycles = (uint32_t)(bench_now() - start);
    bench_record_process(s_last_process_cycles);

    fault_set_phase(AMP_PHASE_IDLE);
    return true;
}

bool amp_set_params(const uint16_t *params)
{
    if (!s_loaded || params == NULL) {
        fault_set_phase(AMP_PHASE_IDLE);
        return false;
    }
    {
        uint32_t index;
        for (index = 0u; index < AMP_PARAM_COUNT; ++index) {
            s_params[index] = params[index];
        }
    }
    /* Parameter updates restart the model from a clean state slot. */
    return amp_init_with_phase(s_params, AMP_PHASE_PARAMS);
}

bool amp_reset(void)
{
    if (!s_loaded) {
        fault_set_phase(AMP_PHASE_IDLE);
        return false;
    }
    return amp_init_with_phase(s_params, AMP_PHASE_RESET);
}

void amp_set_tempo(uint16_t tempo)
{
    s_tempo = tempo;
}

void amp_set_enable(uint8_t enable)
{
    s_enable = (enable != 0u) ? 1u : 0u;
}

void amp_set_bypass(uint8_t bypass)
{
    s_bypass = bypass;
}

uint16_t amp_loaded_model(void)
{
    return (s_asset != NULL) ? s_asset->model_id : 0xFFFFu;
}

bool amp_is_loaded(void)
{
    return s_loaded;
}

bool amp_is_initialized(void)
{
    return s_initialized;
}

const char *amp_loaded_name(void)
{
    return (s_asset != NULL) ? s_asset->name : "";
}

bool amp_model_available(uint16_t model_id)
{
    return find_asset(model_id) != NULL;
}

bool amp_asset_info(uint16_t model_id, amp_asset_info_t *info)
{
    const amp_asset *asset = find_asset(model_id);

    if (asset == NULL || info == NULL) {
        return false;
    }
    info->model_id = asset->model_id;
    info->parameter_count = asset->parameter_count;
    info->name = asset->name;
    info->size = asset->size;
    info->crc32 = asset->crc32;
    memcpy(info->sha256, asset->sha256, SHA256_DIGEST_SIZE);
    info->init_address = asset->init;
    info->process_address = asset->process;
    info->patch_count = asset->patch_count;
    info->original_size = asset->original_size;
    return true;
}

uint32_t amp_last_init_cycles(void)
{
    return s_last_init_cycles;
}

uint32_t amp_last_process_cycles(void)
{
    return s_last_process_cycles;
}
