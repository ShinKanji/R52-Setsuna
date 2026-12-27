ENTRY(publish_awb)
prepare_pair = 0x3dfb84;
record = 0x3ab000;
dgo_publish = 0x3baa94;
photo_dispatch = 0x3d35b8;
SECTIONS {
  .lookup 0x3bff70 : { *(.lookup) }
  ASSERT(. <= 0x3c0000, ".lookup overflow")
  .install 0x3c2860 : { *(.install) }
  ASSERT(. <= 0x3c2980, ".install overflow")
  .page 0x3c3f10 : { *(.page) }
  ASSERT(. <= 0x3c4000, ".page overflow")
  .gate 0x3ccb90 : { *(.gate) }
  ASSERT(. <= 0x3ccc00, ".gate overflow")
  .select 0x3cce80 : { *(.select) }
  ASSERT(. <= 0x3cd000, ".select overflow")
  .capture 0x3d7ef4 : { *(.capture) }
  ASSERT(. <= 0x3d8000, ".capture overflow")
  .edits 0x3ded44 : { *(.edits) }
  ASSERT(. <= 0x3dee00, ".edits overflow")
  /DISCARD/ : { *(.comment*) *(.note*) *(.eh_frame*) }
}
