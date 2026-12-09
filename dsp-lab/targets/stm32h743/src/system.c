#include "system.h"

#include <stddef.h>

#include "fault.h"
#include "util.h"

clock_info g_clock;
uint32_t SystemCoreClock = AMP_CLOCK_HSI_HZ;
bool g_dwt_ok = false;
static bool s_iwdg_ok = false;

extern uint8_t _sstack[];
extern uint8_t _estack[];

#define FLASH_LATENCY_FALLBACK 2u
#define FLASH_WRHIGHFREQ_FALLBACK 0u

#define WAIT_LIMIT_FAST 5000000u
#define WAIT_LIMIT_SHORT 200000u

#define STACK_PAINT_WORD 0xC0DEC0DEu
#define STACK_PAINT_MARGIN 256u

#ifndef AMP_CLOCK_FORCE_CONSERVATIVE
#define AMP_CLOCK_FORCE_CONSERVATIVE 0
#endif

/* 480 MHz/VOS0 is opt-in.  AUTO and the default build stay at HSE 400 MHz. */
#ifndef AMP_CLOCK_ALLOW_480
#define AMP_CLOCK_ALLOW_480 0
#endif

static amp_clock_plan s_plan;
static bool s_stack_painted;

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
    return amp_clock_hpre_divider(field);
}

uint32_t clock_apb_divider(uint32_t field)
{
    return amp_clock_apb_divider(field);
}

static uint32_t hpre_code(uint32_t divider)
{
    return amp_clock_hpre_code(divider);
}

static uint32_t apb_code(uint32_t divider)
{
    return amp_clock_apb_code(divider);
}

static uint32_t pll_source_hz(uint32_t pllckselr, uint32_t hsi_div)
{
    switch (pllckselr & RCC_PLLCKSELR_PLLSRC_MASK) {
    case RCC_PLLCKSELR_PLLSRC_HSI:
        return AMP_CLOCK_HSI_HZ / (hsi_div != 0u ? hsi_div : 1u);
    case RCC_PLLCKSELR_PLLSRC_HSE:
        return AMP_CLOCK_HSE_HZ;
    default:
        return 0u;
    }
}

void clock_update_from_registers(void)
{
    uint32_t cfgr = RCC_CFGR;
    uint32_t sws = amp_clock_sws(cfgr);
    uint32_t d1cfgr = RCC_D1CFGR;
    uint32_t d2cfgr = RCC_D2CFGR;
    uint32_t d3cfgr = RCC_D3CFGR;
    uint32_t hsidiv_field = (RCC_CR & RCC_CR_HSIDIV_MASK) >> 3;
    uint32_t pllckselr = RCC_PLLCKSELR;
    uint32_t pllcfgr_raw = RCC_PLLCFGR;
    uint32_t plldivr_raw = RCC_PLL1DIVR;
    amp_pllcfgr_fields pllcfgr = amp_clock_decode_pllcfgr(pllcfgr_raw);
    uint32_t n;
    uint32_t p;
    uint32_t q;
    uint32_t r;
    uint32_t d1cpre = clock_hpre_divider((d1cfgr & RCC_D1CFGR_D1CPRE_MASK) >> 8);
    uint32_t hpre = clock_hpre_divider(d1cfgr & RCC_D1CFGR_HPRE_MASK);
    uint32_t d1ppre = clock_apb_divider((d1cfgr & RCC_D1CFGR_D1PPRE_MASK) >> 4);
    uint32_t d2ppre1 = clock_apb_divider((d2cfgr & RCC_D2CFGR_D2PPRE1_MASK) >> 4);
    uint32_t d2ppre2 = clock_apb_divider((d2cfgr & RCC_D2CFGR_D2PPRE2_MASK) >> 8);
    uint32_t d3ppre = clock_apb_divider((d3cfgr & RCC_D3CFGR_D3PPRE_MASK) >> 4);
    uint32_t source_hz;
    uint32_t sysclk = 0u;

    g_clock.hsi_div = 1u << (hsidiv_field & 3u);
    g_clock.flash_latency = FLASH_ACR & FLASH_ACR_LATENCY_MASK;
    g_clock.flash_wrhighfreq = (FLASH_ACR & FLASH_ACR_WRHIGHFREQ_MASK) >> 4;
    g_clock.actual_vos = (PWR_CSR1 & PWR_CSR1_ACTVOS_MASK) >> 14;
    g_clock.vos_configured = (PWR_D3CR & PWR_D3CR_VOS_MASK) >> 14;
    g_clock.flags = 0u;
    g_clock.pll_ref_hz = 0u;
    g_clock.pll_vco_hz = 0u;
    g_clock.pll_source = pllckselr & RCC_PLLCKSELR_PLLSRC_MASK;
    g_clock.pll_rge = pllcfgr.rge;
    g_clock.pll_outputs_enabled = (pllcfgr.divp_en ? 1u : 0u) |
                                  (pllcfgr.divq_en ? 2u : 0u) |
                                  (pllcfgr.divr_en ? 4u : 0u);
    g_clock.pll_m = (pllckselr >> RCC_PLLCKSELR_DIVM1_Pos) & 0x3Fu;
    amp_clock_decode_divr(plldivr_raw, &n, &p, &q, &r);
    g_clock.pll_n = n;
    g_clock.pll_p = p;
    g_clock.pll_q = q;
    g_clock.pll_r = r;

    if (d1cpre == 0u || hpre == 0u || d1ppre == 0u || d2ppre1 == 0u ||
        d2ppre2 == 0u || d3ppre == 0u) {
        d1cpre = hpre = d1ppre = d2ppre1 = d2ppre2 = d3ppre = 1u;
    }

    source_hz = pll_source_hz(pllckselr, g_clock.hsi_div);
    if ((RCC_CR & RCC_CR_PLL1RDY) != 0u) {
        g_clock.flags |= CLOCK_FLAG_PLL_LOCKED;
        if (source_hz != 0u && g_clock.pll_m != 0u) {
            g_clock.pll_ref_hz = source_hz / g_clock.pll_m;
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

    if (sws == RCC_CFGR_SWS_PLL1_VALUE) {
        if ((g_clock.flags & CLOCK_FLAG_PLL_LOCKED) != 0u &&
            source_hz != 0u && g_clock.pll_m != 0u && g_clock.pll_p != 0u &&
            g_clock.pll_q != 0u && g_clock.pll_r != 0u &&
            g_clock.pll_ref_hz >= AMP_PLL_INPUT_MIN_HZ &&
            g_clock.pll_ref_hz <= AMP_PLL_INPUT_MAX_HZ &&
            g_clock.pll_rge == amp_clock_rge_for_ref(g_clock.pll_ref_hz) &&
            pllcfgr.vco_sel == AMP_PLL_VCOSEL_WIDE &&
            g_clock.pll_vco_hz >= AMP_PLL_VCO_WIDE_MIN_HZ &&
            g_clock.pll_vco_hz <= AMP_PLL_VCO_WIDE_MAX_HZ) {
            sysclk = (g_clock.pll_vco_hz / g_clock.pll_p) / d1cpre;
        }
    } else if (sws == RCC_CFGR_SWS_HSE_VALUE) {
        g_clock.flags |= CLOCK_FLAG_HSE;
        sysclk = AMP_CLOCK_HSE_HZ / d1cpre;
    } else if (sws == RCC_CFGR_SWS_HSI_VALUE) {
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
    (void)wait_bits(RCC_BASE + 0x10u, RCC_CFGR_SWS_MASK,
                    RCC_CFGR_SWS_HSI_FIELD, WAIT_LIMIT_FAST);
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
    (void)amp_clock_plan_build(&s_plan, AMP_CLOCK_PROFILE_HSI,
                               AMP_CLOCK_HSI_HZ, 0u);
    return false;
}

static bool clock_start_hse(void)
{
    RCC_CR &= ~RCC_CR_HSEBYP;
    RCC_CR |= RCC_CR_HSEON;
    if (!wait_bits(RCC_BASE + 0x00u, RCC_CR_HSERDY, RCC_CR_HSERDY,
                   WAIT_LIMIT_FAST)) {
        RCC_CR &= ~RCC_CR_HSEON;
        return false;
    }
    return true;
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
        if (!wait_bits(PWR_BASE + 0x04u, PWR_CSR1_ACTVOSRDY,
                       PWR_CSR1_ACTVOSRDY, WAIT_LIMIT_FAST)) {
            return false;
        }
        SYSCFG_PWRCR |= SYSCFG_PWRCR_ODEN;
        if (!wait_bits(PWR_BASE + 0x04u,
                       PWR_CSR1_ACTVOSRDY | PWR_CSR1_ACTVOS_MASK,
                       PWR_CSR1_ACTVOSRDY | PWR_CSR1_ACTVOS_SCALE0,
                       WAIT_LIMIT_FAST) ||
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
    uint32_t source = (plan->source == AMP_CLOCK_SRC_HSE) ?
                      RCC_PLLCKSELR_PLLSRC_HSE : RCC_PLLCKSELR_PLLSRC_HSI;

    if (!amp_clock_plan_valid(plan)) {
        return false;
    }
    if (plan->source == AMP_CLOCK_SRC_HSE &&
        (RCC_CR & RCC_CR_HSERDY) == 0u) {
        return false;
    }

    /* PLL1 must be off while its dividers and source are rewritten. */
    RCC_CR &= ~RCC_CR_PLL1ON;
    if (!wait_bits(RCC_BASE + 0x00u, RCC_CR_PLL1RDY, 0u, WAIT_LIMIT_SHORT)) {
        return false;
    }
    RCC_PLLCKSELR = (plan->m << RCC_PLLCKSELR_DIVM1_Pos) | source;
    RCC_PLLCFGR = amp_clock_encode_pllcfgr(plan->ref_hz, true);
    RCC_PLL1DIVR = amp_clock_encode_divr(plan->n, plan->p, plan->q, plan->r);
    RCC_PLL1FRACR = 0u;
    RCC_CR |= RCC_CR_PLL1ON;
    return wait_bits(RCC_BASE + 0x00u, RCC_CR_PLL1RDY, RCC_CR_PLL1RDY,
                     WAIT_LIMIT_FAST);
}

static void clock_apply_dividers(const amp_clock_plan *plan)
{
    RCC_D1CFGR = (hpre_code(plan->d1cpre) << 8) |
                 hpre_code(plan->hpre) |
                 (apb_code(plan->d1ppre) << 4);
    RCC_D2CFGR = (apb_code(plan->d2ppre1) << 4) |
                 (apb_code(plan->d2ppre2) << 8);
    RCC_D3CFGR = (apb_code(plan->d3ppre) << 4);
    dsb();
    isb();
}

bool clock_matches_plan(const amp_clock_plan *plan)
{
    uint32_t expected_vos;
    uint32_t expected_source;

    if (plan == 0 || !amp_clock_plan_valid(plan)) {
        return false;
    }
    expected_source = (plan->source == AMP_CLOCK_SRC_HSE) ?
                      RCC_PLLCKSELR_PLLSRC_HSE : RCC_PLLCKSELR_PLLSRC_HSI;

    if (g_clock.sysclk_hz != plan->sysclk_hz ||
        g_clock.hclk_hz != plan->hclk_hz ||
        g_clock.pclk1_hz != plan->pclk1_hz ||
        g_clock.pclk2_hz != plan->pclk2_hz ||
        g_clock.pclk4_hz != plan->pclk4_hz ||
        g_clock.flash_latency < plan->flash_latency ||
        g_clock.flash_wrhighfreq < plan->flash_wrhighfreq) {
        return false;
    }
    if (plan->profile == AMP_CLOCK_PROFILE_HSI) {
        return g_clock.hsi_div == plan->hsi_div &&
               (g_clock.flags & CLOCK_FLAG_HSI) != 0u &&
               g_clock.actual_vos == (PWR_CSR1_ACTVOS_SCALE1 >> 14);
    }
    if (g_clock.pll_source != expected_source ||
        g_clock.pll_m != plan->m || g_clock.pll_n != plan->n ||
        g_clock.pll_p != plan->p || g_clock.pll_q != plan->q ||
        g_clock.pll_r != plan->r ||
        g_clock.pll_ref_hz != plan->ref_hz ||
        g_clock.pll_vco_hz != plan->vco_hz ||
        g_clock.pll_rge != amp_clock_rge_for_ref(plan->ref_hz)) {
        return false;
    }
    if (g_clock.pll_outputs_enabled != 7u) {
        return false;
    }
    expected_vos = plan->overdrive ? PWR_CSR1_ACTVOS_SCALE0 :
                                    PWR_CSR1_ACTVOS_SCALE1;
    if (g_clock.actual_vos != (expected_vos >> 14)) {
        return false;
    }
    if (plan->overdrive) {
        return (g_clock.flags & CLOCK_FLAG_OVERDRIVE) != 0u;
    }
    return (g_clock.flags & CLOCK_FLAG_OVERDRIVE) == 0u;
}

bool clock_init(void)
{
    amp_clock_plan selected;
    amp_clock_profile requested;
    uint32_t hse_hz = AMP_CLOCK_HSE_HZ;
    bool ok;
    bool rev_gated = false;

    read_identification();
    (void)amp_clock_plan_build(&s_plan, AMP_CLOCK_PROFILE_HSI,
                               AMP_CLOCK_HSI_HZ, 0u);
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
    if (!wait_bits(RCC_BASE + 0x00u, RCC_CR_HSIRDY, RCC_CR_HSIRDY,
                   WAIT_LIMIT_FAST)) {
        return clock_fallback(CLOCK_FALLBACK_HSI);
    }
    if ((RCC_CR & RCC_CR_HSIDIV_MASK) != 0u) {
        RCC_CR &= ~RCC_CR_HSIDIV_MASK;
        if (!wait_bits(RCC_BASE + 0x00u, RCC_CR_HSIRDY, RCC_CR_HSIRDY,
                       WAIT_LIMIT_FAST)) {
            return clock_fallback(CLOCK_FALLBACK_HSI);
        }
    }

    /* SYSCFG is needed for the overdrive bit. */
    RCC_APB4ENR |= RCC_APB4ENR_SYSCFGEN;
    (void)RCC_APB4ENR;

#if AMP_CLOCK_ALLOW_480
    requested = AMP_CLOCK_PROFILE_480;
#else
    requested = AMP_CLOCK_PROFILE_AUTO;
#endif

    if (requested != AMP_CLOCK_PROFILE_HSI) {
        if (!clock_start_hse()) {
            return clock_fallback(CLOCK_FALLBACK_HSE);
        }
    } else {
        hse_hz = 0u;
    }

    if (!amp_clock_plan_select(&selected, requested, g_clock.rev_id,
                               AMP_CLOCK_FORCE_CONSERVATIVE != 0,
                               AMP_CLOCK_HSI_HZ, hse_hz)) {
        return clock_fallback(CLOCK_FALLBACK_HSI);
    }
    if (requested == AMP_CLOCK_PROFILE_480 &&
        selected.profile == AMP_CLOCK_PROFILE_400) {
        rev_gated = (AMP_CLOCK_FORCE_CONSERVATIVE == 0);
    }

    if (!clock_configure_voltage(&selected)) {
        return clock_fallback(selected.overdrive ? CLOCK_FALLBACK_OVERDRIVE :
                                                    CLOCK_FALLBACK_VOS);
    }

    FLASH_ACR = FLASH_ACR_LATENCY(selected.flash_latency) |
                FLASH_ACR_WRHIGHFREQ(selected.flash_wrhighfreq);
    dsb();
    if ((FLASH_ACR & (FLASH_ACR_LATENCY_MASK | FLASH_ACR_WRHIGHFREQ_MASK)) !=
        (FLASH_ACR_LATENCY(selected.flash_latency) |
         FLASH_ACR_WRHIGHFREQ(selected.flash_wrhighfreq))) {
        return clock_fallback(CLOCK_FALLBACK_FLASH);
    }

    clock_apply_dividers(&selected);

    if (selected.profile == AMP_CLOCK_PROFILE_HSI) {
        RCC_CFGR = (RCC_CFGR & ~RCC_CFGR_SW_MASK) | RCC_CFGR_SW_HSI;
        if (!wait_bits(RCC_BASE + 0x10u, RCC_CFGR_SWS_MASK,
                       RCC_CFGR_SWS_HSI_FIELD, WAIT_LIMIT_FAST)) {
            return clock_fallback(CLOCK_FALLBACK_SWITCH);
        }
    } else {
        if (!clock_configure_pll(&selected)) {
            return clock_fallback(CLOCK_FALLBACK_PLL_LOCK);
        }
        RCC_CFGR = (RCC_CFGR & ~RCC_CFGR_SW_MASK) | RCC_CFGR_SW_PLL1;
        if (!wait_bits(RCC_BASE + 0x10u, RCC_CFGR_SWS_MASK,
                       RCC_CFGR_SWS_PLL1_FIELD, WAIT_LIMIT_FAST)) {
            return clock_fallback(CLOCK_FALLBACK_SWITCH);
        }
    }

    clock_update_from_registers();
    ok = clock_matches_plan(&selected);
    if (!ok) {
        return clock_fallback(CLOCK_FALLBACK_READBACK);
    }

    s_plan = selected;
    g_clock.flags |= CLOCK_FLAG_READBACK;
    if (rev_gated) {
        g_clock.flags |= CLOCK_FLAG_REV_GATED;
    }
    if (selected.profile == AMP_CLOCK_PROFILE_400) {
        g_clock.flags |= CLOCK_FLAG_CONSERVATIVE;
    }
    if (selected.profile == AMP_CLOCK_PROFILE_480) {
        g_clock.flags |= CLOCK_FLAG_OVERDRIVE;
    }
    if (selected.source == AMP_CLOCK_SRC_HSE) {
        g_clock.flags |= CLOCK_FLAG_HSE;
    }
    g_clock.flags |= CLOCK_FLAG_VOS_OK;
    g_clock.fallback_reason = CLOCK_FALLBACK_NONE;
    return true;
}

const amp_clock_plan *clock_active_plan(void)
{
    return &s_plan;
}

bool clock_profile_is_performance(void)
{
    return s_plan.profile == AMP_CLOCK_PROFILE_400 ||
           s_plan.profile == AMP_CLOCK_PROFILE_480;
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

/*
 * IWDG bring-up follows the ST sequence: start the watchdog (this also starts
 * the LSI), unlock the PR/RLR registers, program them, wait for the update
 * flags with a bounded timeout, then refresh.  The previous code waited for
 * the update flags *before* starting the watchdog, which never completed.
 * The watchdog is disabled by default and must stay that way during bring-up.
 */
bool iwdg_init(void)
{
    s_iwdg_ok = false;
#if defined(AMP_ENABLE_IWDG) && (AMP_ENABLE_IWDG != 0)
    IWDG_KR = IWDG_KR_ENABLE;
    IWDG_KR = IWDG_KR_UNLOCK;
    IWDG_PR = 6u;   /* /256 */
    IWDG_RLR = 0xFFFu; /* ~32 s at LSI 32 kHz / 256 */
    if (!wait_bits(IWDG_BASE + 0x0Cu, IWDG_UPDATE_FLAGS, 0u,
                   WAIT_LIMIT_FAST)) {
        /* Keep the running watchdog refreshed, but report that the requested
         * timing was not accepted. */
        IWDG_KR = IWDG_KR_RELOAD;
        return false;
    }
    IWDG_KR = IWDG_KR_RELOAD;
    s_iwdg_ok = true;
#endif
    return s_iwdg_ok;
}

void iwdg_refresh(void)
{
#if defined(AMP_ENABLE_IWDG) && (AMP_ENABLE_IWDG != 0)
    if (s_iwdg_ok) {
        IWDG_KR = IWDG_KR_RELOAD;
    }
#endif
}

bool iwdg_ready(void)
{
    return s_iwdg_ok;
}

/* ------------------------------------------------------------------------- */
/* Onboard LED (PE3, active low)                                             */
/* ------------------------------------------------------------------------- */
void led_init(void)
{
    RCC_AHB4ENR |= RCC_AHB4ENR_GPIOEEN;
    (void)RCC_AHB4ENR;
    GPIOE_MODER = (GPIOE_MODER & ~(3u << (LED_PIN * 2u))) |
                  (GPIO_MODE_OUTPUT << (LED_PIN * 2u));
    GPIOE_OTYPER &= ~(1u << LED_PIN);
    GPIOE_OSPEEDR = (GPIOE_OSPEEDR & ~(3u << (LED_PIN * 2u))) |
                    (GPIO_OSPEED_LOW << (LED_PIN * 2u));
    GPIOE_PUPDR &= ~(3u << (LED_PIN * 2u));
    led_off();
}

void led_on(void)
{
    GPIOE_BSRR = LED_BSRR_RESET; /* active low */
}

void led_off(void)
{
    GPIOE_BSRR = LED_BSRR_SET;
}

void led_toggle(void)
{
    static bool on;

    on = !on;
    if (on) {
        led_on();
    } else {
        led_off();
    }
}

static void led_delay(uint32_t loops)
{
    volatile uint32_t spin;

    for (spin = 0u; spin < loops; ++spin) {
        nop();
    }
}

void led_fault_pattern(uint32_t kind)
{
    uint32_t pulses = (kind >= AMP_FAULT_HARD && kind <= AMP_FAULT_USAGE) ?
                      kind : AMP_FAULT_DEFAULT;
    uint32_t index;

    /* One long pulse separates repeats of the code. */
    led_on();
    led_delay(4000000u);
    led_off();
    led_delay(2000000u);
    for (index = 0u; index < pulses; ++index) {
        led_on();
        led_delay(800000u);
        led_off();
        led_delay(800000u);
    }
}

void stack_init_instrumentation(void)
{
    uint32_t *word;
    uint32_t *limit;

    s_stack_painted = false;
    /* Preserve the active reset/SystemInit frames: paint only below them. */
    limit = (uint32_t *)(uintptr_t)(get_msp() - STACK_PAINT_MARGIN);
    for (word = (uint32_t *)(uintptr_t)_sstack; word < limit; ++word) {
        *word = STACK_PAINT_WORD;
    }
    dsb();
    s_stack_painted = true;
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
    uint32_t size = stack_size_bytes();

    /* An exhausted stack overwrites the lowest painted word, which makes the
     * high-water mark equal to the full size.  That is a failure, not a pass:
     * the old check accepted it. */
    return s_stack_painted && (_estack > _sstack) && (size != 0u) &&
           (used >= STACK_PAINT_MARGIN) && (used < size) &&
           (*(const uint32_t *)(uintptr_t)_sstack == STACK_PAINT_WORD);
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
    led_init();
    led_off();
    stack_init_instrumentation();

    /* Precise faults for diagnostics.  Unaligned accesses are intentionally
     * left enabled; the protocol code does not require trapping them. */
    SCB_SHCSR |= SCB_SHCSR_MEMFAULTENA | SCB_SHCSR_BUSFAULTENA |
                 SCB_SHCSR_USGFAULTENA;
    dsb();
    isb();
}
