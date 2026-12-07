#!/usr/bin/env python3
"""Fail the firmware build if the memory layout is not exactly as specified.

Checks the linker map MEMORY regions, ELF section addresses/sizes, and the
``_estack``/state symbols.  Run automatically after every link and available
as the ``check_map`` CMake target.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

EXPECTED_REGIONS = {
    "FLASH": (0x08000000, 0x00200000),
    "ITCM_LOW": (0x00000000, 0x00008000),
    "ITCM_OVERLAY": (0x00008000, 0x00008000),
    "DTCM_LOW": (0x20000000, 0x0001B400),
    "AMP_STATE": (0x2001B400, 0x00001800),
    "DTCM_MID": (0x2001CC00, 0x00001400),
    "STACK": (0x2001E000, 0x00002000),
    "AXI": (0x24000000, 0x00080000),
    "D2": (0x30000000, 0x00048000),
    "D3": (0x38000000, 0x00010000),
}

STATE_BASE = 0x2001B400
STATE_SIZE = 0x1800
OVERLAY_BASE = 0x8000
OVERLAY_SIZE = 0x8000
STACK_BASE = 0x2001E000
STACK_TOP = 0x20020000
AXI_BASE = 0x24000000
AXI_END = 0x24080000


class Failure(Exception):
    pass


def run(command: list[str]) -> str:
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        raise Failure(f"command failed: {' '.join(command)}\n{result.stderr}")
    return result.stdout


def parse_regions(map_text: str) -> dict[str, tuple[int, int]]:
    regions: dict[str, tuple[int, int]] = {}
    in_table = False
    for line in map_text.splitlines():
        if "Memory Configuration" in line:
            in_table = True
            continue
        if not in_table:
            continue
        stripped = line.strip()
        if not stripped or stripped.startswith("Name"):
            if regions and not stripped:
                break
            continue
        match = re.match(r"^(\S+)\s+(0x[0-9A-Fa-f]+)\s+(0x[0-9A-Fa-f]+)\s+(\S*)$",
                         stripped)
        if match:
            regions[match.group(1)] = (int(match.group(2), 16), int(match.group(3), 16))
        elif regions:
            break
    if not regions:
        raise Failure("could not find a Memory Configuration table in the map")
    return regions


def parse_sections(readelf_text: str) -> dict[str, dict]:
    sections: dict[str, dict] = {}
    pattern = re.compile(
        r"^\s*\[\s*\d+\]\s+(\S+)\s+(\S+)\s+([0-9A-Fa-f]+)\s+([0-9A-Fa-f]+)\s+"
        r"([0-9A-Fa-f]+)\s+([0-9A-Fa-f]+)\s+(\S*)\s+")
    for line in readelf_text.splitlines():
        match = pattern.match(line)
        if not match:
            continue
        name, kind, address, offset, size, entry, flags = match.groups()
        sections[name] = dict(
            name=name, type=kind, address=int(address, 16), offset=int(offset, 16),
            size=int(size, 16), entry=int(entry, 16), flags=flags,
        )
    if not sections:
        raise Failure("could not parse readelf section headers")
    return sections


def parse_symbols(nm_text: str) -> dict[str, int]:
    symbols: dict[str, int] = {}
    for line in nm_text.splitlines():
        parts = line.split()
        if len(parts) >= 3:
            try:
                symbols[parts[2]] = int(parts[0], 16)
            except ValueError:
                continue
    return symbols


def require(condition: bool, message: str) -> None:
    if not condition:
        raise Failure(message)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--elf", type=Path, required=True)
    parser.add_argument("--map", type=Path, required=True)
    parser.add_argument("--readelf", default="arm-none-eabi-readelf")
    parser.add_argument("--nm", default="arm-none-eabi-nm")
    args = parser.parse_args(argv)

    try:
        require(args.elf.is_file(), f"missing ELF: {args.elf}")
        require(args.map.is_file(), f"missing map: {args.map}")
        regions = parse_regions(args.map.read_text(encoding="utf-8", errors="replace"))
        sections = parse_sections(run([args.readelf, "-S", "-W", str(args.elf)]))
        symbols = parse_symbols(run([args.nm, "-n", str(args.elf)]))

        for name, expected in EXPECTED_REGIONS.items():
            require(name in regions, f"map is missing MEMORY region {name}")
            require(regions[name] == expected,
                    f"region {name} is {regions[name][0]:#x}/{regions[name][1]:#x}, "
                    f"expected {expected[0]:#x}/{expected[1]:#x}")

        names = list(regions)
        for index, left in enumerate(names):
            left_base, left_size = regions[left]
            for right in names[index + 1:]:
                right_base, right_size = regions[right]
                require(left_base + left_size <= right_base or
                        right_base + right_size <= left_base,
                        f"memory regions {left} and {right} overlap")

        state = sections.get(".amp_state")
        require(state is not None, "ELF has no .amp_state section")
        require(state["type"] == "NOBITS", ".amp_state must be NOBITS/NOLOAD")
        require(state["address"] == STATE_BASE,
                f".amp_state at {state['address']:#x}, expected {STATE_BASE:#x}")
        require(state["size"] == STATE_SIZE,
                f".amp_state size {state['size']:#x}, expected {STATE_SIZE:#x}")

        overlay = sections.get(".overlay_window")
        require(overlay is not None, "ELF has no .overlay_window section")
        require(overlay["address"] == OVERLAY_BASE,
                f".overlay_window at {overlay['address']:#x}, expected {OVERLAY_BASE:#x}")
        require(overlay["size"] == OVERLAY_SIZE,
                f".overlay_window size {overlay['size']:#x}, expected {OVERLAY_SIZE:#x}")

        stack = sections.get(".stack")
        require(stack is not None, "ELF has no .stack section")
        require(stack["address"] >= 0x2001CC00,
                f".stack starts at {stack['address']:#x}, inside the AMP state slot")
        require(stack["address"] + stack["size"] <= STACK_TOP,
                ".stack overflows DTCM")
        require(stack["size"] == STACK_TOP - STACK_BASE,
                f".stack size {stack['size']:#x}, expected {STACK_TOP - STACK_BASE:#x}")

        fault_stack = sections.get(".fault_stack")
        require(fault_stack is not None, "ELF has no .fault_stack section")
        require(fault_stack["address"] >= 0x20000000 and
                fault_stack["address"] + fault_stack["size"] <= STATE_BASE,
                "fault stack overlaps the AMP state slot")

        scratch = sections.get(".dtcm_scratch")
        require(scratch is not None, "ELF has no .dtcm_scratch section")
        require(scratch["type"] == "NOBITS", ".dtcm_scratch must be NOBITS/NOLOAD")
        require(scratch["address"] == 0x2001CC00,
                f".dtcm_scratch at {scratch['address']:#x}, expected 0x2001cc00")
        require(scratch["size"] == 0x1000,
                f".dtcm_scratch size {scratch['size']:#x}, expected 0x1000")
        require(scratch["address"] + scratch["size"] <= STACK_BASE,
                ".dtcm_scratch overlaps the main stack")

        vector = sections.get(".isr_vector")
        require(vector is not None and vector["address"] == 0x08000000,
                ".isr_vector must be at 0x08000000")

        for name in (".data", ".bss"):
            section = sections.get(name)
            require(section is not None, f"ELF has no {name} section")
            require(AXI_BASE <= section["address"] and
                    section["address"] + section["size"] <= AXI_END,
                    f"{name} is outside AXI SRAM")

        allocated = [section for section in sections.values()
                     if "A" in section["flags"] and section["size"] > 0 and
                     section["type"] != "NULL"]
        allocated.sort(key=lambda section: section["address"])
        for left, right in zip(allocated, allocated[1:]):
            require(left["address"] + left["size"] <= right["address"],
                    f"sections {left['name']} and {right['name']} overlap")

        require(symbols.get("_estack") == STACK_TOP,
                f"_estack is {symbols.get('_estack')}, expected {STACK_TOP:#x}")
        require(symbols.get("_sstack") == STACK_BASE,
                f"_sstack is {symbols.get('_sstack')}, expected {STACK_BASE:#x}")
        require(symbols.get("_samp_state") == STATE_BASE,
                f"_samp_state is {symbols.get('_samp_state')}, expected {STATE_BASE:#x}")
        require(symbols.get("_eamp_state") == STATE_BASE + STATE_SIZE,
                f"_eamp_state is {symbols.get('_eamp_state')}, expected "
                f"{STATE_BASE + STATE_SIZE:#x}")
        require(symbols.get("_soverlay") == OVERLAY_BASE,
                f"_soverlay is {symbols.get('_soverlay')}, expected {OVERLAY_BASE:#x}")
        require(symbols.get("_efault_stack") is not None and
                symbols["_efault_stack"] <= STATE_BASE,
                "fault stack top overlaps the AMP state slot")

        print(f"check_map: PASS ({len(regions)} regions, {len(sections)} sections)")
        print(f"  .amp_state       {state['address']:#010x} + {state['size']:#x}")
        print(f"  .overlay_window  {overlay['address']:#010x} + {overlay['size']:#x}")
        print(f"  .stack           {stack['address']:#010x} + {stack['size']:#x}")
        print(f"  .fault_stack     {fault_stack['address']:#010x} + {fault_stack['size']:#x}")
        print(f"  .dtcm_scratch    {scratch['address']:#010x} + {scratch['size']:#x}")
        return 0
    except Failure as error:
        print(f"check_map: FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
