/*
 * Lock-free, allocation-free parameter snapshot for the AMP engine.
 *
 * The audio path must never observe a partially written parameter set.  The
 * control path writes the inactive bank, executes a memory barrier, and then
 * publishes the bank index with one aligned 32-bit store.  The audio path reads
 * the index once per block and uses only that bank; because the control path
 * never writes the published bank, the snapshot stays coherent for the whole
 * block even if a publish happens in the middle of it.
 *
 * This is the mechanism that lets a future ESP32-S3 controller update knobs at
 * any time without locks, without allocation and without resetting the model.
 */
#ifndef AMP_PARAM_BANK_H
#define AMP_PARAM_BANK_H

#include <stdbool.h>
#include <stdint.h>

#define AMP_PARAM_BANK_COUNT 15u

typedef struct {
    uint16_t bank[2][AMP_PARAM_BANK_COUNT];
    volatile uint32_t active;
    volatile uint32_t generation;
} amp_param_bank;

typedef struct {
    uint8_t enable;
    uint8_t bypass;
    uint16_t tempo;
} amp_control_value;

typedef struct {
    amp_control_value bank[2];
    volatile uint32_t active;
    volatile uint32_t generation;
} amp_control_bank;

#if defined(__arm__) || defined(__thumb__)
#define AMP_DATA_BARRIER() __asm volatile("dmb 0xf" ::: "memory")
#else
#define AMP_DATA_BARRIER() __sync_synchronize()
#endif

void amp_param_bank_reset(amp_param_bank *bank, const uint16_t *values);
void amp_param_bank_publish(amp_param_bank *bank, const uint16_t *values);
const uint16_t *amp_param_bank_active(const amp_param_bank *bank);
uint32_t amp_param_bank_generation(const amp_param_bank *bank);
void amp_param_bank_copy(uint16_t *destination, const amp_param_bank *bank);

/* Copy the active bank under a short PRIMASK save/restore.  This is the
 * snapshot the audio block and init call actually consume: it is coherent even
 * if the control context publishes several times while the block runs.  On a
 * host build there is no PRIMASK and the copy is a plain memcpy-like loop. */
void amp_param_bank_snapshot(uint16_t *destination, const amp_param_bank *bank);

void amp_control_bank_reset(amp_control_bank *bank, amp_control_value value);
void amp_control_bank_publish(amp_control_bank *bank, amp_control_value value);
amp_control_value amp_control_bank_active(const amp_control_bank *bank);
uint32_t amp_control_bank_generation(const amp_control_bank *bank);

#endif /* AMP_PARAM_BANK_H */
