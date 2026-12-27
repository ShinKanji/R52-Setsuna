ENTRY(receive_photo)
photo_index = 0x2125eec;
clip_state = 0x2136100;
release_packet = 0x213ab17;
fine_continue = 0x212015b;
movie_controller = 0x2121db3;
movie_owns_panel = 0x2121a0b;
movie_lookup = 0x2121d61;
movie_frame = 0x2121dfb;
fitted_waveform_rows = 0x2127604;
SECTIONS {
  .receive_photo 0x21201b4 : { KEEP(*(.receive_photo)) }
  ASSERT(. <= 0x2120200, "overlap with playback")
  .photo 0x21205dc : { KEEP(*(.photo)) *(.text*) *(.rodata*) }
  ASSERT(. <= 0x212077c, "overlap with playback reject")
  .lookup 0x2120d00 : { KEEP(*(.lookup)) }
  .extra : { *(.extra) }
  ASSERT(. <= 0x2120da4, "overlap with playback control")
  /DISCARD/ : { *(.ARM.exidx*) *(.comment*) *(.note*) }
}
