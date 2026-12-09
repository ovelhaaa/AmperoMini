/*
 * Position-dependent link for the synthetic overlay payload.
 * The descriptor must be the first word at 0x00008000, exactly like the
 * recovered AMP overlays.
 */
SECTIONS
{
    . = 0x00008000;
    .payload :
    {
        KEEP(*(.synthetic_descriptor))
        *(.text*)
        *(.rodata*)
        *(.data*)
        . = ALIGN(4);
    }
    /DISCARD/ :
    {
        *(.ARM.attributes)
        *(.comment)
        *(.ARM.exidx*)
        *(.bss*)
        *(COMMON)
    }
}
