/*
 * GENERATED FILE - do not edit by hand.
 *
 * Copy of Components/Effects/cabinet_ir.c for the host harness.
 * Source SHA-256: c9f19c5b88fe5c2f8cba8668312d2f24b27be65e0a5b5b57380a7e20140db9ff
 * Generator: python -B dsp-lab/tools/cab_generate.py
 *
 * The vendor source is untouched.  The exact list of harness substitutions
 * and the two selectable corrections are documented in
 * dsp-lab/cab/README.md and in the generator script.
 *
 * This file is an experimental host build, not the firmware and not the
 * commercial implementation.
 */
/*
 * 载入箱体脉冲响应，并对音频帧执行卷积与滤波。
 * Loads cabinet impulse responses and applies convolution and filtering to audio frames.
 */

#include "cab_host.h" /* host shim (generated): replaces vendor headers */

/* ---- host harness: selectable corrections (see cab/README.md) ---- */
#ifndef CAB_PATCH_COMPLEX_COUNT
#  define CAB_PATCH_COMPLEX_COUNT 0
#endif
#ifndef CAB_PATCH_DISABLE_BOUNDS
#  define CAB_PATCH_DISABLE_BOUNDS 0
#endif
#include <math.h>
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include <stdlib.h>
#include <signal.h>
/* global.h replaced by cab_host.h (host shim) */

#define CABINET_IR_FRAME_SAMPLES (64)
#define CABINET_IR_IMPULSE_SAMPLES (1024)
#define CABINET_IR_FFT_POINTS (CABINET_IR_FRAME_SAMPLES * 2)
#define CABINET_IR_PARTITION_COUNT (CABINET_IR_IMPULSE_SAMPLES / CABINET_IR_FRAME_SAMPLES)
#define CABINET_IR_FFT_BUFFER_FLOATS  (2*CABINET_IR_FFT_POINTS)

#define CABINET_IR_Q23_SCALE 0.00000011920928955078125f
#define CABINET_IR_Q15_SCALE 0.000030517578125f

#define CABINET_IR_MIC_FILTER_STAGES 4


float tmp_value;
int nTmp;
const float fs_1 = 2.267573696e-5f;

/* Host harness: the file-scope buffers above became guarded instances in
 * host_support.c; these macros map the original names onto their data. */
#include "cab_guards.h"

static float knobGain, knobGainOld;







static  float knobLowCut, knobLowCutOld;
static  float knobHiCut, knobHiCutOld;


const float numMicro_Cond67[4][3] = {
    1.0210062f, -1.2008714f, 0.1892380f,
    0.7374714f, -1.2008714f, 0.5984975f,
    1.0935224f, -1.2008714f, 0.5408020f,
    1.2008714f, -0.8212288f, 0.0262158f};
const float denMicro_Cond67[4][2] = {
    -1.2243946f, 0.2381389f,
    -1.5829013f, 0.7543795f,
    -1.3367280f, 0.5983306f,
    -0.5166118f, 0.0614591f};

const float numMicro_Cond87A[4][3] = {
    0.8146218f, -1.5721631f, 0.7582519f,
    1.0890852f, -1.5721631f, 0.7533941f,
    1.2461899f, -1.5721631f, 1.1153248f,
    1.5233570f, -1.5721631f, 0.0705011f};
const float denMicro_Cond87A[4][2] = {
    -1.9615849f, 0.9624643f,
    -1.4080650f, 0.6931924f,
    -1.2662317f, 0.9021364f,
    -0.8873898f, 0.0039114f};

const float numMicro_CondU87[4][3] = {
    0.6552625f, -1.2098854f, 0.5562642f,
    1.0770683f, -1.2098854f, 0.4202884f,
    1.2037525f, -1.2098854f, 0.5913925f,
    1.2098854f, -0.4995773f, 0.2764980f};
const float denMicro_CondU87[4][2] = {
    -1.8906077f, 0.8935994f,
    -1.1368523f, 0.4784928f,
    -1.0194253f, 0.4330779f,
    -0.3396001f, 0.2646976f};

const float numMicro_DynD112[4][3] = {
    0.6518847f, -0.8266906f, 0.2199069f,
    0.9839069f, -1.2451600f, 0.8856720f,
    0.6955836f, -0.8623112f, 0.1705619f,
    1.7613033f, -2.7116642f, 1.0201847f};
const float denMicro_DynD112[4][2] = {
    -1.4197773f, 0.6274217f,
    -1.2873446f, 0.8285174f,
    -1.0309382f, 0.0534718f,
    -1.7681070f, 0.7730353f};

const float numMicro_DynE609[4][3] = {
    0.8745776f, -1.3704029f, 0.7133904f,
    0.9831335f, -1.3704029f, 0.3971186f,
    1.1526248f, -1.3704029f, 0.9407673f,
    1.3672851f, -1.3704029f, 0.0258896f};
const float denMicro_DynE609[4][2] = {
    -1.9507365f, 0.9517362f,
    -1.2451080f, 0.8785122f,
    -1.4944218f, 0.7516922f,
    -0.3225491f, 0.0081177f};

const float numMicro_DynRe16[4][3] = {
    0.7504036f, -1.3386754f, 0.5896810f,
    0.9143059f, -1.3386754f, 0.8389351f,
    1.3386754f, -0.4272082f, 0.0538723f,
    1.3386754f, -0.0088404f, 0.0013820f};
const float denMicro_DynRe16[4][2] = {
    -1.7961911f, 0.8022595f,
    -1.4817965f, 0.9336634f,
    -0.7492433f, 0.2927190f,
    0.4685370f, 0.0898413f};

const float numMicro_DynDy57[4][3] = {
    0.8501609f, -1.3375209f, 0.4904164f,
    1.3375209f, -1.2596841f, 0.1660726f,
    1.1866300f, -1.3375209f, 0.5462669f,
    1.3375209f, -1.0826195f, 0.0066019f};
const float denMicro_DynDy57[4][2] = {
    -1.0045494f, 0.0572098f,
    -1.4168210f, 0.5701812f,
    -0.8511673f, 0.4180015f,
    -0.9509484f, 0.0067893f};

const float numMicro_DynDy58[4][3] = {
    0.1400387f, -0.1418982f, 0.0709289f,
    1.8485992f, -3.0782320f, 1.2387264f,
    2.5030704f, -3.0782320f, 2.3180212f,
    3.0782320f, -0.5276564f, 0.2220059f};
const float denMicro_DynDy58[4][2] = {
    -1.0978272f, 0.5851146f,
    -1.4683982f, 0.4950085f,
    -1.2314162f, 0.9292728f,
    -0.0983326f, 0.1055451f};

const float numMicro_DynDy421[4][3] = {
    0.8439389f, -1.4475458f, 0.6055236f,
    1.0682695f, -1.4475458f, 0.9350647f,
    1.4475458f, -1.4311754f, 0.9163232f,
    1.4475458f, 0.6203235f, 0.1093613f};
const float denMicro_DynDy421[4][2] = {
    -1.2232547f, 0.2346106f,
    -1.3190231f, 0.8229315f,
    -1.1685681f, 0.7255945f,
    0.2103892f, 0.0115391f};

const float numMicro_Invert[4][3] = {
    0.7955776f, -1.5839753f, 0.7888849f,
    0.8465730f, -1.5839753f, 0.7739854f,
    1.1818860f, -1.5839753f, 1.1805396f,
    1.2448861f, -1.5839753f, 1.1800475f};
const float denMicro_Invert[4][2] = {
    -1.9920678f, 0.9926665f,
    -1.8641524f, 0.9082836f,
    -1.3405739f, 0.9994546f,
    -1.2697567f, 0.9447368f};

const float numMicro_RibR121[4][3] = {
    0.7130110f, -1.2698513f, 0.5584054f,
    0.9756324f, -1.2698513f, 0.3707913f,
    1.2698513f, -1.2219998f, 0.8039985f,
    1.2698513f, 0.0004752f, 0.0052809f};
const float denMicro_RibR121[4][2] = {
    -1.8852193f, 0.8872563f,
    -1.3845202f, 0.5284825f,
    -0.8821101f, 0.6175422f,
    0.0562901f, 0.0088558f};

void calcPeakFilterCoeff(float dbGain, uint16_t f0, float *num, float *den)
{
    float A, w0, a;
    float aDivA;
    float aMultA;

    A = powf(10, (dbGain / 40.f));

    w0 = (float)1.308996938995746e-4 * f0;

    a = sinf(w0) * 0.25f;
    aDivA = a / A;
    aMultA = a * A;

    num[0] = 1 + aMultA;
    num[1] = -2.f * cosf(w0);
    num[2] = 1 - aMultA;

    den[0] = 1 + aDivA;
    den[1] = num[1];
    den[2] = 1 - aDivA;
}

void highpass(float f0, float Q, float *num, float *den) {
  float w0 = 2 * PI * (f0 * fs_1);
  float a = sinf(w0) / (2 * Q);

  num[0] = (1 + cosf(w0)) * 0.5f;
  num[1] = -(1 + cosf(w0));
  num[2] = num[0];
  den[0] = 1 + a;
  den[1] = -2 * cosf(w0);
  den[2] = 1 - a;
}

void lowpass(float f0, float Q, float *num, float *den) {
  float w0 = 2 * PI * (f0 * fs_1);
  float a = sinf(w0) / (2 * Q);

  num[0] = (1 - cosf(w0)) * 0.5f;
  num[1] = 1 - cosf(w0);
  num[2] = num[0];
  den[0] = 1 + a;
  den[1] = -2 * cosf(w0);
  den[2] = 1 - a;
}

void calcLowCutFilterCoeff(void) 
{
  float fc = knobLowCutOld;
  highpass(fc, 0.707f, numHP, denHP);
}

void calcHiCutFilterCoeff(void) 
{
  float fc = knobHiCutOld;
  lowpass(fc, 0.707f, numLP, denLP);
}

static void MicPhoneIIR_Filter(float *inOutData, const float num[CABINET_IR_MIC_FILTER_STAGES][3], const float den[CABINET_IR_MIC_FILTER_STAGES][2])
{
    uint32_t stage;
    uint32_t next_stage;
    uint32_t sample_index;
    for (sample_index = 0; sample_index < CABINET_IR_FRAME_SAMPLES; sample_index++)
    {
        xMicPhone[0][0] = inOutData[sample_index];
        for (stage = 0; stage < CABINET_IR_MIC_FILTER_STAGES; stage++)
        {
            secondOrderFilter((float *)&num[stage][0], (float *)&den[stage][0], &xMicPhone[stage][0], &yMicPhone[stage][0]);
            next_stage = stage + 1;
            xMicPhone[next_stage][0] = yMicPhone[stage][0];
        }
        inOutData[sample_index] = yMicPhone[CABINET_IR_MIC_FILTER_STAGES - 1][0];
    }
}

static void MicPhoneTypeSelect(float *inOutData, __IO uint16_t *knob)
{
    switch (knob[0])
    {
    case 1:
        MicPhoneIIR_Filter(inOutData, numMicro_DynDy57, denMicro_DynDy57);
        break;
    case 2:
        MicPhoneIIR_Filter(inOutData, numMicro_DynDy58, denMicro_DynDy58);
        break;
    case 3:
        MicPhoneIIR_Filter(inOutData, numMicro_DynDy421, denMicro_DynDy421);
        break;
    case 4:
        MicPhoneIIR_Filter(inOutData, numMicro_DynRe16, denMicro_DynRe16);
        break;
    case 5:
        MicPhoneIIR_Filter(inOutData, numMicro_DynD112, denMicro_DynD112);
        break;
    case 6:
        MicPhoneIIR_Filter(inOutData, numMicro_DynE609, denMicro_DynE609);
        break;
    case 7:
        MicPhoneIIR_Filter(inOutData, numMicro_DynE609, denMicro_DynE609);
        break;
    case 8:
        MicPhoneIIR_Filter(inOutData, numMicro_Cond87A, denMicro_Cond87A);
        break;
    case 9:
        MicPhoneIIR_Filter(inOutData, numMicro_CondU87, denMicro_CondU87);
        break;
    case 10:
        MicPhoneIIR_Filter(inOutData, numMicro_RibR121, denMicro_RibR121);
        break;
    case 11:
        MicPhoneIIR_Filter(inOutData, numMicro_Cond67, denMicro_Cond67);
        break;
    case 12:
        MicPhoneIIR_Filter(inOutData, numMicro_Invert, denMicro_Invert);
        break;
    default:
        break;
    }
}

void AllFiterInit(__IO uint16_t *knob, int flag)
{
    static float gainBass;
    static float gainBassOld;

    static float gainMiddle;
    static float gainMiddleOld;

    static float gainTreble;
    static float gainTrebleOld;

    gainBass = (float)12.f * knob[2] / 255.f;
    if ((gainBass != gainBassOld) || flag)
    {
        calcPeakFilterCoeff(gainBass, 80.f, numBass, denBass);

        gainBassOld = gainBass;
    }

    gainMiddle = (float)(-8.f * knob[4] / 255.f);
    if (gainMiddle != gainMiddleOld || flag)
    {
        calcPeakFilterCoeff(gainMiddle, 500.f, numMiddle, denMiddle);

        gainMiddleOld = gainMiddle;
    }

    gainTreble = (float)12.f * knob[3] / 255.f;
    if (gainTreble != gainTrebleOld || flag)
    {
        calcPeakFilterCoeff(gainTreble, 2000.f, numTreble, denTreble);

        gainTrebleOld = gainTreble;
    }

    calcLowCutFilterCoeff();
    calcHiCutFilterCoeff();
}

void XYZ_Filter(float *inOutData, __IO uint16_t *knob)
{
    if (knob[0] != 0)
    {
        for (uint16_t cnt = 0; cnt < CABINET_IR_FRAME_SAMPLES; cnt++)
        {
            xBass[0] = inOutData[cnt];
            SecondOrderFilterVA(numBass, denBass, xBass, yBass);
            inOutData[cnt] = yBass[0];

            xMiddle[0] = inOutData[cnt];
            SecondOrderFilterVA(numMiddle, denMiddle, xMiddle, yMiddle);
            inOutData[cnt] = yMiddle[0];

            xTreble[0] = inOutData[cnt];
            SecondOrderFilterVA(numTreble, denTreble, xTreble, yTreble);
            inOutData[cnt] = yTreble[0] * (1.f - (knob[4] / 2550.f));
        }
    }
}

static float Limit(float x, float Line)
{
    if (x < -Line)
    {
        x = -Line;
    }
    else if (x > Line)
    {
        x = Line;
    }
    return x;
}

void complex_mul_and_add(float *tmpConv, float *tmpRef)
{
  memset(tmp_mul_add, 0, sizeof(float) * CABINET_IR_FFT_BUFFER_FLOATS);
#if CAB_PATCH_COMPLEX_COUNT
	/* PATCH 1: each buffer holds CABINET_IR_FFT_BUFFER_FLOATS (256) floats,
	 * i.e. 256 / 2 = 128 complex samples. */
	arm_cmplx_mult_cmplx_f32(tmpConv, tmpRef, tmp_mul_add, CABINET_IR_FFT_BUFFER_FLOATS / 2);
#else
	arm_cmplx_mult_cmplx_f32(tmpConv, tmpRef, tmp_mul_add, CABINET_IR_FFT_BUFFER_FLOATS);
#endif
	for (int j = 0; j < CABINET_IR_FFT_BUFFER_FLOATS; j++)
			tmp_add_store[j] += tmp_mul_add[j];
}

void LoadIR_File(__IO uint16_t *knob)
{
    knobLowCutOld = knob[5];
    knobHiCutOld = knob[6];

    knobGainOld = knob[1]*d255;

    memset(MIC_output, 0, sizeof(MIC_output));
    memset(xMicPhone, 0, sizeof(xMicPhone));
    memset(yMicPhone, 0, sizeof(yMicPhone));
    memset(xBass, 0, sizeof(xBass));
    memset(yBass, 0, sizeof(yBass));
    memset(xMiddle, 0, sizeof(xMiddle));
    memset(yMiddle, 0, sizeof(yMiddle));
    memset(xTreble, 0, sizeof(xTreble));
    memset(yTreble, 0, sizeof(yTreble));

    memset(ir_fft, 0, sizeof(float) * CABINET_IR_PARTITION_COUNT * CABINET_IR_FFT_BUFFER_FLOATS);
	memset(convolution_add_array, 0, sizeof(float) * CABINET_IR_PARTITION_COUNT * CABINET_IR_FFT_BUFFER_FLOATS);
	memset(ref_old, 0, sizeof(float) * CABINET_IR_FRAME_SAMPLES);
	memset(tmp_store, 0, sizeof(float) * CABINET_IR_FFT_BUFFER_FLOATS);
	memset(tmp_add_store, 0, sizeof(float) * CABINET_IR_FFT_BUFFER_FLOATS);

	for (int i = 0; i < CABINET_IR_PARTITION_COUNT; i++)
	{
		memset(tmp_ir_store, 0, sizeof(float) * CABINET_IR_FFT_BUFFER_FLOATS);
		for (int j = 0; j < CABINET_IR_FRAME_SAMPLES; j++)
   	{
			tmp_ir_store[2*j] = IR_wav_data[i*CABINET_IR_FRAME_SAMPLES+j]* CABINET_IR_Q23_SCALE;
		}
		arm_cfft_f32(&arm_cfft_sR_f32_len128, tmp_ir_store, 0, 1);
		for (int j = 0; j < CABINET_IR_FFT_BUFFER_FLOATS; j++)
			ir_fft[i][j] = tmp_ir_store[j]; 	
	}

  AllFiterInit(knob, 1);
}

void IR_CAB_IR_init(__IO uint16_t *knob, uint16_t *tapTempo)
{
    LoadIR_File(knob);
}

void IR_CAB_IR_process(float *data, 
	uint16_t frameSize, 
__IO uint16_t *knob, 
uchar *bypassType, 
uchar *moduleSwitch, 
uint16_t *tapTempo, 
uint16_t *extParam)
{
	knobGain = knob[1]*d255;
	float gain_smoothing_factor = 2.2676e-04;
    float gain_delta = (knobGain - knobGainOld) * gain_smoothing_factor;
    knobGainOld += gain_delta;
    knobGainOld = knobRotateDelta(knobGainOld, knobGain, 0.002f);

    if (*moduleSwitch)
    {
        knobLowCut = knob[5];
        knobHiCut = knob[6];

        for (int i = 0; i < frameSize; i += 2)
        {
        		tmp_value = data[i];
        		ref_frame[i/2 + CABINET_IR_FRAME_SAMPLES] = tmp_value;
        		ref_frame[i/2] = ref_old[i/2];
        		ref_old[i/2] = tmp_value;
        }

        memset(tmp_store,0,sizeof(float)*CABINET_IR_FFT_BUFFER_FLOATS);
        arm_rfft_fast_instance_f32 real_fft;
        arm_rfft_fast_init_f32(&real_fft, CABINET_IR_FFT_POINTS);
        arm_rfft_fast_f32(&real_fft, ref_frame, tmp_store, 0);

        tmp_store[2 * CABINET_IR_FRAME_SAMPLES] = tmp_store[1];
        tmp_store[1] = 0;
        tmp_store[2 * CABINET_IR_FRAME_SAMPLES + 1] = 0;
        for (int i = CABINET_IR_FFT_POINTS + 2; i < CABINET_IR_FFT_BUFFER_FLOATS; i++)
        {
        	if (!(i % 2))
        		tmp_store[i] = tmp_store[CABINET_IR_FFT_BUFFER_FLOATS - i];
        	else
        		tmp_store[i] = -tmp_store[CABINET_IR_FFT_BUFFER_FLOATS - i + 2];
        }

        memset(tmp_add_store, 0, sizeof(float) * CABINET_IR_FFT_BUFFER_FLOATS);
        for (int i = CABINET_IR_PARTITION_COUNT - 2; i >= 0; i--)
        {
        		memcpy(convolution_add_array[i + 1], convolution_add_array[i], sizeof(float) * CABINET_IR_FFT_BUFFER_FLOATS);
        		complex_mul_and_add(convolution_add_array[i + 1], ir_fft[i + 1]);
        }
        memcpy(convolution_add_array[0], tmp_store, sizeof(float) * CABINET_IR_FFT_BUFFER_FLOATS);
        complex_mul_and_add(convolution_add_array[0], ir_fft[0]);

        arm_cfft_f32(&arm_cfft_sR_f32_len128, tmp_add_store, 1, 1);

        for (size_t i = 0; i < CABINET_IR_FRAME_SAMPLES; i++)
        {
        	MIC_output[i] = tmp_add_store[CABINET_IR_FFT_POINTS+i*2];
        }

        MicPhoneTypeSelect(MIC_output, knob);

        AllFiterInit(knob, 0);

        XYZ_Filter(MIC_output, knob);

        for (size_t i = 0; i < CABINET_IR_FRAME_SAMPLES; i++)
        {
        	float limited_sample = Limit(MIC_output[i]*knobGainOld*0.27f, 2.7549f);

            if (knobLowCutOld != knobLowCut) 
            {
                knobLowCutOld = knobLowCut;
                calcLowCutFilterCoeff();
            }
            if (knobHiCutOld != knobHiCut) 
            {
                knobHiCutOld = knobHiCut;
                calcHiCutFilterCoeff();
            }

            if(knobHiCutOld > 20000)
                yLP[0] = limited_sample;
            else
            {
                xLP[0] = limited_sample;
                SecondOrderFilterVA(numLP, denLP, xLP, yLP);
            }
            if(knobLowCutOld < 20)
                yHP[0] = yLP[0];
            else
            {
                xHP[0] = yLP[0];
                SecondOrderFilterVA(numHP, denHP, xHP, yHP);
            }
            data[2*i + 1] = data[2*i] = yHP[0];
        }
    }
    else
    {
#if CAB_PATCH_DISABLE_BOUNDS
        /* PATCH 2: frameSize counts scalars, so write each scalar once. */
        for (size_t i = 0; i < frameSize; i++)
        {
            data[i] = data[i];
        }
#else
        for (size_t i = 0; i < frameSize; i++ )
        {
            data[2*i] = data[2*i];
            data[2*i + 1] = data[2*i + 1];
        }
#endif
    }
}
