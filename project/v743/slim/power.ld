ENTRY(wake_tick)
dgo_storage_tick = 0x3bb524;
dgo = 0x3bf770;
SECTIONS {
  .aux 0x3df630 : { *(.aux) }
  ASSERT(. <= 0x3df730, "AUX overflow")
  .receipt 0x3df730 (NOLOAD) : { *(.receipt) }
  ASSERT(. == 0x3df760, "receipt extent")
  .power 0x3fee50 : { *(.text*) }
  ASSERT(. <= 0x3ff000, "UI overflow")
  /DISCARD/ : { *(.comment*) *(.note*) *(.eh_frame*) }
}
