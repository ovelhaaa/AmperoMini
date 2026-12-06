"""Compare the portable CMSIS reference against the vendor ARM object.

The vendor `arm_cmplx_mult_cmplx_f32` member is extracted from the CMSIS
archive by parsing the `!<arch>` container in cab_archive.py (no `ar`
command), loaded into Unicorn and executed on deterministic vectors.  The
same vectors are passed to the compile-host reference in cab_p11.dll.

Two things are reported:
  * the 128-complex case, with bit-exact fraction / max absolute error / max
    ULP difference between the vendor object and the portable reference;
  * the 256-complex (faulting) case, with the first access outside the three
    256-float buffers, reproducing the overrun from the vendor object.

Only hashes, offsets and metrics leave this script; the member bytes are never
written to disk.
"""
from __future__ import annotations

import ctypes
import hashlib
import io
import json
from pathlib import Path
import struct
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from cab_archive import read_archive
import cab_model as model

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = ROOT / "SDK/CMSIS/Lib/ARM/arm_cortexM7lfsp_math.lib"
WORK = 0x21000000
BUFFER_BYTES = 1024  # three buffers of 256 floats
BUFFERS = (WORK, WORK + 0x1000, WORK + 0x2000)


def _ulf(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """ULP distance between two float32 arrays (no NaNs)."""
    ua = np.asarray(a, dtype=np.float32).view(np.uint32).astype(np.int64)
    ub = np.asarray(b, dtype=np.float32).view(np.uint32).astype(np.int64)
    ordered_a = np.where(ua & 0x80000000, ua ^ 0x7FFFFFFF, ua)
    ordered_b = np.where(ub & 0x80000000, ub ^ 0x7FFFFFFF, ub)
    return np.abs(ordered_a - ordered_b)


def vectors(count: int, kind: str, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    generator = np.random.default_rng(seed)
    if kind == "grid":
        grid = np.array([-1.0, -0.5, -0.25, 0.0, 0.25, 0.5, 1.0], dtype=np.float32)
        indices = generator.integers(0, grid.size, size=2 * count)
        return grid[indices], grid[generator.integers(0, grid.size, size=2 * count)]
    if kind == "normal":
        return (generator.standard_normal(count).astype(np.float32),
                generator.standard_normal(count).astype(np.float32))
    if kind == "scaled":
        magnitudes = np.array([1e-20, 1e-8, 1e-3, 1.0, 1e3, 1e8], dtype=np.float64)
        scale = magnitudes[generator.integers(0, magnitudes.size, size=count)]
        return ((generator.standard_normal(count) * scale).astype(np.float32),
                (generator.standard_normal(count) * scale).astype(np.float32))
    raise ValueError(kind)


def interleave(real: np.ndarray, imag: np.ndarray) -> np.ndarray:
    values = np.empty(real.size * 2, dtype=np.float32)
    values[0::2] = real
    values[1::2] = imag
    return values


def load_vendor_member():
    from elftools.elf.elffile import ELFFile

    archive = read_archive(ARCHIVE)
    member = archive.member_for_symbol("arm_cmplx_mult_cmplx_f32")
    elf = ELFFile(io.BytesIO(member.body))
    symbol = elf.get_section_by_name(".symtab").get_symbol_by_name("arm_cmplx_mult_cmplx_f32")[0]
    section = elf.get_section(symbol["st_shndx"])
    for candidate in elf.iter_sections():
        if (candidate["sh_type"] in ("SHT_REL", "SHT_RELA")
                and candidate["sh_info"] == symbol["st_shndx"]):
            raise RuntimeError("vendor cmplx member unexpectedly needs code relocation")
    return {
        "member": member.name,
        "member_sha256": hashlib.sha256(member.body).hexdigest(),
        "section": section.name,
        "section_size": section["sh_size"],
        "function_offset": symbol["st_value"],
        "function_size": symbol["st_size"],
        "code": section.data(),
    }


def run_vendor(code: bytes, entry_offset: int, a: np.ndarray, b: np.ndarray,
               count: int) -> dict:
    from poc import call, cpu, load_code
    from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_MEM_WRITE
    from unicorn.arm_const import UC_ARM_REG_PC

    base = 0x10000
    engine = cpu()
    load_code(engine, base, code)
    engine.mem_write(BUFFERS[0], np.ascontiguousarray(a, dtype="<f4")[:256].tobytes())
    engine.mem_write(BUFFERS[1], np.ascontiguousarray(b, dtype="<f4")[:256].tobytes())
    fault: list[dict] = []

    def access(emu, access_type, address, size, _value, _user):
        inside = any(start <= address and address + size <= start + BUFFER_BYTES
                     for start in BUFFERS)
        if not inside and WORK <= address < WORK + 0x8000:
            fault.append({
                "access": "write" if access_type == UC_MEM_WRITE else "read",
                "address": address,
                "address_hex": f"0x{address:08x}",
                "size": size,
                "pc": emu.reg_read(UC_ARM_REG_PC),
                "pc_hex": f"0x{emu.reg_read(UC_ARM_REG_PC):08x}",
            })
            emu.emu_stop()
        return False

    engine.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, access)
    error = None
    try:
        call(engine, base + entry_offset, BUFFERS[0], BUFFERS[1], BUFFERS[2], count)
    except RuntimeError as exception:
        error = str(exception)
    if error is not None and not fault:
        return {"error": error}
    output = None
    if not fault:
        output = np.frombuffer(bytes(engine.mem_read(BUFFERS[2], BUFFER_BYTES)), dtype="<f4").copy()
    return {
        "first_violation": fault[0] if fault else None,
        "output": output,
    }


def reference_output(a: np.ndarray, b: np.ndarray, count: int) -> np.ndarray:
    library = ctypes.CDLL(str(model.BUILD / "cab_p11.dll"))
    function = library.arm_cmplx_mult_cmplx_f32
    pointer = ctypes.POINTER(ctypes.c_float)
    function.argtypes = [pointer, pointer, pointer, ctypes.c_uint32]
    function.restype = None
    output = np.zeros(2 * count, dtype=np.float32)
    function(a.ctypes.data_as(pointer), b.ctypes.data_as(pointer),
             output.ctypes.data_as(pointer), count)
    return output


def probe() -> dict:
    import unicorn

    vendor = load_vendor_member()
    cases = []
    for kind, seed in (("grid", 1), ("normal", 2), ("scaled", 3)):
        a = interleave(*vectors(128, kind, seed))
        b = interleave(*vectors(128, kind, seed + 100))
        result = run_vendor(vendor["code"], vendor["function_offset"], a, b, 128)
        reference = reference_output(a, b, 128)
        measured = result.pop("output")
        if measured is None:
            cases.append({"kind": kind, **result})
            continue
        ulp = _ulf(measured, reference)
        cases.append({
            "kind": kind,
            "bit_exact_fraction": float(np.mean(measured.view(np.uint32) == reference.view(np.uint32))),
            "max_abs_error": float(np.max(np.abs(measured.astype(np.float64)
                                                - reference.astype(np.float64)))),
            "max_ulp": int(ulp.max()),
            "mean_ulp": float(ulp.mean()),
            **result,
        })

    # The faulting 256-complex call: the three buffers still hold only 256
    # floats each, but the function is told to process 256 complex samples.
    a = interleave(*vectors(128, "normal", 7))
    b = interleave(*vectors(128, "normal", 8))
    faulting = run_vendor(vendor["code"], vendor["function_offset"], a, b, 256)
    faulting.pop("output", None)

    return {
        "archive": str(ARCHIVE.relative_to(ROOT)).replace("\\", "/"),
        "archive_sha256": model.sha256_file(ARCHIVE),
        "member": vendor["member"],
        "member_sha256": vendor["member_sha256"],
        "function_offset": vendor["function_offset"],
        "function_size": vendor["function_size"],
        "unicorn_version": unicorn.__version__,
        "cases_128_complex": cases,
        "case_256_complex": faulting,
        "note": ("The reference is portable C compiled with -ffp-contract=off; "
                 "the vendor object was built by ARM Compiler and may use "
                 "fused multiply-add. Bit-exactness is not assumed."),
    }


def main() -> int:
    print(json.dumps(probe(), indent=2, default=lambda value: hex(value)
                     if isinstance(value, int) else str(value)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
