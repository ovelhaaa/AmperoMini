"""Scatter-defined guest regions and independently bounded ABI buffers."""
from dataclasses import dataclass

PAGE = 4096
STATE_KIB = dict(FX1=91, FX2=100, AMP=109, NR=115, CAB=117, EQ=118,
                 FX3=120, DLY=130, RVB=134)
# The AMP state slot keeps its original RT1052 address; it lies inside the
# 128 KiB DTCM of the STM32H743 and is reserved verbatim by the linker script.
AMP_STATE_BASE = 0x20000000 + STATE_KIB["AMP"] * 1024
AMP_STATE_SIZE = 6 * 1024
SDRAM = dict(FX2=0x803E0000, DLY=0x80420000, RVB=0x80720000,
             FX1=0x80780000, FX3=0x80800000, AMP=0x81FC0000)
AUDIO, KNOBS, BYPASS, ENABLE, TEMPO, EXT = (
    0x21000000 + offset for offset in (0x20, 0x280, 0x2C0, 0x300, 0x340, 0x380)
)
STACK = 0x21006000
STACK_END = STACK + 2048
RETURN = 0x00100000


@dataclass(frozen=True)
class Region:
    name: str
    start: int
    size: int
    access: str

    @property
    def end(self):
        return self.start + self.size

    def contains(self, address, size):
        return self.start <= address and address + size <= self.end


def regions(overlay, sdram=True):
    d = overlay.descriptor
    base = d["base"]
    state = 0x20000000 + STATE_KIB[d["group"]] * 1024
    result = [
        Region("descriptor", base, 20, "r"),
        Region("overlay", base + 20, d["size"] - 20, "rx"),
        Region("DTCM", state, d["slot_state_capacity"], "rw"),
        Region("audio", AUDIO, 512, "rw"),
        Region("knobs", KNOBS, 30, "rw"),
        Region("bypass", BYPASS, 1, "rw"),
        Region("enable", ENABLE, 1, "rw"),
        Region("tempo", TEMPO, 2, "rw"),
        Region("ext", EXT, 30, "rw"),
        Region("stack", STACK, STACK_END - STACK, "rw"),
    ]
    if sdram and d["group"] in SDRAM:
        result.append(Region("SDRAM", SDRAM[d["group"]], d["layout_sdram_capacity"], "rw"))
    return result
