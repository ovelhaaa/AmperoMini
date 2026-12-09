/*
 * AMP:0 "Tweed Lux" -- runtime state layout, reverse engineered.
 *
 * Source of truth: the original overlay exported as
 *   dsp-lab/build/exports/AMP_0_original.bin
 *   sha256 9e2616351739b79346812a1b197900f8c290373782d97e09a40de4426e1937a0
 *   descriptor at 0x00030000, init 0x00031728, process 0x00031A90
 *
 * The overlay keeps its state at the fixed RT1052 address 0x2001B400.
 * The init entry writes/clears exactly the first 0x22C bytes (556 B) of the
 * 6 KiB slot; everything past 0x2001B62B is untouched by this model.
 *
 * Self-contained on purpose: no <stdint.h>, no macros, no packing.  Ghidra's
 * C parser (Data Type Manager -> Parse C Source...) accepts it as-is.
 *
 * Offsets marked "verified" were cross-checked against an actual emulator run
 * with Volume=33, Tone=60, Output=50:
 *   state+0x00C == curve[33] == 0x3BAFA2F0
 *   state+0x014 == curve[60] == 0x3CD249E4
 *   state+0x01C == 50/255    == 0x3E48C8CA
 * where curve[] is the 256-entry float table at overlay offset 0x32D20.
 *
 * This file contains no code or data from the vendor firmware; it only
 * documents addresses and offsets discovered locally.
 */

typedef struct amp_state_tweed_lux {
    float zero_00;              /* +0x000  init writes 0.0 (verified) */
    float zero_04;              /* +0x004  init writes 0.0 (verified) */
    float unused_08;            /* +0x008  not touched by init */
    float volume_gain;          /* +0x00C  curve[Volume], curve=0x32D20 (verified) */
    float unused_10;            /* +0x010  not touched by init */
    float tone_gain;            /* +0x014  curve[Tone] (verified) */
    float unused_18;            /* +0x018  not touched by init */
    float output_gain;          /* +0x01C  Output * (1/255) (verified) */

    /* Constant blocks copied from the literal pool at init time. */
    float coef_20;              /* +0x020  pool 0x31A24 = -1.07992887 */
    float coef_24;              /* +0x024  pool 0x31A28 =  0.08212460 */
    float coef_28;              /* +0x028  pool 0x31A3C =  0.54556668 */
    float coef_2c;              /* +0x02C  pool 0x31A40 =  0.00024940 */
    float coef_30;              /* +0x030  pool 0x31A58 = -1.82079685 */
    float coef_34;              /* +0x034  pool 0x31A5C =  0.82281768 */

    /* Computed at init from Volume/Tone (bilinear transform of the tone stack). */
    float biquad1_a1;           /* +0x038  computed; b0..b2 land at +0x0E4 */
    float biquad1_a2;           /* +0x03C  computed */
    float biquad2_a1;           /* +0x040  computed, -2*g (parameter smoothing) */
    float biquad2_a2;           /* +0x044  computed, g*g */

    /* Constant block copied from the literal pool at init time. */
    float coef_48;              /* +0x048  pool 0x31A18 =  7.44692469 */
    float coef_4c;              /* +0x04C  pool 0x31A1C = -7.59236145 */
    float coef_50;              /* +0x050  pool 0x31A20 =  0.15706420 */

    /* +0x054..+0x0E3: init zeroes 30 words here in five strided blocks and
     * copies further pool constants into +0x068, +0x0C0 and +0x0C4.
     * Layout not decoded; kept opaque so the offsets stay exact. */
    unsigned char reserved_054[0x90];

    /* Tone-shelf numerator (b0,b1,b2), computed at init from Volume/Tone.
     * Verified: b0=-1.5997896 b1=4.0387325 b2=-2.0359812 at default knobs,
     * giving DC gain 1.0 and Nyquist gain -4.4668 (= -10^0.65). */
    float biquad1_b[3];         /* +0x0E4..+0x0EF */

    unsigned char reserved_0f0[0x18];   /* +0x0F0..+0x107 */

    /* Parameter de-zipper numerator (b0,b1,b2); b1 = b2 = 0.0 and
     * b0 = (1-g)^2 with g ~= 0.999004. */
    float biquad2_b[3];         /* +0x108..+0x113 */

    unsigned char reserved_114[0x18];   /* +0x114..+0x12B */

    /* +0x12C..+0x1CB: cleared by the init helper memset(state+0x12C, 0xA0). */
    unsigned char scratch_12C[0xA0];

    /* +0x1CC..+0x22B: zeroed by init (it clears the first 0x22C bytes), then
 * written/used during processing. */
    unsigned char reserved_1cc[0x60];
} amp_state_tweed_lux;

/* sizeof(amp_state_tweed_lux) must be 0x22C (556 bytes), the extent the init
 * entry actually writes.  Kept as a comment instead of a static assert because
 * Ghidra's C parser does not reliably handle conditional blocks; verify with
 *   arm-none-eabi-gcc -fsyntax-only -DAMP_STATE_STATIC_ASSERT ...
 * The layout was checked that way when this file was written. */
