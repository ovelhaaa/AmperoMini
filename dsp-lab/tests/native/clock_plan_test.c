/* Host unit test for the pure clock-plan arithmetic used by the firmware. */
#include <stdio.h>
#include <string.h>

#include "clock_plan.h"

static int failures;

#define CHECK(condition)                                                       \
    do {                                                                       \
        if (!(condition)) {                                                    \
            printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #condition);        \
            ++failures;                                                        \
        }                                                                      \
    } while (0)

int main(void)
{
    amp_clock_plan plan;
    amp_clock_plan bad;

    CHECK(amp_clock_plan_build(&plan, AMP_CLOCK_PROFILE_480, AMP_CLOCK_HSI_HZ));
    CHECK(strcmp(plan.name, "h743-480-vos0") == 0);
    CHECK(plan.ref_hz == 16000000u);
    CHECK(plan.vco_hz == 480000000u);
    CHECK(plan.pll_p_hz == 480000000u);
    CHECK(plan.pll_q_hz == 48000000u);
    CHECK(plan.sysclk_hz == 480000000u);
    CHECK(plan.hclk_hz == 240000000u);
    CHECK(plan.pclk1_hz == 120000000u);
    CHECK(plan.pclk2_hz == 120000000u);
    CHECK(plan.pclk4_hz == 120000000u);
    CHECK(plan.flash_latency == 4u);
    CHECK(plan.overdrive);
    CHECK(plan.vos == 0u);
    CHECK(amp_clock_plan_valid(&plan, AMP_CLOCK_HSI_HZ));
    CHECK(amp_clock_plan_supported_by_revision(&plan, AMP_REV_ID_V));
    CHECK(!amp_clock_plan_supported_by_revision(&plan, AMP_REV_ID_Y));
    CHECK(!amp_clock_plan_supported_by_revision(&plan, 0u));

    CHECK(amp_clock_plan_build(&plan, AMP_CLOCK_PROFILE_400, AMP_CLOCK_HSI_HZ));
    CHECK(strcmp(plan.name, "h743-400-vos1") == 0);
    CHECK(plan.vco_hz == 400000000u);
    CHECK(plan.sysclk_hz == 400000000u);
    CHECK(plan.hclk_hz == 200000000u);
    CHECK(plan.pclk2_hz == 100000000u);
    CHECK(plan.flash_latency == 3u);
    CHECK(!plan.overdrive);
    CHECK(amp_clock_plan_valid(&plan, AMP_CLOCK_HSI_HZ));
    CHECK(amp_clock_plan_supported_by_revision(&plan, AMP_REV_ID_Y));

    CHECK(amp_clock_plan_select(&plan, AMP_REV_ID_Y, false, AMP_CLOCK_HSI_HZ));
    CHECK(plan.profile == AMP_CLOCK_PROFILE_400);
    CHECK(amp_clock_plan_select(&plan, AMP_REV_ID_V, false, AMP_CLOCK_HSI_HZ));
    CHECK(plan.profile == AMP_CLOCK_PROFILE_480);
    CHECK(amp_clock_plan_select(&plan, AMP_REV_ID_V, true, AMP_CLOCK_HSI_HZ));
    CHECK(plan.profile == AMP_CLOCK_PROFILE_400);
    CHECK(amp_clock_plan_select(&plan, 0xDEADu, false, AMP_CLOCK_HSI_HZ));
    CHECK(plan.profile == AMP_CLOCK_PROFILE_400);

    CHECK(amp_clock_plan_build(&plan, AMP_CLOCK_PROFILE_HSI, AMP_CLOCK_HSI_HZ));
    CHECK(plan.sysclk_hz == AMP_CLOCK_HSI_HZ);
    CHECK(plan.vco_hz == 0u);
    CHECK(amp_clock_plan_valid(&plan, AMP_CLOCK_HSI_HZ));

    /* The M1.5 defect: a 960 MHz VCO is outside the 192..836 MHz range. */
    CHECK(amp_clock_plan_build(&bad, AMP_CLOCK_PROFILE_480, AMP_CLOCK_HSI_HZ));
    bad.vco_hz = 960000000u;
    CHECK(!amp_clock_plan_valid(&bad, AMP_CLOCK_HSI_HZ));
    CHECK(amp_clock_plan_build(&bad, AMP_CLOCK_PROFILE_480, AMP_CLOCK_HSI_HZ));
    bad.flash_latency = 2u;
    CHECK(!amp_clock_plan_valid(&bad, AMP_CLOCK_HSI_HZ));
    CHECK(amp_clock_plan_build(&bad, AMP_CLOCK_PROFILE_400, AMP_CLOCK_HSI_HZ));
    bad.flash_latency = 4u;
    CHECK(amp_clock_plan_valid(&bad, AMP_CLOCK_HSI_HZ)); /* extra WS is safe */
    CHECK(amp_clock_plan_build(&bad, AMP_CLOCK_PROFILE_400, AMP_CLOCK_HSI_HZ));
    bad.hclk_hz = 250000000u;
    CHECK(!amp_clock_plan_valid(&bad, AMP_CLOCK_HSI_HZ));

    if (failures == 0) {
        printf("clock_plan_test: PASS\n");
        return 0;
    }
    printf("clock_plan_test: %d failure(s)\n", failures);
    return 1;
}
