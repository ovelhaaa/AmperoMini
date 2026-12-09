"""Empirically identify the libm and soft-float helpers inside an AMP overlay.

The overlays statically link parts of libm and of the AEABI double runtime, so
Ghidra shows them as anonymous ``FUN_xxxx`` entries.  This tool calls each
candidate entry point inside the emulator with known inputs and compares the
result against a float32/double reference, so the naming used in the
documentation is evidence, not a guess.

Usage:
    python dsp-lab/tools/probe_overlay_math.py
    python dsp-lab/tools/probe_overlay_math.py --model 0 --json

The overlay payload is read from the local checkout; nothing is redistributed.
"""

from __future__ import annotations

import argparse
import json
import struct
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from runtime import Store  # noqa: E402
from runtime.instance import Instance  # noqa: E402
from runtime.memory_map import RETURN, STACK_END  # noqa: E402
from unicorn import arm_const as arm  # noqa: E402

# Entry points of AMP:0 (Tweed Lux); the same offsets are used by all models
# that link these helpers.
ENTRIES = {
    "pow": 0x30BFC,
    "tan": 0x31260,
    "dmemset": 0x3012C,
    "dneg": 0x322A8,
    "ddiv": 0x3248C,
    "d2f": 0x322C0,
}

POW_CASES = (0.0, 0.3, 0.5, 0.65, 1.0, 1.7, 2.0, -0.7, -1.0)
TAN_CASES = (0.0, 0.284951717, 0.5, 1.0, -0.4)
DIV_CASES = ((6.0, 2.0), (1.0, 3.0), (10.0, 4.0), (2.0, 7.0))
NEG_CASES = (1.0, -2.5, 0.0, 1234.5)
D2F_CASES = (1.5, -0.25, 0.9990039, 65504.0)
MEMSET_ADDRESS = 0x2001B600
MEMSET_LENGTH = 24


def f2w(value):
    return struct.unpack("<I", struct.pack("<f", value))[0]


def w2f(word):
    return struct.unpack("<f", struct.pack("<I", word & 0xFFFFFFFF))[0]


def d2w(value):
    return struct.unpack("<II", struct.pack("<d", value))


def w2d(low, high):
    return struct.unpack("<d", struct.pack("<II", low & 0xFFFFFFFF, high & 0xFFFFFFFF))[0]


class Prober:
    def __init__(self, model=0):
        self.store = Store()
        self.overlay = self.store.overlay("AMP", model)
        # Single-step mode: the QEMU IT-state translation limit observed on
        # AMP:3, AMP:10 and AMP:24 also trips on these entry points.
        self.instance = Instance(self.store, "AMP", model, step=True, budget=40000)
        self.machine = self.instance.machine

    def _enter(self):
        cpu = self.machine.cpu
        cpu.reg_write(arm.UC_ARM_REG_SP, STACK_END - 16)
        cpu.reg_write(arm.UC_ARM_REG_LR, RETURN | 1)
        return cpu

    def _run(self, entry):
        cpu = self.machine.cpu
        return_code = RETURN
        pc = entry & ~1
        for _ in range(40000):
            cpu.emu_start(pc | 1, return_code, count=1)
            pc = cpu.reg_read(arm.UC_ARM_REG_PC)
            if pc == return_code:
                break
        return cpu

    def float_result(self, entry, *args):
        cpu = self._enter()
        for index, value in enumerate(args):
            cpu.reg_write(getattr(arm, "UC_ARM_REG_S%d" % index), f2w(value))
        return w2f(self._run(entry).reg_read(arm.UC_ARM_REG_S0))

    def word_result(self, entry, *words):
        cpu = self._enter()
        for index, value in enumerate(words[:4]):
            cpu.reg_write(getattr(arm, "UC_ARM_REG_R%d" % index), value & 0xFFFFFFFF)
        cpu = self._run(entry)
        return cpu.reg_read(arm.UC_ARM_REG_R0), cpu.reg_read(arm.UC_ARM_REG_R1)

    def double_result(self, entry, *values):
        words = []
        for value in values:
            words.extend(d2w(value))
        low, high = self.word_result(entry, *words)
        return w2d(low, high)

    def memset_check(self):
        cpu = self.machine.cpu
        cpu.mem_write(MEMSET_ADDRESS, b"\xA5" * (MEMSET_LENGTH * 2))
        self.word_result(ENTRIES["dmemset"], MEMSET_ADDRESS, MEMSET_LENGTH)
        return bytes(cpu.mem_read(MEMSET_ADDRESS, MEMSET_LENGTH * 2))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=int, default=0,
                        help="AMP model id; only 0 is supported until per-model "
                             "helper tables are verified")
    parser.add_argument("--json", action="store_true", help="emit JSON instead of a table")
    opts = parser.parse_args(argv)
    if opts.model != 0:
        parser.error("--model is limited to 0: the fixed helper table belongs to "
                     "AMP:0 and addresses in other overlays are not verified")

    prober = Prober(opts.model)
    checks = []
    failures = 0

    def record(kind, name, address, detail, ok):
        nonlocal failures
        failures += 0 if ok else 1
        checks.append(dict(kind=kind, name=name, address=address, detail=detail, ok=ok))

    for value in POW_CASES:
        got = prober.float_result(ENTRIES["pow"], 10.0, value)
        ref = float(np.power(np.float32(10.0), np.float32(value), dtype=np.float32))
        record("pow", "powf(10, x)", ENTRIES["pow"],
               dict(x=value, got=f2w(got), expected=f2w(ref)),
               f2w(got) == f2w(ref))

    for value in TAN_CASES:
        got = prober.float_result(ENTRIES["tan"], value)
        ref = float(np.tan(np.float32(value), dtype=np.float32))
        delta = abs(f2w(got) - f2w(ref))
        record("tan", "tanf(x)", ENTRIES["tan"],
               dict(x=value, got=f2w(got), expected=f2w(ref), ulp_delta=delta),
               delta <= 1)

    for value in NEG_CASES:
        got = prober.double_result(ENTRIES["dneg"], value)
        record("dneg", "__aeabi_dneg", ENTRIES["dneg"],
               dict(x=value, got=got), got == -value and abs(got) == abs(value))

    for left, right in DIV_CASES:
        got = prober.double_result(ENTRIES["ddiv"], left, right)
        record("ddiv", "__aeabi_ddiv", ENTRIES["ddiv"],
               dict(a=left, b=right, got=got, expected=left / right),
               abs(got - left / right) <= 1e-12)

    for value in D2F_CASES:
        low, high = prober.word_result(ENTRIES["d2f"], *d2w(value))
        got = w2f(low)
        record("d2f", "__aeabi_d2f", ENTRIES["d2f"],
               dict(x=value, got=f2w(got), expected=f2w(np.float32(value))),
               f2w(got) == f2w(np.float32(value)))

    memory = prober.memset_check()
    ok = memory[:MEMSET_LENGTH] == bytes(MEMSET_LENGTH) and memory[MEMSET_LENGTH:] == b"\xA5" * MEMSET_LENGTH
    record("memset", "memset(ptr, len)", ENTRIES["dmemset"],
           dict(prefix=memory[:MEMSET_LENGTH].hex(), suffix=memory[MEMSET_LENGTH:].hex()), ok)

    summary = dict(
        model=opts.model,
        overlay=dict(base=prober.overlay.descriptor["base"], size=prober.overlay.descriptor["size"],
                     sha256=prober.overlay.descriptor["sha256"], name=prober.overlay.descriptor["embedded_name"]),
        checks=checks,
        failures=failures,
    )

    if opts.json:
        print(json.dumps(summary, indent=2))
    else:
        print(f"AMP:{opts.model} {summary['overlay']['name']} "
              f"base={summary['overlay']['base']:#x} size={summary['overlay']['size']:#x}")
        for check in checks:
            flag = "ok  " if check["ok"] else "FAIL"
            parts = []
            for key, value in check["detail"].items():
                if isinstance(value, int) and key in ("got", "expected"):
                    parts.append(f"{key}={value:#010x}")
                else:
                    parts.append(f"{key}={value}")
            print(f"  {flag} {check['name']:<14} @ {check['address']:#07x}  {' '.join(parts)}")
        print(f"\n{len(checks) - failures}/{len(checks)} checks passed")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
