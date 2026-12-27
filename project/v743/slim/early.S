/* Same x8-x11 scratch as the inherited sound copier. */
.section .early,"ax",%progbits
.global copy_preview
copy_preview:
    adr x8, preview_source
    movz x9,#0xb100
    movk x9,#0x3a,lsl #16
    mov x10,#512
1:  ldr x11,[x8],#8
    str x11,[x9],#8
    subs x10,x10,#8
    b.ne 1b
    b sound_copy
