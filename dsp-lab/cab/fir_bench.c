/*
 * Host-only FIR alternative benchmark.
 *
 * Compares a direct 1024-tap float FIR with the independent 16-partition
 * 128-point FFT convolution in portable_cab.c.  This is a host x86 timing and
 * an algorithmic comparison, NOT a Cortex-M7 cycle measurement.  CMSIS-DSP is
 * not linked here; the repository's SDK archive does contain arm_fir_f32.o for
 * Cortex-M7, which is why this alternative is worth measuring on hardware
 * before any replacement decision.
 */
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <time.h>

#include "portable_cab.h"

#define FRAMES 64
#define TAPS 1024
#define ITERATIONS 2000

static float g_ir[TAPS];
static float g_history[TAPS];
static float g_audio[2 * FRAMES];
static uint8_t g_cab[PORTABLE_CAB_STATE_BYTES] __attribute__((aligned(8)));

static double now_seconds(void)
{
    return (double)clock() / (double)CLOCKS_PER_SEC;
}

static void direct_fir(float *interleaved, size_t frames)
{
    size_t frame;
    for (frame = 0; frame < frames; ++frame) {
        float input = interleaved[2 * frame];
        float output = 0.0f;
        size_t tap;
        memmove(&g_history[1], &g_history[0], (TAPS - 1) * sizeof(float));
        g_history[0] = input;
        for (tap = 0; tap < TAPS; ++tap) {
            output += g_history[tap] * g_ir[tap];
        }
        interleaved[2 * frame] = output;
        interleaved[2 * frame + 1] = output;
    }
}

static void fill_input(float *interleaved, size_t frames, uint32_t seed)
{
    size_t frame;
    uint32_t lcg = seed;
    for (frame = 0; frame < frames; ++frame) {
        lcg = lcg * 1664525u + 1013904223u;
        interleaved[2 * frame] = ((float)((lcg >> 8) & 0xFFFFu) / 32768.0f - 1.0f) * 0.1f;
        interleaved[2 * frame + 1] = interleaved[2 * frame];
    }
}

int main(void)
{
    double start;
    double direct_seconds = 0.0;
    double cab_seconds = 0.0;
    size_t index;
    size_t order;

    for (index = 0; index < TAPS; ++index) {
        g_ir[index] = 0.0f;
    }
    g_ir[0] = 0.5f;
    g_ir[1] = -0.25f;
    g_ir[63] = 0.125f;
    g_ir[1023] = 0.03125f;

    if (!portable_cab_init(g_cab, sizeof(g_cab), 44100.0f) ||
        !portable_cab_set_ir(g_ir, TAPS)) {
        fprintf(stderr, "portable_cab init failed\n");
        return 1;
    }
    portable_cab_process(g_audio, FRAMES); /* apply the staged IR */

    /*
     * Counterbalance the execution order.  Always timing the direct FIR first
     * lets cache/temperature/clock drift bias the comparison; run one pass in
     * each order and average the two measurements.
     */
    for (order = 0; order < 2; ++order) {
        if (order == 0) {
            start = now_seconds();
            for (index = 0; index < ITERATIONS; ++index) {
                fill_input(g_audio, FRAMES, (uint32_t)index);
                direct_fir(g_audio, FRAMES);
            }
            direct_seconds += now_seconds() - start;

            start = now_seconds();
            for (index = 0; index < ITERATIONS; ++index) {
                fill_input(g_audio, FRAMES, (uint32_t)index);
                portable_cab_process(g_audio, FRAMES);
            }
            cab_seconds += now_seconds() - start;
        } else {
            start = now_seconds();
            for (index = 0; index < ITERATIONS; ++index) {
                fill_input(g_audio, FRAMES, (uint32_t)index);
                portable_cab_process(g_audio, FRAMES);
            }
            cab_seconds += now_seconds() - start;

            start = now_seconds();
            for (index = 0; index < ITERATIONS; ++index) {
                fill_input(g_audio, FRAMES, (uint32_t)index);
                direct_fir(g_audio, FRAMES);
            }
            direct_seconds += now_seconds() - start;
        }
    }

    printf("host_fir_bench: direct_ns_per_block=%.1f partitioned_ns_per_block=%.1f\n",
           direct_seconds * 1e9 / (2.0 * (double)ITERATIONS),
           cab_seconds * 1e9 / (2.0 * (double)ITERATIONS));
    printf("host_fir_bench: taps=%d frames=%d iterations=%d order=direct-first+cab-first\n",
           TAPS, FRAMES, ITERATIONS);
    printf("note: host x86 measurement; not a Cortex-M7 cycle count\n");
    return 0;
}
