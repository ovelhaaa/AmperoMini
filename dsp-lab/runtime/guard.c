/* Optional in-process hooks. Unicorn retains page protections and the budget. */
#include <stdint.h>
#include <unicorn/unicorn.h>
#include <unicorn/arm.h>

typedef struct {
    uint32_t lo, hi, permissions;
    uint32_t read_lo, read_hi, write_lo, write_hi;
} Region;

typedef struct {
    Region *regions;
    uint32_t count, code_lo, code_hi, stack_lo, stack_hi, min_sp;
    uint32_t kind, access, size, address;
    uc_err (*stop)(uc_engine *);
    uc_err (*read_reg)(uc_engine *, int, void *);
} Guard;

static void fail(Guard *guard, uc_engine *cpu, uint32_t kind,
                 uint32_t access, uint32_t address, uint32_t size)
{
    if (!guard->kind) {
        guard->kind = kind;
        guard->access = access;
        guard->address = address;
        guard->size = size;
    }
    guard->stop(cpu);
}

void guard_memory(uc_engine *cpu, uc_mem_type access, uint64_t address,
                  int size, int64_t value, void *opaque)
{
    Guard *guard = opaque;
    uint64_t end = address + size;
    uint32_t write = access == UC_MEM_WRITE;
    for (uint32_t i = 0; i < guard->count; i++) {
        Region *region = &guard->regions[i];
        if (address < region->lo || end > region->hi)
            continue;
        if (!(region->permissions & (write ? UC_PROT_WRITE : UC_PROT_READ))) {
            fail(guard, cpu, 1, access, address, size);
            return;
        }
        uint32_t *lo = write ? &region->write_lo : &region->read_lo;
        uint32_t *hi = write ? &region->write_hi : &region->read_hi;
        if (address < *lo)
            *lo = address;
        if (end > *hi)
            *hi = end;
        return;
    }
    fail(guard, cpu, 2, access, address, size);
}

void guard_block(uc_engine *cpu, uint64_t address, uint32_t size, void *opaque)
{
    Guard *guard = opaque;
    uint32_t sp;
    if (address < guard->code_lo || address + size > guard->code_hi) {
        fail(guard, cpu, 3, UC_MEM_FETCH, address, size);
        return;
    }
    guard->read_reg(cpu, UC_ARM_REG_SP, &sp);
    if (sp < guard->min_sp)
        guard->min_sp = sp;
    if (sp < guard->stack_lo || sp > guard->stack_hi || sp % 4)
        fail(guard, cpu, 4, 0, sp, 0);
}
