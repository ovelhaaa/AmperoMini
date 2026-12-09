/*
 * Synthetic AMP-ABI overlay used only by the test-only firmware build.
 *
 * It is not derived from, and contains no bytes of, any proprietary algorithm.
 * It exists so that the loader, parameter banks, bypass/enable path, DWT
 * instrumentation and serial protocol can be qualified on hardware without any
 * locally supplied vendor asset.
 *
 * Build: dsp-lab/tools/build_synthetic_overlay.py
 */
#include <stdint.h>

#define SYN_STATE_BASE 0x2001B400u
#define SYN_STATE_MAGIC 0x53594E31u /* "SYN1" */

typedef struct {
    const char *name;
    void (*init)(volatile uint16_t *knobs, uint16_t *tap_tempo);
    void (*process)(float *data, uint16_t scalar_count,
                    volatile uint16_t *knobs, uint8_t *bypass,
                    uint8_t *module_switch, uint16_t *tap_tempo,
                    uint16_t *ext_param);
    uint32_t magic;
    uint32_t next;
} syn_descriptor;

typedef struct {
    float lowpass[2];
    uint32_t magic;
    uint32_t calls;
    uint32_t last_scalars;
    uint32_t generation;
} syn_state;

static void syn_init(volatile uint16_t *knobs, uint16_t *tap_tempo);
static void syn_process(float *data, uint16_t scalar_count,
                        volatile uint16_t *knobs, uint8_t *bypass,
                        uint8_t *module_switch, uint16_t *tap_tempo,
                        uint16_t *ext_param);

static const char syn_name[] = "Synthetic Loopback";

__attribute__((section(".synthetic_descriptor"), used))
static const syn_descriptor syn_descriptor_value = {
    syn_name, syn_init, syn_process, 0x5555AAAAu, 0u
};

static syn_state *syn_state_ptr(void)
{
    return (syn_state *)(uintptr_t)SYN_STATE_BASE;
}

static void syn_init(volatile uint16_t *knobs, uint16_t *tap_tempo)
{
    syn_state *state = syn_state_ptr();
    uint32_t index;

    (void)knobs;
    (void)tap_tempo;
    for (index = 0u; index < 2u; ++index) {
        state->lowpass[index] = 0.0f;
    }
    state->magic = SYN_STATE_MAGIC;
    state->calls = 0u;
    state->last_scalars = 0u;
    state->generation = 0u;
}

static void syn_process(float *data, uint16_t scalar_count,
                        volatile uint16_t *knobs, uint8_t *bypass,
                        uint8_t *module_switch, uint16_t *tap_tempo,
                        uint16_t *ext_param)
{
    syn_state *state = syn_state_ptr();
    float gain;
    uint32_t index;

    (void)tap_tempo;
    (void)ext_param;
    if (state->magic != SYN_STATE_MAGIC) {
        syn_init(knobs, tap_tempo);
    }
    state->calls += 1u;
    state->last_scalars = scalar_count;
    state->generation = state->generation + 1u;
    if (bypass != 0 && *bypass != 0u) {
        return; /* true bypass: samples untouched, state preserved */
    }
    if (module_switch != 0 && *module_switch == 0u) {
        return;
    }
    gain = (float)knobs[0] / 100.0f;
    for (index = 0u; index < scalar_count; ++index) {
        float input = data[index];
        uint32_t channel = index & 1u;
        /* y[n] = y[n-1] + 0.1 * (x[n] - y[n-1]); bounded for any input. */
        state->lowpass[channel] += 0.1f * (input - state->lowpass[channel]);
        data[index] = state->lowpass[channel] * gain;
    }
}
