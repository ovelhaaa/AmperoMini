"""Run the original SDK biquad in native C and on an emulated Cortex-M7."""
import argparse
import ctypes
import hashlib
import json
import math
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

from audit import source


SENTINEL = 0x00100000
WORK = 0x21000000
STACK = WORK + 0x8000


def cpu():
    import unicorn as uc
    from unicorn import arm_const as reg

    engine = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB | uc.UC_MODE_MCLASS)
    engine.ctl_set_cpu_model(reg.UC_CPU_ARM_CORTEX_M7)
    engine.mem_map(WORK, 0x8000, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
    engine.mem_map(SENTINEL, 0x1000, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
    engine.reg_write(reg.UC_ARM_REG_C1_C0_2, 0xF00000)
    engine.reg_write(reg.UC_ARM_REG_FPSCR, 0)
    return engine


def call(engine, entry, *args):
    from unicorn import arm_const as reg

    for register, value in zip((reg.UC_ARM_REG_R0, reg.UC_ARM_REG_R1,
                                reg.UC_ARM_REG_R2, reg.UC_ARM_REG_R3), args):
        engine.reg_write(register, value)
    sp = STACK - 0x100
    engine.mem_write(sp, struct.pack(f"<{len(args[4:])}I", *args[4:]))
    engine.reg_write(reg.UC_ARM_REG_SP, sp)
    engine.reg_write(reg.UC_ARM_REG_LR, SENTINEL | 1)
    engine.emu_start(entry, SENTINEL, count=1_000_000)
    pc = engine.reg_read(reg.UC_ARM_REG_PC)
    if pc != SENTINEL:
        raise RuntimeError(f"instruction budget exhausted at 0x{pc:08x}")


def load_code(engine, base, code):
    import unicorn as uc

    page = base & ~0xFFF
    span = ((base - page + len(code) + 0xFFF) // 0x1000) * 0x1000
    engine.mem_map(page, span)
    engine.mem_write(base, code)
    engine.mem_protect(page, span, uc.UC_PROT_READ | uc.UC_PROT_EXEC)


def signals():
    return {
        "silence": [0.0] * 128,
        "impulse": [0.5, -0.25] + [0.0] * 126,
        "periodic_dyadic": [((n * 17) % 127 - 63) / 128 for n in range(128)],
    }


def reference(root, zig):
    from elftools.elf.elffile import ELFFile

    original = source(root / "MainDSP/Audio/global.h")
    function = re.search(r"inline static void SecondOrderFilterVA\([^;{]+\{[^}]+\}", original)[0]
    wrapper = """
void biquad(float *samples, unsigned n, float *num, float *den)
{
    float x[2][3] = {{0}}, y[2][3] = {{0}};
    for (unsigned i = 0; i < n; ++i) {
        unsigned channel = i % 2;
        x[channel][0] = samples[i];
        SecondOrderFilterVA(num, den, x[channel], y[channel]);
        samples[i] = y[channel][0];
    }
}
unsigned dsp_probe(unsigned a, unsigned b) {
    unsigned result;
    __asm__("uqadd8 %0, %1, %2" : "=r"(result) : "r"(a), "r"(b));
    return result;
}
void fp64_probe(double *value) { *value = *value / 2.0 + 0.25; }
"""
    with TemporaryDirectory(prefix="ampero-poc-",
                            ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        src = tmp / "probe.c"
        elf = tmp / "probe.elf"
        lib = tmp / "probe.so"
        src.write_text(function + wrapper.split("unsigned dsp_probe", 1)[0])
        flags = ["-O2", "-ffp-contract=off"]
        subprocess.run([os.environ.get("CC", "cc"), *flags, "-shared", "-fPIC", src, "-o", lib], check=True)
        native = ctypes.CDLL(str(lib)).biquad
        float_ptr = ctypes.POINTER(ctypes.c_float)
        native.argtypes = [float_ptr, ctypes.c_uint, float_ptr, float_ptr]
        native.restype = None
        src.write_text(function + wrapper)
        subprocess.run([zig, "cc", "-target", "thumb-freestanding-eabihf", "-mcpu=cortex_m7",
                        *flags, "-ffreestanding", "-nostdlib",
                        "-Wl,-e,biquad", src, "-o", elf], check=True, cwd=tmp,
                       env={**os.environ, "ZIG_GLOBAL_CACHE_DIR": str(tmp / "zig-cache")})
        with elf.open("rb") as file:
            image = ELFFile(file)
            code = image.get_section_by_name(".text")
            symbols = image.get_section_by_name(".symtab")
            addresses = {name: symbols.get_symbol_by_name(name)[0]["st_value"]
                         for name in ("biquad", "dsp_probe", "fp64_probe")}
            engine = cpu()
            load_code(engine, code["sh_addr"], code.data())

        coeffs = ([0.25, 0.125, 0.0625], [1.125, -0.5, 0.25])
        engine.mem_write(WORK + 0x200, struct.pack("<6f", *coeffs[0], *coeffs[1]))
        results = {}
        for name, values in signals().items():
            c_array = (ctypes.c_float * len(values))(*values)
            native(c_array, len(values), *((ctypes.c_float * 3)(*c) for c in coeffs))
            engine.mem_write(WORK, struct.pack("<128f", *values))
            call(engine, addresses["biquad"] | 1, WORK, 128, WORK + 0x200, WORK + 0x20C)
            arm_bytes = bytes(engine.mem_read(WORK, 512))
            arm_values = struct.unpack("<128f", arm_bytes)
            results[name] = dict(bit_exact=arm_bytes == bytes(c_array),
                                 max_abs_error=max(abs(a - b) for a, b in zip(arm_values, c_array)),
                                 sha256=hashlib.sha256(arm_bytes).hexdigest())
        from unicorn import arm_const as reg

        call(engine, addresses["dsp_probe"] | 1, 0xFF1002FF, 0x0280FF01)
        dsp = engine.reg_read(reg.UC_ARM_REG_R0)
        engine.mem_write(WORK, struct.pack("<d", 3.0))
        call(engine, addresses["fp64_probe"] | 1, WORK)
        fp64 = struct.unpack("<d", bytes(engine.mem_read(WORK, 8)))[0]
        return dict(reference=results, uqadd8=f"0x{dsp:08x}", fp64=fp64,
                    passed=all(r["bit_exact"] for r in results.values())
                    and dsp == 0xFF90FFFF and fp64 == 1.75)


def trial(store, group, index):
    """Run the M0 vectors through the guarded overlay runtime."""
    from runtime import DSPFault, Instance
    from runtime.memory_map import SDRAM, STATE_KIB

    instance = Instance(store, group, index, trace="full")
    entry = instance.overlay.descriptor
    result = {"module": f"{group}[{index}] {instance.model['display_name']}",
              "init_entry": hex(entry["init"]), "process_entry": hex(entry["process"]),
              "state_base": hex(0x20000000 + STATE_KIB[group] * 1024),
              "sdram_base": hex(SDRAM[group]) if group in SDRAM else None,
              "knobs": instance.values, "runs": [], "faults": []}
    try:
        instance.init()
        result["init_returned"] = True
        for name, values in signals().items():
            instance.reset()
            before = struct.pack("<128f", *values)
            after = instance.process_bytes(before)
            output = struct.unpack("<128f", after)
            result["runs"].append(dict(signal=name, finite=all(map(math.isfinite, output)),
                                       modified=before != after, peak=max(map(abs, output)),
                                       sha256=hashlib.sha256(after).hexdigest()))
    except DSPFault as error:
        result.update(error=str(error), faults=[error.report])
    spans = instance.machine.stats()["data_spans"]
    result["touched_data_span_exclusive"] = {}
    for key, bounds in spans.items():
        region, mode = key.split(":")
        result["touched_data_span_exclusive"].setdefault(region, {})[
            "read" if mode == "r" else "write"] = list(map(hex, bounds))
    return result


def main():
    import unicorn

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zig", default="zig")
    parser.add_argument("--overlays", action="store_true", help="also run two original overlays")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    result = reference(root, args.zig)
    result["unicorn"] = unicorn.__version__
    result["zig"] = subprocess.check_output([args.zig, "version"], text=True).strip()
    result["native_compiler"] = subprocess.check_output(
        [os.environ.get("CC", "cc"), "--version"], text=True).splitlines()[0]
    if args.overlays:
        sys.path.insert(0, str(root / "dsp-lab"))
        from runtime import Store

        store = Store(root)
        result["proprietary"] = [trial(store, group, 0) for group in ("NR", "AMP")]
    print(json.dumps(result, indent=2))
    overlays_passed = all(
        len(module["runs"]) == len(signals())
        and all(run["finite"] for run in module["runs"])
        and not module["faults"]
        and "error" not in module
        for module in result.get("proprietary", [])
    )
    return 0 if result["passed"] and overlays_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
