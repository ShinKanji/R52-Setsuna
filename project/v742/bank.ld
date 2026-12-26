/* Main CPU, FW 1.3.2 only. Source bytes are in the resident image;
   the only runtime destination is our own extension of the photo bank. */
ENTRY(snd_prepare)
snd_bank = 0x3ab790;
snd_part0 = 0x090b0800;
snd_part1 = 0x090b2800;
snd_resume_copy = 0x090b0004;
snd_other_action = 0x3d3830;
snd_action_result = 0x3d3628;
snd_existing_build = 0x3fb0b8;
snd_existing_rows = 0x3fbf34;
snd_existing_rows_done = 0x3fbfbc;
snd_existing_back = 0x3fd2b8;
snd_existing_back_close = 0x3fd2c4;
snd_existing_accept = 0x3fd314;
snd_existing_accept_end = 0x3fd3cc;
snd_existing_close = 0x3fd188;
snd_existing_ui_text = 0x3fd000;
snd_existing_footer_test = 0x3fd0e4;
snd_existing_footer_done = 0x3fd110;
snd_existing_close_resume = 0x3fd1b4;
snd_existing_teardown_resume = 0x3fc76c;
snd_existing_focus = 0x3fd760;
snd_existing_ui_page = 0x3fe080;
snd_existing_publish = 0x7a66b0;

SECTIONS {
    . = snd_bank;
    .text : { *(.text*) }
    .rodata : { *(.rodata*) }
    .data : { *(.data*) }
    ASSERT(. <= 0x3ae000, "sound code overlaps private audio page")
    /* [0x3ae000,0x3af000) is the private runtime audio page. */
    . = 0x3af000;
    .bss (NOLOAD) : { *(.bss*) *(COMMON) }
    ASSERT(. <= 0x3af790, "sound BSS overlaps the photo bank")
    .early_sound 0x090b0580 : { *(.early_sound) }
    ASSERT(. <= snd_part0, "early sound copier exceeds reserved space")
    /DISCARD/ : { *(.comment*) *(.note*) *(.eh_frame*) }
}
