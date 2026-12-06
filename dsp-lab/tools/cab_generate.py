"""Generate the host-build copy of Components/Effects/cabinet_ir.c.

The vendor source is never modified.  This script reads it, checks that every
substitution matches exactly once, applies the documented harness changes and
the two selectable corrections, and writes dsp-lab/cab/cabinet_ir_host.c.

Only three kinds of changes are made to the algorithm text:

1. host includes and the patch macro defaults (build plumbing);
2. the file-scope buffers are replaced by guarded instances (test harness);
3. the two documented corrections, each behind its own CAB_PATCH_* macro.

Everything else is copied byte-for-byte from the vendor source.  See
dsp-lab/cab/README.md for the before/after of each patch.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "Components/Effects/cabinet_ir.c"
OUTPUT = ROOT / "dsp-lab/cab/cabinet_ir_host.c"

BANNER = """/*
 * GENERATED FILE - do not edit by hand.
 *
 * Copy of Components/Effects/cabinet_ir.c for the host harness.
 * Source SHA-256: {source_sha256}
 * Generator: python -B dsp-lab/tools/cab_generate.py
 *
 * The vendor source is untouched.  The exact list of harness substitutions
 * and the two selectable corrections are documented in
 * dsp-lab/cab/README.md and in the generator script.
 *
 * This file is an experimental host build, not the firmware and not the
 * commercial implementation.
 */
"""

PATCH_DEFAULTS = """
/* ---- host harness: selectable corrections (see cab/README.md) ---- */
#ifndef CAB_PATCH_COMPLEX_COUNT
#  define CAB_PATCH_COMPLEX_COUNT 0
#endif
#ifndef CAB_PATCH_DISABLE_BOUNDS
#  define CAB_PATCH_DISABLE_BOUNDS 0
#endif
"""

COMPLEX_BEFORE = "\tarm_cmplx_mult_cmplx_f32(tmpConv, tmpRef, tmp_mul_add, CABINET_IR_FFT_BUFFER_FLOATS);"
COMPLEX_AFTER = """#if CAB_PATCH_COMPLEX_COUNT
	/* PATCH 1: each buffer holds CABINET_IR_FFT_BUFFER_FLOATS (256) floats,
	 * i.e. 256 / 2 = 128 complex samples. */
	arm_cmplx_mult_cmplx_f32(tmpConv, tmpRef, tmp_mul_add, CABINET_IR_FFT_BUFFER_FLOATS / 2);
#else
	arm_cmplx_mult_cmplx_f32(tmpConv, tmpRef, tmp_mul_add, CABINET_IR_FFT_BUFFER_FLOATS);
#endif"""

DISABLE_BEFORE = """    else
    {
        for (size_t i = 0; i < frameSize; i++ )
        {
            data[2*i] = data[2*i];
            data[2*i + 1] = data[2*i + 1];
        }
    }"""

DISABLE_AFTER = """    else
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
    }"""

BUFFER_DECLARATIONS = [
    "float convolution_add_array[CABINET_IR_PARTITION_COUNT][CABINET_IR_FFT_BUFFER_FLOATS];\n",
    "float ir_fft[CABINET_IR_PARTITION_COUNT][CABINET_IR_FFT_BUFFER_FLOATS];\n",
    "float tmp_store[CABINET_IR_FFT_BUFFER_FLOATS];\n",
    "float tmp_mul_add[CABINET_IR_FFT_BUFFER_FLOATS];\n",
    "float tmp_ir_store[CABINET_IR_FFT_BUFFER_FLOATS];\n",
    "float tmp_add_store[CABINET_IR_FFT_BUFFER_FLOATS];\n",
    "float ref_old[CABINET_IR_FRAME_SAMPLES];\n",
    "float ref_frame[CABINET_IR_FFT_BUFFER_FLOATS];\n",
    "extern int32_t IR_wav_data[1024];\n",
    "extern void init_timer1(void);\n",
    "static float MIC_output[CABINET_IR_FRAME_SAMPLES];\n",
    "static float xMicPhone[CABINET_IR_MIC_FILTER_STAGES + 1][3];\n",
    "static float yMicPhone[CABINET_IR_MIC_FILTER_STAGES][3];\n",
]

FILTER_DECLARATIONS = (
    "static float numBass[3];\n",
    "static float denBass[3];\n",
    "static float xBass[3];\n",
    "static float yBass[3];\n",
    "static float numMiddle[3];\n",
    "static float denMiddle[3];\n",
    "static float xMiddle[3];\n",
    "static float yMiddle[3];\n",
    "static float numTreble[3];\n",
    "static float denTreble[3];\n",
    "static float xTreble[3];\n",
    "static float yTreble[3];\n",
    "static  float numLP[3], denLP[3], xLP[3], yLP[3];\n",
    "static  float numHP[3], denHP[3], xHP[3], yHP[3];\n",
)

GUARD_INCLUDE = (
    "const float fs_1 = 2.267573696e-5f;\n"
    "\n"
    "/* Host harness: the file-scope buffers above became guarded instances in\n"
    " * host_support.c; these macros map the original names onto their data. */\n"
    '#include "cab_guards.h"\n'
)


def _replace_once(text: str, old: str, new: str, label: str) -> str:
    count = text.count(old)
    if count != 1:
        raise ValueError(f"{label}: expected exactly one match, found {count}")
    return text.replace(old, new, 1)


def generate(write: bool = True) -> dict:
    raw = SOURCE.read_bytes()
    source_sha = hashlib.sha256(raw).hexdigest()
    # The vendor source uses CRLF.  Work in LF for the substitutions and write
    # the copy back with CRLF so the diff contains only the documented changes.
    text = raw.decode("utf-8").replace("\r\n", "\n")

    text = _replace_once(
        text,
        '#include "cabinet_ir.h"',
        '#include "cab_host.h" /* host shim (generated): replaces vendor headers */',
        "cabinet_ir.h include",
    )
    text = _replace_once(
        text,
        '#include "global.h"',
        "/* global.h replaced by cab_host.h (host shim) */",
        "global.h include",
    )

    # Patch macro defaults, inserted after the include block.
    marker = '#include "cab_host.h" /* host shim (generated): replaces vendor headers */\n'
    text = _replace_once(text, marker, marker + PATCH_DEFAULTS, "patch defaults")

    for declaration in BUFFER_DECLARATIONS:
        text = _replace_once(text, declaration, "", f"buffer declaration {declaration.strip()}")
    for declaration in FILTER_DECLARATIONS:
        text = _replace_once(text, declaration, "", f"filter declaration {declaration.strip()}")

    # Insert the guarded-name include where the declarations used to be.
    anchor = "const float fs_1 = 2.267573696e-5f;\n"
    text = _replace_once(text, anchor, GUARD_INCLUDE, "guard include anchor")

    text = _replace_once(text, COMPLEX_BEFORE, COMPLEX_AFTER, "complex-count patch")
    text = _replace_once(text, DISABLE_BEFORE, DISABLE_AFTER, "disabled-branch patch")

    generated = BANNER.format(source_sha256=source_sha) + text
    output_bytes = generated.replace("\n", "\r\n").encode("utf-8")
    if write:
        OUTPUT.write_bytes(output_bytes)

    return {
        "source": str(SOURCE.relative_to(ROOT)).replace("\\", "/"),
        "output": str(OUTPUT.relative_to(ROOT)).replace("\\", "/"),
        "source_sha256": source_sha,
        "output_sha256": hashlib.sha256(output_bytes).hexdigest(),
        "source_lines": len(text.splitlines()),
        "substitutions": [
            "vendor includes replaced by cab_host.h",
            "file-scope buffers replaced by guarded instances (cab_guards.h)",
            "IR_wav_data becomes a guarded host array",
            "CAB_PATCH_COMPLEX_COUNT correction behind #if",
            "CAB_PATCH_DISABLE_BOUNDS correction behind #if",
        ],
    }


def main() -> int:
    info = generate()
    print(json.dumps(info, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
