/*
 * portable_cab - independent experimental partitioned convolution.
 * See portable_cab.h.  Not the Hotone cabinet, no vendor data or code used.
 */
#include "portable_cab.h"

#include "portable_cab_twiddle.h"

#include <stdint.h>
#include <string.h>

#define PC_BLOCK 64
#define PC_FFT 128
#define PC_HALF (PC_FFT / 2)
#define PC_PARTS 16
#define PC_TAPS (PC_BLOCK * PC_PARTS)
#define PC_MAGIC 0x50434142u /* "PCAB" */

typedef struct
{
    uint32_t magic;
    float sample_rate;
    uint32_t taps;
    uint32_t pending;
    uint32_t ring_pos;
    float ir[PC_TAPS];
    float pending_ir[PC_TAPS];
    float ir_spec[PC_PARTS][2 * PC_FFT];
    float ring[PC_PARTS][2 * PC_FFT];
    float accum[2 * PC_FFT]; /* interleaved complex accumulator */
    float history[PC_BLOCK];
    float current[PC_BLOCK];
    float tw_cos[PC_HALF];
    float tw_sin[PC_HALF];
    uint16_t bitrev[PC_FFT];
} portable_cab_state;

static portable_cab_state *g_state = NULL;

_Static_assert(sizeof(portable_cab_state) == PORTABLE_CAB_STATE_BYTES,
               "portable_cab state size changed; update the header constant");

static unsigned int pc_bitrev7(unsigned int value)
{
    unsigned int result = 0;
    int bit;
    for (bit = 0; bit < 7; bit++) {
        result = (result << 1) | ((value >> bit) & 1u);
    }
    return result;
}

static void pc_fft(portable_cab_state *state, float *p, int inverse)
{
    int i;
    int len;
    for (i = 0; i < PC_FFT; i++) {
        unsigned int j = state->bitrev[i];
        if ((int)j > i) {
            float re = p[2 * i];
            float im = p[2 * i + 1];
            p[2 * i] = p[2 * (int)j];
            p[2 * i + 1] = p[2 * (int)j + 1];
            p[2 * (int)j] = re;
            p[2 * (int)j + 1] = im;
        }
    }
    for (len = 2; len <= PC_FFT; len <<= 1) {
        int half = len >> 1;
        int step = PC_FFT / len;
        int start;
        for (start = 0; start < PC_FFT; start += len) {
            int k;
            for (k = 0; k < half; k++) {
                float wr = state->tw_cos[k * step];
                float wi = inverse ? state->tw_sin[k * step] : -state->tw_sin[k * step];
                float ur = p[2 * (start + k)];
                float ui = p[2 * (start + k) + 1];
                float vr = p[2 * (start + k + half)];
                float vi = p[2 * (start + k + half) + 1];
                float tr = vr * wr - vi * wi;
                float ti = vr * wi + vi * wr;
                p[2 * (start + k)] = ur + tr;
                p[2 * (start + k) + 1] = ui + ti;
                p[2 * (start + k + half)] = ur - tr;
                p[2 * (start + k + half) + 1] = ui - ti;
            }
        }
    }
}

static void pc_recompute_ir(portable_cab_state *state)
{
    int partition;
    for (partition = 0; partition < PC_PARTS; partition++) {
        float *spectrum = state->ir_spec[partition];
        int i;
        memset(spectrum, 0, sizeof(state->ir_spec[partition]));
        for (i = 0; i < PC_BLOCK; i++) {
            spectrum[2 * i] = state->ir[partition * PC_BLOCK + i];
        }
        pc_fft(state, spectrum, 0);
    }
}

size_t portable_cab_state_bytes(void)
{
    return sizeof(portable_cab_state);
}

bool portable_cab_init(void *memory, size_t bytes, float sample_rate)
{
    portable_cab_state *state;
    int i;

    if (memory == NULL || bytes < sizeof(portable_cab_state)) {
        return false;
    }
    if (((uintptr_t)memory & 7u) != 0) {
        return false;
    }
    state = (portable_cab_state *)memory;
    memset(state, 0, sizeof(*state));
    state->magic = PC_MAGIC;
    state->sample_rate = sample_rate;
    state->taps = 0;
    state->pending = 0;
    state->ring_pos = 0;
    for (i = 0; i < PC_HALF; i++) {
        state->tw_cos[i] = pc_tw_cos[i];
        state->tw_sin[i] = pc_tw_sin[i];
    }
    for (i = 0; i < PC_FFT; i++) {
        state->bitrev[i] = (uint16_t)pc_bitrev7((unsigned int)i);
    }
    g_state = state;
    return true;
}

bool portable_cab_set_ir(const float *ir, size_t taps)
{
    portable_cab_state *state = g_state;
    if (state == NULL || state->magic != PC_MAGIC || ir == NULL) {
        return false;
    }
    if (taps > PC_TAPS) {
        taps = PC_TAPS;
    }
    memset(state->pending_ir, 0, sizeof(state->pending_ir));
    memcpy(state->pending_ir, ir, taps * sizeof(float));
    state->taps = (uint32_t)taps;
    state->pending = 1;
    return true;
}

void portable_cab_reset(void)
{
    portable_cab_state *state = g_state;
    if (state == NULL || state->magic != PC_MAGIC) {
        return;
    }
    memset(state->history, 0, sizeof(state->history));
    memset(state->ring, 0, sizeof(state->ring));
    memset(state->accum, 0, sizeof(state->accum));
    state->ring_pos = 0;
}

void portable_cab_process(float *interleaved, size_t frames)
{
    portable_cab_state *state = g_state;
    size_t block;

    if (state == NULL || state->magic != PC_MAGIC || interleaved == NULL) {
        return;
    }
    if (frames == 0 || (frames % PC_BLOCK) != 0) {
        return;
    }
    if (state->pending) {
        memcpy(state->ir, state->pending_ir, sizeof(state->ir));
        pc_recompute_ir(state);
        state->pending = 0;
    }

    for (block = 0; block < frames / PC_BLOCK; block++) {
        float *spectrum = state->ring[state->ring_pos];
        float *accum = state->accum;
        size_t base = block * PC_BLOCK;
        int i;
        int partition;

        for (i = 0; i < PC_BLOCK; i++) {
            float input = interleaved[2 * (base + (size_t)i)];
            state->current[i] = input;
            spectrum[2 * i] = state->history[i];
            spectrum[2 * i + 1] = 0.0f;
            spectrum[2 * (PC_BLOCK + i)] = input;
            spectrum[2 * (PC_BLOCK + i) + 1] = 0.0f;
        }
        pc_fft(state, spectrum, 0);

        memset(accum, 0, sizeof(state->accum));
        for (partition = 0; partition < PC_PARTS; partition++) {
            const float *src = state->ring[(state->ring_pos + PC_PARTS - (uint32_t)partition) % PC_PARTS];
            const float *h = state->ir_spec[partition];
            int k;
            for (k = 0; k < PC_FFT; k++) {
                float ar = src[2 * k];
                float ai = src[2 * k + 1];
                float br = h[2 * k];
                float bi = h[2 * k + 1];
                accum[2 * k] += ar * br - ai * bi;
                accum[2 * k + 1] += ar * bi + ai * br;
            }
        }

        pc_fft(state, accum, 1);
        {
            float scale = 1.0f / (float)PC_FFT;
            for (i = 0; i < PC_BLOCK; i++) {
                float output = accum[2 * (PC_BLOCK + i)] * scale;
                interleaved[2 * (base + (size_t)i)] = output;
                interleaved[2 * (base + (size_t)i) + 1] = output;
            }
        }
        for (i = 0; i < PC_BLOCK; i++) {
            state->history[i] = state->current[i];
        }
        state->ring_pos = (state->ring_pos + 1u) % PC_PARTS;
    }
}
