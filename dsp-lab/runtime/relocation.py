"""Relocate original overlay payloads to an STM32H743 execution base.

The original RT1052 slots are fixed addresses.  An overlay is not a flat
position-independent blob: it mixes PC-relative code, literal pools with
absolute pointers to its own tables, a scatter-load table and absolute
references to the preserved DTCM state slot.  This module applies only the
patches listed in an audited manifest and refuses incomplete manifests.
"""
from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
import struct

# STM32H743VIT6 memory, current revision of the reference manual (RM0433).
H743_REGIONS = {
    "ITCM": dict(base=0x00000000, size=64 * 1024, access="rx", dma=False),
    "DTCM": dict(base=0x20000000, size=128 * 1024, access="rw", dma=False),
    "AXI": dict(base=0x24000000, size=512 * 1024, access="rwx", dma=True),
    "D2": dict(base=0x30000000, size=288 * 1024, access="rw", dma=True),
    "D3": dict(base=0x38000000, size=64 * 1024, access="rw", dma=True),
    "FLASH": dict(base=0x08000000, size=2 * 1024 * 1024, access="rx", dma=False),
}

# Two relocation strategies.  ITCM keeps the upper half free for one overlay;
# SRAM AXI starts at its base.  Both are checked against the block size.
STRATEGIES = {
    "itcm": dict(base=0x00008000, capacity=0x00008000, region="ITCM",
                 executable=True, cacheable=False, dma_reachable=False),
    "axi": dict(base=0x24000000, capacity=0x00080000, region="AXI",
                executable=True, cacheable=True, dma_reachable=True),
}

AMP_STATE_BASE = 0x2001B400
AMP_STATE_SIZE = 6 * 1024

SCHEMA = "ampero-relocation-manifest/1"
PATCH_SCHEMA = "ampero-relocation-patches/1"
RELOCATABLE = {
    "descriptor_name": "descriptor name pointer into the overlay",
    "descriptor_init": "descriptor init entry (Thumb bit preserved)",
    "descriptor_process": "descriptor process entry (Thumb bit preserved)",
    "self_pointer_literal": "integer literal pool pointer into the overlay",
    "self_pointer_pool": "unreferenced word inside a literal pool pointing into the overlay",
    "self_pointer_table": "pointer table entry into the overlay",
    "scatter_source": "scatter-load source address inside the overlay",
    "scatter_function": "scatter-load copy/memset helper entry (Thumb bit preserved)",
}
PRESERVED = {
    "state_pointer": "absolute pointer to the preserved AMP DTCM state slot",
    "pc_relative_offset": "value added to PC at run time; moves with the block",
    "constant": "non-address constant",
    "constant_fp": "floating-point constant",
    "external_reference": "reference outside the overlay",
}


def sha256(data):
    return hashlib.sha256(bytes(data)).hexdigest()


def load_manifest(path):
    manifest = json.loads(path.read_text())
    if manifest.get("schema") != SCHEMA:
        raise ValueError(f"{path}: unsupported manifest schema")
    return manifest


def validate_manifest(manifest, block, group, model_id):
    origin = manifest.get("origin", {})
    if manifest.get("group") != group or manifest.get("id") != model_id:
        raise ValueError("manifest identifies another model")
    if origin.get("size") != len(block):
        raise ValueError("manifest size differs from payload")
    if origin.get("sha256") != sha256(block):
        raise ValueError("manifest hash differs from payload")
    if origin.get("base") != (manifest.get("descriptor") or {}).get("base"):
        raise ValueError("manifest origin base differs from descriptor base")
    return origin


def relocate(block, manifest, new_base, *, capacity=None):
    """Apply the manifest to a payload.  Returns (bytes, patch report)."""
    block = bytes(block)
    origin = validate_manifest(manifest, block, manifest["group"], manifest["id"])
    old_base = origin["base"]
    size = origin["size"]
    if new_base % 4 or not 0 <= new_base <= 0xFFFFFFFF - size:
        raise ValueError("new base must be 32-bit aligned and leave room for the block")
    if capacity is not None and size > capacity:
        raise ValueError("payload does not fit the destination capacity")
    if manifest.get("unresolved_critical"):
        raise ValueError("manifest has unresolved critical references: "
                         + ", ".join(hex(item["offset"]) if isinstance(item["offset"], int)
                                     else str(item["offset"])
                                     for item in manifest["unresolved_critical"]))
    delta = new_base - old_base
    data = bytearray(block)
    patches = []
    applied = {}
    for reference in sorted(manifest["references"], key=lambda item: item["offset"]):
        offset, old, kind = reference["offset"], reference["value"], reference["kind"]
        if kind in PRESERVED:
            continue
        if kind not in RELOCATABLE:
            raise ValueError(f"unsupported reference kind {kind!r} at {offset:#x}")
        if offset % 4 or offset + 4 > size:
            raise ValueError(f"unaligned or out-of-range patch at {offset:#x}")
        if struct.unpack_from("<I", block, offset)[0] != old:
            raise ValueError(f"payload differs from manifest at {offset:#x}")
        new = (old + delta) & 0xFFFFFFFF
        if offset in applied:
            if applied[offset] == new:
                continue
            raise ValueError(f"conflicting patches at {offset:#x}")
        if (new & 1) != (old & 1):
            raise ValueError("relocation changed the Thumb bit")
        if not new_base <= new <= new_base + size:
            raise ValueError("relocated pointer escapes the payload")
        struct.pack_into("<I", data, offset, new)
        applied[offset] = new
        patches.append(dict(offset=offset, original_bytes=block[offset:offset + 4].hex(),
                            patched_bytes=bytes(data[offset:offset + 4]).hex(),
                            address=old_base + offset, new_address=new_base + offset,
                            previous=old, value=new, kind=kind, confidence=reference["confidence"],
                            reason=RELOCATABLE[kind], evidence=reference.get("evidence", [])))
    relocated = bytes(data)
    report = dict(schema=PATCH_SCHEMA, group=manifest["group"], id=manifest["id"],
                  name=manifest.get("name"), old_base=old_base, new_base=new_base,
                  sha256_original=sha256(block), sha256_relocated=sha256(relocated),
                  size=size, patch_count=len(patches), patches=patches,
                  skipped_preserved=sum(1 for item in manifest["references"]
                                        if item["kind"] in PRESERVED),
                  manifest_sha256=sha256(json.dumps(manifest, sort_keys=True).encode()))
    return relocated, report


def deterministic(report_path, block, manifest, new_base):
    """Recompute a relocation and compare it with a stored report."""
    relocated, report = relocate(block, manifest, new_base)
    stored = json.loads(report_path.read_text())
    return stored == report, sha256(relocated)


@dataclass(frozen=True)
class RelocatedOverlay:
    """An overlay whose payload and descriptor entries use a new base."""

    model: dict
    code: bytes
    strategy: dict
    patches: dict

    @property
    def descriptor(self):
        return self.model["module"]

    @property
    def new_base(self):
        return self.strategy["base"]

    @classmethod
    def build(cls, store, group, model_id, manifest, name):
        strategy = STRATEGIES[name]
        overlay = store.overlay(group, model_id)
        block = bytes(overlay.code)
        relocated, report = relocate(block, manifest, strategy["base"],
                                     capacity=strategy["capacity"])
        model = deepcopy(overlay.model)
        module = model["module"]
        module["original_base"] = module["base"]
        module["original_init"] = module["init"]
        module["original_process"] = module["process"]
        module["base"] = strategy["base"]
        module["init"] = manifest["entry_points"]["init"] + strategy["base"] - module["original_base"]
        module["process"] = manifest["entry_points"]["process"] + strategy["base"] - module["original_base"]
        module["relocated_sha256"] = report["sha256_relocated"]
        return cls(model=model, code=relocated,
                   strategy=dict(strategy, name=name), patches=report)
