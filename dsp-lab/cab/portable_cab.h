/*
 * portable_cab - an independent, experimental partitioned-convolution cabinet
 * simulator.  It is NOT the Hotone cabinet and is not claimed to be equivalent
 * to it.
 *
 * Fixed configuration: 1024 taps, 64-frame blocks, 128-point FFT, 16
 * partitions, mono input duplicated to the left and right outputs.
 *
 * All buffers are preallocated by the caller (portable_cab_state_bytes()
 * bytes, 8-byte aligned).  No allocation happens during processing.  An IR
 * swap requested with portable_cab_set_ir() is staged and applied at the next
 * block boundary.
 */
#ifndef PORTABLE_CAB_H
#define PORTABLE_CAB_H

#include <stdbool.h>
#include <stddef.h>

#ifdef _WIN32
#  ifdef PORTABLE_CAB_BUILD
#    define PORTABLE_CAB_API __declspec(dllexport)
#  else
#    define PORTABLE_CAB_API
#  endif
#else
#  define PORTABLE_CAB_API __attribute__((visibility("default")))
#endif

#ifdef __cplusplus
extern "C" {
#endif

/* Fixed state size of this implementation, in bytes.  Exposed so a bare-metal
 * caller can allocate static storage without calling portable_cab_state_bytes()
 * at run time.  portable_cab.c asserts sizeof(portable_cab_state) == this. */
#define PORTABLE_CAB_STATE_BYTES 43284u

/* Size of the state, in bytes. */
PORTABLE_CAB_API size_t portable_cab_state_bytes(void);

/* Initialise the singleton in caller-provided memory.  Returns false when the
 * memory is NULL, too small or not 8-byte aligned. */
PORTABLE_CAB_API bool portable_cab_init(void *memory, size_t bytes, float sample_rate);

/* Stage an IR (up to 1024 taps, normalised float).  It takes effect at the
 * next block boundary.  Returns false when the state is not initialised. */
PORTABLE_CAB_API bool portable_cab_set_ir(const float *ir, size_t taps);

/* Process `frames` interleaved stereo frames.  The left channel is the input;
 * both output channels receive the same convolution result.  `frames` must be
 * a multiple of 64 (the block size); otherwise nothing is processed. */
PORTABLE_CAB_API void portable_cab_process(float *interleaved, size_t frames);

/* Clear the input history and the partition ring.  The loaded IR is kept. */
PORTABLE_CAB_API void portable_cab_reset(void);

#ifdef __cplusplus
}
#endif

#endif /* PORTABLE_CAB_H */
