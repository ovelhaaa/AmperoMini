"""Inventory Sound Clone artifacts without passing a fabricated model to init."""
import hashlib
import json
from pathlib import Path
import re
import struct
import sys

import capstone

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from runtime import Store
from runtime.overlay import read_array


def describe():
    store = Store()
    source = store_path() / "MainDSP/Audio/namClo.c"
    data = read_array(source)
    decoder = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_MCLASS | capstone.CS_MODE_THUMB)
    groups = {}
    for group in ("FX1", "FX2", "AMP"):
        entries = [store.index[group, n] for n in range(55, 60)]
        e = entries[0]
        block = store.data[e["offset"]:e["offset"] + e["size"]]
        entry_offset = (e["init"] & ~1) - e["base"]
        head = list(decoder.disasm(block[entry_offset:entry_offset + 48], e["init"] & ~1, count=12))
        groups[group] = dict(ids=list(range(55, 60)), distinct_hashes=sorted({v["sha256"] for v in entries}),
                             init=e["init"], process=e["process"], size=e["size"],
                             embedded_name=e["embedded_name"],
                             vtsi_byte_offsets=[m.start() for m in re.finditer(b"VTSI", block)],
                             init_prefix=[dict(address=hex(i.address), mnemonic=i.mnemonic,
                                               operands=i.op_str) for i in head])
    return dict(package_sha256=store.catalog["package_sha256"], firmware_buffer_bytes=8192, groups=groups,
                embedded_array=dict(size=len(data), sha256=hashlib.sha256(data).hexdigest(),
                                    magic_offsets=[m.start() for m in re.finditer(b"VTSI", data)],
                                    header_words=[hex(i) for i in struct.unpack_from("<3I", data)]))


def store_path():
    return Path(__file__).resolve().parents[2]


if __name__ == "__main__":
    print(json.dumps(describe(), indent=2))
