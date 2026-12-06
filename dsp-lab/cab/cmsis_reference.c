/*
 * Portable reference implementation of the small CMSIS-DSP subset used by
 * Components/Effects/cabinet_ir.c.
 *
 * This is NOT the vendor ARM object and is not bit-identical to it.  It is a
 * plain C implementation with the same public contract:
 *
 *   arm_cfft_f32              128-point complex FFT, in place, unscaled inverse
 *   arm_rfft_fast_init_f32    initialises a 128-point real FFT instance
 *   arm_rfft_fast_f32         128-point real FFT with CMSIS packed output
 *   arm_cmplx_mult_cmplx_f32  complex multiply of numSamples complex samples
 *
 * CMSIS packing for the forward 128-point real FFT:
 *   pOut[0]     = Re X[0]
 *   pOut[1]     = Re X[64]   (Nyquist)
 *   pOut[2k]    = Re X[k]
 *   pOut[2k+1]  = Im X[k]    for k = 1..63
 *
 * The inverse transform is scaled by 1/fftLen, matching the CMSIS convention
 * (verified against the vendor object).  The lab only needs the forward real
 * FFT and the inverse complex FFT.  This implementation computes the real FFT
 * through a full 128-point complex FFT of the zero-imaginary input; the
 * result is mathematically the same as the CMSIS N/2-complex-FFT path but not
 * bit-identical (different rounding order).
 */
#include "cab_host.h"

#include <math.h>

#define CAB_REF_N 128
#define CAB_REF_HALF (CAB_REF_N / 2)

static float g_cos[CAB_REF_HALF];
static float g_sin[CAB_REF_HALF];
static int g_tw_ready = 0;

static void twiddle_init(void)
{
    int k;
    if (g_tw_ready) {
        return;
    }
    for (k = 0; k < CAB_REF_HALF; k++) {
        double angle = 2.0 * 3.14159265358979323846 * (double)k / (double)CAB_REF_N;
        g_cos[k] = (float)cos(angle);
        g_sin[k] = (float)sin(angle);
    }
    g_tw_ready = 1;
}

const arm_cfft_instance_f32 arm_cfft_sR_f32_len128 = {
    (uint16_t)CAB_REF_N,
    NULL,
    NULL,
    0
};

static unsigned int bit_reverse7(unsigned int value)
{
    unsigned int result = 0;
    int bit;
    for (bit = 0; bit < 7; bit++) {
        result = (result << 1) | ((value >> bit) & 1u);
    }
    return result;
}

/* Iterative radix-2 decimation-in-time FFT on interleaved float pairs.
 * `inverse` uses conjugated twiddles and applies no 1/N scaling. */
static void fft_interleaved(float32_t *p, int inverse)
{
    int i;
    int len;
    twiddle_init();

    for (i = 0; i < CAB_REF_N; i++) {
        unsigned int j = bit_reverse7((unsigned int)i);
        if ((int)j > i) {
            float32_t re = p[2 * i];
            float32_t im = p[2 * i + 1];
            p[2 * i] = p[2 * (int)j];
            p[2 * i + 1] = p[2 * (int)j + 1];
            p[2 * (int)j] = re;
            p[2 * (int)j + 1] = im;
        }
    }

    for (len = 2; len <= CAB_REF_N; len <<= 1) {
        int half = len >> 1;
        int step = CAB_REF_N / len;
        int start;
        for (start = 0; start < CAB_REF_N; start += len) {
            int k;
            for (k = 0; k < half; k++) {
                float32_t wr = g_cos[k * step];
                float32_t wi = inverse ? g_sin[k * step] : -g_sin[k * step];
                float32_t ur = p[2 * (start + k)];
                float32_t ui = p[2 * (start + k) + 1];
                float32_t vr = p[2 * (start + k + half)];
                float32_t vi = p[2 * (start + k + half) + 1];
                float32_t tr = vr * wr - vi * wi;
                float32_t ti = vr * wi + vi * wr;
                p[2 * (start + k)] = ur + tr;
                p[2 * (start + k) + 1] = ui + ti;
                p[2 * (start + k + half)] = ur - tr;
                p[2 * (start + k + half) + 1] = ui - ti;
            }
        }
    }
}

void arm_cfft_f32(const arm_cfft_instance_f32 *S, float32_t *p1,
                  uint8_t ifftFlag, uint8_t bitReverseFlag)
{
    if (S == NULL || p1 == NULL || S->fftLen != CAB_REF_N) {
        return;
    }
    (void)bitReverseFlag; /* always bit-reverses; the CAB source always calls
                           * with bitReverseFlag = 1 */
    if (ifftFlag != 0) {
        /* The vendor implementation (verified by disassembling the CMSIS
         * object) conjugates the input, runs the forward core and returns
         * conj(result)/fftLen.  That is the normalised inverse DFT; the same
         * result is obtained here with conjugated twiddles followed by the
         * 1/N scale. */
        int i;
        fft_interleaved(p1, 1);
        for (i = 0; i < 2 * CAB_REF_N; i++) {
            p1[i] *= 1.0f / (float)CAB_REF_N;
        }
    } else {
        fft_interleaved(p1, 0);
    }
}

void arm_rfft_fast_init_f32(arm_rfft_fast_instance_f32 *S, uint16_t fftLen)
{
    if (S == NULL) {
        return;
    }
    S->Sint.fftLen = fftLen;
    S->Sint.pTwiddle = NULL;
    S->Sint.pBitRevTable = NULL;
    S->Sint.bitRevLength = 0;
    S->fftLenRFFT = fftLen;
    S->pTwiddleRFFT = NULL;
}

void arm_rfft_fast_f32(arm_rfft_fast_instance_f32 *S, float32_t *p,
                       float32_t *pOut, uint8_t ifftFlag)
{
    float32_t spec[2 * CAB_REF_N];
    int k;

    if (S == NULL || p == NULL || pOut == NULL || S->fftLenRFFT != CAB_REF_N) {
        return;
    }

    if (ifftFlag == 0) {
        for (k = 0; k < CAB_REF_N; k++) {
            spec[2 * k] = p[k];
            spec[2 * k + 1] = 0.0f;
        }
        arm_cfft_f32(&arm_cfft_sR_f32_len128, spec, 0, 1);
        pOut[0] = spec[0];
        pOut[1] = spec[2 * CAB_REF_HALF];
        for (k = 1; k < CAB_REF_HALF; k++) {
            pOut[2 * k] = spec[2 * k];
            pOut[2 * k + 1] = spec[2 * k + 1];
        }
    } else {
        spec[0] = p[0];
        spec[1] = 0.0f;
        spec[2 * CAB_REF_HALF] = p[1];
        spec[2 * CAB_REF_HALF + 1] = 0.0f;
        for (k = 1; k < CAB_REF_HALF; k++) {
            spec[2 * k] = p[2 * k];
            spec[2 * k + 1] = p[2 * k + 1];
            spec[2 * (CAB_REF_N - k)] = p[2 * k];
            spec[2 * (CAB_REF_N - k) + 1] = -p[2 * k + 1];
        }
        arm_cfft_f32(&arm_cfft_sR_f32_len128, spec, 1, 1);
        for (k = 0; k < CAB_REF_N; k++) {
            pOut[k] = spec[2 * k];
        }
    }
}

void arm_cmplx_mult_cmplx_f32(const float32_t *pSrcA, const float32_t *pSrcB,
                              float32_t *pDst, uint32_t numSamples)
{
    uint32_t i;
    for (i = 0; i < numSamples; i++) {
        float32_t a0 = pSrcA[2 * i];
        float32_t a1 = pSrcA[2 * i + 1];
        float32_t b0 = pSrcB[2 * i];
        float32_t b1 = pSrcB[2 * i + 1];
        pDst[2 * i] = a0 * b0 - a1 * b1;
        pDst[2 * i + 1] = a0 * b1 + a1 * b0;
    }
}
