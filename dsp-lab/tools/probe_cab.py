"""Reproduce the CAB complex-multiply length violation with the original CMSIS object."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import struct
import subprocess

from elftools.elf.elffile import ELFFile
from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_MEM_READ
from unicorn.arm_const import UC_ARM_REG_PC

from poc import call, cpu, load_code, WORK

ROOT = Path(__file__).resolve().parents[2]


def probe():
    archive = ROOT / "SDK/CMSIS/Lib/ARM/arm_cortexM7lfsp_math.lib"
    symbol = "arm_cmplx_mult_cmplx_f32"
    member = subprocess.check_output(["ar", "p", archive, symbol + ".o"])
    elf = ELFFile(BytesIO(member))
    function = elf.get_section_by_name(".symtab").get_symbol_by_name(symbol)[0]
    section = elf.get_section(function["st_shndx"])
    if any(s["sh_type"] in {"SHT_REL", "SHT_RELA"} and s["sh_info"] == function["st_shndx"]
           for s in elf.iter_sections()):
        raise ValueError("CMSIS member requires code relocation")
    base = 0x10000
    addresses = [WORK + offset for offset in (0, 0x1000, 0x2000)]
    cases = []
    for count in (128, 256):
        engine = cpu()
        load_code(engine, base, section.data())
        for ptr in addresses[:2]:
            engine.mem_write(ptr, struct.pack("<256f", *([.5, 0] * 128)))
        fault = []

        def access(emu, mode, address, size, _value, _user):
            if addresses[0] <= address < addresses[-1] + 4096 and not any(
                    start <= address and address + size <= start + 1024 for start in addresses):
                fault.append(dict(access="read" if mode == UC_MEM_READ else "write",
                                  address=hex(address), size=size, pc=hex(emu.reg_read(UC_ARM_REG_PC))))
                emu.emu_stop()

        engine.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, access)
        try:
            call(engine, base + function["st_value"], *addresses, count)
        except RuntimeError:
            if not fault:
                raise
        cases.append(dict(complex_count=count, floats_per_buffer=256, first_violation=fault[0] if fault else None,
                          output_matches_control=None if fault else
                          bytes(engine.mem_read(addresses[-1], 1024)) == struct.pack("<256f", *([.25, 0] * 128))))
    return dict(archive_sha256=sha256(archive.read_bytes()).hexdigest(),
                member_sha256=sha256(member).hexdigest(), function=symbol, cases=cases)


if __name__ == "__main__":
    print(json.dumps(probe(), indent=2))
