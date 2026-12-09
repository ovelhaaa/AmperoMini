/*
 * Host unit test for the clock-plan arithmetic and the real register
 * encodings used by the STM32H743 firmware.
 *
 * The M1.6 defect was not in the M/N/P arithmetic: it was in the fact that the
 * divider values were written to RCC_PLL1DIVR without the minus-one offset and
 * read back as if they were stored directly.  These tests therefore assert the
 * raw register words produced from the official field definitions, not only
 * the abstract frequencies.
 */
#include <stdio.h>
#include <string.h>

#include "clock_plan.h"
#include "registers.h"

static int failures;

#define CHECK(condition)                                                       \
    do {                                                                       \
        if (!(condition)) {                                                    \
            printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #condition);        \
            ++failures;                                                        \
        }                                                                      \
    } while (0)

static void test_plan_400(void)
{
    amp_clock_plan plan;
    amp_pllcfgr_fields cfgr;
    uint32_t n;
    uint32_t p;
    uint32_t q;
    uint32_t r;
    uint32_t raw;

    CHECK(amp_clock_plan_build(&plan, AMP_CLOCK_PROFILE_400,
                               AMP_CLOCK_HSI_HZ, AMP_CLOCK_HSE_HZ));
    CHECK(strcmp(plan.name, "h743-400-vos1-hse") == 0);
    CHECK(plan.source == AMP_CLOCK_SRC_HSE);
    CHECK(plan.source_hz == AMP_CLOCK_HSE_HZ);
    CHECK(plan.m == 5u && plan.n == 160u && plan.p == 2u &&
          plan.q == 4u && plan.r == 2u);
    CHECK(plan.ref_hz == 5000000u);
    CHECK(plan.vco_hz == 800000000u);
    CHECK(plan.pll_p_hz == 400000000u);
    CHECK(plan.pll_q_hz == 200000000u);
    CHECK(plan.pll_r_hz == 400000000u);
    CHECK(plan.sysclk_hz == 400000000u);
    CHECK(plan.hclk_hz == 200000000u);
    CHECK(plan.pclk1_hz == 100000000u);
    CHECK(plan.pclk2_hz == 100000000u);
    CHECK(plan.pclk4_hz == 100000000u);
    CHECK(!plan.overdrive && plan.vos == 1u);
    CHECK(amp_clock_plan_valid(&plan));
    CHECK(amp_clock_plan_supported_by_revision(&plan, AMP_REV_ID_Y));
    CHECK(amp_clock_plan_supported_by_revision(&plan, 0u));

    /* RM0433: DIVN1/P/Q/R store divide-factor minus one. */
    raw = amp_clock_encode_divr(plan.n, plan.p, plan.q, plan.r);
    CHECK(raw == 0x0103029Fu);
    amp_clock_decode_divr(raw, &n, &p, &q, &r);
    CHECK(n == 160u && p == 2u && q == 4u && r == 2u);

    /* A raw write of the divide factors (the M1.6 defect) decodes as +1. */
    raw = (plan.n << AMP_PLL1DIVR_N1_Pos) |
          (plan.p << AMP_PLL1DIVR_P1_Pos) |
          (plan.q << AMP_PLL1DIVR_Q1_Pos) |
          (plan.r << AMP_PLL1DIVR_R1_Pos);
    amp_clock_decode_divr(raw, &n, &p, &q, &r);
    CHECK(n == 161u && p == 3u && q == 5u && r == 3u);
    CHECK(n != plan.n && p != plan.p && q != plan.q && r != plan.r);

    /* 5 MHz input selects PLL1RGE=10 (4..8 MHz), wide VCO, outputs enabled. */
    raw = amp_clock_encode_pllcfgr(plan.ref_hz, true);
    CHECK(raw == 0x00070008u);
    cfgr = amp_clock_decode_pllcfgr(raw);
    CHECK(cfgr.rge == AMP_PLL_RGE_4_8);
    CHECK(cfgr.vco_sel == AMP_PLL_VCOSEL_WIDE);
    CHECK(cfgr.divp_en && cfgr.divq_en && cfgr.divr_en);
    CHECK(!cfgr.frac_en);
    CHECK(amp_clock_encode_pllcfgr(8000000u, false) == (AMP_PLL_RGE_8_16 << 2));
}

static void test_plan_480(void)
{
    amp_clock_plan plan;
    amp_pllcfgr_fields cfgr;
    uint32_t raw;

    CHECK(amp_clock_plan_build(&plan, AMP_CLOCK_PROFILE_480,
                               AMP_CLOCK_HSI_HZ, AMP_CLOCK_HSE_HZ));
    CHECK(strcmp(plan.name, "h743-480-vos0-hse") == 0);
    CHECK(plan.m == 5u && plan.n == 96u && plan.p == 1u &&
          plan.q == 10u && plan.r == 2u);
    CHECK(plan.ref_hz == 5000000u);
    CHECK(plan.vco_hz == 480000000u);
    CHECK(plan.pll_p_hz == 480000000u);
    CHECK(plan.sysclk_hz == 480000000u);
    CHECK(plan.hclk_hz == 240000000u);
    CHECK(plan.pclk2_hz == 120000000u);
    CHECK(plan.flash_latency == 4u);
    CHECK(plan.overdrive && plan.vos == 0u);
    CHECK(amp_clock_plan_valid(&plan));
    CHECK(amp_clock_plan_supported_by_revision(&plan, AMP_REV_ID_V));
    CHECK(!amp_clock_plan_supported_by_revision(&plan, AMP_REV_ID_Y));
    CHECK(!amp_clock_plan_supported_by_revision(&plan, 0u));

    raw = amp_clock_encode_divr(plan.n, plan.p, plan.q, plan.r);
    CHECK(raw == 0x0109005Fu);
    cfgr = amp_clock_decode_pllcfgr(amp_clock_encode_pllcfgr(plan.ref_hz, true));
    CHECK(cfgr.rge == AMP_PLL_RGE_4_8);
}

static void test_plan_hsi(void)
{
    amp_clock_plan plan;

    CHECK(amp_clock_plan_build(&plan, AMP_CLOCK_PROFILE_HSI,
                               AMP_CLOCK_HSI_HZ, 0u));
    CHECK(strcmp(plan.name, "hsi-64") == 0);
    CHECK(plan.source == AMP_CLOCK_SRC_HSI);
    CHECK(plan.sysclk_hz == AMP_CLOCK_HSI_HZ);
    CHECK(plan.hclk_hz == AMP_CLOCK_HSI_HZ);
    CHECK(plan.vco_hz == 0u);
    CHECK(!plan.overdrive);
    CHECK(amp_clock_plan_valid(&plan));
    CHECK(!amp_clock_plan_build(&plan, AMP_CLOCK_PROFILE_HSI, 0u, 0u));
    CHECK(!amp_clock_plan_build(&plan, AMP_CLOCK_PROFILE_400,
                                AMP_CLOCK_HSI_HZ, 0u));
}

static void test_selection(void)
{
    amp_clock_plan plan;

    /* AUTO is deliberately conservative: 400 MHz on every revision. */
    CHECK(amp_clock_plan_select(&plan, AMP_CLOCK_PROFILE_AUTO,
                                AMP_REV_ID_Y, false,
                                AMP_CLOCK_HSI_HZ, AMP_CLOCK_HSE_HZ));
    CHECK(plan.profile == AMP_CLOCK_PROFILE_400);
    CHECK(amp_clock_plan_select(&plan, AMP_CLOCK_PROFILE_AUTO,
                                AMP_REV_ID_V, false,
                                AMP_CLOCK_HSI_HZ, AMP_CLOCK_HSE_HZ));
    CHECK(plan.profile == AMP_CLOCK_PROFILE_400);

    /* 480 MHz is explicit and revision gated. */
    CHECK(amp_clock_plan_select(&plan, AMP_CLOCK_PROFILE_480,
                                AMP_REV_ID_V, false,
                                AMP_CLOCK_HSI_HZ, AMP_CLOCK_HSE_HZ));
    CHECK(plan.profile == AMP_CLOCK_PROFILE_480);
    CHECK(amp_clock_plan_select(&plan, AMP_CLOCK_PROFILE_480,
                                AMP_REV_ID_Y, false,
                                AMP_CLOCK_HSI_HZ, AMP_CLOCK_HSE_HZ));
    CHECK(plan.profile == AMP_CLOCK_PROFILE_400);
    CHECK(amp_clock_plan_select(&plan, AMP_CLOCK_PROFILE_480,
                                AMP_REV_ID_V, true,
                                AMP_CLOCK_HSI_HZ, AMP_CLOCK_HSE_HZ));
    CHECK(plan.profile == AMP_CLOCK_PROFILE_400);
    CHECK(amp_clock_plan_select(&plan, AMP_CLOCK_PROFILE_480,
                                0xDEADu, false,
                                AMP_CLOCK_HSI_HZ, AMP_CLOCK_HSE_HZ));
    CHECK(plan.profile == AMP_CLOCK_PROFILE_400);

    /* No HSE: AUTO must fall back to the diagnostic HSI plan. */
    CHECK(amp_clock_plan_select(&plan, AMP_CLOCK_PROFILE_AUTO,
                                AMP_REV_ID_V, false,
                                AMP_CLOCK_HSI_HZ, 0u));
    CHECK(plan.profile == AMP_CLOCK_PROFILE_HSI);
    CHECK(plan.sysclk_hz == AMP_CLOCK_HSI_HZ);
}

static void test_bounds(void)
{
    amp_clock_plan bad;

    /* 960 MHz VCO: outside the documented 192..836 MHz wide range. */
    CHECK(amp_clock_plan_build(&bad, AMP_CLOCK_PROFILE_480,
                               AMP_CLOCK_HSI_HZ, AMP_CLOCK_HSE_HZ));
    bad.n = 192u;
    bad.vco_hz = 960000000u;
    bad.pll_p_hz = 960000000u;
    bad.pll_q_hz = 96000000u;
    bad.pll_r_hz = 480000000u;
    bad.sysclk_hz = 960000000u;
    bad.hclk_hz = 480000000u;
    bad.pclk1_hz = 240000000u;
    bad.pclk2_hz = 240000000u;
    bad.pclk4_hz = 240000000u;
    CHECK(!amp_clock_plan_valid(&bad));

    /* The 400 MHz plan needs at least 2 WS at 200 MHz (table 17). */
    CHECK(amp_clock_plan_build(&bad, AMP_CLOCK_PROFILE_400,
                               AMP_CLOCK_HSI_HZ, AMP_CLOCK_HSE_HZ));
    bad.flash_latency = 1u;
    CHECK(!amp_clock_plan_valid(&bad));
    bad.flash_latency = 2u;
    CHECK(amp_clock_plan_valid(&bad));
    bad.flash_latency = 4u;
    CHECK(amp_clock_plan_valid(&bad)); /* extra WS is safe */

    /* The 480 MHz plan needs 4 WS and VOS0/overdrive. */
    CHECK(amp_clock_plan_build(&bad, AMP_CLOCK_PROFILE_480,
                               AMP_CLOCK_HSI_HZ, AMP_CLOCK_HSE_HZ));
    bad.flash_latency = 3u;
    CHECK(!amp_clock_plan_valid(&bad));
    CHECK(amp_clock_plan_build(&bad, AMP_CLOCK_PROFILE_480,
                               AMP_CLOCK_HSI_HZ, AMP_CLOCK_HSE_HZ));
    bad.overdrive = false;
    bad.vos = 1u;
    CHECK(!amp_clock_plan_valid(&bad));

    /* Bus limit. */
    CHECK(amp_clock_plan_build(&bad, AMP_CLOCK_PROFILE_400,
                               AMP_CLOCK_HSI_HZ, AMP_CLOCK_HSE_HZ));
    bad.hclk_hz = 250000000u;
    CHECK(!amp_clock_plan_valid(&bad));

    /* RGE boundaries from RM0433 table 16. */
    CHECK(amp_clock_rge_for_ref(1000000u) == AMP_PLL_RGE_1_2);
    CHECK(amp_clock_rge_for_ref(1999999u) == AMP_PLL_RGE_1_2);
    CHECK(amp_clock_rge_for_ref(2000000u) == AMP_PLL_RGE_2_4);
    CHECK(amp_clock_rge_for_ref(3999999u) == AMP_PLL_RGE_2_4);
    CHECK(amp_clock_rge_for_ref(4000000u) == AMP_PLL_RGE_4_8);
    CHECK(amp_clock_rge_for_ref(7999999u) == AMP_PLL_RGE_4_8);
    CHECK(amp_clock_rge_for_ref(8000000u) == AMP_PLL_RGE_8_16);
    CHECK(amp_clock_rge_for_ref(16000000u) == AMP_PLL_RGE_8_16);
    CHECK(amp_clock_rge_for_ref(16000001u) == AMP_PLL_RGE_NONE);
    CHECK(amp_clock_rge_for_ref(999999u) == AMP_PLL_RGE_NONE);
}

static void test_register_definitions(void)
{
    /* RCC_CFGR.SWS is shifted by three bits; SW is not. */
    CHECK(amp_clock_sws(AMP_RCC_CFGR_SWS_PLL1_FIELD) == 3u);
    CHECK(amp_clock_sws(AMP_RCC_CFGR_SWS_HSI_FIELD) == 0u);
    CHECK(amp_clock_sws(AMP_RCC_CFGR_SWS_HSE_FIELD) == 2u);
    CHECK(amp_clock_sw(AMP_RCC_CFGR_SW_PLL1) == 3u);

    /* PWR_D3CR/CSR1 voltage scaling: 10 = VOS1, 01 = VOS2, 11 = VOS0. */
    CHECK(PWR_D3CR_VOS_SCALE1 == 0x00008000u);
    CHECK(PWR_D3CR_VOS_SCALE2 == 0x00004000u);
    CHECK(PWR_D3CR_VOS_SCALE0 == 0x0000C000u);
    CHECK(PWR_CSR1_ACTVOS_SCALE1 == 0x00008000u);
    CHECK(PWR_CSR1_ACTVOS_SCALE2 == 0x00004000u);
    CHECK(PWR_CSR1_ACTVOS_SCALE0 == 0x0000C000u);

    /* PLL1DIVR field positions from CMSIS stm32h743xx.h. */
    CHECK(RCC_PLL1DIVR_N1_Pos == 0u);
    CHECK(RCC_PLL1DIVR_P1_Pos == 9u);
    CHECK(RCC_PLL1DIVR_Q1_Pos == 16u);
    CHECK(RCC_PLL1DIVR_R1_Pos == 24u);
    CHECK(RCC_PLLCKSELR_DIVM1_Pos == 4u);
    CHECK(RCC_PLLCKSELR_PLLSRC_HSE == 2u);

    /* HSE and watchdog bits. */
    CHECK(RCC_CR_HSEON == 0x00010000u);
    CHECK(RCC_CR_HSERDY == 0x00020000u);
    CHECK(IWDG_SR_PVU == 1u && IWDG_SR_RVU == 2u && IWDG_SR_WVU == 4u);

    /* WeAct LED: PE3, active low. */
    CHECK(LED_PIN == 3u);
    CHECK(LED_BSRR_RESET == (1u << 19));
    CHECK(LED_BSRR_SET == (1u << 3));
}

static void test_divider_encodings(void)
{
    static const uint32_t hpre_codes[] = {0u, 8u, 9u, 10u, 11u, 12u, 13u, 14u, 15u};
    static const uint32_t hpre_values[] = {1u, 2u, 4u, 8u, 16u, 64u, 128u, 256u, 512u};
    static const uint32_t apb_codes[] = {0u, 4u, 5u, 6u, 7u};
    static const uint32_t apb_values[] = {1u, 2u, 4u, 8u, 16u};
    uint32_t index;

    for (index = 0u; index < sizeof(hpre_codes) / sizeof(hpre_codes[0]); ++index) {
        CHECK(amp_clock_hpre_divider(hpre_codes[index]) == hpre_values[index]);
        CHECK(amp_clock_hpre_code(hpre_values[index]) == hpre_codes[index]);
    }
    for (index = 0u; index < sizeof(apb_codes) / sizeof(apb_codes[0]); ++index) {
        CHECK(amp_clock_apb_divider(apb_codes[index]) == apb_values[index]);
        CHECK(amp_clock_apb_code(apb_values[index]) == apb_codes[index]);
    }
    CHECK(amp_clock_hpre_divider(1u) == 0u);
    CHECK(amp_clock_apb_divider(1u) == 0u);
}

int main(void)
{
    test_plan_400();
    test_plan_480();
    test_plan_hsi();
    test_selection();
    test_bounds();
    test_register_definitions();
    test_divider_encodings();

    if (failures == 0) {
        printf("clock_plan_test: PASS\n");
        return 0;
    }
    printf("clock_plan_test: %d failure(s)\n", failures);
    return 1;
}
