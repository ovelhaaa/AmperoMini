/*
 * STM32H743VIT6 linker script for the AMP overlay lab firmware.
 *
 *   FLASH      2 MiB @ 0x08000000   vector table, code, rodata, .data LMA
 *   ITCM       64 KiB @ 0x00000000  upper 32 KiB reserved for the overlay
 *   DTCM       128 KiB @ 0x20000000 split so that the AMP state slot keeps
 *                                   its absolute address 0x2001B400
 *   AXI SRAM   512 KiB @ 0x24000000 .data, .bss, protocol buffers
 *   D2 SRAM    288 KiB @ 0x30000000 (declared, unused by this image)
 *   D3 SRAM     64 KiB @ 0x38000000 (declared, unused by this image)
 *
 * The AMP state slot is not initialised by the boot code: the overlay loader
 * zeros all 0x1800 bytes before every init call.  It is NOLOAD because the
 * original overlay code addresses it by absolute address.
 *
 * Stack choice: the main stack lives above the state slot, at the top of
 * DTCM (0x2001E000..0x20020000).  The region below 0x2001B400 is left free
 * except for the 4 KiB fault-diagnostic stack at 0x20000000.
 */
ENTRY(Reset_Handler)

MEMORY
{
    FLASH       (rx)  : ORIGIN = 0x08000000, LENGTH = 2M
    ITCM_LOW    (rwx) : ORIGIN = 0x00000000, LENGTH = 32K
    ITCM_OVERLAY (rwx) : ORIGIN = 0x00008000, LENGTH = 32K
    DTCM_LOW    (rw)  : ORIGIN = 0x20000000, LENGTH = 0x1B400
    AMP_STATE   (rw)  : ORIGIN = 0x2001B400, LENGTH = 0x1800
    DTCM_MID    (rw)  : ORIGIN = 0x2001CC00, LENGTH = 0x1400
    STACK       (rw)  : ORIGIN = 0x2001E000, LENGTH = 0x2000
    AXI         (rwx) : ORIGIN = 0x24000000, LENGTH = 512K
    D2          (rw)  : ORIGIN = 0x30000000, LENGTH = 288K
    D3          (rw)  : ORIGIN = 0x38000000, LENGTH = 64K
}

/* The main stack is 8 KiB and ends exactly at the top of DTCM. */
__stack_size = 0x2000;
__fault_stack_size = 0x1000;

SECTIONS
{
    .isr_vector :
    {
        KEEP(*(.isr_vector))
    } > FLASH

    .text :
    {
        . = ALIGN(4);
        *(.text)
        *(.text*)
        *(.rodata)
        *(.rodata*)
        *(.glue_7)
        *(.glue_7t)
        *(.eh_frame)
        KEEP(*(.init))
        KEEP(*(.fini))
        . = ALIGN(4);
        _etext = .;
    } > FLASH

    .ARM.exidx :
    {
        *(.ARM.exidx*)
    } > FLASH

    .data :
    {
        . = ALIGN(8);
        _sdata = .;
        *(.data)
        *(.data*)
        . = ALIGN(8);
        _edata = .;
    } > AXI AT > FLASH
    _sidata = LOADADDR(.data);

    .bss (NOLOAD) :
    {
        . = ALIGN(8);
        _sbss = .;
        *(.bss)
        *(.bss*)
        *(COMMON)
        . = ALIGN(8);
        _ebss = .;
    } > AXI

    /*
     * The overlay window is deliberately NOLOAD: the payload is copied in at
     * run time from a generated asset.  The C object that declares the window
     * lives in .overlay_window, which fixes the output section address.
     */
    .overlay_window (NOLOAD) :
    {
        . = ORIGIN(ITCM_OVERLAY);
        _soverlay = .;
        KEEP(*(.overlay_window))
        . = _soverlay + 0x8000;
        _eoverlay = .;
    } > ITCM_OVERLAY

    .amp_state (NOLOAD) :
    {
        . = ORIGIN(AMP_STATE);
        _samp_state = .;
        KEEP(*(.amp_state))
        . = _samp_state + 0x1800;
        _eamp_state = .;
    } > AMP_STATE

    .fault_stack (NOLOAD) :
    {
        . = ORIGIN(DTCM_LOW);
        _sfault_stack = .;
        KEEP(*(.fault_stack))
        . = _sfault_stack + __fault_stack_size;
        _efault_stack = .;
    } > DTCM_LOW

    /* 4 KiB of otherwise unused DTCM, used by the memory self-test. */
    .dtcm_scratch (NOLOAD) :
    {
        . = ORIGIN(DTCM_MID);
        _sdtcm_scratch = .;
        KEEP(*(.dtcm_scratch))
        . = _sdtcm_scratch + 0x1000;
        _edtcm_scratch = .;
    } > DTCM_MID

    .stack (NOLOAD) :
    {
        . = ORIGIN(STACK);
        _sstack = .;
        KEEP(*(.stack))
        . = _sstack + __stack_size;
        _estack = .;
    } > STACK

    /DISCARD/ :
    {
        *(.ARM.attributes)
        *(.comment)
    }
}

/* Exact placement assertions: the loader and the overlay ABI depend on these. */
ASSERT(ADDR(.amp_state) == 0x2001B400, "amp_state must be at 0x2001B400")
ASSERT(SIZEOF(.amp_state) == 0x1800, "amp_state must be exactly 6 KiB")
ASSERT(ADDR(.stack) >= 0x2001CC00, "stack must not overlap the AMP state slot")
ASSERT(_estack == 0x20020000, "stack must end at the top of DTCM")
ASSERT(_estack - _sstack == __stack_size, "stack size mismatch")
ASSERT(_efault_stack <= 0x2001B400, "fault stack must stay below the AMP state slot")
ASSERT(ADDR(.dtcm_scratch) == 0x2001CC00, "dtcm scratch must start at 0x2001CC00")
ASSERT(SIZEOF(.dtcm_scratch) == 0x1000, "dtcm scratch must be 4 KiB")
ASSERT(ADDR(.stack) >= 0x2001DC00, "stack must not overlap the dtcm scratch")
ASSERT(ADDR(.overlay_window) == 0x00008000, "overlay window must start at 0x8000")
ASSERT(SIZEOF(.overlay_window) == 0x8000, "overlay window must be 32 KiB")
ASSERT(ADDR(.data) >= 0x24000000, "data must be in AXI SRAM")
ASSERT(ADDR(.data) + SIZEOF(.data) <= 0x24080000, "data overflows AXI SRAM")
ASSERT(ADDR(.bss) >= 0x24000000, "bss must be in AXI SRAM")
ASSERT(ADDR(.bss) + SIZEOF(.bss) <= 0x24080000, "bss overflows AXI SRAM")
ASSERT(ADDR(.isr_vector) == 0x08000000, "vector table must be at flash start")


