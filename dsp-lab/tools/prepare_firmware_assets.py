#!/usr/bin/env python3
"""Prepare local AMP overlay assets for the STM32H743 firmware.

The input payloads are produced locally by ``relocate_overlay.py`` and are
never committed.  This tool re-verifies the original package hash, the
analysis manifest, and the deterministic relocation before emitting C arrays
and an allow-list into the firmware's git-ignored ``assets/`` directory.

Exit status is non-zero when a selected model has an unresolved manifest, a
missing payload, or any hash/size/descriptor mismatch.  Models selected by
``priority``/``all`` whose payloads have not been generated yet are skipped
with a warning; if nothing remains, an empty allow-list is emitted only with
``--allow-empty``.
"""
from __future__ import annotations

import argparse
import binascii
import hashlib
import json
import sys
from pathlib import Path

SCHEMA = "ampero-relocation-manifest/1"
BASE = 0x00008000
CAPACITY = 0x00008000
STATE_BASE = 0x2001B400
STATE_SIZE = 0x1800
OVERLAY_BASE = 0x00008000
OVERLAY_SIZE = 0x00008000
MAGIC = 0x5555AAAA


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def c_string(text: str) -> str:
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    escaped = "".join(ch if 32 <= ord(ch) < 127 else "?" for ch in escaped)
    return f'"{escaped}"'


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def resolve_ids(root: Path, models: list[str], manifests_dir: Path) -> tuple[list[int], bool]:
    tokens = []
    for item in models:
        tokens.extend(part for part in item.split(",") if part)
    explicit = False
    ids: list[int] = []
    for token in tokens:
        lowered = token.casefold()
        if lowered == "priority":
            report = root / "dsp-lab" / "reports" / "m015_priority.json"
            if report.is_file():
                ids.extend(int(value) for value in load_json(report).get("models", []))
            else:
                ids.extend(manifest_ids(manifests_dir))
        elif lowered == "none":
            continue
        elif lowered == "all":
            ids.extend(manifest_ids(manifests_dir))
        else:
            explicit = True
            ids.append(int(token, 0))
    return sorted(set(ids)), explicit


def manifest_ids(manifests_dir: Path) -> list[int]:
    ids = []
    for path in manifests_dir.glob("AMP_*.json"):
        try:
            ids.append(int(path.stem.rsplit("_", 1)[1]))
        except (IndexError, ValueError):
            continue
    return ids


def default_params(store, model_id: int) -> list[int]:
    model = store.describe("AMP", model_id)
    values = [int(parameter["default"]) for parameter in model.get("parameters", [])]
    if len(values) > 15:
        raise ValueError(f"AMP:{model_id} has {len(values)} parameters, ABI allows 15")
    for parameter, value in zip(model.get("parameters", []), values):
        if not 0 <= value <= 0xFFFF:
            raise ValueError(f"AMP:{model_id} parameter {parameter['name']} out of range")
    return values + [0] * (15 - len(values))


def parameter_metadata(store, model_id: int) -> list[dict]:
    """Name, absolute maximum and default for each of the 15 ABI slots.

    A Sync parameter has two domains; the absolute maximum (sync on) is
    reported, while the default stays the catalog default.
    """
    model = store.describe("AMP", model_id)
    result: list[dict] = []
    for parameter in model.get("parameters", []):
        maximum = parameter["max"]
        if isinstance(maximum, dict):
            maximum = max(int(value) for value in maximum["sync_off_on"])
        name = str(parameter["name"])
        if not name:
            raise ValueError(f"AMP:{model_id}: empty parameter name")
        result.append(dict(name=name, max=int(maximum),
                           default=int(parameter["default"])))
    if len(result) > 15:
        raise ValueError(f"AMP:{model_id} has {len(result)} parameters, ABI allows 15")
    while len(result) < 15:
        result.append(dict(name="-", max=0, default=0))
    return result


def verify_payload(root: Path, model_id: int, manifest_path: Path, payload_path: Path,
                   patch_path: Path | None):
    from runtime import Store
    from runtime.relocation import relocate, validate_manifest

    manifest = load_json(manifest_path)
    if manifest.get("schema") != SCHEMA:
        raise ValueError(f"{manifest_path}: unsupported manifest schema")
    if manifest.get("group") != "AMP" or manifest.get("id") != model_id:
        raise ValueError(f"{manifest_path}: manifest identifies another model")
    for key in ("unresolved_critical", "unresolved"):
        unresolved = manifest.get(key) or []
        if unresolved:
            raise ValueError(f"{manifest_path}: unresolved references ({key}={len(unresolved)})")
    fit = manifest.get("strategy_fit")
    if fit is not None and "itcm" not in fit:
        raise ValueError(f"{manifest_path}: manifest does not mark the itcm strategy")

    store = Store(root)
    overlay = store.overlay("AMP", model_id)
    block = bytes(overlay.code)
    validate_manifest(manifest, block, "AMP", model_id)

    relocated, report = relocate(block, manifest, BASE, capacity=CAPACITY)
    payload = payload_path.read_bytes()
    if payload != relocated:
        raise ValueError(
            f"{payload_path}: bytes differ from the deterministic relocation "
            f"(expected {sha256_bytes(relocated)[:16]}, got {sha256_bytes(payload)[:16]})")
    if len(payload) != manifest["origin"]["size"]:
        raise ValueError(f"{payload_path}: size differs from the manifest")
    if len(payload) > CAPACITY:
        raise ValueError(f"{payload_path}: payload does not fit the 32 KiB ITCM window")

    if patch_path is not None and patch_path.is_file():
        patch_report = load_json(patch_path)
        if patch_report.get("sha256_relocated") != sha256_bytes(payload):
            raise ValueError(f"{patch_path}: relocated hash mismatch")
        if patch_report.get("size") != len(payload):
            raise ValueError(f"{patch_path}: relocated size mismatch")
        if patch_report.get("new_base") != BASE:
            raise ValueError(f"{patch_path}: unexpected relocation base")

    # Descriptor and entry points, in the relocated address space.
    import struct

    delta = BASE - int(manifest["origin"]["base"])
    name_pointer, init_pointer, process_pointer, magic, next_pointer = struct.unpack_from(
        "<5I", payload, 0)
    expected_name = int(manifest["descriptor"]["name"]) + delta
    expected_init = int(manifest["entry_points"]["init"]) + delta
    expected_process = int(manifest["entry_points"]["process"]) + delta
    if name_pointer != expected_name:
        raise ValueError(f"{payload_path}: descriptor name pointer mismatch")
    if init_pointer != expected_init:
        raise ValueError(f"{payload_path}: descriptor init pointer mismatch")
    if process_pointer != expected_process:
        raise ValueError(f"{payload_path}: descriptor process pointer mismatch")
    if magic != MAGIC or next_pointer != 0:
        raise ValueError(f"{payload_path}: descriptor magic/next mismatch")
    end = BASE + len(payload)
    for label, pointer in (("init", init_pointer), ("process", process_pointer)):
        if pointer & 1 == 0:
            raise ValueError(f"{payload_path}: {label} pointer has no Thumb bit")
        if not BASE <= (pointer & ~1) < end:
            raise ValueError(f"{payload_path}: {label} pointer escapes the overlay")
    if not BASE <= name_pointer < end:
        raise ValueError(f"{payload_path}: name pointer escapes the overlay")

    offset = name_pointer - BASE
    terminator = payload.find(b"\x00", offset)
    if terminator < 0:
        raise ValueError(f"{payload_path}: embedded name is not NUL terminated")
    embedded_name = payload[offset:terminator].decode("ascii", "replace")

    model = store.describe("AMP", model_id)
    return dict(
        manifest=manifest,
        payload=payload,
        report=report,
        model=model,
        defaults=default_params(store, model_id),
        parameters=parameter_metadata(store, model_id),
        embedded_name=embedded_name,
    )


def load_synthetic(path: Path) -> dict:
    """Load the JSON produced by build_synthetic_overlay.py and verify it."""
    import struct

    document = load_json(path)
    if document.get("schema") != "ampero-synthetic-asset/1":
        raise ValueError(f"{path}: unsupported synthetic asset schema")
    payload_path = Path(document["payload"])
    if not payload_path.is_file():
        raise ValueError(f"{path}: synthetic payload {payload_path} is missing")
    payload = payload_path.read_bytes()
    if len(payload) != int(document["payload_size"]):
        raise ValueError(f"{path}: synthetic payload size mismatch")
    if hashlib.sha256(payload).hexdigest() != document["payload_sha256"]:
        raise ValueError(f"{path}: synthetic payload SHA-256 mismatch")
    if (binascii.crc32(payload) & 0xFFFFFFFF) != int(document["payload_crc32"]):
        raise ValueError(f"{path}: synthetic payload CRC-32 mismatch")
    name_ptr, init_ptr, process_ptr, magic, next_ptr = struct.unpack_from(
        "<5I", payload, 0)
    base = int(document["base"])
    end = base + len(payload)
    if base != BASE or magic != MAGIC or next_ptr != 0:
        raise ValueError(f"{path}: synthetic descriptor mismatch")
    if not (BASE <= name_ptr < end and BASE <= (init_ptr & ~1) < end and
            BASE <= (process_ptr & ~1) < end):
        raise ValueError(f"{path}: synthetic descriptor pointer escapes the payload")
    if (init_ptr & 1) == 0 or (process_ptr & 1) == 0:
        raise ValueError(f"{path}: synthetic entry point has no Thumb bit")
    parameters = document["parameters"]
    defaults = document["defaults"]
    if len(parameters) != 15 or len(defaults) != 15:
        raise ValueError(f"{path}: synthetic asset must describe 15 parameters")
    return dict(
        model_id=int(document["model_id"]),
        display_name=str(document["display_name"]),
        manifest_name="synthetic",
        embedded_name=str(document["display_name"]),
        payload=payload,
        sha256=hashlib.sha256(payload).digest(),
        crc32=binascii.crc32(payload) & 0xFFFFFFFF,
        defaults=[int(value) for value in defaults],
        parameters=[dict(name=str(item["name"]), max=int(item["max"]),
                         default=int(item["default"])) for item in parameters],
        init_pointer=init_ptr,
        process_pointer=process_ptr,
        patch_count=0,
        original_size=len(payload),
    )


def generate_c(entries: list[dict], set_id: str, set_sha256: str) -> tuple[str, str]:
    lines: list[str] = []
    lines.append("/*")
    lines.append(" * Generated by dsp-lab/tools/prepare_firmware_assets.py.")
    lines.append(" * LOCAL, GIT-IGNORED ASSET FILE - do not commit.")
    lines.append(" */")
    lines.append('#include "amp_assets.h"')
    lines.append("")
    for entry in entries:
        model_id = entry["model_id"]
        lines.append(f"/* AMP:{model_id} {entry['display_name']} */")
        lines.append(f"static const char amp_name_{model_id}[] = {c_string(entry['display_name'])};")
        defaults = ", ".join(f"{value}u" for value in entry["defaults"])
        lines.append(f"static const uint16_t amp_defaults_{model_id}[15] = {{ {defaults} }};")
        lines.append(f"static const amp_param_meta amp_params_{model_id}[15] = {{")
        for parameter in entry["parameters"]:
            lines.append(
                f"    {{ {c_string(parameter['name'])}, {parameter['max']}u, "
                f"{parameter['default']}u }},")
        lines.append("};")
        payload = entry["payload"]
        lines.append(f"static const uint8_t amp_payload_{model_id}[{len(payload)}]")
        lines.append("    __attribute__((aligned(8))) = {")
        for start in range(0, len(payload), 12):
            chunk = payload[start:start + 12]
            lines.append("    " + ", ".join(f"0x{byte:02X}" for byte in chunk) + ",")
        lines.append("};")
        lines.append("")
    if entries:
        lines.append("const amp_asset amp_assets[] = {")
        for entry in entries:
            model_id = entry["model_id"]
            digest = ", ".join(f"0x{byte:02X}" for byte in entry["sha256"])
            lines.append(
                f"    {{ {model_id}u, 15u, amp_name_{model_id}, amp_defaults_{model_id}, "
                f"amp_params_{model_id}, amp_payload_{model_id}, {len(entry['payload'])}u, 0x{entry['crc32']:08X}u,")
            lines.append(f"      {{ {digest} }},")
            lines.append(
                f"      0x{entry['init_pointer']:08X}u, 0x{entry['process_pointer']:08X}u, "
                f"{entry['patch_count']}u, {entry['original_size']}u }},")
        lines.append("};")
        lines.append("const uint32_t amp_asset_count =")
        lines.append("    (uint32_t)(sizeof(amp_assets) / sizeof(amp_assets[0]));")
    else:
        lines.append("const amp_asset amp_assets[1] = {{0}};")
        lines.append("const uint32_t amp_asset_count = 0u;")
    lines.append("")
    source = "\n".join(lines)

    header = f"""/*
 * Generated by dsp-lab/tools/prepare_firmware_assets.py.
 * LOCAL, GIT-IGNORED ASSET FILE - do not commit.
 */
#ifndef AMP_ASSETS_H
#define AMP_ASSETS_H

#include <stdint.h>

#define AMP_ASSET_SET_ID {c_string(set_id)}
#define AMP_ASSET_SET_SHA256 {c_string(set_sha256)}
#define AMP_ASSET_STATE_BASE 0x{STATE_BASE:08X}u
#define AMP_ASSET_STATE_SIZE 0x{STATE_SIZE:04X}u
#define AMP_ASSET_OVERLAY_BASE 0x{OVERLAY_BASE:08X}u
#define AMP_ASSET_OVERLAY_SIZE 0x{OVERLAY_SIZE:04X}u

typedef struct {{
    const char *name;
    uint16_t max;
    uint16_t default_value;
}} amp_param_meta;

typedef struct {{
    uint16_t model_id;
    uint16_t parameter_count;
    const char *name;
    const uint16_t *defaults;
    const amp_param_meta *params;
    const uint8_t *payload;
    uint32_t size;
    uint32_t crc32;
    uint8_t sha256[32];
    uint32_t init;
    uint32_t process;
    uint32_t patch_count;
    uint32_t original_size;
}} amp_asset;

extern const amp_asset amp_assets[];
extern const uint32_t amp_asset_count;

#endif /* AMP_ASSETS_H */
"""
    return header, source


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--models", nargs="+", default=["priority"],
                        help="priority, all, or one or more numeric AMP ids")
    parser.add_argument("--target-dir", type=Path, default=None)
    parser.add_argument("--overlays", type=Path, default=None)
    parser.add_argument("--manifests", type=Path, default=None)
    parser.add_argument("--allow-empty", action="store_true")
    parser.add_argument("--synthetic-json", type=Path,
                        help="test-only synthetic asset description")
    parser.add_argument("--profile", default="",
                        help="asset profile name recorded in the manifest")
    parser.add_argument("--require-count", type=int, default=None,
                        help="fail unless exactly this many assets are emitted")
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)

    root = args.root.resolve()
    lab = root / "dsp-lab"
    target_dir = args.target_dir or (lab / "targets" / "stm32h743" / "assets")
    overlays_dir = args.overlays or (lab / "build" / "overlays")
    manifests_dir = args.manifests or (lab / "reports" / "relocation" / "manifests")
    patch_dir = lab / "build" / "reports"

    sys.path.insert(0, str(lab))
    sys.path.insert(0, str(lab / "tools"))

    try:
        ids, explicit = resolve_ids(root, args.models, manifests_dir)
        entries = []
        skipped = []
        for model_id in ids:
            manifest_path = manifests_dir / f"AMP_{model_id}.json"
            payload_path = overlays_dir / f"AMP_{model_id}_itcm.bin"
            patch_path = patch_dir / f"AMP_{model_id}_itcm.patches.json"
            if not manifest_path.is_file():
                if payload_path.is_file():
                    raise ValueError(
                        f"AMP:{model_id}: payload {payload_path} exists but the "
                        f"manifest {manifest_path} is missing")
                message = f"AMP:{model_id}: manifest and payload not generated"
                if explicit:
                    raise ValueError(message)
                skipped.append(message)
                if args.verbose:
                    print(f"skip {message}", file=sys.stderr)
                continue
            if not payload_path.is_file():
                message = f"AMP:{model_id}: manifest present but payload not generated"
                if explicit:
                    raise ValueError(message)
                skipped.append(message)
                if args.verbose:
                    print(f"skip {message}", file=sys.stderr)
                continue
            verified = verify_payload(root, model_id, manifest_path, payload_path, patch_path)
            payload = verified["payload"]
            descriptor_init = int.from_bytes(payload[4:8], "little")
            descriptor_process = int.from_bytes(payload[8:12], "little")
            entries.append(dict(
                model_id=model_id,
                display_name=verified["model"]["display_name"],
                manifest_name=verified["manifest"]["name"],
                embedded_name=verified["embedded_name"],
                payload=payload,
                sha256=hashlib.sha256(payload).digest(),
                crc32=binascii.crc32(payload) & 0xFFFFFFFF,
                defaults=verified["defaults"],
                parameters=verified["parameters"],
                init_pointer=descriptor_init,
                process_pointer=descriptor_process,
                patch_count=int(verified["report"]["patch_count"]),
                original_size=int(verified["manifest"]["origin"]["size"]),
            ))

        if args.synthetic_json is not None:
            synthetic = load_synthetic(args.synthetic_json)
            if any(entry["model_id"] == synthetic["model_id"] for entry in entries):
                raise ValueError(
                    f"synthetic model id {synthetic['model_id']} collides with an AMP asset")
            entries.append(synthetic)

        if not entries and not args.allow_empty:
            raise ValueError("no assets selected; pass --allow-empty to emit an empty allow-list")
        if args.require_count is not None and len(entries) != args.require_count:
            raise ValueError(
                f"asset profile requires {args.require_count} assets, got {len(entries)}")

        entries.sort(key=lambda item: item["model_id"])
        digest = hashlib.sha256()
        for entry in entries:
            digest.update(entry["model_id"].to_bytes(2, "little"))
            digest.update(entry["sha256"])
            digest.update(len(entry["payload"]).to_bytes(4, "little"))
        set_sha256 = digest.hexdigest()
        set_id = f"assets:{set_sha256[:12]}" if entries else "assets:empty"
        header, source = generate_c(entries, set_id, set_sha256)

        target_dir.mkdir(parents=True, exist_ok=True)
        if not args.check_only:
            for name, text in (("amp_assets.h", header), ("amp_assets.c", source)):
                path = target_dir / name
                if path.is_file() and path.read_text(encoding="utf-8") == text:
                    continue  # keep timestamps stable for incremental builds
                temporary = path.with_suffix(path.suffix + ".tmp")
                temporary.write_text(text, encoding="utf-8", newline="\n")
                temporary.replace(path)

        summary = dict(
            count=len(entries),
            set_id=set_id,
            set_sha256=set_sha256,
            target_dir=str(target_dir),
            profile=args.profile,
            assets=[dict(model_id=entry["model_id"], name=entry["display_name"],
                         size=len(entry["payload"]), sha256=entry["sha256"].hex(),
                         init=entry["init_pointer"], process=entry["process_pointer"],
                         patches=entry["patch_count"],
                         parameters=[dict(name=item["name"], max=item["max"],
                                          default=item["default"])
                                     for item in entry["parameters"]])
                    for entry in entries],
            skipped=skipped,
        )
        manifest = dict(
            schema="ampero-firmware-assets/1",
            profile=args.profile,
            count=len(entries),
            set_id=set_id,
            set_sha256=set_sha256,
            state_base=f"0x{STATE_BASE:08X}",
            state_size=f"0x{STATE_SIZE:04X}",
            overlay_base=f"0x{OVERLAY_BASE:08X}",
            overlay_size=f"0x{OVERLAY_SIZE:04X}",
            assets=summary["assets"],
            skipped=skipped,
            note=("generated local asset set; do not commit payloads"
                  if entries else "empty allow-list: every LOAD is refused"),
        )
        if not args.check_only:
            (target_dir / "amp_assets_manifest.json").write_text(
                json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8")
        print(json.dumps(summary, ensure_ascii=False))
        return 0
    except (OSError, ValueError, KeyError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
