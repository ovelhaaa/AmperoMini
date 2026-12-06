/*
 * Host support for the cabinet-IR lab: platform shims, the two filter helpers
 * copied verbatim from MainDSP/Audio/global.h, the guarded buffer instances
 * and the canary bookkeeping.
 *
 * Copied math (unchanged) from MainDSP/Audio/global.h:
 *   - SecondOrderFilterVA   (second-order transposed-direct-form-II biquad)
 *   - secondOrderFilter     (biquad used by the microphone IIR cascade)
 *   - knobRotateDelta       (rate-limited knob follower used for gain smoothing)
 * Only the `inline static` linkage is dropped so the host build can call them
 * across translation units.  The arithmetic and the order of operations are
 * identical to the vendor header.
 */
#include "cab_host.h"

#include <math.h>
#include <string.h>

const float d255 = 0.003921568627451f;

/* ---- exact copies from MainDSP/Audio/global.h --------------------------- */

float knobRotateDelta(float prev, float cur, float delta)
{
    if (prev != cur) {
        if (cur > prev) {
            prev = prev + delta;
            if (prev >= cur) {
                prev = cur;
            }
        } else {
            prev = prev - delta;
            if (prev <= cur) {
                prev = cur;
            }
        }
    } else {
        prev = cur;
    }
    return prev;
}

void secondOrderFilter(float *num, float *den, float *X, float *Y)
{
    Y[0] = X[0] * num[0] + X[1] * num[1] + X[2] * num[2] - Y[1] * den[0] - Y[2] * den[1];
    X[2] = X[1];
    X[1] = X[0];
    Y[2] = Y[1];
    Y[1] = Y[0];
}

void SecondOrderFilterVA(float *num, float *den, float *X, float *Y)
{
    Y[0] = X[0] * num[0] + X[1] * num[1] + X[2] * num[2] - Y[1] * den[1] - Y[2] * den[2];
    Y[0] = Y[0] / den[0];
    X[2] = X[1];
    X[1] = X[0];
    Y[2] = Y[1];
    Y[1] = Y[0];
}

void init_timer1(void)
{
    /* The firmware only needs a timer for the (unused) tap-tempo argument. */
}

/* ---- guarded buffer instances ------------------------------------------ */
cab_guard_f32_16x256 cab_g_convolution_add_array;
cab_guard_f32_16x256 cab_g_ir_fft;
cab_guard_f32_256 cab_g_tmp_store;
cab_guard_f32_256 cab_g_tmp_mul_add;
cab_guard_f32_256 cab_g_tmp_ir_store;
cab_guard_f32_256 cab_g_tmp_add_store;
cab_guard_f32_64 cab_g_ref_old;
cab_guard_f32_256 cab_g_ref_frame;
cab_guard_f32_64 cab_g_MIC_output;
cab_guard_f32_5x3 cab_g_xMicPhone;
cab_guard_f32_4x3 cab_g_yMicPhone;
cab_guard_f32_3 cab_g_numBass;
cab_guard_f32_3 cab_g_denBass;
cab_guard_f32_3 cab_g_xBass;
cab_guard_f32_3 cab_g_yBass;
cab_guard_f32_3 cab_g_numMiddle;
cab_guard_f32_3 cab_g_denMiddle;
cab_guard_f32_3 cab_g_xMiddle;
cab_guard_f32_3 cab_g_yMiddle;
cab_guard_f32_3 cab_g_numTreble;
cab_guard_f32_3 cab_g_denTreble;
cab_guard_f32_3 cab_g_xTreble;
cab_guard_f32_3 cab_g_yTreble;
cab_guard_f32_3 cab_g_numLP;
cab_guard_f32_3 cab_g_denLP;
cab_guard_f32_3 cab_g_xLP;
cab_guard_f32_3 cab_g_yLP;
cab_guard_f32_3 cab_g_numHP;
cab_guard_f32_3 cab_g_denHP;
cab_guard_f32_3 cab_g_xHP;
cab_guard_f32_3 cab_g_yHP;
cab_guard_i32_1024 cab_g_ir_wav_data;

/* The guard zones must be immediately adjacent to the data, otherwise the
 * canary test would be meaningless. */
#define CAB_GUARD_ASSERT(type)                                                     \
    _Static_assert(offsetof(type, data) == CAB_CANARY_WORDS * 4u,                  \
                   "leading canary is not adjacent to data");                      \
    _Static_assert(offsetof(type, after) == offsetof(type, data) + sizeof(((type *)0)->data), \
                   "trailing canary is not adjacent to data")
CAB_GUARD_ASSERT(cab_guard_f32_16x256);
CAB_GUARD_ASSERT(cab_guard_f32_256);
CAB_GUARD_ASSERT(cab_guard_f32_64);
CAB_GUARD_ASSERT(cab_guard_f32_5x3);
CAB_GUARD_ASSERT(cab_guard_f32_4x3);
CAB_GUARD_ASSERT(cab_guard_f32_3);
CAB_GUARD_ASSERT(cab_guard_i32_1024);
#undef CAB_GUARD_ASSERT

#define CAB_GUARD_BYTES (CAB_CANARY_WORDS * 4u)

typedef struct
{
    const char *name;
    void *before;
    void *data;
    void *after;
    size_t data_bytes;
} cab_guard_entry;

#define CAB_ENTRY(name)                                                          \
    { #name, cab_g_##name.before, cab_g_##name.data, cab_g_##name.after,          \
      sizeof(cab_g_##name.data) }

static const cab_guard_entry guard_entries[] = {
    CAB_ENTRY(convolution_add_array),
    CAB_ENTRY(ir_fft),
    CAB_ENTRY(tmp_store),
    CAB_ENTRY(tmp_mul_add),
    CAB_ENTRY(tmp_ir_store),
    CAB_ENTRY(tmp_add_store),
    CAB_ENTRY(ref_old),
    CAB_ENTRY(ref_frame),
    CAB_ENTRY(MIC_output),
    CAB_ENTRY(xMicPhone),
    CAB_ENTRY(yMicPhone),
    CAB_ENTRY(numBass),
    CAB_ENTRY(denBass),
    CAB_ENTRY(xBass),
    CAB_ENTRY(yBass),
    CAB_ENTRY(numMiddle),
    CAB_ENTRY(denMiddle),
    CAB_ENTRY(xMiddle),
    CAB_ENTRY(yMiddle),
    CAB_ENTRY(numTreble),
    CAB_ENTRY(denTreble),
    CAB_ENTRY(xTreble),
    CAB_ENTRY(yTreble),
    CAB_ENTRY(numLP),
    CAB_ENTRY(denLP),
    CAB_ENTRY(xLP),
    CAB_ENTRY(yLP),
    CAB_ENTRY(numHP),
    CAB_ENTRY(denHP),
    CAB_ENTRY(xHP),
    CAB_ENTRY(yHP),
    CAB_ENTRY(ir_wav_data),
};
#undef CAB_ENTRY

#define CAB_GUARD_COUNT ((int)(sizeof(guard_entries) / sizeof(guard_entries[0])))

static int g_guard_ready = 0;
static unsigned char g_canary_expect[CAB_GUARD_BYTES];

static void guard_init_patterns(void)
{
    if (g_guard_ready) {
        return;
    }
    memset(g_canary_expect, 0xA5, sizeof(g_canary_expect));
    g_guard_ready = 1;
}

int cab_guard_count(void)
{
    return CAB_GUARD_COUNT;
}

const char *cab_guard_name(int index)
{
    if (index < 0 || index >= CAB_GUARD_COUNT) {
        return NULL;
    }
    return guard_entries[index].name;
}

void cab_guards_fill(void)
{
    int i;
    guard_init_patterns();
    for (i = 0; i < CAB_GUARD_COUNT; i++) {
        memset(guard_entries[i].before, 0xA5, CAB_GUARD_BYTES);
        memset(guard_entries[i].after, 0xA5, CAB_GUARD_BYTES);
    }
}

static int guard_changed_bytes(const cab_guard_entry *entry)
{
    const unsigned char *before = (const unsigned char *)entry->before;
    const unsigned char *after = (const unsigned char *)entry->after;
    int changed = 0;
    size_t i;
    for (i = 0; i < CAB_GUARD_BYTES; i++) {
        if (before[i] != g_canary_expect[i]) {
            changed++;
        }
        if (after[i] != g_canary_expect[i]) {
            changed++;
        }
    }
    return changed;
}

int cab_guard_check(int *bad_indices, int capacity)
{
    int i;
    int bad = 0;
    guard_init_patterns();
    for (i = 0; i < CAB_GUARD_COUNT; i++) {
        if (guard_changed_bytes(&guard_entries[i]) != 0) {
            if (bad_indices != NULL && bad < capacity) {
                bad_indices[bad] = i;
            }
            bad++;
        }
    }
    return bad;
}

int cab_guard_corrupt_bytes(int index)
{
    if (index < 0 || index >= CAB_GUARD_COUNT) {
        return -1;
    }
    return guard_changed_bytes(&guard_entries[index]);
}
