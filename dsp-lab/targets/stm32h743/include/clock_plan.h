/*
 * Pure clock-plan arithmetic for the STM32H743.
 *
 * This header is deliberately free of register access so the same code can be
 * compiled for the target and for a host unit test.  It encodes the two
 * supported PLL1 plans and the conservative HSI fallback.
 *
 * References (official ST documentation):
 *   - RM0433 Rev 8, section 9 (RCC), "PLL1 configuration":
 *       PLL1 input (ref1_ck) 1..16 MHz;
 *       PLL1 VCO wide range 192..836 MHz, medium range 150..420 MHz;
 *       PLL1RGE: 00=1..2, 01=2..4, 10=4..8, 11=8..16 MHz.
 *   - RM0433 Rev 8, Table 17 (FLASH wait states):
 *       240 MHz AXI in VOS0 -> 4 wait states (also ST AN DM00306681);
 *       200 MHz AXI in VOS1 -> 3 wait states (conservative).
 *   - ES0392 Rev 9, limitation 2.2.20: VOS0/480 MHz is not available on
 *     silicon revision Y (REV_ID 0x1003); revision V (REV_ID 0x2003) supports
 *     it.  Unknown/older revisions therefore receive the 400 MHz plan.
 *
 * The PLL1 VCO is 480 MHz (480 MHz plan) or 400 MHz (400 MHz plan), never
 * 960 MHz: with PLL1P=2 the old M=4/N=60 configuration produced a 960 MHz VCO,
 * outside the 192..836 MHz wide range.  Using PLL1P=1 keeps the VCO inside the
 * documented range while producing the same CPU frequency.
 */
#ifndef AMP_CLOCK_PLAN_H
#define AMP_CLOCK_PLAN_H

#include <stdbool.h>
#include <stdint.h>

#define AMP_CLOCK_HSI_HZ 64000000u

#define AMP_PLL_INPUT_MIN_HZ 1000000u
#define AMP_PLL_INPUT_MAX_HZ 16000000u
#define AMP_PLL_VCO_WIDE_MIN_HZ 192000000u
#define AMP_PLL_VCO_WIDE_MAX_HZ 836000000u
#define AMP_PLL_DIV_MIN 1u
#define AMP_PLL_DIV_MAX 128u

#define AMP_SYSCLK_ABS_MAX_HZ 480000000u
#define AMP_SYSCLK_CONSERVATIVE_MAX_HZ 400000000u
#define AMP_HCLK_ABS_MAX_HZ 240000000u
#define AMP_APB_ABS_MAX_HZ 120000000u

/* DBGMCU IDCODE revision identifiers (ES0392). */
#define AMP_REV_ID_Y 0x1003u
#define AMP_REV_ID_V 0x2003u

typedef enum {
    AMP_CLOCK_PROFILE_AUTO = 0, /* 480 MHz only on revision V or newer */
    AMP_CLOCK_PROFILE_480 = 1,  /* VOS0 + overdrive, revision-gated */
    AMP_CLOCK_PROFILE_400 = 2,  /* VOS1, no overdrive, all revisions */
    AMP_CLOCK_PROFILE_HSI = 3   /* fallback: HSI 64 MHz */
} amp_clock_profile;

typedef struct {
    const char *name;
    amp_clock_profile profile;
    uint32_t m; /* PLL1 DIVM1 */
    uint32_t n; /* PLL1 DIVN1 */
    uint32_t p; /* PLL1 DIVP1 */
    uint32_t q; /* PLL1 DIVQ1 */
    uint32_t r; /* PLL1 DIVR1 */
    uint32_t hsi_div; /* HSIDIV: 1, 2, 4 or 8 */
    uint32_t ref_hz;
    uint32_t vco_hz;
    uint32_t pll_p_hz;
    uint32_t pll_q_hz;
    uint32_t pll_r_hz;
    uint32_t d1cpre;
    uint32_t hpre;
    uint32_t d1ppre;
    uint32_t d2ppre1;
    uint32_t d2ppre2;
    uint32_t d3ppre;
    uint32_t sysclk_hz;
    uint32_t hclk_hz;
    uint32_t pclk1_hz;
    uint32_t pclk2_hz;
    uint32_t pclk4_hz;
    uint32_t flash_latency;
    uint32_t flash_wrhighfreq;
    uint32_t vos;       /* 0 = VOS0, 1 = VOS1, 2 = VOS2, 3 = VOS3 */
    bool overdrive;     /* SYSCFG_PWRCR.ODEN must be set */
    uint32_t min_rev_id;/* minimum IDCODE revision for this plan */
} amp_clock_plan;

static inline uint32_t amp_clock_div_valid(uint32_t value, uint32_t minimum)
{
    return (value >= minimum) && (value <= 512u);
}

/* Conservative lower bound for the number of FLASH wait states.  A larger
 * value is always safe for reads; this only rejects configurations that would
 * be too fast for the documentation. */
static inline uint32_t amp_clock_required_latency(uint32_t hclk_hz)
{
    if (hclk_hz > 225000000u) {
        return 4u;
    }
    if (hclk_hz > 180000000u) {
        return 3u;
    }
    if (hclk_hz > 120000000u) {
        return 2u;
    }
    if (hclk_hz > 60000000u) {
        return 1u;
    }
    return 0u;
}

static inline uint32_t amp_clock_required_wrhighfreq(uint32_t hclk_hz)
{
    if (hclk_hz > 185000000u) {
        return 2u;
    }
    if (hclk_hz > 120000000u) {
        return 1u;
    }
    return 0u;
}

static inline bool amp_clock_plan_valid(const amp_clock_plan *plan, uint32_t hsi_hz);

static inline bool amp_clock_plan_build(amp_clock_plan *plan,
                                        amp_clock_profile profile,
                                        uint32_t hsi_hz)
{
    amp_clock_plan value = {0};

    if (plan == 0) {
        return false;
    }
    switch (profile) {
    case AMP_CLOCK_PROFILE_480:
        value.name = "h743-480-vos0";
        value.profile = profile;
        value.m = 4u;
        value.n = 30u;
        value.p = 1u;
        value.q = 10u; /* 48 MHz PLL1Q, available for a future USB clock */
        value.r = 2u;  /* 240 MHz PLL1R, unused by this image */
        value.flash_latency = 4u;
        value.flash_wrhighfreq = 2u;
        value.vos = 0u;
        value.overdrive = true;
        value.min_rev_id = AMP_REV_ID_V;
        break;
    case AMP_CLOCK_PROFILE_400:
        value.name = "h743-400-vos1";
        value.profile = profile;
        value.m = 4u;
        value.n = 25u;
        value.p = 1u;
        value.q = 8u; /* 50 MHz PLL1Q, unused */
        value.r = 4u; /* 100 MHz PLL1R, unused */
        value.flash_latency = 3u;
        value.flash_wrhighfreq = 2u;
        value.vos = 1u;
        value.overdrive = false;
        value.min_rev_id = 0u;
        break;
    case AMP_CLOCK_PROFILE_HSI:
        value.name = "hsi-64";
        value.profile = profile;
        value.hsi_div = 1u;
        value.d1cpre = 1u;
        value.hpre = 1u;
        value.d1ppre = 1u;
        value.d2ppre1 = 1u;
        value.d2ppre2 = 1u;
        value.d3ppre = 1u;
        value.sysclk_hz = hsi_hz;
        value.hclk_hz = hsi_hz;
        value.pclk1_hz = hsi_hz;
        value.pclk2_hz = hsi_hz;
        value.pclk4_hz = hsi_hz;
        value.flash_latency = 2u; /* conservative; table needs at most 1 */
        value.flash_wrhighfreq = 0u;
        value.vos = 1u;
        value.overdrive = false;
        value.min_rev_id = 0u;
        *plan = value;
        return amp_clock_plan_valid(plan, hsi_hz);
    case AMP_CLOCK_PROFILE_AUTO:
    default:
        return false;
    }

    /* Common for the two PLL plans: HSI / M, /1 D1CPRE, /2 HPRE, /2 APB. */
    value.hsi_div = 1u;
    value.d1cpre = 1u;
    value.hpre = 2u;
    value.d1ppre = 2u;
    value.d2ppre1 = 2u;
    value.d2ppre2 = 2u;
    value.d3ppre = 2u;
    if (value.m == 0u) {
        return false;
    }
    value.ref_hz = hsi_hz / value.hsi_div / value.m;
    value.vco_hz = value.ref_hz * value.n;
    value.pll_p_hz = value.vco_hz / value.p;
    value.pll_q_hz = value.vco_hz / value.q;
    value.pll_r_hz = value.vco_hz / value.r;
    value.sysclk_hz = value.pll_p_hz / value.d1cpre;
    value.hclk_hz = value.sysclk_hz / value.hpre;
    value.pclk1_hz = value.hclk_hz / value.d2ppre1;
    value.pclk2_hz = value.hclk_hz / value.d2ppre2;
    value.pclk4_hz = value.hclk_hz / value.d3ppre;
    *plan = value;
    return amp_clock_plan_valid(plan, hsi_hz);
}

static inline bool amp_clock_plan_valid(const amp_clock_plan *plan, uint32_t hsi_hz)
{
    uint32_t ref;
    uint32_t vco;

    if (plan == 0 || hsi_hz == 0u) {
        return false;
    }
    if (plan->profile == AMP_CLOCK_PROFILE_HSI) {
        return plan->hsi_div >= 1u && plan->hsi_div <= 8u &&
               (plan->hsi_div & (plan->hsi_div - 1u)) == 0u &&
               plan->sysclk_hz == hsi_hz / plan->hsi_div &&
               plan->hclk_hz == plan->sysclk_hz && plan->pclk2_hz == plan->hclk_hz &&
               plan->flash_latency >= amp_clock_required_latency(plan->hclk_hz) &&
               !plan->overdrive;
    }
    if (!amp_clock_div_valid(plan->m, 1u) || plan->m > 64u ||
        !amp_clock_div_valid(plan->n, 4u) || plan->n > 512u ||
        !amp_clock_div_valid(plan->p, 1u) || plan->p > 128u ||
        !amp_clock_div_valid(plan->q, 1u) || plan->q > 128u ||
        !amp_clock_div_valid(plan->r, 1u) || plan->r > 128u) {
        return false;
    }
    if (plan->hsi_div != 1u) {
        return false;
    }
    ref = hsi_hz / plan->m;
    vco = ref * plan->n;
    if (ref < AMP_PLL_INPUT_MIN_HZ || ref > AMP_PLL_INPUT_MAX_HZ) {
        return false;
    }
    if (vco < AMP_PLL_VCO_WIDE_MIN_HZ || vco > AMP_PLL_VCO_WIDE_MAX_HZ) {
        return false;
    }
    if (plan->vco_hz != vco || plan->ref_hz != ref) {
        return false;
    }
    if (plan->pll_p_hz != vco / plan->p ||
        plan->pll_q_hz != vco / plan->q ||
        plan->pll_r_hz != vco / plan->r) {
        return false;
    }
    if (plan->pll_p_hz > AMP_SYSCLK_ABS_MAX_HZ ||
        plan->pll_q_hz > AMP_SYSCLK_ABS_MAX_HZ ||
        plan->pll_r_hz > AMP_SYSCLK_ABS_MAX_HZ) {
        return false;
    }
    if (plan->sysclk_hz != plan->pll_p_hz / plan->d1cpre ||
        plan->hclk_hz != plan->sysclk_hz / plan->hpre ||
        plan->pclk1_hz != plan->hclk_hz / plan->d2ppre1 ||
        plan->pclk2_hz != plan->hclk_hz / plan->d2ppre2 ||
        plan->pclk4_hz != plan->hclk_hz / plan->d3ppre) {
        return false;
    }
    if (plan->sysclk_hz > AMP_SYSCLK_ABS_MAX_HZ ||
        plan->hclk_hz > AMP_HCLK_ABS_MAX_HZ ||
        plan->pclk1_hz > AMP_APB_ABS_MAX_HZ ||
        plan->pclk2_hz > AMP_APB_ABS_MAX_HZ ||
        plan->pclk4_hz > AMP_APB_ABS_MAX_HZ) {
        return false;
    }
    if (plan->flash_latency < amp_clock_required_latency(plan->hclk_hz) ||
        plan->flash_wrhighfreq < amp_clock_required_wrhighfreq(plan->hclk_hz)) {
        return false;
    }
    if (plan->overdrive) {
        if (plan->vos != 0u) {
            return false;
        }
    } else {
        if (plan->vos == 0u) {
            return false;
        }
        if (plan->sysclk_hz > AMP_SYSCLK_CONSERVATIVE_MAX_HZ) {
            return false;
        }
    }
    return true;
}

static inline bool amp_clock_plan_supported_by_revision(const amp_clock_plan *plan,
                                                        uint32_t rev_id)
{
    if (plan == 0) {
        return false;
    }
    if (!plan->overdrive) {
        return true;
    }
    /* Only the 0x2xxx revision family (V and documented successors) has VOS0.
     * An unknown or malformed IDCODE must not accidentally enable overdrive. */
    return rev_id >= plan->min_rev_id && rev_id < 0x3000u;
}

/* Choose the fastest plan this revision can safely run.  An unknown revision
 * (including 0 from a failed IDCODE read) gets the conservative 400 MHz plan. */
static inline bool amp_clock_plan_select(amp_clock_plan *plan, uint32_t rev_id,
                                         bool force_conservative, uint32_t hsi_hz)
{
    amp_clock_plan candidate;

    if (plan == 0) {
        return false;
    }
    if (!force_conservative && amp_clock_plan_build(&candidate, AMP_CLOCK_PROFILE_480, hsi_hz) &&
        amp_clock_plan_supported_by_revision(&candidate, rev_id)) {
        *plan = candidate;
        return true;
    }
    return amp_clock_plan_build(plan, AMP_CLOCK_PROFILE_400, hsi_hz);
}

#endif /* AMP_CLOCK_PLAN_H */
