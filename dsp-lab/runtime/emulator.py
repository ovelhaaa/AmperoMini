"""Cortex-M7 execution and logical access guards."""
import os
import struct

import unicorn as uc
from unicorn import arm_const as arm

from .memory_map import PAGE, RETURN, STACK, STACK_END, regions

ARGS = (arm.UC_ARM_REG_R0, arm.UC_ARM_REG_R1, arm.UC_ARM_REG_R2, arm.UC_ARM_REG_R3)
ACCESS = {
    uc.UC_MEM_READ: "read", uc.UC_MEM_WRITE: "write", uc.UC_MEM_FETCH: "execute",
    uc.UC_MEM_READ_UNMAPPED: "read", uc.UC_MEM_WRITE_UNMAPPED: "write",
    uc.UC_MEM_FETCH_UNMAPPED: "execute", uc.UC_MEM_READ_PROT: "read",
    uc.UC_MEM_WRITE_PROT: "write", uc.UC_MEM_FETCH_PROT: "execute",
}


class DSPFault(RuntimeError):
    def __init__(self, report):
        self.report = report
        super().__init__(f"{report['group']}:{report['id']} {report['phase']} "
                         f"block {report['block']} at {report['pc']:#x}: {report['reason']}")


class Machine:
    def __init__(self, overlay, *, trace="reduced", budget=250000, fpscr=0, sdram=True, step=False):
        if trace not in {"reduced", "full"} or type(budget) is not int or budget <= 0:
            raise ValueError("expected reduced/full trace and positive instruction budget")
        if type(fpscr) is not int or not 0 <= fpscr <= 0xFFFFFFFF:
            raise ValueError("FPSCR must be uint32")
        if type(sdram) is not bool or type(step) is not bool:
            raise ValueError("sdram and step flags must be bool")
        self.overlay = overlay
        self.trace = trace
        self.budget = budget
        self.sdram = sdram
        self.step = step
        self.regions = regions(overlay, sdram=sdram)
        self.cpu = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB | uc.UC_MODE_MCLASS)
        self.cpu.ctl_set_cpu_model(arm.UC_CPU_ARM_CORTEX_M7)
        self.cpu.reg_write(arm.UC_ARM_REG_C1_C0_2, 0xF00000)
        self.cpu.reg_write(arm.UC_ARM_REG_FPSCR, fpscr)
        self.pages = {}
        for region in self.regions:
            perms = uc.UC_PROT_READ | (uc.UC_PROT_EXEC if "x" in region.access else 0)
            perms |= uc.UC_PROT_WRITE if "w" in region.access else 0
            for page in range(region.start & -PAGE, region.end, PAGE):
                self.pages[page] = self.pages.get(page, 0) | perms
        for page, perms in self.pages.items():
            self.cpu.mem_map(page, PAGE, perms)
        self.cpu.mem_map(RETURN, PAGE, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        self.cpu.mem_write(overlay.descriptor["base"], bytes(overlay.code))
        self.code = next(region for region in self.regions if "x" in region.access)
        self.by_page = {
            page: [(r.start, r.end, r.access, r.name) for r in self.regions
                   if r.start < page + PAGE and page < r.end] for page in self.pages
        }
        self.touches = {}
        self.min_sp = STACK_END
        self.instructions = 0
        self.indirect = set()
        self.external = set()
        self.pending_branch = None
        self.fault = None
        self.cpu.hook_add(uc.UC_HOOK_MEM_INVALID, self._invalid)
        self.native = None
        if trace == "reduced" and os.environ.get("AMPERO_LAB_NATIVE_GUARD") == "1":
            from .native_guard import NativeGuard

            self.native = NativeGuard(self)
        else:
            self.cpu.hook_add(uc.UC_HOOK_MEM_READ | uc.UC_HOOK_MEM_WRITE, self._memory)
            self.cpu.hook_add(uc.UC_HOOK_BLOCK, self._block)
        if trace == "full":
            import capstone
            self.decoder = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB | capstone.CS_MODE_MCLASS)
            self.decoded = {}
            self.cpu.hook_add(uc.UC_HOOK_CODE, self._instruction)

    def _reg(self, register):
        return self.cpu.reg_read(register)

    def _fail(self, reason, address=None, access=None, size=None):
        if self.fault:
            return
        pc = self._reg(arm.UC_ARM_REG_PC)
        sp = self._reg(arm.UC_ARM_REG_SP)
        lr = self._reg(arm.UC_ARM_REG_LR)
        instruction = None
        if self.code.contains(pc, 2):
            import capstone
            decoder = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
            data = self.cpu.mem_read(pc, min(4, self.code.end - pc))
            ins = next(decoder.disasm(bytes(data), pc, count=1), None)
            if ins:
                instruction = f"{ins.mnemonic} {ins.op_str}".strip()
        model = self.overlay.model
        registers = {f"r{i}": self._reg(getattr(arm, f"UC_ARM_REG_R{i}")) for i in range(13)}
        registers.update(fpscr=self._reg(arm.UC_ARM_REG_FPSCR), xpsr=self._reg(arm.UC_ARM_REG_XPSR))
        self.fault = DSPFault(dict(model=model["display_name"], group=model["group"], id=model["id"],
                                   phase=self.phase, block=self.index, pc=pc, sp=sp, lr=lr,
                                   address=address, access=access, size=size,
                                   registers=registers, instruction=instruction, reason=reason,
                                   indirect_source=self.pending_branch if access == "execute" else None))
        self.cpu.emu_stop()

    def _invalid(self, _cpu, access, address, size, _value, _user):
        mode = ACCESS[access]
        padding = address & -PAGE in self.pages
        region = next((r for r in self.regions if r.contains(address, size)), None)
        if mode == "execute":
            self.external.add(address)
            if self.pending_branch is not None:
                self.indirect.add((self.pending_branch, address))
        reason = ("permission" if region else "logical_padding" if padding else "unclassified_address")
        self._fail(reason, address, mode, size)
        return False

    def _memory(self, _cpu, access, address, size, _value, _user):
        end = address + size
        mode = "r" if access == uc.UC_MEM_READ else "w"
        for lo, hi, permissions, name in self.by_page.get(address & -PAGE, ()):
            if lo <= address and end <= hi:
                if mode not in permissions:
                    self._fail("permission", address, ACCESS[access], size)
                    return
                key = (name, mode)
                bounds = self.touches.get(key)
                if bounds is None:
                    self.touches[key] = [address, end]
                else:
                    bounds[0] = min(bounds[0], address)
                    bounds[1] = max(bounds[1], end)
                return
        reason = "logical_padding" if address & -PAGE in self.pages else "unclassified_address"
        self._fail(reason, address, ACCESS[access], size)

    def _check_sp(self):
        sp = self._reg(arm.UC_ARM_REG_SP)
        self.min_sp = min(self.min_sp, sp)
        if not STACK <= sp <= STACK_END or sp % 4:
            self._fail("stack_pointer", sp, "stack", 0)

    def _block(self, _cpu, address, size, _user):
        if address != RETURN and not self.code.contains(address, size):
            self.external.add(address)
            if self.pending_branch is not None:
                self.indirect.add((self.pending_branch, address))
            self._fail("execution_outside_overlay", address, "execute", size)
        self._check_sp()

    def _instruction(self, _cpu, address, size, _user):
        if self.pending_branch is not None:
            self.indirect.add((self.pending_branch, address))
            self.pending_branch = None
        self.instructions += 1
        self._check_sp()
        if address not in self.decoded:
            instruction = next(self.decoder.disasm(bytes(self.cpu.mem_read(address, size)), address), None)
            self.decoded[address] = bool(instruction and (
                instruction.mnemonic.startswith(("bx", "blx", "tbb", "tbh"))
                or instruction.op_str.startswith("pc,")
                or (instruction.mnemonic.startswith(("pop", "ldm")) and "pc" in instruction.op_str)
            ))
        if self.decoded[address]:
            self.pending_branch = address

    def call(self, entry, phase, index, *args):
        self.phase, self.index, self.fault = phase, index, None
        self.pending_branch = None
        if self.native:
            self.native.state.kind = 0
        sp = STACK_END - 16
        for reg, value in zip(ARGS, (*args[:4], *([0] * (4 - len(args[:4]))))):
            self.cpu.reg_write(reg, value)
        self.cpu.mem_write(sp, struct.pack("<4I", *args[4:], *([0] * (4 - len(args[4:])))))
        self.cpu.reg_write(arm.UC_ARM_REG_SP, sp)
        self.cpu.reg_write(arm.UC_ARM_REG_LR, RETURN | 1)
        try:
            if self.step:
                # One instruction per emu_start.  This keeps QEMU from crossing
                # the translation-block boundary that triggers the AMP:24
                # decoder limitation, at a large wall-clock cost.
                pc = entry & ~1
                for _ in range(self.budget):
                    self.cpu.emu_start(pc | 1, RETURN, count=1)
                    pc = self._reg(arm.UC_ARM_REG_PC)
                    if pc == RETURN:
                        break
            else:
                self.cpu.emu_start(entry, RETURN, count=self.budget)
        except uc.UcError as error:
            self._fail(f"unicorn: {error}")
        if self.native and self.native.state.kind:
            state = self.native.state
            reasons = {1: "permission", 2: "logical_padding" if state.address & -PAGE in self.pages
                       else "unclassified_address", 3: "execution_outside_overlay", 4: "stack_pointer"}
            if state.kind == 3:
                self.external.add(state.address)
            self._fail(reasons[state.kind], state.address, ACCESS.get(state.access, "stack"), state.size)
        if self.pending_branch is not None and self._reg(arm.UC_ARM_REG_PC) == RETURN:
            self.indirect.add((self.pending_branch, RETURN))
        if not self.fault and self._reg(arm.UC_ARM_REG_PC) != RETURN:
            self._fail("instruction_budget")
        if not self.fault and self._reg(arm.UC_ARM_REG_SP) != sp:
            self._fail("unbalanced_stack")
        if self.fault:
            raise self.fault

    def stats(self):
        low = self.native.state.min_sp if self.native else self.min_sp
        spans = self.native.spans(self.regions) if self.native else {
            f"{name}:{mode}": span for (name, mode), span in self.touches.items()}
        return dict(guard_backend="native" if self.native else "python", mapped_bytes=(len(self.pages) + 1) * PAGE,
                    instructions=self.instructions if self.trace == "full" else None,
                    stack_lowest_observed=low, stack_bytes=STACK_END - low,
                    data_spans=spans,
                    indirect_targets=sorted(self.indirect), external_targets=sorted(self.external))
