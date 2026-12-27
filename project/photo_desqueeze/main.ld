ENTRY(photo_monitor_menu)
sound_menu = 0x3acb70;
original_menu = 0x3df800;
prepare_display = 0x7a4cb4;
SECTIONS {
  /* Retired Main playback tracing slots from release_slim/build.py. */
  .state 0x7a0078 : { *(.bss*) }
  ASSERT(SIZEOF(.state) == 4, "unexpected RAM use")
  .middle 0x7a0080 : { *(.middle) }
  ASSERT(. <= 0x7a0178, "overlap with playback header")
  .code 0x7a0900 : { KEEP(*(.text*)) *(.rodata*) }
  ASSERT(. <= 0x7a0fb8, "overlap with playback installer")
  /* Between the linked V7.3.1 icons and FINE sender. */
  .edges 0x7a6930 : { *(.edges) }
  ASSERT(. <= 0x7a6a00, "overlap with FINE sender")
  /DISCARD/ : { *(.comment*) *(.note*) *(.eh_frame*) }
}
