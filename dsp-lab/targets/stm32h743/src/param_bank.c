#include "param_bank.h"

#include <string.h>

static void copy_params(uint16_t *destination, const uint16_t *source)
{
    uint32_t index;

    for (index = 0u; index < AMP_PARAM_BANK_COUNT; ++index) {
        destination[index] = source[index];
    }
}

void amp_param_bank_reset(amp_param_bank *bank, const uint16_t *values)
{
    if (bank == NULL || values == NULL) {
        return;
    }
    copy_params(bank->bank[0], values);
    copy_params(bank->bank[1], values);
    bank->active = 0u;
    bank->generation = 0u;
    AMP_DATA_BARRIER();
}

void amp_param_bank_publish(amp_param_bank *bank, const uint16_t *values)
{
    uint32_t inactive;

    if (bank == NULL || values == NULL) {
        return;
    }
    inactive = (bank->active ^ 1u) & 1u;
    copy_params(bank->bank[inactive], values);
    AMP_DATA_BARRIER();
    bank->active = inactive;
    AMP_DATA_BARRIER();
    bank->generation = bank->generation + 1u;
}

const uint16_t *amp_param_bank_active(const amp_param_bank *bank)
{
    uint32_t index;

    if (bank == NULL) {
        return NULL;
    }
    index = bank->active & 1u;
    return bank->bank[index];
}

uint32_t amp_param_bank_generation(const amp_param_bank *bank)
{
    return (bank != NULL) ? bank->generation : 0u;
}

void amp_param_bank_copy(uint16_t *destination, const amp_param_bank *bank)
{
    const uint16_t *source;

    if (destination == NULL) {
        return;
    }
    source = amp_param_bank_active(bank);
    if (source != NULL) {
        copy_params(destination, source);
    }
}

void amp_param_bank_snapshot(uint16_t *destination, const amp_param_bank *bank)
{
    if (destination == NULL || bank == NULL) {
        return;
    }
#if defined(__arm__) || defined(__thumb__)
    {
        uint32_t primask;
        __asm volatile("mrs %0, primask" : "=r"(primask)::"memory");
        __asm volatile("cpsid i" ::: "memory");
        copy_params(destination, bank->bank[bank->active & 1u]);
        __asm volatile("dmb 0xf" ::: "memory");
        if ((primask & 1u) == 0u) {
            __asm volatile("cpsie i" ::: "memory");
        }
    }
#else
    copy_params(destination, bank->bank[bank->active & 1u]);
    AMP_DATA_BARRIER();
#endif
}

void amp_control_bank_reset(amp_control_bank *bank, amp_control_value value)
{
    if (bank == NULL) {
        return;
    }
    bank->bank[0] = value;
    bank->bank[1] = value;
    bank->active = 0u;
    bank->generation = 0u;
    AMP_DATA_BARRIER();
}

void amp_control_bank_publish(amp_control_bank *bank, amp_control_value value)
{
    uint32_t inactive;

    if (bank == NULL) {
        return;
    }
    inactive = (bank->active ^ 1u) & 1u;
    bank->bank[inactive] = value;
    AMP_DATA_BARRIER();
    bank->active = inactive;
    AMP_DATA_BARRIER();
    bank->generation = bank->generation + 1u;
}

amp_control_value amp_control_bank_active(const amp_control_bank *bank)
{
    amp_control_value value = {1u, 0u, 500u};
    uint32_t index;

    if (bank == NULL) {
        return value;
    }
    index = bank->active & 1u;
    return bank->bank[index];
}

uint32_t amp_control_bank_generation(const amp_control_bank *bank)
{
    return (bank != NULL) ? bank->generation : 0u;
}
