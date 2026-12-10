/* The mod lives in memory the game already has but does not use, so no other file needs patching:
 * the end of the last page of code, and the end of the last page of zeroed data.
 * HOOK is the address of the instruction in GlobalContext_Update, given per version by build.sh. */
SECTIONS
{
    .hook HOOK : { *(.hook) }
    .text 0x004C99A8 : { *(.text.frame_hook) *(.text*) *(.rodata*) }
    ASSERT(. <= 0x004CA000, "code does not fit in the spare end of the code section")
    .bss 0x005C6F20 (NOLOAD) : { *(.bss*) *(COMMON) }
    ASSERT(. <= 0x005C7000, "variables do not fit after the mailbox")
    .data : { *(.data*) }
    ASSERT(SIZEOF(.data) == 0, "the patch cannot initialise variables")
    /DISCARD/ : { *(.ARM.*) *(.comment) *(.note*) }
}
