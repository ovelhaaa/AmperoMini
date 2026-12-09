#include <stdint.h>

#include "bench.h"
#include "fault.h"
#include "overlay.h"
#include "protocol.h"
#include "registers.h"
#include "selftest.h"
#include "system.h"
#include "uart.h"

/* The main stack is placed by the linker at 0x2001E000..0x20020000. */
uint8_t main_stack[8192] __attribute__((section(".stack"), aligned(8), used));

int main(void)
{
    uint32_t last_uart_attempt;

    fault_init();
    bench_init();
    fault_set_phase(AMP_PHASE_BOOT);
    led_on();

    uart_init();
    protocol_init();
    (void)selftest_boot();
    (void)iwdg_init();
    led_off();
    fault_set_phase(AMP_PHASE_IDLE);
    last_uart_attempt = dwt_cycles();

    for (;;) {
        iwdg_refresh();
        if (!uart_is_ready() &&
            (uint32_t)(dwt_cycles() - last_uart_attempt) >
                (g_clock.sysclk_hz / 10u)) {
            uart_init();
            last_uart_attempt = dwt_cycles();
        }
        protocol_poll();
    }
}
