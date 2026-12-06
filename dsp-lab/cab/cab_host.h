/*
 * Host shims and API for the experimental cabinet-IR ("CAB") lab.
 *
 * This header replaces the vendor headers (cabinet_ir.h / global.h /
 * fsl_device_registers.h) for the host build of the algorithm COPY.  It is
 * NOT part of the firmware and is not used by the firmware build.
 *
 * The algorithm copy in cabinet_ir_host.c is generated from
 * Components/Effects/cabinet_ir.c by dsp-lab/tools/cab_generate.py.  The
 * original file is never modified.
 */
#ifndef CAB_HOST_H
#define CAB_HOST_H

#include <stddef.h>
#include <stdint.h>
#include <stdbool.h>

#ifdef _WIN32
#  ifdef CAB_BUILD_API
#    define CAB_API __declspec(dllexport)
#  else
#    define CAB_API
#  endif
#else
#  define CAB_API __attribute__((visibility("default")))
#endif

/* ---- platform shims (originally supplied by the vendor headers) ---- */
#ifndef __IO
#  define __IO volatile
#endif
typedef uint8_t uchar;

#define CAB_PI 3.1415926535f
#define CAB_D255 0.003921568627451f
#ifndef PI
#  define PI CAB_PI
#endif

/* ---- two independent, selectable corrections (see README) ---- */
#ifndef CAB_PATCH_COMPLEX_COUNT
#  define CAB_PATCH_COMPLEX_COUNT 0   /* 0 = original (passes 256), 1 = 128 complex samples */
#endif
#ifndef CAB_PATCH_DISABLE_BOUNDS
#  define CAB_PATCH_DISABLE_BOUNDS 0  /* 0 = original disabled branch, 1 = in-bounds no-op loop */
#endif

/* ---- algorithm entry points implemented by the generated copy ---- */
void IR_CAB_IR_init(__IO uint16_t *knob, uint16_t *tapTempo);
void IR_CAB_IR_process(float *data,
                       uint16_t frameSize,
                       __IO uint16_t *knob,
                       uchar *bypassType,
                       uchar *moduleSwitch,
                       uint16_t *tapTempo,
                       uint16_t *extParam);

/* ---- CMSIS-DSP subset used by the copy, implemented in cmsis_reference.c ----
 * Field layout mirrors the CMSIS 5.x arm_cfft_instance_f32 /
 * arm_rfft_fast_instance_f32 declarations in SDK/CMSIS/Include/arm_math.h so
 * the same source call sites compile unchanged.  The reference implementation
 * is portable C; it is not the vendor object and is not assumed bit-identical.
 */
typedef float float32_t;

typedef struct
{
    uint16_t fftLen;
    const float32_t *pTwiddle;
    const uint16_t *pBitRevTable;
    uint16_t bitRevLength;
} arm_cfft_instance_f32;

typedef struct
{
    arm_cfft_instance_f32 Sint;
    uint16_t fftLenRFFT;
    float32_t *pTwiddleRFFT;
} arm_rfft_fast_instance_f32;

extern const arm_cfft_instance_f32 arm_cfft_sR_f32_len128;

void arm_cfft_f32(const arm_cfft_instance_f32 *S, float32_t *p1,
                  uint8_t ifftFlag, uint8_t bitReverseFlag);
void arm_rfft_fast_init_f32(arm_rfft_fast_instance_f32 *S, uint16_t fftLen);
void arm_rfft_fast_f32(arm_rfft_fast_instance_f32 *S, float32_t *p,
                       float32_t *pOut, uint8_t ifftFlag);
void arm_cmplx_mult_cmplx_f32(const float32_t *pSrcA, const float32_t *pSrcB,
                              float32_t *pDst, uint32_t numSamples);

/* ---- filter helpers copied verbatim (math unchanged) from
 *      MainDSP/Audio/global.h ---- */
void SecondOrderFilterVA(float *num, float *den, float *X, float *Y);
void secondOrderFilter(float *num, float *den, float *X, float *Y);
float knobRotateDelta(float prev, float cur, float delta);
void init_timer1(void);

extern const float d255;

/* ---- guarded static buffers of the copy -----------------------------------
 * Every writable file-scope buffer of the original algorithm is placed in a
 * struct with a canary zone before and after the data and a slack area after
 * the trailing canary.  The slack absorbs the 256-float overrun of the
 * unfixed complex multiply so that the measurement stays inside the object.
 * The layout is checked with _Static_assert in host_support.c.
 */
#define CAB_CANARY_WORDS 32
#define CAB_CANARY_SLACK_WORDS 512

typedef struct
{
    uint32_t before[CAB_CANARY_WORDS];
    float data[16][256];
    uint32_t after[CAB_CANARY_WORDS];
    uint32_t slack[CAB_CANARY_SLACK_WORDS];
} cab_guard_f32_16x256;

typedef struct
{
    uint32_t before[CAB_CANARY_WORDS];
    float data[256];
    uint32_t after[CAB_CANARY_WORDS];
    uint32_t slack[CAB_CANARY_SLACK_WORDS];
} cab_guard_f32_256;

typedef struct
{
    uint32_t before[CAB_CANARY_WORDS];
    float data[64];
    uint32_t after[CAB_CANARY_WORDS];
    uint32_t slack[CAB_CANARY_SLACK_WORDS];
} cab_guard_f32_64;

typedef struct
{
    uint32_t before[CAB_CANARY_WORDS];
    float data[5][3];
    uint32_t after[CAB_CANARY_WORDS];
    uint32_t slack[CAB_CANARY_SLACK_WORDS];
} cab_guard_f32_5x3;

typedef struct
{
    uint32_t before[CAB_CANARY_WORDS];
    float data[4][3];
    uint32_t after[CAB_CANARY_WORDS];
    uint32_t slack[CAB_CANARY_SLACK_WORDS];
} cab_guard_f32_4x3;

typedef struct
{
    uint32_t before[CAB_CANARY_WORDS];
    float data[3];
    uint32_t after[CAB_CANARY_WORDS];
    uint32_t slack[CAB_CANARY_SLACK_WORDS];
} cab_guard_f32_3;

typedef struct
{
    uint32_t before[CAB_CANARY_WORDS];
    int32_t data[1024];
    uint32_t after[CAB_CANARY_WORDS];
    uint32_t slack[CAB_CANARY_SLACK_WORDS];
} cab_guard_i32_1024;

/* Instances live in host_support.c. */
extern cab_guard_f32_16x256 cab_g_convolution_add_array;
extern cab_guard_f32_16x256 cab_g_ir_fft;
extern cab_guard_f32_256 cab_g_tmp_store;
extern cab_guard_f32_256 cab_g_tmp_mul_add;
extern cab_guard_f32_256 cab_g_tmp_ir_store;
extern cab_guard_f32_256 cab_g_tmp_add_store;
extern cab_guard_f32_64 cab_g_ref_old;
extern cab_guard_f32_256 cab_g_ref_frame;
extern cab_guard_f32_64 cab_g_MIC_output;
extern cab_guard_f32_5x3 cab_g_xMicPhone;
extern cab_guard_f32_4x3 cab_g_yMicPhone;
extern cab_guard_f32_3 cab_g_numBass;
extern cab_guard_f32_3 cab_g_denBass;
extern cab_guard_f32_3 cab_g_xBass;
extern cab_guard_f32_3 cab_g_yBass;
extern cab_guard_f32_3 cab_g_numMiddle;
extern cab_guard_f32_3 cab_g_denMiddle;
extern cab_guard_f32_3 cab_g_xMiddle;
extern cab_guard_f32_3 cab_g_yMiddle;
extern cab_guard_f32_3 cab_g_numTreble;
extern cab_guard_f32_3 cab_g_denTreble;
extern cab_guard_f32_3 cab_g_xTreble;
extern cab_guard_f32_3 cab_g_yTreble;
extern cab_guard_f32_3 cab_g_numLP;
extern cab_guard_f32_3 cab_g_denLP;
extern cab_guard_f32_3 cab_g_xLP;
extern cab_guard_f32_3 cab_g_yLP;
extern cab_guard_f32_3 cab_g_numHP;
extern cab_guard_f32_3 cab_g_denHP;
extern cab_guard_f32_3 cab_g_xHP;
extern cab_guard_f32_3 cab_g_yHP;
extern cab_guard_i32_1024 cab_g_ir_wav_data;

/* ---- ctypes-facing harness API (cab_harness.c) ---- */
#define CAB_FFT_POINTS 128
#define CAB_FRAME_SAMPLES 64
#define CAB_PARTITION_COUNT 16
#define CAB_FFT_BUFFER_FLOATS 256
#define CAB_COMPLEX_SAMPLES 128
#define CAB_KNOB_COUNT 16

CAB_API int cab_patch_complex_count(void);
CAB_API int cab_patch_disable_bounds(void);

CAB_API int cab_guard_count(void);
CAB_API const char *cab_guard_name(int index);
CAB_API int cab_guard_check(int *bad_indices, int capacity);
CAB_API int cab_guard_corrupt_bytes(int index);
CAB_API void cab_guards_fill(void);

CAB_API void cab_set_knobs(const uint16_t *knobs, int count);
CAB_API void cab_default_knobs(uint16_t *knobs, int count);
CAB_API void cab_set_ir_q23(const int32_t *values, int taps);
CAB_API void cab_init(void);
CAB_API void cab_process(float *interleaved, int scalar_count, int module_switch);

#endif /* CAB_HOST_H */
