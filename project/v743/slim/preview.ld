ENTRY(send_and_publish)
publish_result = 0x3bc01c;
transfer = 0x3bcfd8;
preview_source = 0x090b0600;
sound_copy = 0x090b0580;
SECTIONS {
 .render 0x3ab100 : { *(.render) *(.text.pair) }
 ASSERT(.<=0x3ab300, "preview RAM")
 .stage 0x3ccc00 : { *(.stage) }
 ASSERT(.<=0x3cce80,"collision with AWB")
 .rows 0x3ced40 : { *(.rows) *(.rodata*) }
 ASSERT(.<=0x3cef90,"legacy preview")
 .line 0x7a6924 : { *(.line) }
 ASSERT(.<=0x7a6a00,"collision with icon sender")
 .entry 0x7a6b00 : { *(.entry) *(.announce) . = 0x7a6d90; KEEP(*(.gateway)) *(.select) }
 ASSERT(.<=0x7a6f00,"sender area")
 .early 0x090b05d0 : { KEEP(*(.early)) }
 ASSERT(.<=0x090b0600,"copier area")
 /DISCARD/ : { *(.comment*) *(.note*) *(.eh_frame*) }
}
