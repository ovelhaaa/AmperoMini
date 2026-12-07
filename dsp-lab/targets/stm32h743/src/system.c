#include "system.h"

#include <stddef.h>

#include "util.h"

clock_info g_clock;
uint32_t SystemCoreClock = AMP_CLOCK_HSI_HZ;
bool g_dwt_ok = false;

extern uint8_t _sstack[];
extern uint8_t _estack[];

#define FLASH_LATENCY_FALLBACK 2u
#define FLASH_WRHIGHFREQ_FALLBACK 0u

#define WAIT_LIMIT_FAST 5000000u
#define WAIT_LIMIT_SHORT 200000u

#define STACK_PAINT_WORD 0xC0DEC0DEu
#define STACK_PAINT_MARGIN 256u

static amp_clock_plan s_plan;

#ifndef AMP_CLOCK_FORCE_CONSERVATIVE
#define AMP_CLOCK_FORCE_CONSERVATIVE 0
#endif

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
        return 0u;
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
        return 0u;
    }
}

static uint32_t hpre_code(uint32_t divider)
{
    switch (divider) {
    case 1u:
        return 0u;
    case 2u:
        return 8u;
    case 4u:
        return 9u;
    case 8u:
        return 10u;
    case 16u:
        return 11u;
    case 64u:
        return 12u;
    case 128u:
        return 13u;
    case 256u:
        return 14u;
    case 512u:
        return 15u;
    default:
        return 0u;
    }
}

static uint32_t apb_code(uint32_t divider)
{
    switch (divider) {
    case 1u:
        return 0u;
    case 2u:
        return 4u;
    case 4u:
        return 5u;
    case 8u:
        return 6u;
    case 16u:
        return 7u;
    default:
        return 0u;
    }
}

void clock_update_from_registers(void)
{
    uint32_t cfgr = RCC_CFGR;
    uint32_t sws = (cfgr & RCC_CFGR_SWS_MASK) >> 3;
    uint32_t d1cfgr = RCC_D1CFGR;
    uint32_t d2cfgr = RCC_D2CFGR;
    uint32_t d3cfgr = RCC_D3CFGR;
    uint32_t hsidiv_field = (RCC_CR & RCC_CR_HSIDIV_MASK) >> 3;
    uint32_t d1cpre = clock_hpre_divider((d1cfgr & RCC_D1CFGR_D1CPRE_MASK) >> 8);
    uint32_t hpre = clock_hpre_divider(d1cfgr & RCC_D1CFGR_HPRE_MASK);
    uint32_t d1ppre = clock_apb_divider((d1cfgr & RCC_D1CFGR_D1PPRE_MASK) >> 4);
    uint32_t d2ppre1 = clock_apb_divider((d2cfgr & RCC_D2CFGR_D2PPRE1_MASK) >> 4);
    uint32_t d2ppre2 = clock_apb_divider((d2cfgr & RCC_D2CFGR_D2PPRE2_MASK) >> 8);
    uint32_t d3ppre = clock_apb_divider((d3cfgr & RCC_D3CFGR_D3PPRE_MASK) >> 4);
    uint32_t sysclk = 0u;

    g_clock.hsi_div = 1u << (hsidiv_field & 3u);
    g_clock.flash_latency = FLASH_ACR & FLASH_ACR_LATENCY_MASK;
    g_clock.flash_wrhighfreq = (FLASH_ACR & FLASH_ACR_WRHIGHFREQ_MASK) >> 4;
    g_clock.actual_vos = (PWR_CSR1 & PWR_CSR1_ACTVOS_MASK) >> 14;
    g_clock.vos_configured = (PWR_D3CR & PWR_D3CR_VOS_MASK) >> 14;
    g_clock.pll_m = (RCC_PLLCKSELR >> RCC_PLLCKSELR_DIVM1_Pos) & 0x3Fu;
    g_clock.pll_n = RCC_PLL1DIVR & 0x1FFu;
    g_clock.pll_p = (RCC_PLL1DIVR >> RCC_PLL1DIVR_P1_Pos) & 0x7Fu;
    g_clock.pll_q = (RCC_PLL1DIVR >> RCC_PLL1DIVR_Q1_Pos) & 0x7Fu;
    g_clock.pll_r = (RCC_PLL1DIVR >> RCC_PLL1DIVR_R1_Pos) & 0x7Fu;
    g_clock.flags = 0u;
    g_clock.pll_ref_hz = 0u;
    g_clock.pll_vco_hz = 0u;

    if (d1cpre == 0u || hpre == 0u || d1ppre == 0u || d2ppre1 == 0u ||
        d2ppre2 == 0u || d3ppre == 0u) {
        d1cpre = hpre = d1ppre = d2ppre1 = d2ppre2 = d3ppre = 1u;
    }

    if ((RCC_CR & RCC_CR_PLL1RDY) != 0u) {
        g_clock.flags |= CLOCK_FLAG_PLL_LOCKED;
        g_clock.pll_ref_hz = 0u;
        g_clock.pll_vco_hz = 0u;
        if ((RCC_PLLCKSELR & 0x3u) == RCC_PLLCKSELR_PLLSRC_HSI &&
            g_clock.pll_m != 0u && g_clock.pll_p != 0u) {
            g_clock.pll_ref_hz = (AMP_CLOCK_HSI_HZ / g_clock.hsi_div) / g_clock.pll_m;
            g_clock.pll_vco_hz = g_clock.pll_ref_hz * g_clock.pll_n;
        }
    }
    if ((SYSCFG_PWRCR & SYSCFG_PWRCR_ODEN) != 0u) {
        g_clock.flags |= CLOCK_FLAG_OVERDRIVE;
    }
    g_clock.overdrive = (g_clock.flags & CLOCK_FLAG_OVERDRIVE) != 0u;
    if ((PWR_CR3 & PWR_CR3_LDOEN) != 0u) {
        g_clock.flags |= CLOCK_FLAG_LDO;
    }

    if (sws == RCC_CFGR_SWS_PLL1) {
        if ((RCC_PLLCKSELR & 0x3u) == RCC_PLLCKSELR_PLLSRC_HSI &&
            g_clock.pll_m != 0u && g_clock.pll_p != 0u &&
            g_clock.pll_ref_hz >= AMP_PLL_INPUT_MIN_HZ &&
            g_clock.pll_ref_hz <= AMP_PLL_INPUT_MAX_HZ &&
            g_clock.pll_vco_hz >= AMP_PLL_VCO_WIDE_MIN_HZ &&
            g_clock.pll_vco_hz <= AMP_PLL_VCO_WIDE_MAX_HZ) {
            sysclk = (g_clock.pll_vco_hz / g_clock.pll_p) / d1cpre;
        }
    } else if (sws == RCC_CFGR_SWS_HSI) {
        g_clock.flags |= CLOCK_FLAG_HSI;
        sysclk = (AMP_CLOCK_HSI_HZ / g_clock.hsi_div) / d1cpre;
    }

    g_clock.sysclk_hz = sysclk;
    g_clock.hclk_hz = sysclk / hpre;
    g_clock.pclk1_hz = g_clock.hclk_hz / d2ppre1;
    g_clock.pclk2_hz = g_clock.hclk_hz / d2ppre2;
    g_clock.pclk4_hz = g_clock.hclk_hz / d3ppre;
    SystemCoreClock = g_clock.sysclk_hz;
}

static void read_identification(void)
{
    uint32_t idcode = DBGMCU_IDCODE;

    g_clock.dev_id = idcode & DBGMCU_IDCODE_DEV_ID_MASK;
    g_clock.rev_id = (idcode >> DBGMCU_IDCODE_REV_ID_Pos) & 0xFFFFu;
    g_clock.sram_size_kib = 512u; /* AXI SRAM of the H743; DTCM/ITCM separate. */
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
    RCC_CR &= ~RCC_CR_HSIDIV_MASK; /* HSIDIV = /1 */
    (void)wait_bits(RCC_BASE + 0x00u, RCC_CR_HSIRDY, RCC_CR_HSIRDY, WAIT_LIMIT_SHORT);

    SYSCFG_PWRCR &= ~SYSCFG_PWRCR_ODEN;
    PWR_D3CR = (PWR_D3CR & ~PWR_D3CR_VOS_MASK) | PWR_D3CR_VOS_SCALE1;
    (void)wait_bits(PWR_BASE + 0x04u, PWR_CSR1_ACTVOSRDY, PWR_CSR1_ACTVOSRDY,
                    WAIT_LIMIT_SHORT);

    FLASH_ACR = FLASH_ACR_LATENCY(FLASH_LATENCY_FALLBACK) |
                FLASH_ACR_WRHIGHFREQ(FLASH_WRHIGHFREQ_FALLBACK);

    clock_update_from_registers();
    g_clock.flags |= CLOCK_FLAG_FALLBACK;
    g_clock.fallback_reason = reason;
    if (g_clock.sysclk_hz == 0u) {
        g_clock.sysclk_hz = AMP_CLOCK_HSI_HZ;
        g_clock.hclk_hz = AMP_CLOCK_HSI_HZ;
        g_clock.pclk1_hz = AMP_CLOCK_HSI_HZ;
        g_clock.pclk2_hz = AMP_CLOCK_HSI_HZ;
        g_clock.pclk4_hz = AMP_CLOCK_HSI_HZ;
        SystemCoreClock = AMP_CLOCK_HSI_HZ;
        g_clock.flags |= CLOCK_FLAG_HSI;
    }
    (void)amp_clock_plan_build(&s_plan, AMP_CLOCK_PROFILE_HSI, AMP_CLOCK_HSI_HZ);
    return false;
}

static bool clock_configure_voltage(const amp_clock_plan *plan)
{
    uint32_t expected_vos;

    if ((PWR_CR3 & PWR_CR3_LDOEN) == 0u) {
        return false;
    }
    if (plan->overdrive) {
        /* VOS0 is reached by first selecting VOS1 and then setting ODEN. */
        PWR_D3CR = (PWR_D3CR & ~PWR_D3CR_VOS_MASK) | PWR_D3CR_VOS_SCALE1;
        if (!wait_bits(PWR_BASE + 0x04u, PWR_CSR1_ACTVOSRDY, PWR_CSR1_ACTVOSRDY,
                       WAIT_LIMIT_FAST)) {
            return false;
        }
        SYSCFG_PWRCR |= SYSCFG_PWRCR_ODEN;
        if (!wait_bits(PWR_BASE + 0x04u,
                       PWR_CSR1_ACTVOSRDY | PWR_CSR1_ACTVOS_MASK,
                       PWR_CSR1_ACTVOSRDY | PWR_CSR1_ACTVOS_SCALE0, WAIT_LIMIT_FAST) ||
            (SYSCFG_PWRCR & SYSCFG_PWRCR_ODEN) == 0u) {
            return false;
        }
        return true;
    }

    /* VOS1 without overdrive: valid on every H743 revision. */
    SYSCFG_PWRCR &= ~SYSCFG_PWRCR_ODEN;
    PWR_D3CR = (PWR_D3CR & ~PWR_D3CR_VOS_MASK) | PWR_D3CR_VOS_SCALE1;
    expected_vos = PWR_D3CR_VOS_SCALE1;
    if (!wait_bits(PWR_BASE + 0x04u,
                   PWR_CSR1_ACTVOSRDY | PWR_CSR1_ACTVOS_MASK,
                   PWR_CSR1_ACTVOSRDY | (expected_vos & PWR_CSR1_ACTVOS_MASK),
                   WAIT_LIMIT_FAST)) {
        return false;
    }
    return true;
}

static bool clock_configure_pll(const amp_clock_plan *plan)
{
    uint32_t cfgr;

    /* PLL1 must be off while its dividers and source are rewritten. */
    RCC_CR &= ~RCC_CR_PLL1ON;
    if (!wait_bits(RCC_BASE + 0x00u, RCC_CR_PLL1RDY, 0u, WAIT_LIMIT_SHORT)) {
        return false;
    }
    RCC_PLLCKSELR = ((plan->m & 0x3Fu) << RCC_PLLCKSELR_DIVM1_Pos) |
                    RCC_PLLCKSELR_PLLSRC_HSI;
    /* RGE=3 (8..16 MHz input), wide VCO, P/Q/R outputs enabled. */
    cfgr = (3u << 2) | RCC_PLLCFGR_DIVP1EN | RCC_PLLCFGR_DIVQ1EN |
           RCC_PLLCFGR_DIVR1EN;
    RCC_PLLCFGR = cfgr;
    RCC_PLL1DIVR = ((plan->n & 0x1FFu) << RCC_PLL1DIVR_N1_Pos) |
                   ((plan->p & 0x7Fu) << RCC_PLL1DIVR_P1_Pos) |
                   ((plan->q & 0x7Fu) << RCC_PLL1DIVR_Q1_Pos) |
                   ((plan->r & 0x7Fu) << RCC_PLL1DIVR_R1_Pos);
    RCC_PLL1FRACR = 0u;
    RCC_CR |= RCC_CR_PLL1ON;
    return wait_bits(RCC_BASE + 0x00u, RCC_CR_PLL1RDY, RCC_CR_PLL1RDY, WAIT_LIMIT_FAST);
}

static void clock_apply_dividers(const amp_clock_plan *plan)
{
    RCC_D1CFGR = ((plan->d1cpre == 1u ? 0u : hpre_code(plan->d1cpre)) << 8) |
                 hpre_code(plan->hpre) |
                 (apb_code(plan->d1ppre) << 4);
    RCC_D2CFGR = (apb_code(plan->d2ppre1) << 4) | (apb_code(plan->d2ppre2) << 8);
    RCC_D3CFGR = (apb_code(plan->d3ppre) << 4);
    dsb();
    isb();
}

static bool clock_verify_plan(const amp_clock_plan *plan)
{
    if (g_clock.sysclk_hz != plan->sysclk_hz ||
        g_clock.hclk_hz != plan->hclk_hz ||
        g_clock.pclk2_hz != plan->pclk2_hz ||
        g_clock.pclk1_hz != plan->pclk1_hz ||
        g_clock.pll_m != plan->m || g_clock.pll_n != plan->n ||
        g_clock.pll_p != plan->p || g_clock.pll_q != plan->q ||
        g_clock.pll_r != plan->r ||
        g_clock.pll_ref_hz != plan->ref_hz ||
        g_clock.pll_vco_hz != plan->vco_hz ||
        g_clock.pclk4_hz != plan->pclk4_hz ||
        g_clock.flash_latency < plan->flash_latency ||
        g_clock.flash_wrhighfreq < plan->flash_wrhighfreq) {
        return false;
    }
    if (plan->overdrive) {
        if ((g_clock.flags & CLOCK_FLAG_OVERDRIVE) == 0u ||
            g_clock.actual_vos != (PWR_CSR1_ACTVOS_SCALE0 >> 14)) {
            return false;
        }
    } else if (g_clock.actual_vos != (PWR_CSR1_ACTVOS_SCALE1 >> 14)) {
        return false;
    }
    return true;
}

bool clock_init(void)
{
    amp_clock_plan selected;
    bool ok;

    read_identification();
    (void)amp_clock_plan_build(&s_plan, AMP_CLOCK_PROFILE_HSI, AMP_CLOCK_HSI_HZ);
    g_clock.sysclk_hz = AMP_CLOCK_HSI_HZ;
    g_clock.hclk_hz = AMP_CLOCK_HSI_HZ;
    g_clock.pclk1_hz = AMP_CLOCK_HSI_HZ;
    g_clock.pclk2_hz = AMP_CLOCK_HSI_HZ;
    g_clock.pclk4_hz = AMP_CLOCK_HSI_HZ;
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

    if (!amp_clock_plan_select(&selected, g_clock.rev_id,
                              AMP_CLOCK_FORCE_CONSERVATIVE != 0,
                              AMP_CLOCK_HSI_HZ)) {
        return clock_fallback(CLOCK_FALLBACK_HSI);
    }
    if (selected.profile == AMP_CLOCK_PROFILE_480 &&
        !amp_clock_plan_supported_by_revision(&selected, g_clock.rev_id)) {
        return clock_fallback(CLOCK_FALLBACK_REVISION);
    }

    if (!clock_configure_voltage(&selected)) {
        return clock_fallback(CLOCK_FALLBACK_OVERDRIVE);
    }

    FLASH_ACR = FLASH_ACR_LATENCY(selected.flash_latency) |
                FLASH_ACR_WRHIGHFREQ(selected.flash_wrhighfreq);
    if ((FLASH_ACR & (FLASH_ACR_LATENCY_MASK | FLASH_ACR_WRHIGHFREQ_MASK)) !=
        (FLASH_ACR_LATENCY(selected.flash_latency) |
         FLASH_ACR_WRHIGHFREQ(selected.flash_wrhighfreq))) {
        return clock_fallback(CLOCK_FALLBACK_FLASH);
    }

    if (!clock_configure_pll(&selected)) {
        return clock_fallback(CLOCK_FALLBACK_PLL_LOCK);
    }
    clock_apply_dividers(&selected);

    RCC_CFGR = (RCC_CFGR & ~RCC_CFGR_SW_MASK) | RCC_CFGR_SW_PLL1;
    if (!wait_bits(RCC_BASE + 0x10u, RCC_CFGR_SWS_MASK, RCC_CFGR_SWS_PLL1,
                   WAIT_LIMIT_FAST)) {
        return clock_fallback(CLOCK_FALLBACK_SWITCH);
    }

    clock_update_from_registers();
    ok = clock_verify_plan(&selected);
    if (!ok) {
        return clock_fallback(CLOCK_FALLBACK_READBACK);
    }

    s_plan = selected;
    g_clock.flags |= CLOCK_FLAG_READBACK;
    if (selected.profile == AMP_CLOCK_PROFILE_400) {
        g_clock.flags |= CLOCK_FLAG_CONSERVATIVE;
        if (!AMP_CLOCK_FORCE_CONSERVATIVE && g_clock.rev_id < AMP_REV_ID_V) {
            g_clock.flags |= CLOCK_FLAG_REV_GATED;
        }
    }
    g_clock.fallback_reason = CLOCK_FALLBACK_NONE;
    return true;
}

const amp_clock_plan *clock_active_plan(void)
{
    return &s_plan;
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
    /* 3: AXI SRAM for .data/.bss and protocol buffers, write-back, XN.
     * Single-core image: S=0 avoids marking the region shareable, which keeps
     * write-allocate behaviour on Cortex-M7. */
    mpu_region(3u, AXI_BASE, AXI_SIZE,
               MPU_RASR_AP(3u) | MPU_RASR_TEX(0u) | MPU_RASR_C |
               MPU_RASR_B | MPU_RASR_XN);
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

void iwdg_init(void)
{
#if defined(AMP_ENABLE_IWDG) && (AMP_ENABLE_IWDG != 0)
    /* LSI ~32 kHz, /256, reload 0xFFF -> about 32 s.  Long enough for the
     * diagnostic protocol, short enough to recover a hung DSP call. */
    IWDG_KR = IWDG_KR_UNLOCK;
    IWDG_PR = 6u;   /* /256 */
    IWDG_RLR = 0xFFFu;
    while ((IWDG_SR & 3u) != 0u) {
        nop();
    }
    IWDG_KR = IWDG_KR_RELOAD;
    IWDG_KR = IWDG_KR_ENABLE;
#endif
}

void iwdg_refresh(void)
{
#if defined(AMP_ENABLE_IWDG) && (AMP_ENABLE_IWDG != 0)
    IWDG_KR = IWDG_KR_RELOAD;
#endif
}

void stack_init_instrumentation(void)
{
    uint32_t *word;
    uint32_t *limit;

    /* Preserve the active reset/SystemInit frames: paint only below them. */
    limit = (uint32_t *)(uintptr_t)(get_msp() - STACK_PAINT_MARGIN);
    for (word = (uint32_t *)(uintptr_t)_sstack; word < limit; ++word) {
        *word = STACK_PAINT_WORD;
    }
    dsb();
}

uint32_t stack_size_bytes(void)
{
    return (uint32_t)((uintptr_t)_estack - (uintptr_t)_sstack);
}

uint32_t stack_high_water_bytes(void)
{
    const uint32_t *word;
    const uint32_t *end = (const uint32_t *)(uintptr_t)_estack;

    for (word = (const uint32_t *)(uintptr_t)_sstack; word < end; ++word) {
        if (*word != STACK_PAINT_WORD) {
            return (uint32_t)((uintptr_t)end - (uintptr_t)word);
        }
    }
    return 0u;
}

uint32_t stack_free_bytes(void)
{
    uint32_t used = stack_high_water_bytes();

    return (stack_size_bytes() > used) ? (stack_size_bytes() - used) : 0u;
}

bool stack_instrumentation_ok(void)
{
    uint32_t used = stack_high_water_bytes();

    return (_estack > _sstack) && (used <= stack_size_bytes()) &&
           (used >= STACK_PAINT_MARGIN);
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
    stack_init_instrumentation();

    /* Precise faults for diagnostics.  Unaligned accesses are intentionally
     * left enabled; the protocol code does not require trapping them. */
    SCB_SHCSR |= SCB_SHCSR_MEMFAULTENA | SCB_SHCSR_BUSFAULTENA | SCB_SHCSR_USGFAULTENA;
    dsb();
    isb();
}
