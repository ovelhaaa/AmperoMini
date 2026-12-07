#!/usr/bin/env python3
"""Build and run the host direct-FIR vs partitioned-convolution benchmark.

The result is a host x86 indicator and an algorithmic comparison.  It is not a
Cortex-M7 cycle measurement.  The CMSIS-DSP archive in the SDK contains
arm_fir_f32.o for Cortex-M7; integrating it is deferred until hardware timing.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
CAB = LAB / "cab"
BUILD = LAB / "build" / "cab_fir"


def main() -> int:
    cc = shutil.which("gcc") or shutil.which("cc")
    if cc is None:
        print("error: host C compiler not available", file=sys.stderr)
        return 1
    BUILD.mkdir(parents=True, exist_ok=True)
    binary = BUILD / ("fir_bench.exe" if sys.platform.startswith("win") else "fir_bench")
    command = [cc, "-O2", "-std=c11", "-Wall", "-Wextra",
               f"-I{CAB}", str(CAB / "fir_bench.c"),
               str(CAB / "portable_cab.c"), "-o", str(binary)]
    compiled = subprocess.run(command, capture_output=True, text=True)
    if compiled.returncode != 0:
        print(compiled.stderr, file=sys.stderr)
        return 1
    run = subprocess.run([str(binary)], capture_output=True, text=True)
    if run.returncode != 0:
        print(run.stderr, file=sys.stderr)
        return 1
    direct = re.search(r"direct_ns_per_block=([0-9.]+)", run.stdout)
    partitioned = re.search(r"partitioned_ns_per_block=([0-9.]+)", run.stdout)
    if not direct or not partitioned:
        print("error: unexpected benchmark output", file=sys.stderr)
        return 1
    directory = float(direct.group(1))
    fft = float(partitioned.group(1))
    document = dict(
        schema="ampero-m16-cab-fir-benchmark/1",
        physical_execution=False,
        host=True,
        note=("host x86 timing, not Cortex-M7 cycles; CMSIS-DSP arm_fir_f32 is "
              "present in the SDK archive but is not integrated or measured here"),
        taps=1024, frames=64,
        direct_fir_ns_per_block=directory,
        partitioned_fft_ns_per_block=fft,
        speedup_partitioned_vs_direct=(directory / fft if fft else None),
        decision=("keep the partitioned portable convolution as the reference; "
                  "do not replace the default until CMSIS-DSP FIR is timed on "
                  "the STM32H743 with the real IR and memory placement"),
        raw=run.stdout.strip().splitlines(),
    )
    output = LAB / "reports" / "m16_cab_fir_bench.json"
    output.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: document[key] for key in (
        "direct_fir_ns_per_block", "partitioned_fft_ns_per_block",
        "speedup_partitioned_vs_direct", "decision")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
