/*
 * Reset handler, vector table and fault entry stubs for the STM32H743 image.
 *
 * There is no vendor startup code.  The vector table is placed at the very
 * start of flash and VTOR is set to 0x08000000 by SystemInit().
 */
    .syntax unified
    .cpu cortex-m7
    .fpu fpv5-d16
    .thumb

    .section .isr_vector, "a", %progbits
    .global g_pfnVectors
    .type g_pfnVectors, %object
g_pfnVectors:
    .word _estack
    .word Reset_Handler
    .word Default_Handler       /* NMI */
    .word HardFault_Handler
    .word MemManage_Handler
    .word BusFault_Handler
    .word UsageFault_Handler
    .word 0
    .word 0
    .word 0
    .word 0
    .word Default_Handler       /* SVCall */
    .word Default_Handler       /* DebugMon */
    .word 0
    .word Default_Handler       /* PendSV */
    .word Default_Handler       /* SysTick */
    /* IRQ 0..149: every line is present, all default to a trap loop. */
    .rept 150
    .word Default_Handler
    .endr
    .size g_pfnVectors, . - g_pfnVectors

    .text
    .thumb_func
    .global Reset_Handler
    .type Reset_Handler, %function
Reset_Handler:
    ldr r0, =_estack
    msr msp, r0

    /* Enable CP10/CP11 before any C code that might use the FPU. */
    ldr r0, =0xE000ED88
    ldr r1, [r0]
    orr r1, r1, #(0xF << 20)
    str r1, [r0]
    dsb
    isb

    /* Copy initialised data from flash to AXI SRAM. */
    ldr r0, =_sdata
    ldr r1, =_edata
    ldr r2, =_sidata
1:
    cmp r0, r1
    bcs 2f
    ldr r3, [r2], #4
    str r3, [r0], #4
    b 1b
2:
    /* Zero .bss. */
    ldr r0, =_sbss
    ldr r1, =_ebss
    movs r3, #0
3:
    cmp r0, r1
    bcs 4f
    str r3, [r0], #4
    b 3b
4:
    bl SystemInit
    bl main
5:
    b 5b
    .size Reset_Handler, . - Reset_Handler

    .thumb_func
    .global Default_Handler
    .type Default_Handler, %function
Default_Handler:
    b Default_Handler
    .size Default_Handler, . - Default_Handler

    /*
     * Fault entry.  R2 carries the fault kind (1=HardFault, 2=MemManage,
     * 3=BusFault, 4=UsageFault).  Capture the exception frame pointer from
     * MSP/PSP, switch to a dedicated fault stack, and never return.
     */
    .thumb_func
    .global HardFault_Handler
    .type HardFault_Handler, %function
HardFault_Handler:
    movs r2, #1
    b fault_common
    .size HardFault_Handler, . - HardFault_Handler

    .thumb_func
    .global MemManage_Handler
    .type MemManage_Handler, %function
MemManage_Handler:
    movs r2, #2
    b fault_common
    .size MemManage_Handler, . - MemManage_Handler

    .thumb_func
    .global BusFault_Handler
    .type BusFault_Handler, %function
BusFault_Handler:
    movs r2, #3
    b fault_common
    .size BusFault_Handler, . - BusFault_Handler

    .thumb_func
    .global UsageFault_Handler
    .type UsageFault_Handler, %function
UsageFault_Handler:
    movs r2, #4
    b fault_common
    .size UsageFault_Handler, . - UsageFault_Handler

    .thumb_func
    .local fault_common
    .type fault_common, %function
fault_common:
    tst lr, #4
    ite eq
    mrseq r0, msp
    mrsne r0, psp
    mov r1, lr
    ldr sp, =_efault_stack
    bl fault_entry
    b .
    .size fault_common, . - fault_common

    .ltorg
