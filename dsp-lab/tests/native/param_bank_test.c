/* Host unit test for the lock-free parameter/control double buffers. */
#include <stdio.h>
#include <string.h>

#include "param_bank.h"

static int failures;

#define CHECK(condition)                                                       \
    do {                                                                       \
        if (!(condition)) {                                                    \
            printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #condition);        \
            ++failures;                                                        \
        }                                                                      \
    } while (0)

static void fill(uint16_t *values, uint16_t base)
{
    uint32_t index;
    for (index = 0u; index < AMP_PARAM_BANK_COUNT; ++index) {
        values[index] = (uint16_t)(base + index);
    }
}

int main(void)
{
    amp_param_bank params;
    amp_control_bank control;
    amp_control_value value;
    uint16_t first[AMP_PARAM_BANK_COUNT];
    uint16_t second[AMP_PARAM_BANK_COUNT];
    uint16_t snapshot[AMP_PARAM_BANK_COUNT];
    const uint16_t *held;
    uint32_t index;

    fill(first, 1000u);
    fill(second, 2000u);
    memset(&params, 0xFF, sizeof(params));
    amp_param_bank_reset(&params, first);
    CHECK(params.active == 0u);
    CHECK(amp_param_bank_generation(&params) == 0u);
    CHECK(memcmp(params.bank[0], first, sizeof(first)) == 0);
    CHECK(memcmp(params.bank[1], first, sizeof(first)) == 0);
    held = amp_param_bank_active(&params);
    CHECK(held == params.bank[0]);

    amp_param_bank_publish(&params, second);
    CHECK(params.active == 1u);
    CHECK(amp_param_bank_generation(&params) == 1u);
    /* The previously published bank MUST remain untouched: a reader that
     * snapshotted it keeps a coherent block. */
    CHECK(memcmp(params.bank[0], first, sizeof(first)) == 0);
    CHECK(memcmp(params.bank[1], second, sizeof(second)) == 0);
    CHECK(memcmp(held, first, sizeof(first)) == 0);

    for (index = 0u; index < 1000u; ++index) {
        fill(snapshot, (uint16_t)(index * 3u));
        amp_param_bank_publish(&params, snapshot);
        {
            uint16_t copied[AMP_PARAM_BANK_COUNT];
            amp_param_bank_snapshot(copied, &params);
            CHECK(memcmp(copied, snapshot, sizeof(snapshot)) == 0);
        }
    }
    CHECK(amp_param_bank_generation(&params) == 1001u);

    value.enable = 1u;
    value.bypass = 0u;
    value.tempo = 500u;
    amp_control_bank_reset(&control, value);
    CHECK(control.active == 0u);
    value.enable = 0u;
    value.bypass = 1u;
    value.tempo = 700u;
    amp_control_bank_publish(&control, value);
    CHECK(control.active == 1u);
    CHECK(amp_control_bank_generation(&control) == 1u);
    CHECK(control.bank[0].enable == 1u && control.bank[0].bypass == 0u &&
          control.bank[0].tempo == 500u);
    CHECK(control.bank[1].enable == 0u && control.bank[1].bypass == 1u &&
          control.bank[1].tempo == 700u);
    {
        amp_control_value active = amp_control_bank_active(&control);
        CHECK(active.enable == 0u && active.bypass == 1u && active.tempo == 700u);
    }

    if (failures == 0) {
        printf("param_bank_test: PASS\n");
        return 0;
    }
    printf("param_bank_test: %d failure(s)\n", failures);
    return 1;
}
