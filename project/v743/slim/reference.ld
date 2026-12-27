ENTRY(prepare_pair)
page_data = 0x3a9000;
prepare_stats = 0x3c3f10;
ticket_for = 0x3bff70;
receipt = 0x3ab300;
tickets = 0x3ab010;
SECTIONS {
    .reference 0x3dfb00 : {
        *(.hook)
        *(.text .text.*)
        *(.rodata .rodata.*)
    }
    ASSERT(. <= 0x3e0000, "AWB reference exceeds trampoline tail")
    /DISCARD/ : { *(.comment*) *(.note*) *(.eh_frame*) }
}
