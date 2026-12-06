"""Optional Linux acceleration for the reduced trace, compiled in a temp directory."""
import ctypes as ct
from functools import lru_cache
import os
from pathlib import Path
import subprocess

import unicorn
from unicorn.unicorn_py3.unicorn import uclib

from .memory_map import STACK, STACK_END

U32 = ct.c_uint32


class Range(ct.Structure):
    _fields_ = [(name, U32) for name in (
        "lo", "hi", "permissions", "read_lo", "read_hi", "write_lo", "write_hi")]


class State(ct.Structure):
    _fields_ = [("regions", ct.POINTER(Range))] + [(name, U32) for name in (
        "count", "code_lo", "code_hi", "stack_lo", "stack_hi", "min_sp",
        "kind", "access", "size", "address")] + [("stop", ct.c_void_p), ("read_reg", ct.c_void_p)]


LAB = Path(__file__).resolve().parents[1]
CACHE = LAB / "build" / "native_guard"


@lru_cache(maxsize=1)
def library():
    """Compile the guard once into a local, git-ignored cache directory."""
    suffix = ".dll" if os.name == "nt" else ".so"
    output = CACHE / ("guard" + suffix)
    source = Path(__file__).with_name("guard.c")
    include = Path(unicorn.__file__).resolve().parent / "include"
    if not output.is_file() or output.stat().st_mtime < source.stat().st_mtime:
        CACHE.mkdir(parents=True, exist_ok=True)
        command = [os.environ.get("CC", "gcc" if os.name == "nt" else "cc"), "-O3", "-shared"]
        if os.name != "nt":
            command.append("-fPIC")
        command += ["-I", str(include), str(source), "-o", str(output)]
        subprocess.run(command, check=True)
    return ct.CDLL(str(output))


class NativeGuard:
    def __init__(self, machine):
        self.lib = library()
        maximum = 0xFFFFFFFF
        ranges = machine.regions
        self.ranges = (Range * len(ranges))(*(
            Range(region.start, region.end, unicorn.UC_PROT_READ |
                  (unicorn.UC_PROT_WRITE if "w" in region.access else 0),
                  maximum, 0, maximum, 0)
            for region in ranges
        ))
        self.state = State(self.ranges, len(ranges), machine.code.start, machine.code.end,
                           STACK, STACK_END, STACK_END, 0, 0, 0, 0,
                           ct.cast(uclib.uc_emu_stop, ct.c_void_p),
                           ct.cast(uclib.uc_reg_read, ct.c_void_p))
        self.handles = []
        try:
            for callback, event in ((self.lib.guard_memory, unicorn.UC_HOOK_MEM_READ | unicorn.UC_HOOK_MEM_WRITE),
                                    (self.lib.guard_block, unicorn.UC_HOOK_BLOCK)):
                handle = ct.c_size_t()
                status = uclib.uc_hook_add(machine.cpu._uch, ct.byref(handle), event,
                                          ct.cast(callback, ct.c_void_p),
                                          ct.cast(ct.pointer(self.state), ct.c_void_p),
                                          ct.c_uint64(1), ct.c_uint64(0))
                if status != unicorn.UC_ERR_OK:
                    raise unicorn.UcError(status)
                self.handles.append(handle.value)
        except Exception:
            for handle in self.handles:
                machine.cpu.hook_del(handle)
            raise

    def spans(self, regions):
        return {f"{r.name}:{mode}": [lo, hi] for r, span in zip(regions, self.ranges)
                for mode, lo, hi in (("r", span.read_lo, span.read_hi),
                                     ("w", span.write_lo, span.write_hi)) if hi}
