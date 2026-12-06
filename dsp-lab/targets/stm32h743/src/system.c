#include "system.h"

#include <stddef.h>

#include "util.h"

clock_info g_clock;
uint32_t SystemCoreClock = AMP_CLOCK_HSI_HZ;
bool g_dwt_ok = false;

#define PLL_M 4u
#define PLL_N 60u
#define PLL_P 2u

#define FLASH_LATENCY_FAST 4u
#define FLASH_LATENCY_SAFE 2u
#define FLASH_WRHIGHFREQ_FAST 2u
#define FLASH_WRHIGHFREQ_SAFE 0u

#define WAIT_LIMIT_FAST 5000000u
#define WAIT_LIMIT_SHORT 200000u

static bool wait_bits(uint32_t address, uint32_t mask, uint32_t value, uint32_t limit)
{
    volatile uint32_t *reg = (volatile uint32_t *)(uintptr_t)address;

    while (limit-- > 0u) {
        if ((*reg & mask) == value) {
            return true;
        }
    }
    return false;
}

uint32_t clock_hpre_divider(uint32_t field)
{
    switch (field & 0xFu) {
    case 0u:
        return 1u;
    case 8u:
        return 2u;
    case 9u:
        return 4u;
    case 10u:
        return 8u;
    case 11u:
        return 16u;
    case 12u:
        return 64u;
    case 13u:
        return 128u;
    case 14u:
        return 256u;
    case 15u:
        return 512u;
    default:
        return 1u;
    }
}

uint32_t clock_apb_divider(uint32_t field)
{
    switch (field & 0x7u) {
    case 0u:
        return 1u;
    case 4u:
        return 2u;
    case 5u:
        return 4u;
    case 6u:
        return 8u;
    case 7u:
        return 16u;
    default:
        return 1u;
    }
}

void clock_update_from_registers(void)
{
    uint32_t cfgr = RCC_CFGR;
    uint32_t sws = (cfgr & RCC_CFGR_SWS_MASK) >> 3;
    uint32_t d1cfgr = RCC_D1CFGR;
    uint32_t d2cfgr = RCC_D2CFGR;
    uint32_t hsidiv = (RCC_CR & RCC_CR_HSIDIV_MASK) >> 3;
    uint32_t d1cpre = clock_hpre_divider((d1cfgr & RCC_D1CFGR_D1CPRE_MASK) >> 8);
    uint32_t hpre = clock_hpre_divider(d1cfgr & RCC_D1CFGR_HPRE_MASK);
    uint32_t d2ppre2 = clock_apb_divider((d2cfgr & RCC_D2CFGR_D2PPRE2_MASK) >> 8);
    uint32_t sysclk = 0u;

    g_clock.flash_latency = FLASH_ACR & FLASH_ACR_LATENCY_MASK;
    g_clock.flash_wrhighfreq = (FLASH_ACR & FLASH_ACR_WRHIGHFREQ_MASK) >> 4;
    g_clock.actual_vos = (PWR_CSR1 & PWR_CSR1_ACTVOS_MASK) >> 14;
    g_clock.pll_m = (RCC_PLLCKSELR >> RCC_PLLCKSELR_DIVM1_Pos) & 0x3Fu;
    g_clock.pll_n = RCC_PLL1DIVR & 0x1FFu;
    g_clock.pll_p = (RCC_PLL1DIVR >> RCC_PLL1DIVR_P1_Pos) & 0x7Fu;
    g_clock.flags = 0u;
    if ((RCC_CR & RCC_CR_PLL1RDY) != 0u) {
        g_clock.flags |= CLOCK_FLAG_PLL_LOCKED;
    }
    if ((SYSCFG_PWRCR & SYSCFG_PWRCR_ODEN) != 0u) {
        g_clock.flags |= CLOCK_FLAG_OVERDRIVE;
    }
    if ((PWR_CR3 & PWR_CR3_LDOEN) != 0u) {
        g_clock.flags |= CLOCK_FLAG_LDO;
    }

    if (sws == RCC_CFGR_SWS_PLL1) {
        uint32_t source = RCC_PLLCKSELR & 0x3u;
        if (source == RCC_PLLCKSELR_PLLSRC_HSI && g_clock.pll_m != 0u && g_clock.pll_p != 0u) {
            uint64_t reference = (uint64_t)AMP_CLOCK_HSI_HZ / g_clock.pll_m;
            uint64_t vco = reference * g_clock.pll_n;
            sysclk = (uint32_t)(vco / g_clock.pll_p);
        }
    } else if (sws == RCC_CFGR_SWS_HSI) {
        g_clock.flags |= CLOCK_FLAG_HSI;
        sysclk = AMP_CLOCK_HSI_HZ / (1u << hsidiv);
    }

    g_clock.sysclk_hz = sysclk / d1cpre;
    g_clock.hclk_hz = g_clock.sysclk_hz / hpre;
    g_clock.pclk2_hz = g_clock.hclk_hz / d2ppre2;
    SystemCoreClock = g_clock.sysclk_hz;
}

static bool clock_fallback(uint32_t reason)
{
    /* Go back to HSI, undo the dividers, then relax flash timing. */
    RCC_CFGR = (RCC_CFGR & ~RCC_CFGR_SW_MASK) | RCC_CFGR_SW_HSI;
    (void)wait_bits(RCC_BASE + 0x10u, RCC_CFGR_SWS_MASK, RCC_CFGR_SWS_HSI, WAIT_LIMIT_FAST);
    RCC_CR &= ~RCC_CR_PLL1ON;
    (void)wait_bits(RCC_BASE + 0x00u, RCC_CR_PLL1RDY, 0u, WAIT_LIMIT_SHORT);

    RCC_D1CFGR = 0u;
    RCC_D2CFGR = 0u;
    RCC_D3CFGR = 0u;

    SYSCFG_PWRCR &= ~SYSCFG_PWRCR_ODEN;
    (void)wait_bits(PWR_BASE + 0x04u, PWR_CSR1_ACTVOSRDY, PWR_CSR1_ACTVOSRDY,
                    WAIT_LIMIT_SHORT);
    PWR_D3CR = (PWR_D3CR & ~PWR_D3CR_VOS_MASK) | PWR_D3CR_VOS_SCALE1;
    (void)wait_bits(PWR_BASE + 0x04u, PWR_CSR1_ACTVOSRDY, PWR_CSR1_ACTVOSRDY,
                    WAIT_LIMIT_SHORT);

    FLASH_ACR = FLASH_ACR_LATENCY(FLASH_LATENCY_SAFE) |
                FLASH_ACR_WRHIGHFREQ(FLASH_WRHIGHFREQ_SAFE);

    clock_update_from_registers();
    g_clock.flags |= CLOCK_FLAG_FALLBACK;
    g_clock.fallback_reason = reason;
    if (g_clock.sysclk_hz == 0u) {
        g_clock.sysclk_hz = AMP_CLOCK_HSI_HZ;
        g_clock.hclk_hz = AMP_CLOCK_HSI_HZ;
        g_clock.pclk2_hz = AMP_CLOCK_HSI_HZ;
        SystemCoreClock = AMP_CLOCK_HSI_HZ;
    }
    return false;
}

bool clock_init(void)
{
    g_clock.sysclk_hz = AMP_CLOCK_HSI_HZ;
    g_clock.hclk_hz = AMP_CLOCK_HSI_HZ;
    g_clock.pclk2_hz = AMP_CLOCK_HSI_HZ;
    g_clock.flags = 0u;
    g_clock.fallback_reason = CLOCK_FALLBACK_NONE;
    SystemCoreClock = AMP_CLOCK_HSI_HZ;

    /* HSI is the reset clock.  Make sure it is on, ready and undivided. */
    if ((RCC_CR & RCC_CR_HSION) == 0u) {
        RCC_CR |= RCC_CR_HSION;
    }
    if (!wait_bits(RCC_BASE + 0x00u, RCC_CR_HSIRDY, RCC_CR_HSIRDY, WAIT_LIMIT_FAST)) {
        return clock_fallback(CLOCK_FALLBACK_HSI);
    }
    if ((RCC_CR & RCC_CR_HSIDIV_MASK) != 0u) {
        RCC_CR &= ~RCC_CR_HSIDIV_MASK;
        if (!wait_bits(RCC_BASE + 0x00u, RCC_CR_HSIRDY, RCC_CR_HSIRDY, WAIT_LIMIT_FAST)) {
            return clock_fallback(CLOCK_FALLBACK_HSI);
        }
    }

    /* SYSCFG is needed for the overdrive bit. */
    RCC_APB4ENR |= RCC_APB4ENR_SYSCFGEN;
    (void)RCC_APB4ENR;

    /*
     * VOS0 on revision-V H743 parts: select VOS1 first, wait for the
     * regulator, enable overdrive in SYSCFG_PWRCR, then confirm that the
     * active voltage scale readback really became scale 0.  Overdrive is
     * only valid when the internal LDO is enabled.
     */
    if ((PWR_CR3 & PWR_CR3_LDOEN) == 0u) {
        return clock_fallback(CLOCK_FALLBACK_NO_LDO);
    }
    PWR_D3CR = (PWR_D3CR & ~PWR_D3CR_VOS_MASK) | PWR_D3CR_VOS_SCALE1;
    if (!wait_bits(PWR_BASE + 0x04u, PWR_CSR1_ACTVOSRDY, PWR_CSR1_ACTVOSRDY,
                   WAIT_LIMIT_FAST)) {
        return clock_fallback(CLOCK_FALLBACK_OVERDRIVE);
    }
    SYSCFG_PWRCR |= SYSCFG_PWRCR_ODEN;
    if (!wait_bits(PWR_BASE + 0x04u, PWR_CSR1_ACTVOSRDY, PWR_CSR1_ACTVOSRDY,
                   WAIT_LIMIT_FAST) ||
        (PWR_CSR1 & PWR_CSR1_ACTVOS_MASK) != PWR_CSR1_ACTVOS_SCALE0 ||
        (SYSCFG_PWRCR & SYSCFG_PWRCR_ODEN) == 0u) {
        return clock_fallback(CLOCK_FALLBACK_OVERDRIVE);
    }

    /* Four wait states at 240 MHz HCLK in VOS0 (RM0433 table 17). */
    FLASH_ACR = FLASH_ACR_LATENCY(FLASH_LATENCY_FAST) |
                FLASH_ACR_WRHIGHFREQ(FLASH_WRHIGHFREQ_FAST);
    if ((FLASH_ACR & (FLASH_ACR_LATENCY_MASK | FLASH_ACR_WRHIGHFREQ_MASK)) !=
        (FLASH_ACR_LATENCY(FLASH_LATENCY_FAST) |
         FLASH_ACR_WRHIGHFREQ(FLASH_WRHIGHFREQ_FAST))) {
        return clock_fallback(CLOCK_FALLBACK_FLASH);
    }

    /*
     * PLL1: HSI 64 MHz / M=4 = 16 MHz reference, N=60 -> 960 MHz VCO,
     * P=2 -> 480 MHz CPU clock.  PLL1RGE=3 covers the 8..16 MHz input
     * range and PLL1VCOSEL=0 selects the wide VCO range.
     */
    RCC_PLLCKSELR = ((PLL_M & 0x3Fu) << RCC_PLLCKSELR_DIVM1_Pos) |
                    RCC_PLLCKSELR_PLLSRC_HSI;
    RCC_PLLCFGR = (3u << 2) | RCC_PLLCFGR_DIVP1EN;
    RCC_PLL1DIVR = (PLL_N << RCC_PLL1DIVR_N1_Pos) |
                   (PLL_P << RCC_PLL1DIVR_P1_Pos) |
                   (PLL_P << RCC_PLL1DIVR_Q1_Pos) |
                   (PLL_P << RCC_PLL1DIVR_R1_Pos);
    RCC_PLL1FRACR = 0u;
    RCC_CR |= RCC_CR_PLL1ON;
    if (!wait_bits(RCC_BASE + 0x00u, RCC_CR_PLL1RDY, RCC_CR_PLL1RDY, WAIT_LIMIT_FAST)) {
        return clock_fallback(CLOCK_FALLBACK_PLL_LOCK);
    }

    /* Keep HCLK at 240 MHz and both APB domains at 120 MHz. */
    RCC_D1CFGR = (RCC_DIV_DIV1 << 8) | (RCC_HPRE_DIV2 << 0) | (RCC_APB_DIV2 << 4);
    RCC_D2CFGR = (RCC_APB_DIV2 << 4) | (RCC_APB_DIV2 << 8);
    RCC_D3CFGR = (RCC_APB_DIV2 << 4);

    RCC_CFGR = (RCC_CFGR & ~RCC_CFGR_SW_MASK) | RCC_CFGR_SW_PLL1;
    if (!wait_bits(RCC_BASE + 0x10u, RCC_CFGR_SWS_MASK, RCC_CFGR_SWS_PLL1,
                   WAIT_LIMIT_FAST)) {
        return clock_fallback(CLOCK_FALLBACK_SWITCH);
    }

    clock_update_from_registers();
    if (g_clock.sysclk_hz != AMP_CLOCK_TARGET_SYSCLK ||
        g_clock.hclk_hz != AMP_CLOCK_TARGET_HCLK) {
        return clock_fallback(CLOCK_FALLBACK_READBACK);
    }

    g_clock.flags |= CLOCK_FLAG_READBACK;
    g_clock.fallback_reason = CLOCK_FALLBACK_NONE;
    return true;
}

void fpu_init(void)
{
    /* Full access to CP10 and CP11, then a deterministic FPSCR. */
    SCB_CPACR |= (0xFu << 20);
    dsb();
    isb();
    __asm volatile("vmsr fpscr, %0" ::"r"(0u) : "memory");
    dsb();
    isb();
}

static void mpu_region(uint32_t number, uint32_t base, uint32_t size, uint32_t attributes)
{
    uint32_t field = 0u;

    while ((2u << field) < size) {
        ++field;
    }
    MPU_RNR = number;
    MPU_RBAR = base;
    MPU_RASR = attributes | MPU_RASR_SIZE(field) | MPU_RASR_ENABLE;
}

void mpu_init(void)
{
    uint32_t type = MPU_TYPE;
    uint32_t regions = (type >> 8) & 0xFFu;

    g_clock.mpu_regions = regions;
    if (regions < 7u) {
        /* The part reports too few regions; leave the default map in place. */
        return;
    }

    MPU_CTRL = 0u;
    dsb();
    isb();

    /* 0: executable flash, normal write-through, read-only for all modes. */
    mpu_region(0u, FLASH_BASE, FLASH_SIZE,
               MPU_RASR_AP(6u) | MPU_RASR_TEX(0u) | MPU_RASR_C);
    /* 1: ITCM, normal non-cacheable, executable. */
    mpu_region(1u, ITCM_BASE, ITCM_SIZE,
               MPU_RASR_AP(3u) | MPU_RASR_TEX(1u) | MPU_RASR_S);
    /* 2: DTCM (state slot and stacks), normal non-cacheable, XN. */
    mpu_region(2u, DTCM_BASE, DTCM_SIZE,
               MPU_RASR_AP(3u) | MPU_RASR_TEX(1u) | MPU_RASR_S | MPU_RASR_XN);
    /* 3: AXI SRAM for .data/.bss and protocol buffers, write-back, XN. */
    mpu_region(3u, AXI_BASE, AXI_SIZE,
               MPU_RASR_AP(3u) | MPU_RASR_TEX(0u) | MPU_RASR_C |
               MPU_RASR_B | MPU_RASR_S | MPU_RASR_XN);
    /* 4 + 5: D2 SRAM is 288 KiB; MPU regions must be a power of two. */
    mpu_region(4u, D2_BASE, 256u * 1024u,
               MPU_RASR_AP(3u) | MPU_RASR_TEX(1u) | MPU_RASR_S | MPU_RASR_XN);
    mpu_region(5u, D2_BASE + 256u * 1024u, 32u * 1024u,
               MPU_RASR_AP(3u) | MPU_RASR_TEX(1u) | MPU_RASR_S | MPU_RASR_XN);
    /* 6: D3 SRAM, normal non-cacheable, XN. */
    mpu_region(6u, D3_BASE, D3_SIZE,
               MPU_RASR_AP(3u) | MPU_RASR_TEX(1u) | MPU_RASR_S | MPU_RASR_XN);

    MPU_CTRL = MPU_CTRL_ENABLE | MPU_CTRL_PRIVDEFENA;
    dsb();
    isb();
}

static void dcache_invalidate_all_lines(void)
{
    uint32_t ccsidr;
    uint32_t sets;
    uint32_t ways;
    uint32_t set;
    uint32_t way;

    SCB_CSSELR = 0u; /* data cache */
    dsb();
    isb();
    ccsidr = SCB_CCSIDR;
    sets = ((ccsidr >> 13) & 0x7FFFu) + 1u;
    ways = ((ccsidr >> 3) & 0x3FFu) + 1u;
    for (way = 0u; way < ways; ++way) {
        for (set = 0u; set < sets; ++set) {
            SCB_DCISW = (way << 30) | (set << 5);
        }
    }
    dsb();
    isb();
}

void icache_invalidate_all(void)
{
    SCB_ICIALLU = 0u;
    dsb();
    isb();
}

void cache_invalidate_all(void)
{
    dcache_invalidate_all_lines();
    icache_invalidate_all();
}

void dcache_clean_range(const void *address, uint32_t length)
{
    uintptr_t start = (uintptr_t)address & ~(uintptr_t)31u;
    uintptr_t end = ((uintptr_t)address + length + 31u) & ~(uintptr_t)31u;

    for (; start < end; start += 32u) {
        SCB_DCCMVAC = (uint32_t)start;
    }
    dsb();
}

void dcache_invalidate_range(const void *address, uint32_t length)
{
    uintptr_t start = (uintptr_t)address & ~(uintptr_t)31u;
    uintptr_t end = ((uintptr_t)address + length + 31u) & ~(uintptr_t)31u;

    for (; start < end; start += 32u) {
        SCB_DCIMVAC = (uint32_t)start;
    }
    dsb();
}

void dcache_clean_invalidate_range(const void *address, uint32_t length)
{
    uintptr_t start = (uintptr_t)address & ~(uintptr_t)31u;
    uintptr_t end = ((uintptr_t)address + length + 31u) & ~(uintptr_t)31u;

    for (; start < end; start += 32u) {
        SCB_DCCIMVAC = (uint32_t)start;
    }
    dsb();
}

void cache_init(void)
{
    uint32_t ccr;

    cache_invalidate_all();
    ccr = SCB_CCR;
    ccr |= SCB_CCR_IC | SCB_CCR_DC | SCB_CCR_DIV_0_TRP;
    SCB_CCR = ccr;
    dsb();
    isb();
}

bool dwt_init(void)
{
    uint32_t start;
    uint32_t end;
    volatile uint32_t spin;

    REG32(DEMCR_BASE) |= DEMCR_TRCENA;
    DWT_CYCCNT = 0u;
    DWT_CTRL |= DWT_CTRL_CYCCNTENA;
    dsb();

    start = DWT_CYCCNT;
    for (spin = 0u; spin < 1000u; ++spin) {
        nop();
    }
    end = DWT_CYCCNT;
    g_dwt_ok = (end != start);
    return g_dwt_ok;
}

uint32_t dwt_cycles(void)
{
    return DWT_CYCCNT;
}

void SystemInit(void)
{
    irq_disable();
    SCB_VTOR = FLASH_BASE;
    fpu_init();
    (void)clock_init();
    mpu_init();
    cache_init();
    (void)dwt_init();

    /* Precise faults for diagnostics.  Unaligned accesses are intentionally
     * left enabled; the protocol code does not require trapping them. */
    SCB_SHCSR |= SCB_SHCSR_MEMFAULTENA | SCB_SHCSR_BUSFAULTENA | SCB_SHCSR_USGFAULTENA;
    dsb();
    isb();
}
