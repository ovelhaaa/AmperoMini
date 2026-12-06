#include "fault.h"

#include "protocol.h"
#include "registers.h"
#include "system.h"
#include "uart.h"
#include "util.h"

/* A dedicated 4 KiB diagnostic stack, placed at the bottom of DTCM. */
uint8_t fault_stack[4096] __attribute__((section(".fault_stack"), aligned(8), used));

volatile amp_fault_info g_fault;
volatile uint32_t g_amp_phase = AMP_PHASE_BOOT;
volatile uint32_t g_active_model = 0xFFFFFFFFu;

void fault_clear(void)
{
    g_fault.valid = 0u;
    g_fault.kind = AMP_FAULT_NONE;
    g_fault.pc = 0u;
    g_fault.lr = 0u;
    g_fault.sp = 0u;
    g_fault.xpsr = 0u;
    g_fault.cfsr = 0u;
    g_fault.hfsr = 0u;
    g_fault.mmfar = 0u;
    g_fault.bfar = 0u;
    g_fault.active_model = 0xFFFFFFFFu;
    g_fault.phase = AMP_PHASE_BOOT;
    g_fault.first = 0u;
    g_fault.exc_return = 0u;
    g_fault.fault_count = 0u;
    g_fault.frame_pointer = 0u;
    g_amp_phase = AMP_PHASE_BOOT;
    g_active_model = 0xFFFFFFFFu;
}

void fault_init(void)
{
    fault_clear();
}

void fault_set_phase(uint32_t phase)
{
    g_amp_phase = phase;
}

void fault_set_model(uint32_t model_id)
{
    g_active_model = model_id;
}

void fault_encode(uint8_t out[64])
{
    put_u32le(out + 0u, g_fault.valid);
    put_u32le(out + 4u, g_fault.kind);
    put_u32le(out + 8u, g_fault.pc);
    put_u32le(out + 12u, g_fault.lr);
    put_u32le(out + 16u, g_fault.sp);
    put_u32le(out + 20u, g_fault.xpsr);
    put_u32le(out + 24u, g_fault.cfsr);
    put_u32le(out + 28u, g_fault.hfsr);
    put_u32le(out + 32u, g_fault.mmfar);
    put_u32le(out + 36u, g_fault.bfar);
    put_u32le(out + 40u, g_fault.active_model);
    put_u32le(out + 44u, g_fault.phase);
    put_u32le(out + 48u, g_fault.first);
    put_u32le(out + 52u, g_fault.exc_return);
    put_u32le(out + 56u, g_fault.fault_count);
    put_u32le(out + 60u, g_fault.frame_pointer);
}

void fault_entry(uint32_t *frame, uint32_t exc_return, uint32_t kind)
{
    uint32_t frame_size = ((exc_return & (1u << 4)) != 0u) ? 0x20u : 0x68u;

    if (g_fault.valid != 0u) {
        /* A fault while servicing another fault: stop, do not overwrite the
         * first snapshot. */
        ++g_fault.fault_count;
        for (;;) {
            nop();
        }
    }

    g_fault.valid = 1u;
    g_fault.kind = kind;
    g_fault.pc = frame[6];
    g_fault.lr = frame[5];
    g_fault.xpsr = frame[7];
    g_fault.sp = (uint32_t)(uintptr_t)frame + frame_size;
    g_fault.frame_pointer = (uint32_t)(uintptr_t)frame;
    g_fault.cfsr = SCB_CFSR;
    g_fault.hfsr = SCB_HFSR;
    g_fault.mmfar = SCB_MMFAR;
    g_fault.bfar = SCB_BFAR;
    g_fault.active_model = g_active_model;
    g_fault.phase = g_amp_phase;
    g_fault.first = 1u;
    g_fault.exc_return = exc_return;
    g_fault.fault_count = 1u;

    /* Clear the sticky status bits, keeping the snapshot above. */
    SCB_CFSR = g_fault.cfsr;
    SCB_HFSR = g_fault.hfsr;
    dsb();

    if (!uart_is_ready()) {
        (void)uart_init();
    }
    if (uart_is_ready()) {
        /* Unsolicited notification so a host sees the fault immediately. */
        protocol_send_fault_event();
    }
    protocol_fault_service();
}
