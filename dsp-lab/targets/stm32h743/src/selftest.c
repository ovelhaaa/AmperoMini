#include "selftest.h"

#include <stddef.h>

#include "amp_assets.h"
#include "bench.h"
#include "crc32.h"
#include "overlay.h"
#include "portable_cab.h"
#include "registers.h"
#include "system.h"
#include "util.h"

/* 4 KiB of otherwise unused DTCM for the read/write memory test. */
uint8_t dtcm_scratch[4096]
    __attribute__((section(".dtcm_scratch"), aligned(8), used));
/* AXI scratch, explicitly placed in .bss (AXI SRAM). */
static uint32_t s_axi_scratch[64] __attribute__((aligned(8)));
/* Portable cabinet state, allocated statically: no heap, no run-time malloc. */
static uint8_t s_cab_state[PORTABLE_CAB_STATE_BYTES] __attribute__((aligned(8)));
static bool s_cab_ready;
static selftest_report s_boot_report;

static void report_reset(selftest_report *report, uint32_t groups)
{
    memset(report, 0, sizeof(*report));
    report->magic = AMP_SELFTEST_MAGIC;
    report->flags = groups;
}

static void record(selftest_report *report, bool passed)
{
    report->checks += 1u;
    if (!passed) {
        report->failures += 1u;
    }
}

static bool pattern_test(volatile uint32_t *words, uint32_t count, uint32_t seed)
{
    uint32_t index;
    uint32_t value;
    uint32_t result = 1u;

    for (index = 0u; index < count; ++index) {
        words[index] = seed ^ (index * 0x9E3779B9u);
    }
    for (index = 0u; index < count; ++index) {
        if (words[index] != (seed ^ (index * 0x9E3779B9u))) {
            result = 0u;
        }
    }
    for (index = 0u; index < count; ++index) {
        value = 1u << (index & 31u);
        words[index] = value;
        if (words[index] != value) {
            result = 0u;
        }
    }
    for (index = 0u; index < count; ++index) {
        words[index] = 0u;
        if (words[index] != 0u) {
            result = 0u;
        }
    }
    return result != 0u;
}

static bool test_memory(selftest_report *report)
{
    bool axi;
    bool dtcm;
    bool itcm;
    bool flash;
    const uint32_t *vectors = (const uint32_t *)(uintptr_t)FLASH_BASE;
    uint32_t initial_sp = vectors[0];
    uint32_t reset = vectors[1];

    axi = pattern_test((volatile uint32_t *)s_axi_scratch, 64u, 0xA5A5A5A5u);
    dtcm = pattern_test((volatile uint32_t *)dtcm_scratch, 1024u, 0x5A5A5A5Au);
    /* The lower 32 KiB of ITCM is not used by this image (the overlay owns the
     * upper window), so a small pattern is safe there. */
    itcm = pattern_test((volatile uint32_t *)(uintptr_t)ITCM_BASE, 64u, 0xC001D00Du);
    flash = (initial_sp >= DTCM_BASE) && (initial_sp <= DTCM_BASE + DTCM_SIZE) &&
            ((initial_sp & 7u) == 0u) && (reset >= FLASH_BASE) &&
            (reset < FLASH_BASE + FLASH_SIZE) && ((reset & 1u) != 0u);
    report->detail[0] = axi ? 1u : 0u;
    report->detail[1] = dtcm ? 1u : 0u;
    report->detail[2] = itcm ? 1u : 0u;
    report->detail[3] = flash ? 1u : 0u;
    record(report, axi);
    record(report, dtcm);
    record(report, itcm);
    record(report, flash);
    return axi && dtcm && itcm && flash;
}

static bool test_fpu(selftest_report *report)
{
    volatile float a = 1.5f;
    volatile float b = 2.25f;
    volatile float c;
    uint32_t bits = 0u;
    uint32_t fpscr = 0u;
    bool ok;

    c = a * b + 1.0f;
    memcpy(&bits, (const void *)&c, sizeof(bits));
    __asm volatile("vmsr fpscr, %0" ::"r"(0x01000000u) : "memory");
    __asm volatile("vmrs %0, fpscr" : "=r"(fpscr)::"memory");
    __asm volatile("vmsr fpscr, %0" ::"r"(0u) : "memory");
    report->detail[4] = bits;
    report->detail[5] = fpscr;
    /* 4.375f == 0x408C0000; FZ is FPSCR bit 24 (0x01000000), not bit 22. */
    ok = (bits == 0x408C0000u) && ((fpscr & 0x01000000u) != 0u);
    record(report, ok);
    return ok;
}

static bool test_clock(selftest_report *report)
{
    const amp_clock_plan *plan = clock_active_plan();
    bool ok;

    report->detail[6] = g_clock.flags;
    report->detail[7] = g_clock.sysclk_hz;
    report->detail[8] = g_clock.hclk_hz;
    report->detail[9] = g_clock.pll_vco_hz;
    ok = (plan != NULL) && amp_clock_plan_valid(plan) &&
         clock_matches_plan(plan) &&
         !clock_is_fallback() &&
         (g_clock.sysclk_hz == plan->sysclk_hz) &&
         (g_clock.hclk_hz == plan->hclk_hz) &&
         (g_clock.pclk1_hz == plan->pclk1_hz) &&
         (g_clock.pclk2_hz == plan->pclk2_hz) &&
         (g_clock.pclk4_hz == plan->pclk4_hz) &&
         (plan->profile == AMP_CLOCK_PROFILE_HSI ||
          (g_clock.pll_vco_hz >= AMP_PLL_VCO_WIDE_MIN_HZ &&
           g_clock.pll_vco_hz <= AMP_PLL_VCO_WIDE_MAX_HZ));
    record(report, ok);
    return ok;
}

static bool test_stack(selftest_report *report)
{
    bool ok = stack_instrumentation_ok();

    report->detail[10] = stack_size_bytes();
    report->detail[11] = stack_high_water_bytes();
    report->detail[12] = stack_free_bytes();
    if (ok) {
        record(report, true);
        return true;
    }
    record(report, false);
    return false;
}

static bool test_dwt(selftest_report *report)
{
    uint32_t start = bench_now();
    uint32_t end;
    volatile uint32_t spin;

    for (spin = 0u; spin < 10000u; ++spin) {
        nop();
    }
    end = bench_now();
    record(report, g_dwt_ok && end != start);
    return g_dwt_ok && end != start;
}

static bool float_is_finite(float value)
{
    uint32_t bits;
    memcpy(&bits, &value, sizeof(bits));
    return (bits & 0x7F800000u) != 0x7F800000u;
}

static void fill_block(float *block, uint32_t kind, uint32_t seed)
{
    uint32_t index;
    uint32_t lcg = seed;

    for (index = 0u; index < 128u; ++index) {
        float value = 0.0f;
        lcg = lcg * 1664525u + 1013904223u;
        if (kind == 0u) {
            value = 0.0f;
        } else if (kind == 1u) {
            value = (index == 0u) ? 0.5f : 0.0f;
        } else if (kind == 2u) {
            value = ((float)((lcg >> 8) & 0xFFFFu) / 32768.0f) - 1.0f;
            value *= 0.25f;
        } else {
            value = ((index & 1u) == 0u) ? 0.2f : -0.2f;
        }
        block[index] = value;
    }
}

static bool test_overlay(selftest_report *report)
{
    bool loaded_now = false;
    bool ok = true;
    uint32_t block_index;
    uint32_t sample;
    uint32_t crc = 0xFFFFFFFFu;
    uint16_t selected_model;
    float audio[128];

    if (!amp_is_loaded()) {
        uint32_t index;
        bool found = false;
        for (index = 0u; index < amp_asset_count; ++index) {
            if (amp_load(amp_assets[index].model_id)) {
                found = true;
                loaded_now = true;
                break;
            }
        }
        if (!found) {
            report->detail[13] = 0xFFFFFFFFu;
            record(report, false);
            return false;
        }
    }
    selected_model = amp_loaded_model();
    /* Keep an already selected model selected.  Only initialize it if the
     * caller had not done so; never replace it with the first asset. */
    if (!amp_is_initialized() && !amp_init(NULL)) {
        report->detail[13] = (uint32_t)selected_model;
        record(report, false);
        if (loaded_now) {
            amp_unload();
        }
        return false;
    }
    if (amp_loaded_model() != selected_model) {
        ok = false;
    }
    report->detail[13] = (uint32_t)amp_loaded_model();
    for (block_index = 0u; block_index < 4u; ++block_index) {
        fill_block(audio, block_index, 0x12345678u + block_index);
        if (!amp_process(audio, AMP_FRAMES_PER_BLOCK)) {
            ok = false;
            break;
        }
        for (sample = 0u; sample < 128u; ++sample) {
            if (!float_is_finite(audio[sample])) {
                ok = false;
            }
        }
        crc = crc32_update(crc, audio, sizeof(audio));
    }
    report->detail[14] = 4u;
    report->detail[15] = crc ^ 0xFFFFFFFFu;
    report->detail[16] = 128u * 4u;
    record(report, ok);
    if (loaded_now) {
        amp_unload();
    }
    return ok;
}

static bool test_cab(selftest_report *report)
{
    float ir[64];
    float audio[128];
    uint32_t index;
    uint32_t crc;
    bool ok;

    if (!s_cab_ready) {
        if (!portable_cab_init(s_cab_state, sizeof(s_cab_state), 44100.0f)) {
            record(report, false);
            return false;
        }
        s_cab_ready = true;
    }
    memset(ir, 0, sizeof(ir));
    ir[0] = 0.5f;
    ir[1] = 0.25f;
    ir[2] = 0.125f;
    if (!portable_cab_set_ir(ir, 64u)) {
        record(report, false);
        return false;
    }
    memset(audio, 0, sizeof(audio));
    audio[0] = 1.0f;
    portable_cab_process(audio, 64u);
    report->detail[17] = (uint32_t)(audio[0] * 1000000.0f);
    report->detail[18] = (uint32_t)(audio[2] * 1000000.0f);
    report->detail[19] = (uint32_t)(audio[4] * 1000000.0f);
    ok = (audio[0] > 0.4999f && audio[0] < 0.5001f) &&
         (audio[1] > 0.4999f && audio[1] < 0.5001f) &&
         (audio[2] > 0.2499f && audio[2] < 0.2501f) &&
         (audio[3] > 0.2499f && audio[3] < 0.2501f) &&
         (audio[4] > 0.1249f && audio[4] < 0.1251f) &&
         (audio[5] > 0.1249f && audio[5] < 0.1251f) &&
         (audio[2] == audio[3]);
    crc = crc32(audio, sizeof(audio));
    report->detail[20] = crc;
    portable_cab_reset();
    memset(audio, 0, sizeof(audio));
    portable_cab_process(audio, 64u);
    for (index = 0u; index < 128u; ++index) {
        if (audio[index] != 0.0f) {
            ok = false;
        }
    }
    record(report, ok);
    return ok;
}

bool selftest_run(uint32_t groups, selftest_report *report)
{
    uint32_t start;

    if (report == NULL) {
        return false;
    }
    if (groups == 0u) {
        groups = AMP_SELFTEST_ALL;
    }
    report_reset(report, groups);
    start = bench_now();
    if ((groups & AMP_SELFTEST_MEMORY) != 0u) {
        (void)test_memory(report);
    }
    if ((groups & AMP_SELFTEST_FPU) != 0u) {
        (void)test_fpu(report);
    }
    if ((groups & AMP_SELFTEST_CLOCK) != 0u) {
        (void)test_clock(report);
    }
    if ((groups & AMP_SELFTEST_STACK) != 0u) {
        (void)test_stack(report);
    }
    if ((groups & AMP_SELFTEST_OVERLAY) != 0u) {
        (void)test_overlay(report);
    }
    if ((groups & AMP_SELFTEST_CAB) != 0u) {
        (void)test_cab(report);
    }
    (void)test_dwt(report);
    report->cycles = (uint32_t)(bench_now() - start);
    return report->failures == 0u;
}

bool selftest_boot(void)
{
    bool ok = selftest_run(AMP_SELFTEST_MEMORY | AMP_SELFTEST_FPU |
                           AMP_SELFTEST_CLOCK | AMP_SELFTEST_STACK,
                           &s_boot_report);
    return ok && g_dwt_ok;
}

const selftest_report *selftest_boot_report(void)
{
    return &s_boot_report;
}

void selftest_encode(const selftest_report *report, uint8_t out[128])
{
    uint32_t index;

    if (report == NULL || out == NULL) {
        return;
    }
    memset(out, 0, 128u);
    put_u32le(out + 0u, report->magic);
    put_u32le(out + 4u, report->checks);
    put_u32le(out + 8u, report->failures);
    put_u32le(out + 12u, report->flags);
    put_u32le(out + 16u, report->cycles);
    for (index = 0u; index < AMP_SELFTEST_DETAILS && 20u + index * 4u < 128u; ++index) {
        put_u32le(out + 20u + index * 4u, report->detail[index]);
    }
}
