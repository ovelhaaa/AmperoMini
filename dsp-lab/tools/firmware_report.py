#!/usr/bin/env python3
"""Extract machine-readable firmware build/resource data from an ELF build."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
DEFAULT = LAB / "targets" / "stm32h743" / "build"


def run(command):
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit(f"command failed: {' '.join(command)}\n{result.stderr}")
    return result.stdout


def readelf_sections(elf, readelf):
    text = run([readelf, "-S", "-W", str(elf)])
    pattern = re.compile(
        r"^\s*\[\s*\d+\]\s+(\S+)\s+(\S+)\s+([0-9A-Fa-f]+)\s+([0-9A-Fa-f]+)\s+"
        r"([0-9A-Fa-f]+)\s+([0-9A-Fa-f]+)\s+(\S*)\s+")
    sections = {}
    for line in text.splitlines():
        match = pattern.match(line)
        if match:
            name, kind, address, offset, size, entry, flags = match.groups()
            sections[name] = dict(type=kind, address=int(address, 16),
                                  size=int(size, 16), flags=flags)
    return sections


def symbols(elf, nm):
    text = run([nm, "-S", "--size-sort", str(elf)])
    result = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 4:
            try:
                result[parts[3]] = dict(address=int(parts[0], 16),
                                        size=int(parts[1], 16),
                                        kind=parts[2])
            except ValueError:
                continue
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, default=DEFAULT)
    parser.add_argument("--out", type=Path,
                        default=LAB / "reports" / "m16_firmware.json")
    parser.add_argument("--readelf", default="arm-none-eabi-readelf")
    parser.add_argument("--nm", default="arm-none-eabi-nm")
    parser.add_argument("--size", default="arm-none-eabi-size")
    parser.add_argument("--profile", default=None)
    args = parser.parse_args()
    elf = args.build / "firmware.elf"
    if not elf.is_file():
        print(f"error: missing {elf}")
        return 1
    sections = readelf_sections(elf, args.readelf)
    symbols_map = symbols(elf, args.nm)
    size_text = run([args.size, "--format=berkeley", str(elf)])
    size_values = {}
    for line in size_text.splitlines():
        parts = line.split()
        if len(parts) >= 4 and parts[0].isdigit():
            size_values = dict(text=int(parts[0]), data=int(parts[1]),
                               bss=int(parts[2]), dec=int(parts[3]))
    manifest_path = args.build / "generated" / "assets" / "amp_assets_manifest.json"
    manifest = (json.loads(manifest_path.read_text(encoding="utf-8"))
                if manifest_path.is_file() else None)
    interesting = (".text", ".rodata", ".data", ".bss", ".overlay_window",
                   ".amp_state", ".stack", ".fault_stack", ".dtcm_scratch")
    document = dict(
        schema="ampero-m16-firmware/1",
        physical_execution=False,
        profile=args.profile or (manifest or {}).get("profile"),
        asset_count=(manifest or {}).get("count"),
        asset_set_sha256=(manifest or {}).get("set_sha256"),
        size=size_values,
        sections={name: sections[name] for name in interesting if name in sections},
        symbols={name: symbols_map[name] for name in
                 ("amp_overlay_window", "amp_state", "main_stack", "fault_stack",
                  "dtcm_scratch", "s_cab_state")
                 if name in symbols_map},
        note="compilation/link data, not silicon measurements",
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(dict(profile=document["profile"],
                          assets=document["asset_count"],
                          text=size_values.get("text"),
                          bss=size_values.get("bss"),
                          output=str(args.out)), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
