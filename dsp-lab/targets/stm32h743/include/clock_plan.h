/*
 * Pure clock-plan arithmetic for the STM32H743.
 *
 * This header is free of register access so the same code can be compiled for
 * the target and for a host unit test.  It contains three things:
 *
 *   1. the HSE/HSI plan arithmetic (input, PLL1, buses, flash timing, VOS);
 *   2. the *actual* RCC register encoding of the PLL1 dividers, so the target
 *      and the host test share one implementation;
 *   3. the matching decoder used by the readback verification.
 *
 * The register encoding is the part that was wrong in M1.6: RM0433 stores
 * DIVN1/DIVP1/DIVQ1/DIVR1 as "divide factor - 1" and stores DIVM1 directly.
 * Keeping encode and decode here makes a future off-by-one impossible to hide
 * in target-only code.
 *
 * References (official ST documentation):
 *   - RM0433 Rev 9, section 8 (RCC), PLL1 configuration:
 *       PLL1 input (ref1_ck) 1..16 MHz;
 *       PLL1 VCO wide range 192..836 MHz, medium range 150..420 MHz;
 *       PLL1RGE: 00=1..2, 01=2..4, 10=4..8, 11=8..16 MHz;
 *       RCC_PLL1DIVR.DIVN1/DIVP1/DIVQ1/DIVR1 = divide factor - 1;
 *       RCC_PLLCKSELR.DIVM1 = divide factor (1..63).
 *   - RM0433 Rev 9, table 17 (FLASH wait states):
 *       VOS1: 185..210 MHz AXI needs 2 WS and WRHIGHFREQ=10;
 *       VOS0: 225..240 MHz AXI needs 4 WS and WRHIGHFREQ=10.
 *     This project keeps one extra wait state for the 400 MHz plan.
 *   - RM0433 Rev 9, section 9 (PWR):
 *       PWR_D3CR.VOS 00=VOS3, 01=VOS2, 10=VOS1, 11=VOS0.
 *   - ES0392 Rev 16, limitation 2.2.21: VOS0 (480 MHz) is not available on
 *     revision Y (REV_ID 0x1003); revision V (REV_ID 0x2003) supports it.
 *     Unknown/older revisions therefore never receive VOS0 automatically.
 *
 * The WeAct Mini STM32H743VIT6 board used by this project has a 25 MHz HSE.
 * The Laika-Daisy implementation (commit c1f55dca) uses the same board and
 * configures 25 MHz / 5 x 160 / 2 = 400 MHz with VOS1 and LDO.  The AUTO
 * profile follows that conservative plan.  The 480 MHz plan is opt-in.
 */
#ifndef AMP_CLOCK_PLAN_H
#define AMP_CLOCK_PLAN_H

#include <stdbool.h>
#include <stdint.h>

#define AMP_CLOCK_HSI_HZ 64000000u
#define AMP_CLOCK_HSE_HZ 25000000u

#define AMP_PLL_INPUT_MIN_HZ 1000000u
#define AMP_PLL_INPUT_MAX_HZ 16000000u
#define AMP_PLL_VCO_WIDE_MIN_HZ 192000000u
#define AMP_PLL_VCO_WIDE_MAX_HZ 836000000u
#define AMP_PLL_VCO_MEDIUM_MIN_HZ 150000000u
#define AMP_PLL_VCO_MEDIUM_MAX_HZ 420000000u
#define AMP_PLL_DIV_MIN 1u
#define AMP_PLL_DIV_MAX 128u

#define AMP_SYSCLK_ABS_MAX_HZ 480000000u
#define AMP_SYSCLK_CONSERVATIVE_MAX_HZ 400000000u
#define AMP_HCLK_ABS_MAX_HZ 240000000u
#define AMP_APB_ABS_MAX_HZ 120000000u

/* DBGMCU IDCODE revision identifiers (ES0392). */
#define AMP_REV_ID_Y 0x1003u
#define AMP_REV_ID_V 0x2003u

/* RCC_PLLCFGR field values (RM0433 section 8). */
#define AMP_PLL_RGE_1_2 0u
#define AMP_PLL_RGE_2_4 1u
#define AMP_PLL_RGE_4_8 2u
#define AMP_PLL_RGE_8_16 3u
#define AMP_PLL_RGE_NONE 0xFFu
#define AMP_PLL_VCOSEL_WIDE 0u
#define AMP_PLL_VCOSEL_MEDIUM 1u

/* RCC_PLL1DIVR bit positions (CMSIS stm32h743xx.h). */
#define AMP_PLL1DIVR_N1_Pos 0u
#define AMP_PLL1DIVR_P1_Pos 9u
#define AMP_PLL1DIVR_Q1_Pos 16u
#define AMP_PLL1DIVR_R1_Pos 24u

/* RCC_CFGR SWS field values (already shifted into place). */
#define AMP_RCC_CFGR_SW_HSI 0u
#define AMP_RCC_CFGR_SW_PLL1 3u
#define AMP_RCC_CFGR_SWS_HSI_FIELD (0u << 3)
#define AMP_RCC_CFGR_SWS_HSE_FIELD (2u << 3)
#define AMP_RCC_CFGR_SWS_PLL1_FIELD (3u << 3)

typedef enum {
    AMP_CLOCK_SRC_HSI = 0,
    AMP_CLOCK_SRC_HSE = 1
} amp_clock_source;

typedef enum {
    AMP_CLOCK_PROFILE_AUTO = 0, /* conservative HSE 400 MHz, HSI if HSE fails */
    AMP_CLOCK_PROFILE_480 = 1,  /* opt-in VOS0 + overdrive, revision-gated */
    AMP_CLOCK_PROFILE_400 = 2,  /* VOS1, no overdrive, all revisions */
    AMP_CLOCK_PROFILE_HSI = 3   /* diagnostic fallback: HSI 64 MHz */
} amp_clock_profile;

typedef struct {
    const char *name;
    amp_clock_profile profile;
    amp_clock_source source;
    uint32_t source_hz; /* HSI or HSE frequency used for ref1_ck */
    uint32_t m;         /* PLL1 DIVM1, stored directly in the register */
    uint32_t n;         /* PLL1 DIVN1, stored as n-1 */
    uint32_t p;         /* PLL1 DIVP1, stored as p-1 */
    uint32_t q;         /* PLL1 DIVQ1, stored as q-1 */
    uint32_t r;         /* PLL1 DIVR1, stored as r-1 */
    uint32_t hsi_div;   /* HSIDIV: 1, 2, 4 or 8 (HSI plan only) */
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

/* ------------------------------------------------------------------------- */
/* Divider encodings (RM0433 section 8)                                      */
/* ------------------------------------------------------------------------- */
static inline uint32_t amp_clock_hpre_divider(uint32_t field)
{
    switch (field & 0xFu) {
    case 0u: return 1u;
    case 8u: return 2u;
    case 9u: return 4u;
    case 10u: return 8u;
    case 11u: return 16u;
    case 12u: return 64u;
    case 13u: return 128u;
    case 14u: return 256u;
    case 15u: return 512u;
    default: return 0u;
    }
}

static inline uint32_t amp_clock_apb_divider(uint32_t field)
{
    switch (field & 0x7u) {
    case 0u: return 1u;
    case 4u: return 2u;
    case 5u: return 4u;
    case 6u: return 8u;
    case 7u: return 16u;
    default: return 0u;
    }
}

static inline uint32_t amp_clock_hpre_code(uint32_t divider)
{
    switch (divider) {
    case 1u: return 0u;
    case 2u: return 8u;
    case 4u: return 9u;
    case 8u: return 10u;
    case 16u: return 11u;
    case 64u: return 12u;
    case 128u: return 13u;
    case 256u: return 14u;
    case 512u: return 15u;
    default: return 0u;
    }
}

static inline uint32_t amp_clock_apb_code(uint32_t divider)
{
    switch (divider) {
    case 1u: return 0u;
    case 2u: return 4u;
    case 4u: return 5u;
    case 8u: return 6u;
    case 16u: return 7u;
    default: return 0u;
    }
}

/* RCC_CFGR.SWS as a small 0..7 value (not a bit mask). */
static inline uint32_t amp_clock_sws(uint32_t cfgr)
{
    return (cfgr >> 3) & 0x7u;
}

static inline uint32_t amp_clock_sw(uint32_t cfgr)
{
    return cfgr & 0x7u;
}

/* ------------------------------------------------------------------------- */
/* PLL1 register encoding / decoding (the M1.6 defect)                       */
/* ------------------------------------------------------------------------- */
static inline uint32_t amp_clock_rge_for_ref(uint32_t ref_hz)
{
    if (ref_hz >= 1000000u && ref_hz < 2000000u) {
        return AMP_PLL_RGE_1_2;
    }
    if (ref_hz >= 2000000u && ref_hz < 4000000u) {
        return AMP_PLL_RGE_2_4;
    }
    if (ref_hz >= 4000000u && ref_hz < 8000000u) {
        return AMP_PLL_RGE_4_8;
    }
    if (ref_hz >= 8000000u && ref_hz <= 16000000u) {
        return AMP_PLL_RGE_8_16;
    }
    return AMP_PLL_RGE_NONE;
}

/* DIVN1/DIVP1/DIVQ1/DIVR1 are encoded as (divide factor - 1). */
static inline uint32_t amp_clock_encode_divr(uint32_t n, uint32_t p,
                                             uint32_t q, uint32_t r)
{
    return (((n - 1u) & 0x1FFu) << AMP_PLL1DIVR_N1_Pos) |
           (((p - 1u) & 0x7Fu) << AMP_PLL1DIVR_P1_Pos) |
           (((q - 1u) & 0x7Fu) << AMP_PLL1DIVR_Q1_Pos) |
           (((r - 1u) & 0x7Fu) << AMP_PLL1DIVR_R1_Pos);
}

static inline void amp_clock_decode_divr(uint32_t raw, uint32_t *n, uint32_t *p,
                                         uint32_t *q, uint32_t *r)
{
    if (n != 0) {
        *n = ((raw >> AMP_PLL1DIVR_N1_Pos) & 0x1FFu) + 1u;
    }
    if (p != 0) {
        *p = ((raw >> AMP_PLL1DIVR_P1_Pos) & 0x7Fu) + 1u;
    }
    if (q != 0) {
        *q = ((raw >> AMP_PLL1DIVR_Q1_Pos) & 0x7Fu) + 1u;
    }
    if (r != 0) {
        *r = ((raw >> AMP_PLL1DIVR_R1_Pos) & 0x7Fu) + 1u;
    }
}

/*
 * RCC_PLLCFGR: PLL1FRACEN=0, PLL1VCOSEL, PLL1RGE, DIVP1EN/DIVQ1EN/DIVR1EN.
 * The plan uses the wide VCO range and enables all three outputs so readback
 * can prove the settings.  FRACN is deliberately zero (integer mode).
 */
static inline uint32_t amp_clock_encode_pllcfgr(uint32_t ref_hz, bool enable_outputs)
{
    uint32_t rge = amp_clock_rge_for_ref(ref_hz);
    uint32_t value = (rge & 0x3u) << 2; /* PLL1VCOSEL = 0 (wide) */

    if (enable_outputs) {
        value |= (1u << 16) | (1u << 17) | (1u << 18);
    }
    return value;
}

typedef struct {
    uint32_t rge;
    uint32_t vco_sel;
    bool divp_en;
    bool divq_en;
    bool divr_en;
    bool frac_en;
} amp_pllcfgr_fields;

static inline amp_pllcfgr_fields amp_clock_decode_pllcfgr(uint32_t raw)
{
    amp_pllcfgr_fields fields;

    fields.frac_en = (raw & (1u << 0)) != 0u;
    fields.vco_sel = (raw >> 1) & 0x1u;
    fields.rge = (raw >> 2) & 0x3u;
    fields.divp_en = (raw & (1u << 16)) != 0u;
    fields.divq_en = (raw & (1u << 17)) != 0u;
    fields.divr_en = (raw & (1u << 18)) != 0u;
    return fields;
}

/* ------------------------------------------------------------------------- */
/* Plan arithmetic                                                           */
/* ------------------------------------------------------------------------- */
static inline uint32_t amp_clock_required_latency(uint32_t hclk_hz)
{
    /* Conservative lower bound from RM0433 table 17.  A larger value is
     * always safe for reads; this rejects configurations that are too fast. */
    if (hclk_hz > 225000000u) {
        return 4u;
    }
    if (hclk_hz > 210000000u) {
        return 3u;
    }
    if (hclk_hz > 185000000u) {
        return 2u;
    }
    if (hclk_hz > 140000000u) {
        return 2u;
    }
    if (hclk_hz > 70000000u) {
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

static inline bool amp_clock_plan_valid(const amp_clock_plan *plan);

/* Build a plan for the requested profile.  hse_hz is the measured/assumed HSE
 * frequency; pass 0 when the oscillator is unavailable so the caller can fall
 * back to HSI explicitly. */
static inline bool amp_clock_plan_build(amp_clock_plan *plan,
                                        amp_clock_profile profile,
                                        uint32_t hsi_hz, uint32_t hse_hz)
{
    amp_clock_plan value = {0};
    uint32_t source_hz;

    if (plan == 0) {
        return false;
    }
    if (profile == AMP_CLOCK_PROFILE_HSI) {
        if (hsi_hz == 0u) {
            return false;
        }
        value.name = "hsi-64";
        value.profile = profile;
        value.source = AMP_CLOCK_SRC_HSI;
        value.source_hz = hsi_hz;
        value.hsi_div = 1u;
        value.d1cpre = 1u;
        value.hpre = 1u;
        value.d1ppre = 1u;
        value.d2ppre1 = 1u;
        value.d2ppre2 = 1u;
        value.d3ppre = 1u;
        value.sysclk_hz = hsi_hz / value.hsi_div;
        value.hclk_hz = value.sysclk_hz;
        value.pclk1_hz = value.hclk_hz;
        value.pclk2_hz = value.hclk_hz;
        value.pclk4_hz = value.hclk_hz;
        value.flash_latency = 2u; /* conservative; table 17 needs 0 at 64 MHz */
        value.flash_wrhighfreq = 0u;
        value.vos = 1u; /* VOS1 */
        value.overdrive = false;
        value.min_rev_id = 0u;
        *plan = value;
        return amp_clock_plan_valid(plan);
    }
    if (profile != AMP_CLOCK_PROFILE_400 && profile != AMP_CLOCK_PROFILE_480) {
        return false;
    }
    if (hse_hz == 0u) {
        return false;
    }

    value.source = AMP_CLOCK_SRC_HSE;
    value.source_hz = hse_hz;
    value.m = 5u;
    value.hsi_div = 1u;
    value.d1cpre = 1u;
    value.hpre = 2u;
    value.d1ppre = 2u;
    value.d2ppre1 = 2u;
    value.d2ppre2 = 2u;
    value.d3ppre = 2u;

    if (profile == AMP_CLOCK_PROFILE_480) {
        /* 25 MHz / 5 = 5 MHz ref; x 96 = 480 MHz VCO; / 1 = 480 MHz. */
        value.name = "h743-480-vos0-hse";
        value.profile = profile;
        value.n = 96u;
        value.p = 1u;
        value.q = 10u; /* 48 MHz PLL1Q; HSI48 remains the USB clock */
        value.r = 2u;  /* 240 MHz PLL1R, unused */
        value.flash_latency = 4u;
        value.flash_wrhighfreq = 2u;
        value.vos = 0u; /* VOS0 */
        value.overdrive = true;
        value.min_rev_id = AMP_REV_ID_V;
    } else {
        /* Laika-Daisy 400 MHz plan: 25/5 x 160 / 2 = 400 MHz. */
        value.name = "h743-400-vos1-hse";
        value.profile = profile;
        value.n = 160u;
        value.p = 2u;
        value.q = 4u; /* 200 MHz PLL1Q, unused */
        value.r = 2u; /* 400 MHz PLL1R, unused */
        value.flash_latency = 3u; /* table 17 minimum is 2 WS at 200 MHz */
        value.flash_wrhighfreq = 2u;
        value.vos = 1u; /* VOS1 */
        value.overdrive = false;
        value.min_rev_id = 0u;
    }

    source_hz = value.source_hz;
    value.ref_hz = source_hz / value.m;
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
    return amp_clock_plan_valid(plan);
}

static inline bool amp_clock_plan_valid(const amp_clock_plan *plan)
{
    uint32_t ref;
    uint32_t vco;

    if (plan == 0 || plan->source_hz == 0u) {
        return false;
    }
    if (plan->profile == AMP_CLOCK_PROFILE_HSI) {
        return plan->source == AMP_CLOCK_SRC_HSI &&
               plan->hsi_div >= 1u && plan->hsi_div <= 8u &&
               (plan->hsi_div & (plan->hsi_div - 1u)) == 0u &&
               plan->sysclk_hz == plan->source_hz / plan->hsi_div &&
               plan->hclk_hz == plan->sysclk_hz &&
               plan->pclk2_hz == plan->hclk_hz &&
               plan->flash_latency >= amp_clock_required_latency(plan->hclk_hz) &&
               plan->flash_wrhighfreq >=
                   amp_clock_required_wrhighfreq(plan->hclk_hz) &&
               plan->vos != 0u && !plan->overdrive;
    }
    if (plan->source != AMP_CLOCK_SRC_HSE) {
        return false;
    }
    if (plan->m != 5u || plan->hsi_div != 1u ||
        plan->d1cpre != 1u || plan->hpre != 2u ||
        plan->d1ppre != 2u || plan->d2ppre1 != 2u ||
        plan->d2ppre2 != 2u || plan->d3ppre != 2u) {
        /* The WeAct board and the documented plan use exactly these values. */
        return false;
    }
    if (plan->n < 4u || plan->n > 512u ||
        plan->p < 1u || plan->p > 128u ||
        plan->q < 1u || plan->q > 128u ||
        plan->r < 1u || plan->r > 128u) {
        return false;
    }
    ref = plan->source_hz / plan->m;
    vco = ref * plan->n;
    if (ref < AMP_PLL_INPUT_MIN_HZ || ref > AMP_PLL_INPUT_MAX_HZ) {
        return false;
    }
    if (amp_clock_rge_for_ref(ref) == AMP_PLL_RGE_NONE) {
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
        return plan->vos == 0u;
    }
    return plan->vos != 0u &&
           plan->sysclk_hz <= AMP_SYSCLK_CONSERVATIVE_MAX_HZ;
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

/*
 * Select a plan.
 *
 * AUTO deliberately selects the conservative HSE 400 MHz plan.  It never
 * enables overdrive on its own: the owner has not executed the 480 MHz plan
 * on physical silicon, and ES0392 makes it revision dependent.  A 480 MHz
 * build must request AMP_CLOCK_PROFILE_480 explicitly (CMake option
 * AMP_CLOCK_ALLOW_480); an unsupported revision then falls back to 400 MHz.
 * If HSE cannot be validated the caller passes hse_hz=0 and gets the HSI
 * diagnostic plan instead.
 */
static inline bool amp_clock_plan_select(amp_clock_plan *plan,
                                         amp_clock_profile requested,
                                         uint32_t rev_id,
                                         bool force_conservative,
                                         uint32_t hsi_hz,
                                         uint32_t hse_hz)
{
    amp_clock_plan candidate;

    if (plan == 0) {
        return false;
    }
    if (requested == AMP_CLOCK_PROFILE_HSI) {
        return amp_clock_plan_build(plan, AMP_CLOCK_PROFILE_HSI, hsi_hz, hse_hz);
    }
    if (requested == AMP_CLOCK_PROFILE_480 && !force_conservative &&
        amp_clock_plan_build(&candidate, AMP_CLOCK_PROFILE_480, hsi_hz, hse_hz) &&
        amp_clock_plan_supported_by_revision(&candidate, rev_id)) {
        *plan = candidate;
        return true;
    }
    if (amp_clock_plan_build(&candidate, AMP_CLOCK_PROFILE_400, hsi_hz, hse_hz)) {
        *plan = candidate;
        return true;
    }
    return amp_clock_plan_build(plan, AMP_CLOCK_PROFILE_HSI, hsi_hz, hse_hz);
}

#endif /* AMP_CLOCK_PLAN_H */
