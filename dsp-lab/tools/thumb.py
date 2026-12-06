"""Conservative Thumb traversal from declared entry points using Capstone."""
from collections import Counter, deque
import struct


def report(data, entries):
    import capstone
    from capstone import arm

    decoder = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB | capstone.CS_MODE_MCLASS)
    decoder.detail = True

    def inspect(entry):
        base, offset, size = (entry[k] for k in ("base", "offset", "size"))
        code = memoryview(data)[offset:offset + size]
        pending = deque([entry["init"] & ~1, entry["process"] & ~1])
        instructions = {}
        external = set()
        indirect = set()
        unresolved = set()
        literals = {}
        while pending:
            address = pending.popleft()
            if address in instructions:
                continue
            position = address - base
            if not 20 <= position < size:
                external.add(address)
                continue
            ins = next(decoder.disasm(bytes(code[position:position + 4]), address, count=1), None)
            if ins is None:
                unresolved.add(address)
                continue
            instructions[address] = ins.size
            mnemonic = ins.mnemonic.split(".")[0]
            operands = ins.operands
            following = address + ins.size
            for operand in operands:
                if operand.type == arm.ARM_OP_MEM and operand.mem.base == arm.ARM_REG_PC:
                    target = ((address + 4) & ~3) + operand.mem.disp
                    if mnemonic == "ldr" and 0 <= target - base <= size - 4:
                        literals[target] = struct.unpack_from("<I", code, target - base)[0]
            if mnemonic in {"bx", "tbb", "tbh"} or ins.op_str.startswith("pc,"):
                if ins.op_str != "lr":
                    indirect.add(address)
                continue
            if mnemonic in {"pop", "ldm", "ldmia", "ldmdb"} and any(
                op.type == arm.ARM_OP_REG and op.reg == arm.ARM_REG_PC for op in operands
            ):
                continue
            if ins.group(capstone.CS_GRP_JUMP) or ins.group(capstone.CS_GRP_CALL):
                if operands and operands[-1].type == arm.ARM_OP_IMM:
                    pending.append(operands[-1].imm & ~1)
                else:
                    indirect.add(address)
                if mnemonic == "b" and ins.cc == arm.ARM_CC_AL:
                    continue
            pending.append(following)
        counts = Counter()
        locations = []
        for address, width in sorted(instructions.items()):
            pos = address - base
            ins = next(decoder.disasm(bytes(code[pos:pos + width]), address, count=1))
            counts[ins.mnemonic] += 1
            if locations and locations[-1][1] == pos:
                locations[-1][1] += width
            else:
                locations.append([pos, pos + width])
        return dict(group=entry["group"], id=entry["id"], instruction_count=len(instructions),
                    widths=dict(Counter(instructions.values())), mnemonics=dict(sorted(counts.items())),
                    code_ranges_relative=locations, literal_words=literals,
                    direct_targets_outside_module=sorted(external),
                    indirect_sites=sorted(indirect), undecoded_sites=sorted(unresolved))

    return [inspect(entry) for entry in entries]
