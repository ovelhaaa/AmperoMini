# CAB host lab (experimental)

Host-only reference harness for the cabinet-IR effect in
`Components/Effects/cabinet_ir.c`. The vendor source and the vendor CMSIS
archive are read from the checkout and are never modified or copied into this
directory. Nothing here is firmware, and nothing here is validated on hardware
or claimed equivalent to the commercial Hotone cabinet.

## Contents

- `cabinet_ir_host.c` — generated copy of the original algorithm.
- `cab_host.h` — host platform shims, CMSIS-subset declarations, guard types.
- `cab_guards.h` — guarded buffer names used by the generated copy.
- `host_support.c` — `__IO`/`uchar`/`PI`/`d255` shims, the exact math of
  `SecondOrderFilterVA`, `secondOrderFilter` and `knobRotateDelta` copied from
  `MainDSP/Audio/global.h`, guarded buffer instances, canary registry.
- `cmsis_reference.c` — portable CMSIS subset: 128-point complex FFT,
  128-point real FFT with CMSIS packing, complex multiply.
- `cab_harness.c` — ctypes API: knobs, Q23 IR, init/process, guard checks.
- `cab_bounds_probe.c` — guard-page probe for the disabled branch.
- `portable_cab.c` / `portable_cab.h` — independent experimental reference.
- `build/` — generated objects and DLLs (git-ignored, never published).

## Generated copy and documented diffs

`dsp-lab/tools/cab_generate.py` reads
`Components/Effects/cabinet_ir.c` (SHA-256
`c9f19c5b88fe5c2f8cba8668312d2f24b27be65e0a5b5b57380a7e20140db9ff`), checks
that every substitution occurs exactly once, and writes
`cabinet_ir_host.c`. The original file is opened read-only and its hash is
recorded in the copy banner. The copy keeps the vendor file's CRLF line
endings; all algorithm text is copied unchanged except:

1. vendor includes replaced by `cab_host.h` (host shims);
2. the file-scope writable buffers are replaced by guarded instances
   (`cab_guards.h` + `host_support.c`), because the bounds tests need a canary
   before and after each buffer; scalar state is untouched;
3. the two corrections below, each behind its own macro.

Patch 1 — complex-sample count:

```c
/* before (original behaviour) */
arm_cmplx_mult_cmplx_f32(tmpConv, tmpRef, tmp_mul_add, CABINET_IR_FFT_BUFFER_FLOATS); /* 256 */

/* after (CAB_PATCH_COMPLEX_COUNT=1) */
arm_cmplx_mult_cmplx_f32(tmpConv, tmpRef, tmp_mul_add, CABINET_IR_FFT_BUFFER_FLOATS / 2); /* 128 */
```

Each buffer is 256 floats = 128 complex samples. Passing 256 makes the
function read and write 512 floats per buffer; the output buffer `tmp_mul_add`
is only 256 floats.

Patch 2 — disabled branch:

```c
/* before (original behaviour) */
for (size_t i = 0; i < frameSize; i++) {
    data[2*i] = data[2*i];
    data[2*i + 1] = data[2*i + 1];
}

/* after (CAB_PATCH_DISABLE_BOUNDS=1) */
for (size_t i = 0; i < frameSize; i++) {
    data[i] = data[i];
}
```

`frameSize` counts scalars (128 per call), so the original loop indexes up to
255. The corrected loop touches exactly `frameSize` scalars. `data[i] = data[i]`
is retained as the no-op form so the path still compiles as a memory access.

## Build variants

| DLL | complex count | disabled bounds | behaviour |
|---|---|---|---|
| `cab_p00.dll` | original | original | full original behaviour |
| `cab_p10.dll` | patch 1 | original | complex multiply fixed |
| `cab_p01.dll` | original | patch 2 | disabled branch fixed |
| `cab_p11.dll` | patch 1 | patch 2 | both fixed |

The algorithm copy is compiled with `-O0` because gcc removes the
self-assignment loop as a dead store at every optimisation level above `-O0`;
the harness must execute what the source says. The FFT, shims and harness are
compiled with `-O2`. `-ffp-contract=off -fno-fast-math` are used for every
translation unit.

## CMSIS reference and bit-exactness

`cmsis_reference.c` implements the subset called by the CAB code in portable C:
an iterative radix-2 128-point complex FFT (inverse scaled by 1/N, matching the
disassembled vendor behaviour), a 128-point real FFT using CMSIS's packed
output (`out[0]=DC`, `out[1]=Nyquist`, then interleaved bins 1..63), and the
complex multiply. It is **not** the vendor object and is not assumed
bit-identical:

- the vendor object uses ARM Compiler code and CMSIS's radix-8/4/2 structure
  with precomputed twiddle tables; the reference uses runtime cos/sin twiddles
  and a different butterfly order;
- measured forward-FFT error against a float64 numpy reference is
  `3.8e-06` max absolute on unit-scale inputs, round trip `4.9e-07`;
- the end-to-end convolution result is what is validated, against direct
  float64 convolution.

`dsp-lab/tools/cab_cmsis_probe.py` extracts the vendor
`arm_cmplx_mult_cmplx_f32` member by parsing the `!<arch>` container in Python
(no `ar` command), loads the member in Unicorn and compares it with
`arm_cmplx_mult_cmplx_f32` from `cab_p11.dll`. On deterministic grid, normal
and wide-magnitude vectors (128 complex samples) the result was bit-exact
(bit-exact fraction 1.0, max ULP 0). With the original count of 256 the probe
reproduces the first access outside the three 256-float buffers: a 4-byte read
at `0x21000400` (`arm_cmplx_mult_cmplx_f32.o`, member SHA-256
`84f5f398...e1ef376`).

## Measured results

From `dsp-lab/reports/m015_cab.json` (Windows x86-64, gcc 14.2.0):

- Bounds: all 32 writable file-scope buffers carry a 32-word canary before and
  after the data. With the complex patch off, `tmp_mul_add`'s trailing canary
  is the only one damaged (128 bytes); with the patch on, no canary is
  damaged. The disabled branch is invisible to value canaries because it
  stores the value it just read, so `cab_bounds_p00.exe` / `cab_bounds_p10.exe`
  place the 128-scalar block against a `PAGE_NOACCESS` page and exit 42 on the
  first access beyond it; `cab_bounds_p01.exe` / `cab_bounds_p11.exe` exit 0.
- Convolution (neutral knobs, gain 0.27 and limiter remain): synthetic IR and
  deterministic signals, max absolute error `4.3e-09`; 60 factory IRs from
  `Tools/Bin/SysWavIR.bin`, max absolute error `1.4e-08`, mean RMSE
  `1.2e-09`, all finite, all left/right identical.
- Latency: measured impulse peak index equals the IR tap index for taps
  0, 1, 63, 64, 65, 1000 and 1023. The function itself adds **0 samples** of
  block latency; the 64-sample offset sometimes attributed to the effect must
  come from the surrounding audio path, which is not modeled here.
- Q23: one Q23 LSB (2^-23) with gain 1 gives `3.2186509e-08`; expected
  `3.2186508e-08`; relative error `4.0e-08`.
- Portable CAB: `43284` state bytes, max absolute convolution error `1.5e-08`
  against float64 direct convolution, impulse peak at index 0, L/R identical,
  canaries around the caller-provided state intact.

## Build and test

Run from the checkout root:

```sh
python -B dsp-lab/tools/cab_generate.py
python -B dsp-lab/tools/cab_build.py
python -B -m unittest discover -s dsp-lab/tests -p test_cab.py -v
python -B dsp-lab/tools/cab_cmsis_probe.py
python -B dsp-lab/tools/cab_report.py
```

The tests skip cleanly when `gcc` is missing. The Unicorn probe additionally
requires `unicorn` and `pyelftools` and is skipped when they are unavailable.

## Portable CAB

`portable_cab.c` is an independent 1024-tap / 64-frame / 128-point partitioned
convolution, not a substitute for the vendor path. Its API is declared in
`portable_cab.h`; the caller supplies all memory and the state is a singleton.
An IR set with `portable_cab_set_ir` is applied at the next block boundary;
there is no crossfade and no Hotone gain, microphone, tone or limiter stage.
`portable_cab_process` requires a multiple of 64 frames and duplicates the
left input to both outputs.

## Limitations

- Host build only; no hardware validation and no equivalence claim.
- The reference FFT is not bit-identical to the vendor CMSIS object; only the
  complex multiply was compared bit-for-bit under Unicorn.
- The generated copy is compiled at `-O0`; firmware timing and instruction
  selection are not reproduced.
- The fixed 0.27 gain and the 2.7549 limiter remain in the isolated
  convolution path; test amplitudes are kept below the limiter.
- The `-O0` build also means the "disabled branch is a no-op" result is a
  source-level statement about this copy, not a measurement of the shipped
  firmware image.
