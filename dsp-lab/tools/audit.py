"""Inventory Ampero Mini metadata. Read firmware files; write JSON only to stdout."""
import argparse
from collections import Counter
import hashlib
from pathlib import Path
import re
import struct
import subprocess
import sys


# Counts, ITCM bases and code budgets from memory_layout.h and convert_algor.py.
SLOTS = {
    "NR": (2, 0x38000, 13, 2, 0),
    "FX1": (60, 0x23800, 25, 9, 512),
    "FX2": (60, 0x29C00, 25, 9, 256),
    "AMP": (60, 0x30000, 32, 6, 256),
    "CAB": (1, 0x3B400, 1, 1, 0),
    "EQ": (7, 0x3B800, 19, 2, 0),
    "FX3": (30, 0x40400, 20, 10, 128),
    "DLY": (17, 0x45400, 15, 4, 3072),
    "RVB": (11, 0x49000, 25, 10, 384),
}
TAG_OFFSET = 4 + sum(4 + count * 8 for count, *_ in SLOTS.values())
HEADER = TAG_OFFSET + 4
DESCRIPTOR = struct.Struct("<5I")


def source(path):
    return re.sub(rb"/\*.*?\*/|//[^\r\n]*", b" ", path.read_bytes(), flags=re.S).decode("utf-8", "replace")


def read_array(path):
    match = re.search(
        r"\bunsigned\s+char\s+\w+\[(\d+)UL\s*\+\s*1\]\s*=\s*\{([^}]+)\}\s*;",
        source(path),
    )
    if not match:
        raise ValueError("expected Bin2C array")
    count, values = match.groups()
    data = bytes(int(value.strip(), 0) for value in values.strip().rstrip(",").split(","))
    if len(data) == int(count) + 1 and data[-1] == 0:
        return data[:-1]
    if len(data) == int(count):
        return data
    raise ValueError("invalid array length or terminator")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def parse(data):
    if len(data) < HEADER or data[TAG_OFFSET:HEADER] != b"MP50":
        raise ValueError("missing Ampero Mini header/tag")
    if struct.unpack_from("<I", data)[0] != sum(memoryview(data)[4:]) & 0xFFFFFFFF:
        raise ValueError("package checksum mismatch")
    cursor = 4
    entries = []
    for group, (count, base, rom, ram, sdram) in SLOTS.items():
        if struct.unpack_from("<I", data, cursor)[0] != count:
            raise ValueError(f"{group}: group count mismatch")
        cursor += 4
        for index in range(count):
            relative, size = struct.unpack_from("<II", data, cursor)
            cursor += 8
            offset = relative + 4
            if not HEADER <= offset <= len(data) - size or not DESCRIPTOR.size <= size <= rom * 1024:
                raise ValueError(f"{group}[{index}]: invalid range")
            name, init, process, crc, next_link = DESCRIPTOR.unpack_from(data, offset)
            if any(not (entry & 1 and base + DESCRIPTOR.size <= (entry & ~1) < base + size)
                   for entry in (init, process)):
                raise ValueError(f"{group}[{index}]: invalid entry point")
            block = data[offset:offset + size]
            name_offset = name - base
            label = None
            if DESCRIPTOR.size <= name_offset < size:
                candidate = block[name_offset:].split(b"\0", 1)[0]
                if re.fullmatch(rb"[ -~]{1,80}", candidate):
                    label = candidate.decode("ascii")
            entries.append(dict(group=group, id=index, offset=offset, size=size, base=base,
                                init=init, process=process, name_pointer=name, embedded_name=label, crc_word=crc,
                                next_pointer=next_link, sha256=sha(block),
                                slot_capacity=rom * 1024, slot_state_capacity=ram * 1024,
                                layout_sdram_capacity=sdram * 1024))
    return entries


def initializer(text, name):
    match = re.search(r"\b" + re.escape(name) + r"\s*\[[^]]*\]\s*=\s*\{([^}]*)\}", text)
    if not match:
        raise ValueError(f"missing initializer {name}")
    return match[1]


def strings(text, name):
    return re.findall(r'"([^"\\]*)"', initializer(text, name))


def items(text, name):
    return [item.strip() for item in initializer(text, name).split(",") if item.strip()]


def identify(data):
    if data.startswith(b"!<arch>\n"):
        return {"format": "ar"}
    if data.startswith(b"FRMW") and len(data) >= 80:
        length, = struct.unpack_from("<I", data, 4)
        checksum, = struct.unpack_from("<H", data, 14)
        payload = memoryview(data)[48:]
        segments = list(struct.iter_unpack("<II", payload[:32]))
        return dict(format="FRMW", payload_size=length, checksum=checksum,
                    verified=length == len(payload) and checksum == sum(payload) & 0xFF
                    and all(32 <= offset <= len(payload) - size for offset, size in segments),
                    segments=[dict(kind=kind, offset=offset + 48, size=size)
                              for kind, (offset, size) in zip(("MCU", "DSP", "IR", "bank"), segments)])
    if len(data) >= 28:
        rom, rom_size, sdram, sdram_size, *markers = struct.unpack_from("<7I", data)
        if markers == [0x55555555, 0xAAAAAAAA, 0xA5A5A5A5]:
            return dict(format="application", rom_flash_address=rom, rom_size=rom_size,
                        sdram_flash_address=sdram, sdram_size=sdram_size,
                        verified=rom == 0x8001C and sdram == rom + rom_size
                        and len(data) == 28 + rom_size + sdram_size)
    return {"format": "raw_or_custom"}


def inventory(root):
    def read(command):
        return subprocess.check_output(command, cwd=root)

    revision = read(["git", "rev-parse", "HEAD"]).decode().strip()
    paths = [p.decode() for p in read(["git", "ls-tree", "-rz", "--name-only", "HEAD"]).split(b"\0") if p]
    counts = Counter("/".join(Path(path).parts[:2]) if len(Path(path).parts) > 2
                     else Path(path).parts[0] for path in paths)
    binary = []
    for path in paths:
        if Path(path).suffix.lower() in {".lib", ".bin", ".a", ".elf", ".o", ".exe", ".axf"}:
            data = (root / path).read_bytes()
            binary.append(dict(path=path, size=len(data), sha256=sha(data), **identify(data)))
    return dict(revision=revision, tracked_files=len(paths), counts=dict(sorted(counts.items())),
                binary_files=binary)


def main():
    import json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("mode", choices=("inventory", "modules", "catalog", "markdown", "thumb"))
    args = parser.parse_args()
    try:
        if args.mode == "inventory":
            result = inventory(args.root)
        else:
            data = read_array(args.root / "Components/Effects/ADSP_Algor.c")
            entries = parse(data)
            if args.mode in {"catalog", "markdown"}:
                from catalog import catalog
                result = catalog(args.root, data, entries)
                if args.mode == "markdown":
                    from catalog import markdown
                    print(markdown(result), end="")
                    return
            elif args.mode == "thumb":
                from thumb import report
                result = report(data, entries)
            else:
                result = dict(size=len(data), sha256=sha(data), tag_offset=TAG_OFFSET,
                              header_size=HEADER, entries=entries)
        json.dump(result, sys.stdout, ensure_ascii=False, indent=2)
        print()
    except (OSError, ValueError, ImportError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
