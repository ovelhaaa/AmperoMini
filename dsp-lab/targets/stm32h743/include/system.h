/*
 * Clock, FPU, MPU, cache, DWT and stack instrumentation for the bare-metal
 * STM32H743 image.
 */
#ifndef AMP_SYSTEM_H
#define AMP_SYSTEM_H

#include <stdbool.h>
#include <stdint.h>

#include "clock_plan.h"
#include "registers.h"

/* Reported target for the revision-V plan; the 400 MHz plan is the fallback. */
#define AMP_CLOCK_TARGET_SYSCLK 480000000u
#define AMP_CLOCK_TARGET_HCLK 240000000u
#define AMP_CLOCK_TARGET_PCLK2 120000000u
#define AMP_CLOCK_CONSERVATIVE_SYSCLK 400000000u
#define AMP_CLOCK_CONSERVATIVE_HCLK 200000000u
#define AMP_CLOCK_CONSERVATIVE_PCLK2 100000000u

/* g_clock.flags bits. */
#define CLOCK_FLAG_FALLBACK (1u << 0)
#define CLOCK_FLAG_PLL_LOCKED (1u << 1)
#define CLOCK_FLAG_OVERDRIVE (1u << 2)
#define CLOCK_FLAG_READBACK (1u << 3)
#define CLOCK_FLAG_LDO (1u << 4)
#define CLOCK_FLAG_HSI (1u << 5)
#define CLOCK_FLAG_REV_GATED (1u << 6)
#define CLOCK_FLAG_CONSERVATIVE (1u << 7)
#define CLOCK_FLAG_HSE (1u << 8)
#define CLOCK_FLAG_VOS_OK (1u << 9)

/* g_clock.fallback_reason values. */
enum {
    CLOCK_FALLBACK_NONE = 0,
    CLOCK_FALLBACK_NO_LDO = 1,
    CLOCK_FALLBACK_OVERDRIVE = 2,
    CLOCK_FALLBACK_FLASH = 3,
    CLOCK_FALLBACK_PLL_LOCK = 4,
    CLOCK_FALLBACK_SWITCH = 5,
    CLOCK_FALLBACK_READBACK = 6,
    CLOCK_FALLBACK_HSI = 7,
    CLOCK_FALLBACK_REVISION = 8,
    CLOCK_FALLBACK_VOS = 9,
    CLOCK_FALLBACK_HSE = 10,
};

typedef struct {
    uint32_t sysclk_hz;
    uint32_t hclk_hz;
    uint32_t pclk1_hz;
    uint32_t pclk2_hz;
    uint32_t pclk4_hz;
    uint32_t flags;
    uint32_t fallback_reason;
    uint32_t pll_m;
    uint32_t pll_n;
    uint32_t pll_p;
    uint32_t pll_q;
    uint32_t pll_r;
    uint32_t pll_ref_hz;
    uint32_t pll_vco_hz;
    uint32_t pll_rge;
    uint32_t pll_source; /* 0 = HSI, 2 = HSE (RCC_PLLCKSELR value) */
    uint32_t pll_outputs_enabled;
    uint32_t flash_latency;
    uint32_t flash_wrhighfreq;
    uint32_t actual_vos;
    uint32_t vos_configured;
    uint32_t mpu_regions;
    uint32_t hsi_div;
    uint32_t rev_id;
    uint32_t dev_id;
    uint32_t sram_size_kib;
    bool overdrive;
} clock_info;

extern clock_info g_clock;
extern uint32_t SystemCoreClock;
extern bool g_dwt_ok;

/* Called from the reset handler after .data/.bss initialisation. */
void SystemInit(void);

bool clock_init(void);
void clock_update_from_registers(void);
uint32_t clock_hpre_divider(uint32_t field);
uint32_t clock_apb_divider(uint32_t field);
const amp_clock_plan *clock_active_plan(void);
bool clock_matches_plan(const amp_clock_plan *plan);
bool clock_profile_is_performance(void);

void fpu_init(void);
void mpu_init(void);
void cache_init(void);
bool dwt_init(void);

uint32_t dwt_cycles(void);

/* Optional independent watchdog (~32 s at the LSI/256 maximum period).  It is
 * compiled in only with AMP_ENABLE_IWDG=1 and refreshed from the main poll
 * loop, never from a fault handler.  Returns false when the IWDG registers did
 * not accept the configuration within the bounded timeout; the caller must not
 * assume the watchdog is running in that case. */
bool iwdg_init(void);
void iwdg_refresh(void);
bool iwdg_ready(void);

/* Onboard LED diagnostics (PE3, active low). */
void led_init(void);
void led_on(void);
void led_off(void);
void led_toggle(void);
void led_fault_pattern(uint32_t kind);

/* Cache maintenance helpers.  Cortex-M7 lines are 32 bytes. */
void cache_invalidate_all(void);
void dcache_clean_range(const void *address, uint32_t length);
void dcache_invalidate_range(const void *address, uint32_t length);
void dcache_clean_invalidate_range(const void *address, uint32_t length);
void icache_invalidate_all(void);

/* Main-stack instrumentation.  The stack is painted at boot and the high-water
 * mark is derived from the first non-pattern word above _sstack. */
void stack_init_instrumentation(void);
uint32_t stack_size_bytes(void);
uint32_t stack_high_water_bytes(void);
uint32_t stack_free_bytes(void);
bool stack_instrumentation_ok(void);

static inline bool clock_is_fallback(void)
{
    return (g_clock.flags & CLOCK_FLAG_FALLBACK) != 0u;
}

#endif /* AMP_SYSTEM_H */
