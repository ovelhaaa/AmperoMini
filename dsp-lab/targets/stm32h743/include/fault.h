/*
 * Fault snapshot and first-fault diagnostics.
 */
#ifndef AMP_FAULT_H
#define AMP_FAULT_H

#include <stdbool.h>
#include <stdint.h>

#define AMP_FAULT_NONE        0u
#define AMP_FAULT_HARD        1u
#define AMP_FAULT_MEMMANAGE   2u
#define AMP_FAULT_BUS         3u
#define AMP_FAULT_USAGE       4u
#define AMP_FAULT_DEFAULT     5u

#define AMP_PHASE_BOOT        0u
#define AMP_PHASE_IDLE        1u
#define AMP_PHASE_LOAD        2u
#define AMP_PHASE_INIT        3u
#define AMP_PHASE_PROCESS     4u
#define AMP_PHASE_PARAMS      5u
#define AMP_PHASE_RESET       6u
#define AMP_PHASE_UNLOAD      7u
#define AMP_PHASE_SERVICE     8u

typedef struct {
    uint32_t valid;
    uint32_t kind;
    uint32_t pc;
    uint32_t lr;
    uint32_t sp;
    uint32_t xpsr;
    uint32_t cfsr;
    uint32_t hfsr;
    uint32_t mmfar;
    uint32_t bfar;
    uint32_t active_model;
    uint32_t phase;
    uint32_t first;
    uint32_t exc_return;
    uint32_t fault_count;
    uint32_t frame_pointer;
    uint32_t frame_valid;
    uint32_t frame_extended;
} amp_fault_info;

extern volatile amp_fault_info g_fault;
extern volatile uint32_t g_amp_phase;
extern volatile uint32_t g_active_model;

void fault_init(void);
void fault_clear(void);
void fault_set_phase(uint32_t phase);
void fault_set_model(uint32_t model_id);
void fault_encode(uint8_t out[72]);

/* Called from the assembly fault stubs.  Never returns. */
void fault_entry(uint32_t *frame, uint32_t exc_return, uint32_t kind)
    __attribute__((noreturn));

#endif /* AMP_FAULT_H */
