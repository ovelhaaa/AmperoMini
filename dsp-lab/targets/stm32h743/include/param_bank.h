/*
 * Lock-free, allocation-free parameter snapshot for the AMP engine.
 *
 * The audio path must never observe a partially written parameter set.  The
 * control path writes the inactive bank, executes a memory barrier, and then
 * publishes the bank index with one aligned 32-bit store.  The audio path
 * copies the published bank into a block-local array with
 * amp_param_bank_snapshot() while interrupts are masked for a bounded window.
 *
 * CONTRACT (single producer):
 *   - There is exactly one control producer.  publish()/reset() must not be
 *     called concurrently from two contexts (for example an ISR and the main
 *     loop).  The current firmware satisfies this: protocol_poll() is the only
 *     publisher.  A future controller/audio-ISR split must keep publication on
 *     one side, or add a lock; volatile does not make read-modify-write of the
 *     bank index atomic across producers.
 *   - A pointer returned by amp_param_bank_active() is only stable until the
 *     next publication.  A retained pointer can be overwritten after two
 *     publications (write inactive bank A, publish A; write B, publish B).
 *     Consumers that run across a block must use the copy-based snapshot.
 *   - volatile plus the DMB barriers order the stores; they do not provide
 *     mutual exclusion.  The snapshot copy masks interrupts on Cortex-M.
 *
 * The copy is 15 halfwords, so the interrupt-masked critical section is short
 * and deterministic (~30 cycles on Cortex-M7).  No allocation, no reset and no
 * model-state access happens here.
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
