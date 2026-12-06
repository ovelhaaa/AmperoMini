/*
 * ctypes-facing harness around the generated algorithm copy.
 *
 * The harness keeps the algorithm's calling convention (interleaved stereo,
 * frameSize counts scalars) and adds:
 *   - knob and IR storage with the factory default (identity filtering),
 *   - a padded I/O buffer so the unfixed disabled-branch overrun cannot reach
 *     the caller's memory while it is being observed,
 *   - accessors for the patch flags and the canary registry.
 */
#include "cab_host.h"

#include <string.h>

static uint16_t g_knobs[CAB_KNOB_COUNT];
static uint16_t g_tap_tempo = 0;
static uint8_t g_bypass_type = 0;
static int g_ir_loaded = 0;

/* 128 scalars are processed; 512 floats leave room for the documented
 * out-of-bounds writes of the unfixed disabled branch. */
#define CAB_IO_FLOATS 512
static float g_io[CAB_IO_FLOATS];

int cab_patch_complex_count(void)
{
    return CAB_PATCH_COMPLEX_COUNT;
}

int cab_patch_disable_bounds(void)
{
    return CAB_PATCH_DISABLE_BOUNDS;
}

void cab_default_knobs(uint16_t *knobs, int count)
{
    static const uint16_t defaults[CAB_KNOB_COUNT] = {
        0,     /* mic type 0: no microphone IIR                               */
        255,   /* gain: 255/255 = 1.0                                          */
        0,     /* bass:   0 dB                                                  */
        0,     /* treble: 0 dB                                                  */
        0,     /* middle: 0 dB                                                  */
        0,     /* low cut:  0  (< 20 -> high-pass bypassed)                    */
        65535, /* high cut: > 20000 -> low-pass bypassed                       */
        0, 0, 0, 0, 0, 0, 0, 0, 0
    };
    int i;
    for (i = 0; i < CAB_KNOB_COUNT; i++) {
        knobs[i] = (i < count) ? defaults[i] : 0;
    }
}

void cab_set_knobs(const uint16_t *knobs, int count)
{
    int i;
    for (i = 0; i < CAB_KNOB_COUNT; i++) {
        g_knobs[i] = (knobs != NULL && i < count) ? knobs[i] : 0;
    }
}

void cab_set_ir_q23(const int32_t *values, int taps)
{
    int i;
    if (taps < 0) {
        taps = 0;
    }
    if (taps > 1024) {
        taps = 1024;
    }
    for (i = 0; i < 1024; i++) {
        cab_g_ir_wav_data.data[i] = (values != NULL && i < taps) ? values[i] : 0;
    }
    g_ir_loaded = 0;
}

void cab_init(void)
{
    IR_CAB_IR_init((__IO uint16_t *)g_knobs, &g_tap_tempo);
    g_ir_loaded = 1;
}

void cab_process(float *interleaved, int scalar_count, int module_switch)
{
    uint8_t module = module_switch ? 1u : 0u;
    size_t bytes;

    if (interleaved == NULL || scalar_count <= 0 || scalar_count > CAB_FFT_POINTS) {
        return;
    }
    if (!g_ir_loaded) {
        cab_init();
    }

    memset(g_io, 0, sizeof(g_io));
    bytes = (size_t)scalar_count * sizeof(float);
    memcpy(g_io, interleaved, bytes);
    IR_CAB_IR_process(g_io, (uint16_t)scalar_count,
                      (__IO uint16_t *)g_knobs,
                      &g_bypass_type, &module, &g_tap_tempo, NULL);
    memcpy(interleaved, g_io, bytes);
}
