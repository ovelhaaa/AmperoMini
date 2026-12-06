"""Analyze how an original overlay uses addresses before relocation.

The tool combines a Capstone traversal with optional Unicorn instrumentation.
It does not assume that every 32-bit word whose value falls inside the overlay
is a pointer: descriptor fields, scatter-load records, literal pools and
observed memory use are separate evidence classes, and anything unresolved is
reported instead of patched.
"""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import struct
import sys

import capstone

LAB = Path(__file__).resolve().parents[1]
ROOT = LAB.parent
sys.path.insert(0, str(LAB / "tools"))
sys.path.insert(0, str(LAB))

from audit import parse, read_array, sha  # noqa: E402
from runtime.memory_map import AMP_STATE_BASE, AMP_STATE_SIZE, STATE_KIB  # noqa: E402
from runtime.relocation import SCHEMA, STRATEGIES, sha256  # noqa: E402

A = capstone.arm
PC = A.ARM_REG_PC
MEM, IMM, REG = A.ARM_OP_MEM, A.ARM_OP_IMM, A.ARM_OP_REG

# RT1052 memory classes used to classify literal values.
ITCM = (0x00000000, 0x00080000)
DTCM = (0x20000000, 0x20020000)
OCRAM = (0x20200000, 0x20400000)
SDRAM = (0x80000000, 0x82000000)
FLASH = (0x60000000, 0x64000000)
PERIPHERAL = (0x40000000, 0x60000000)

THUMB_FLAG = 1


def within(value, region):
    return region[0] <= value < region[1]


def state_slot(group):
    base = 0x20000000 + STATE_KIB[group] * 1024
    return base, base + STATE_KIB[group] * 1024


def decoder():
    machine = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB | capstone.CS_MODE_MCLASS)
    machine.detail = True
    return machine


class Traversal:
    """Function-based linear decoding with Capstone IT-state tracking."""

    def __init__(self, block, base, size, roots, md):
        self.block, self.base, self.size, self.md = block, base, size, md
        self.insns = {}
        self.order = []
        self.functions = {}
        self.calls = set()
        self.indirect = []
        self.literal_sites = []
        self.targets = set()
        self.index = {}
        self.work = sorted(set(roots))
        self.done = set()
        self._run()

    def slice_at(self, address):
        return self.block[address - self.base:]

    def _run(self):
        while self.work:
            start = self.work.pop()
            if start in self.done:
                continue
            self.done.add(start)
            offset = start - self.base
            if not 20 <= offset < self.size or start % 2:
                continue
            instructions = []
            for ins in self.md.disasm(self.slice_at(start), start):
                if ins.id == 0 or ins.address in self.insns or ins.address in self.targets:
                    break
                instructions.append(ins)
                for operand in ins.operands:
                    if operand.type == MEM and operand.mem.base == PC:
                        target = ((ins.address + 4) & ~3) + operand.mem.disp
                        if self.base <= target < self.base + self.size:
                            self.literal_sites.append((ins.address, ins.mnemonic, ins.op_str, target))
                            self.targets.add(target)
                self._follow(ins)
                if self._terminates(ins):
                    break
            self.functions[start] = [ins.address for ins in instructions]
            for ins in instructions:
                self.insns[ins.address] = ins
                self.index[ins.address] = len(self.order)
                self.order.append(ins)

    def _follow(self, ins):
        mnemonic, operands = ins.mnemonic, ins.operands
        first = operands[0] if operands else None
        if mnemonic.startswith(("bx", "blx")) and first is not None and first.type == REG:
            self.indirect.append((ins.address, mnemonic, ins.op_str))
            return
        if mnemonic.startswith(("tbb", "tbh")):
            self.indirect.append((ins.address, mnemonic, ins.op_str))
            return
        if mnemonic.startswith("bl") and first is not None and first.type == IMM:
            self.work.append(first.imm)
        if mnemonic in ("b", "b.w") and first is not None and first.type == IMM:
            self.work.append(first.imm)

    @staticmethod
    def _terminates(ins):
        mnemonic, operands = ins.mnemonic, ins.operands
        if mnemonic.startswith(("bx", "tbb", "tbh")) or mnemonic in ("udf", "udf.w"):
            return True
        if ("pop" in mnemonic or "ldm" in mnemonic) and "pc" in ins.op_str:
            return True
        if mnemonic in ("b", "b.w") and operands and operands[0].type == IMM:
            return True
        return False


def literal_values(traversal):
    values = {}
    for site, mnemonic, op_str, target in traversal.literal_sites:
        if target in values:
            continue
        value = struct.unpack_from("<I", traversal.block, target - traversal.base)[0]
        values[target] = dict(target=target, value=value, mnemonic=mnemonic, site=site, op_str=op_str)
    return values


def _writes(ins, register):
    if not ins.operands:
        return False
    first = ins.operands[0]
    if first.type != REG or first.reg != register:
        return False
    return not ins.mnemonic.startswith(("cmp", "tst", "cmn", "teq"))


def _uses_register(ins, register):
    for operand in ins.operands:
        if operand.type == REG and operand.reg == register:
            return True
        if operand.type == MEM and (operand.mem.base == register or operand.mem.index == register):
            return True
    return False


def local_use(traversal, site, register, window=28):
    """Classify how a register loaded from a literal is consumed."""
    order = traversal.order
    index = traversal.index.get(site)
    if index is None:
        return "unknown", None
    for ins in order[index + 1:index + 1 + window]:
        if ins.address - site > 160:
            break
        if ins.mnemonic in ("b", "b.w") and ins.operands and ins.operands[0].type == IMM:
            break
        for operand in ins.operands:
            if operand.type == MEM and (operand.mem.base == register or operand.mem.index == register):
                return "address", ins
        if ins.mnemonic.startswith(("bx", "blx")):
            if _uses_register(ins, register):
                return "code_pointer", ins
        if ins.mnemonic.startswith("add") and "pc" in ins.op_str and _uses_register(ins, register):
            return "pc_offset", ins
        if ins.mnemonic.startswith("vmov") and _uses_register(ins, register):
            return "fp_constant", ins
        if ins.mnemonic.startswith(("str", "stm", "push")):
            if _uses_register(ins, register):
                return "stored", ins
        if ins.mnemonic in ("mov", "mov.w") and ins.operands[0].type == REG and _uses_register(ins, register):
            register = ins.operands[0].reg
            continue
        if _writes(ins, register):
            return "overwritten", ins
    return "unknown", None


def find_scatter_tables(traversal, group):
    """Locate the scatter-load records that initialize the DTCM state slot."""
    block, base = traversal.block, traversal.base
    low, high = state_slot(group)
    records = []
    for offset in range(20, len(block) - 15, 4):
        source, destination, length, function = struct.unpack_from("<4I", block, offset)
        if not (base <= source <= base + len(block)):
            continue
        if not low <= destination < high:
            continue
        if not 0 < length <= 0x100000:
            continue
        if not base <= function <= base + len(block):
            continue
        records.append(dict(offset=offset, source=source, destination=destination,
                            length=length, function=function))
    tables = []
    for record in records:
        if tables and record["offset"] == tables[-1][-1]["offset"] + 16:
            tables[-1].append(record)
        else:
            tables.append([record])
    return [table for table in tables if len(table) >= 1]


def classify(store, group, model_id, *, dynamic=None):
    overlay = store.overlay(group, model_id)
    block = bytes(overlay.code)
    descriptor = overlay.descriptor
    base, size = descriptor["base"], descriptor["size"]
    md = decoder()
    roots = [descriptor["init"] & ~1, descriptor["process"] & ~1, base + 20]
    # Executed addresses are instruction boundaries; anchoring there recovers
    # functions reached only through function pointers on the observed paths.
    if dynamic:
        roots.extend(address for address in dynamic.get("executed", ())
                     if base <= address < base + size)
    traversal = Traversal(block, base, size, roots, md)
    values = literal_values(traversal)
    scatter = find_scatter_tables(traversal, group)
    low, high = state_slot(group)
    reads = set(dynamic.get("reads", ())) if dynamic else set()
    writes = set(dynamic.get("writes", ())) if dynamic else set()

    instructions = set()
    for address, ins in traversal.insns.items():
        for byte in range(ins.size):
            instructions.add(address + byte)

    references = []
    unresolved = []
    pools = sorted(values)

    def add(offset, value, kind, confidence, evidence, action="relocate"):
        references.append(dict(offset=offset, address=base + offset, value=value, kind=kind,
                               action=action, confidence=confidence, evidence=evidence))

    # Descriptor fields.
    for offset, kind, label in ((0, "descriptor_name", "name"), (4, "descriptor_init", "init"),
                                (8, "descriptor_process", "process")):
        value = struct.unpack_from("<I", block, offset)[0]
        if base <= value <= base + size:
            add(offset, value, kind, "confirmed", [dict(type="descriptor", field=label)])
        elif value:
            unresolved.append(dict(offset=offset, value=value, kind="descriptor",
                                   reason="descriptor field outside overlay"))

    # Scatter records.
    for table in scatter:
        for record in table:
            offset = record["offset"]
            add(offset, record["source"], "scatter_source", "confirmed",
                [dict(type="scatter_table", table=hex(table[0]["offset"] - base),
                      source=hex(record["source"]), destination=hex(record["destination"]),
                      length=record["length"])])
            add(offset + 12, record["function"], "scatter_function", "confirmed",
                [dict(type="scatter_table", table=hex(table[0]["offset"] - base),
                      helper=hex(record["function"]))])

    # Literal loads.
    covered = set()
    for target, info in sorted(values.items()):
        value, mnemonic = info["value"], info["mnemonic"]
        offset = target - base
        covered.add(offset)
        if mnemonic.startswith(("vldr", "vldm", "vldrd")):
            add(offset, value, "constant_fp", "confirmed",
                [dict(type="literal_pool", site=hex(info["site"]), load=mnemonic)],
                action="preserve")
            continue
        register = 0
        site = traversal.insns.get(info["site"])
        if site and site.operands and site.operands[0].type == REG:
            register = site.operands[0].reg
        use, user = local_use(traversal, info["site"], register)
        used_as_address = value in reads or value in writes
        evidence = [dict(type="literal_pool", site=hex(info["site"]),
                         load=mnemonic + " " + info["op_str"]),
                    dict(type="use", classification=use,
                         instruction=(user.mnemonic + " " + user.op_str) if user else None),
                    dict(type="dynamic_read", observed=target in reads),
                    dict(type="dynamic_use_as_address", observed=used_as_address)]
        if use == "pc_offset":
            target_address = ((user.address + 4) & ~3) + value if user else None
            inside = target_address is not None and base <= target_address < base + size
            add(offset, value, "pc_relative_offset", "confirmed" if inside else "medium",
                evidence + [dict(type="pc_offset_target",
                                 target=hex(target_address) if target_address else None,
                                 inside_overlay=inside)], action="preserve")
        elif base <= value <= base + size:
            confidence = "confirmed" if (use in ("address", "code_pointer") or used_as_address) else "high"
            add(offset, value, "self_pointer_literal", confidence, evidence)
        elif low <= value < high:
            verified = target in reads or not dynamic
            add(offset, value, "state_pointer", "confirmed" if verified else "high",
                evidence, action="preserve")
        elif value == 0:
            add(offset, value, "constant", "confirmed", evidence, action="preserve")
        elif within(value, ITCM):
            if use in ("address", "code_pointer", "stored"):
                unresolved.append(dict(offset=offset, value=value, kind="external_reference",
                                       reason="ITCM-range value used as an address",
                                       instruction=(user.mnemonic + " " + user.op_str) if user else None))
            else:
                add(offset, value, "constant", "confirmed" if use in ("fp_constant", "overwritten")
                    else "medium", evidence, action="preserve")
        elif (within(value, SDRAM) or within(value, FLASH) or within(value, PERIPHERAL)):
            region = ("SDRAM" if within(value, SDRAM) else
                      "FLASH" if within(value, FLASH) else "PERIPHERAL")
            if use in ("address", "code_pointer", "stored"):
                unresolved.append(dict(offset=offset, value=value, kind="external_reference",
                                       reason=f"{region}-range value used as an address",
                                       instruction=(user.mnemonic + " " + user.op_str) if user else None))
            else:
                add(offset, value, "constant", "confirmed" if use in ("fp_constant", "overwritten")
                    else "medium", evidence, action="preserve")
        else:
            add(offset, value, "constant", "confirmed" if use in ("fp_constant", "overwritten")
                else "medium", evidence, action="preserve")

    # Words inside literal pools that no decoded instruction loads explicitly.
    pool_targets = set(pools)
    referenced = {item["offset"] for item in references}
    for offset in range(20, len(block) - 3, 4):
        if offset in covered or offset in instructions or offset in referenced:
            continue
        value = struct.unpack_from("<I", block, offset)[0]
        if not (base <= value <= base + size):
            continue
        address = base + offset
        neighbour = any(address + delta in pool_targets for delta in (-4, 4))
        observed = address in reads and (value in reads or value in writes)
        if observed:
            add(offset, value, "self_pointer_pool", "confirmed",
                [dict(type="dynamic_word_read", observed=True),
                 dict(type="dynamic_use_as_address", observed=True)])
        elif neighbour:
            add(offset, value, "self_pointer_pool", "high",
                [dict(type="literal_pool_neighbour", observed=True),
                 dict(type="target_aligned", observed=value % 4 == 0)])
        else:
            unresolved.append(dict(offset=offset, value=value, kind="self_word",
                                   reason="word inside overlay range without load evidence"))

    # Remaining self-valued words outside instructions are unresolved.
    known = {item["offset"] for item in references}
    for offset in range(0, len(block) - 3, 4):
        if offset in known or offset in instructions:
            continue
        value = struct.unpack_from("<I", block, offset)[0]
        if base <= value <= base + size:
            unresolved.append(dict(offset=offset, value=value, kind="self_word",
                                   reason="not descriptor, scatter, pool or observed pointer"))

    priority = {kind: rank for rank, kind in enumerate((
        "descriptor_name", "descriptor_init", "descriptor_process",
        "scatter_source", "scatter_function", "self_pointer_literal",
        "self_pointer_pool", "self_pointer_table", "state_pointer",
        "pc_relative_offset", "constant_fp", "constant",
    ))}
    grouped = {}
    for item in references:
        grouped.setdefault(item["offset"], []).append(item)
    unique = []
    conflicting = []
    for offset, items in sorted(grouped.items()):
        relocate = [item for item in items if item["action"] == "relocate"]
        preserve = [item for item in items if item["action"] == "preserve"]
        if relocate and preserve:
            conflicting.append(dict(offset=offset, kinds=sorted({item["kind"] for item in items}),
                                    reason="pointer and constant evidence at the same word"))
            continue
        chosen = min(items, key=lambda item: priority.get(item["kind"], 99))
        chosen = dict(chosen)
        if len(items) > 1:
            chosen["evidence"] = [evidence for item in items for evidence in item["evidence"]]
            chosen["kinds"] = sorted({item["kind"] for item in items})
        unique.append(chosen)
    unresolved.extend(conflicting)
    seen_unresolved, deduped_unresolved = set(), []
    for item in unresolved:
        key = (item.get("offset"), item.get("kind"))
        if key in seen_unresolved:
            continue
        seen_unresolved.add(key)
        deduped_unresolved.append(item)
    unresolved = deduped_unresolved
    critical = [item for item in unresolved
                if item.get("kind") in ("self_word", "itcm_value", "external_reference")]
    code_ranges = []
    for ins in traversal.order:
        start, end = ins.address, ins.address + ins.size
        if code_ranges and start <= code_ranges[-1][1] + 2:
            code_ranges[-1][1] = max(code_ranges[-1][1], end)
        else:
            code_ranges.append([start, end])
    literal_pools = []
    for target in pools:
        if literal_pools and target == literal_pools[-1][1]:
            literal_pools[-1][1] = target + 4
        else:
            literal_pools.append([target, target + 4])

    def merge_ranges(ranges):
        merged = []
        for low, high in sorted(ranges):
            if merged and low <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], high)
            else:
                merged.append([low, high])
        return merged

    data_ranges = [[base, base + 20]] + [list(pool) for pool in literal_pools]
    for table in scatter:
        data_ranges.append([base + table[0]["offset"], base + table[-1]["offset"] + 16])
    data_ranges = merge_ranges(data_ranges)
    external = dict(
        dtcm_state_refs=sum(1 for item in unique if item["kind"] == "state_pointer"),
        pc_relative_refs=sum(1 for item in unique if item["kind"] == "pc_relative_offset"),
        unresolved_external=sum(1 for item in unresolved
                                if item.get("kind") == "external_reference"),
        sdram_refs=sum(1 for item in unresolved
                       if item.get("kind") == "external_reference" and "SDRAM" in item.get("reason", "")),
        flash_refs=sum(1 for item in unresolved
                       if item.get("kind") == "external_reference" and "FLASH" in item.get("reason", "")),
        peripheral_refs=sum(1 for item in unresolved
                            if item.get("kind") == "external_reference" and "PERIPHERAL" in item.get("reason", "")),
    )
    manifest = dict(
        schema=SCHEMA, group=group, id=model_id, name=overlay.model.get("symbol"),
        display_name=overlay.model.get("display_name"),
        origin=dict(base=base, size=size, sha256=descriptor["sha256"],
                    package_sha256=store.catalog["package_sha256"]),
        descriptor=dict(base=base, size=size, name=descriptor["name_pointer"],
                        init=descriptor["init"], process=descriptor["process"],
                        crc_word=descriptor["crc_word"], next_pointer=descriptor["next_pointer"]),
        entry_points=dict(init=descriptor["init"], process=descriptor["process"],
                          startup=base + 20),
        functions=len(traversal.functions), instructions=len(traversal.insns),
        code_ranges=code_ranges, data_ranges=data_ranges, literal_pools=literal_pools,
        scatter_tables=[[{**record, "offset": record["offset"]} for record in table]
                        for table in scatter],
        indirect_sites=[dict(address=address, mnemonic=mnemonic, operands=operands)
                        for address, mnemonic, operands in traversal.indirect],
        references=unique,
        external_dependencies=external,
        unresolved=unresolved,
        unresolved_critical=[item for item in critical if "offset" in item],
        observed=_observed_summary(dynamic),
        strategy_fit={name: dict(base=strategy["base"], capacity=strategy["capacity"],
                                 fits=size <= strategy["capacity"])
                      for name, strategy in STRATEGIES.items()},
    )
    return manifest


def _ranges(addresses):
    """Compress sorted addresses into [start, end) ranges for the manifest."""
    ranges = []
    for address in addresses:
        if ranges and address == ranges[-1][1]:
            ranges[-1][1] = address + 4
        else:
            ranges.append([address, address + 4])
    return ranges


def _observed_summary(dynamic):
    if not dynamic:
        return {}
    reads = sorted(dynamic.get("reads", ()))
    writes = sorted(dynamic.get("writes", ()))
    executed = sorted(dynamic.get("executed", ()))
    return dict(blocks=dynamic.get("blocks"), failure=dynamic.get("failure"),
                read_count=len(reads), write_count=len(writes),
                executed_count=len(executed),
                read_ranges=_ranges(reads), write_ranges=_ranges(writes),
                executed_ranges=_ranges(executed))


def dynamic_probe(store, group, model_id, blocks=6, seed=0x51A7):
    """Collect reads, writes and executed blocks for a deterministic stimulus."""
    from runtime import DSPFault, Instance
    from runtime.instance import FLOATS, SAMPLES
    import unicorn as uc

    reads, writes, blocks_seen = set(), set(), set()
    instance = Instance(store, group, model_id, trace="reduced")
    cpu = instance.machine.cpu

    def memory(_cpu, access, address, size, _value, _user):
        if access in (uc.UC_MEM_READ, uc.UC_MEM_READ_PROT, uc.UC_MEM_READ_UNMAPPED):
            reads.add(address)
        elif access in (uc.UC_MEM_WRITE, uc.UC_MEM_WRITE_PROT, uc.UC_MEM_WRITE_UNMAPPED):
            writes.add(address)

    def block(_cpu, address, size, _user):
        blocks_seen.add(address)

    cpu.hook_add(uc.UC_HOOK_MEM_READ, memory)
    cpu.hook_add(uc.UC_HOOK_MEM_WRITE, memory)
    cpu.hook_add(uc.UC_HOOK_BLOCK, block)
    result = dict(blocks=0, failure=None, reads=[], writes=[], executed=[])
    try:
        instance.init()
        for index in range(blocks):
            values = []
            for frame in range(SAMPLES // 2):
                n = index * 64 + frame
                left = 0.35 * (((n * 1103515245 + seed) >> 16) / 32768.0 - 1.0)
                values.extend((left, left * 0.625))
            instance.process_bytes(FLOATS.pack(*values))
        result["blocks"] = blocks
    except DSPFault as error:
        result["failure"] = error.report
    result["reads"] = sorted(reads)
    result["writes"] = sorted(writes)
    result["executed"] = sorted(blocks_seen)
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=ROOT)
    cli.add_argument("--group", default="AMP")
    cli.add_argument("--id", type=int, required=True)
    cli.add_argument("--dynamic", action="store_true", help="include Unicorn observations")
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    sys.path.insert(0, str(LAB))
    from runtime import Store

    try:
        store = Store(args.root)
        dynamic = dynamic_probe(store, args.group, args.id) if args.dynamic else None
        manifest = classify(store, args.group, args.id, dynamic=dynamic)
        text = json.dumps(manifest, indent=2, ensure_ascii=False)
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(text + "\n")
        else:
            print(text)
        return 0
    except (OSError, ValueError, KeyError, struct.error) as error:
        cli.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
