ENTRY(route)
accept = 0x213edb1;
release = 0x213ab17;
inherited = 0x2120141;
SECTIONS {
 .route 0x213ec0c : { *(.route) }
 ASSERT(SIZEOF(.route)==40,"S1 route extent")
 /DISCARD/ : { *(.ARM.exidx*) *(.comment*) *(.note*) }
}
