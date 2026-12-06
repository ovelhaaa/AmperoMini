/*
 * Guarded replacements for the file-scope buffers of the algorithm copy.
 *
 * Included by the generated cabinet_ir_host.c exactly where the original
 * source declared its buffers.  Each preprocessor name below expands to the
 * `.data` member of a guard struct defined in host_support.c, so the
 * algorithm source itself is unchanged apart from the macro expansion.
 *
 * The canary/slack layout is documented in cab_host.h and checked with
 * _Static_assert in host_support.c.
 */
#ifndef CAB_GUARDS_H
#define CAB_GUARDS_H

#include "cab_host.h"

#define CAB_DECL(name, type) extern type cab_g_##name
CAB_DECL(convolution_add_array, cab_guard_f32_16x256);
CAB_DECL(ir_fft, cab_guard_f32_16x256);
CAB_DECL(tmp_store, cab_guard_f32_256);
CAB_DECL(tmp_mul_add, cab_guard_f32_256);
CAB_DECL(tmp_ir_store, cab_guard_f32_256);
CAB_DECL(tmp_add_store, cab_guard_f32_256);
CAB_DECL(ref_old, cab_guard_f32_64);
CAB_DECL(ref_frame, cab_guard_f32_256);
CAB_DECL(MIC_output, cab_guard_f32_64);
CAB_DECL(xMicPhone, cab_guard_f32_5x3);
CAB_DECL(yMicPhone, cab_guard_f32_4x3);
CAB_DECL(numBass, cab_guard_f32_3);
CAB_DECL(denBass, cab_guard_f32_3);
CAB_DECL(xBass, cab_guard_f32_3);
CAB_DECL(yBass, cab_guard_f32_3);
CAB_DECL(numMiddle, cab_guard_f32_3);
CAB_DECL(denMiddle, cab_guard_f32_3);
CAB_DECL(xMiddle, cab_guard_f32_3);
CAB_DECL(yMiddle, cab_guard_f32_3);
CAB_DECL(numTreble, cab_guard_f32_3);
CAB_DECL(denTreble, cab_guard_f32_3);
CAB_DECL(xTreble, cab_guard_f32_3);
CAB_DECL(yTreble, cab_guard_f32_3);
CAB_DECL(numLP, cab_guard_f32_3);
CAB_DECL(denLP, cab_guard_f32_3);
CAB_DECL(xLP, cab_guard_f32_3);
CAB_DECL(yLP, cab_guard_f32_3);
CAB_DECL(numHP, cab_guard_f32_3);
CAB_DECL(denHP, cab_guard_f32_3);
CAB_DECL(xHP, cab_guard_f32_3);
CAB_DECL(yHP, cab_guard_f32_3);
CAB_DECL(ir_wav_data, cab_guard_i32_1024);
#undef CAB_DECL

#define convolution_add_array (cab_g_convolution_add_array.data)
#define ir_fft                (cab_g_ir_fft.data)
#define tmp_store             (cab_g_tmp_store.data)
#define tmp_mul_add           (cab_g_tmp_mul_add.data)
#define tmp_ir_store          (cab_g_tmp_ir_store.data)
#define tmp_add_store         (cab_g_tmp_add_store.data)
#define ref_old               (cab_g_ref_old.data)
#define ref_frame             (cab_g_ref_frame.data)
#define MIC_output            (cab_g_MIC_output.data)
#define xMicPhone             (cab_g_xMicPhone.data)
#define yMicPhone             (cab_g_yMicPhone.data)
#define numBass               (cab_g_numBass.data)
#define denBass               (cab_g_denBass.data)
#define xBass                 (cab_g_xBass.data)
#define yBass                 (cab_g_yBass.data)
#define numMiddle             (cab_g_numMiddle.data)
#define denMiddle             (cab_g_denMiddle.data)
#define xMiddle               (cab_g_xMiddle.data)
#define yMiddle               (cab_g_yMiddle.data)
#define numTreble             (cab_g_numTreble.data)
#define denTreble             (cab_g_denTreble.data)
#define xTreble               (cab_g_xTreble.data)
#define yTreble               (cab_g_yTreble.data)
#define numLP                 (cab_g_numLP.data)
#define denLP                 (cab_g_denLP.data)
#define xLP                   (cab_g_xLP.data)
#define yLP                   (cab_g_yLP.data)
#define numHP                 (cab_g_numHP.data)
#define denHP                 (cab_g_denHP.data)
#define xHP                   (cab_g_xHP.data)
#define yHP                   (cab_g_yHP.data)
#define IR_wav_data           (cab_g_ir_wav_data.data)

#endif /* CAB_GUARDS_H */
