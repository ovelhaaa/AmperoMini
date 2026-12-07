/*
 * On-target self-tests used by the hardware qualification firmware.
 *
 * The tests are self-contained: they need no external codec, no host and no
 * proprietary asset to exercise the clock, FPU, memories, stack, DWT and the
 * independent portable cabinet convolution.  The overlay test runs only when a
 * model is loaded (or can load the first generated asset) and checks that the
 * call path produces finite samples.
 */
#ifndef AMP_SELFTEST_H
#define AMP_SELFTEST_H

#include <stdbool.h>
#include <stdint.h>

#define AMP_SELFTEST_MAGIC 0x54534554u /* "TEST" */
#define AMP_SELFTEST_DETAILS 27u

/* Bit mask for selftest_run(); 0 means "all". */
#define AMP_SELFTEST_MEMORY (1u << 0)
#define AMP_SELFTEST_FPU (1u << 1)
#define AMP_SELFTEST_CLOCK (1u << 2)
#define AMP_SELFTEST_OVERLAY (1u << 3)
#define AMP_SELFTEST_CAB (1u << 4)
#define AMP_SELFTEST_STACK (1u << 5)
#define AMP_SELFTEST_ALL 0xFFFFFFFFu

typedef struct {
    uint32_t magic;
    uint32_t checks;
    uint32_t failures;
    uint32_t flags;
    uint32_t cycles;
    uint32_t detail[AMP_SELFTEST_DETAILS];
} selftest_report;

/* Run the requested groups.  Returns true when every check passed. */
bool selftest_run(uint32_t groups, selftest_report *report);

/* Boot-time subset: memory, FPU, clock, stack and DWT (no overlay/CAB). */
bool selftest_boot(void);

/* Encode into the 128-byte SELFTEST reply payload. */
void selftest_encode(const selftest_report *report, uint8_t out[128]);

const selftest_report *selftest_boot_report(void);

#endif /* AMP_SELFTEST_H */
