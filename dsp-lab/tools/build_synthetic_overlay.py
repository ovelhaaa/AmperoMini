#!/usr/bin/env python3
"""Build the synthetic AMP-ABI payload used by the test-only firmware profile.

This does not use or reproduce any vendor algorithm.  It compiles
``targets/stm32h743/test_assets/synthetic_overlay.c`` at 0x00008000, extracts the
raw payload, verifies the descriptor, and writes a JSON description consumed by
``prepare_firmware_assets.py --synthetic-json``.
"""
from __future__ import annotations

import argparse
import binascii
import hashlib
import json
import shutil
import struct
import subprocess
import sys
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
TARGET = LAB / "targets" / "stm32h743"
SOURCE = TARGET / "test_assets" / "synthetic_overlay.c"
LINKER = TARGET / "test_assets" / "synthetic_link.ld"
BASE = 0x00008000
MAGIC = 0x5555AAAA
MODEL_ID = 0xFF00
NAME = "Synthetic Loopback"


def run(command: list[str]) -> None:
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit(
            f"command failed ({result.returncode}): {' '.join(command)}\n"
            f"{result.stdout}\n{result.stderr}")


def c_string(data: bytes, offset: int) -> str:
    end = data.find(b"\x00", offset)
    if end < 0:
        raise ValueError("unterminated name in synthetic descriptor")
    return data[offset:end].decode("ascii", "replace")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cc", default="arm-none-eabi-gcc")
    parser.add_argument("--objcopy", default=None)
    parser.add_argument("--out", type=Path,
                        default=LAB / "build" / "synthetic" / "synthetic_overlay.bin")
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args(argv)

    cc = shutil.which(args.cc)
    if cc is None:
        print(f"error: compiler not found: {args.cc}", file=sys.stderr)
        return 1
    objcopy_name = args.objcopy or str(Path(cc).with_name(
        "arm-none-eabi-objcopy" if "arm-none-eabi" in Path(cc).name else "objcopy"))
    objcopy = shutil.which(objcopy_name) or objcopy_name

    out = args.out.resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    elf = out.with_suffix(".elf")
    run([cc, "-mcpu=cortex-m7", "-mthumb", "-mfpu=fpv5-d16", "-mfloat-abi=hard",
         "-O2", "-ffreestanding", "-fno-common",
         "-fno-builtin", "-Wall", "-Wextra", "-std=gnu11",
         "-nostdlib", f"-T{LINKER}", "-Wl,--build-id=none",
         "-o", str(elf), str(SOURCE)])
    run([objcopy, "-O", "binary", str(elf), str(out)])
    payload = out.read_bytes()
    if len(payload) < 20 or len(payload) > 0x8000:
        print(f"error: payload size {len(payload)} is outside 20..32768", file=sys.stderr)
        return 1
    # amp_load() rejects any payload whose size is not a multiple of four.
    # The linker script pads .payload with ALIGN(4); this is the independent
    # check that the generated artifact satisfies the real loader contract.
    if len(payload) % 4 != 0:
        print(f"error: payload size {len(payload)} is not a multiple of 4",
              file=sys.stderr)
        return 1
    name_ptr, init_ptr, process_ptr, magic, next_ptr = struct.unpack_from("<5I", payload, 0)
    end = BASE + len(payload)
    if magic != MAGIC or next_ptr != 0:
        print("error: synthetic descriptor magic/next mismatch", file=sys.stderr)
        return 1
    if not (BASE <= name_ptr < end and BASE <= (init_ptr & ~1) < end and
            BASE <= (process_ptr & ~1) < end):
        print("error: synthetic descriptor pointer escapes the payload", file=sys.stderr)
        return 1
    if not (init_ptr & 1) or not (process_ptr & 1):
        print("error: synthetic entry point has no Thumb bit", file=sys.stderr)
        return 1
    name = c_string(payload, name_ptr - BASE)
    if name != NAME:
        print(f"warning: embedded name {name!r} differs from {NAME!r}", file=sys.stderr)
    crc32 = binascii.crc32(payload) & 0xFFFFFFFF

    parameters = [dict(name="Volume", max=100, default=50)]
    parameters += [dict(name="-", max=0, default=0) for _ in range(14)]
    document = dict(
        schema="ampero-synthetic-asset/1",
        model_id=MODEL_ID,
        display_name=name,
        payload=str(out),
        payload_sha256=hashlib.sha256(payload).hexdigest(),
        payload_crc32=crc32,
        payload_size=len(payload),
        base=BASE,
        init_pointer=init_ptr,
        process_pointer=process_ptr,
        original_size=len(payload),
        patch_count=0,
        defaults=[parameter["default"] for parameter in parameters],
        parameters=parameters,
        note="synthetic test-only overlay; no vendor code or data",
    )
    json_out = args.json_out or out.with_suffix(".json")
    json_out.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(dict(payload=str(out), size=len(payload),
                          sha256=document["payload_sha256"],
                          crc32=document["payload_crc32"],
                          init=init_ptr, process=process_ptr,
                          json=str(json_out)), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
