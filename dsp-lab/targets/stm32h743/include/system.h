/*
 * Clock, FPU, MPU, cache and DWT setup for the bare-metal STM32H743 image.
 */
#ifndef AMP_SYSTEM_H
#define AMP_SYSTEM_H

#include <stdbool.h>
#include <stdint.h>

#include "registers.h"

#define AMP_CLOCK_HSI_HZ          64000000u
#define AMP_CLOCK_TARGET_SYSCLK   480000000u
#define AMP_CLOCK_TARGET_HCLK     240000000u
#define AMP_CLOCK_TARGET_PCLK2    120000000u

/* g_clock.flags bits. */
#define CLOCK_FLAG_FALLBACK   (1u << 0)
#define CLOCK_FLAG_PLL_LOCKED (1u << 1)
#define CLOCK_FLAG_OVERDRIVE  (1u << 2)
#define CLOCK_FLAG_READBACK   (1u << 3)
#define CLOCK_FLAG_LDO        (1u << 4)
#define CLOCK_FLAG_HSI        (1u << 5)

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
};

typedef struct {
    uint32_t sysclk_hz;
    uint32_t hclk_hz;
    uint32_t pclk2_hz;
    uint32_t flags;
    uint32_t fallback_reason;
    uint32_t pll_m;
    uint32_t pll_n;
    uint32_t pll_p;
    uint32_t flash_latency;
    uint32_t flash_wrhighfreq;
    uint32_t actual_vos;
    uint32_t mpu_regions;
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

void fpu_init(void);
void mpu_init(void);
void cache_init(void);
bool dwt_init(void);

uint32_t dwt_cycles(void);

/* Cache maintenance helpers.  Cortex-M7 lines are 32 bytes. */
void cache_invalidate_all(void);
void dcache_clean_range(const void *address, uint32_t length);
void dcache_invalidate_range(const void *address, uint32_t length);
void dcache_clean_invalidate_range(const void *address, uint32_t length);
void icache_invalidate_all(void);

static inline bool clock_is_fallback(void)
{
    return (g_clock.flags & CLOCK_FLAG_FALLBACK) != 0u;
}

#endif /* AMP_SYSTEM_H */
