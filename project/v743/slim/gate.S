/* FW132 0xE12DD780, after native choice, before either axis is applied.
 * Keep every live register, including NZCV. X16 is the veneer scratch.
 * x19 == work+0x1c. The five words are local to this development pass. */
.section .hook,"ax",%progbits
.global pre_shift
.type pre_shift,%function
pre_shift:
    stp x0,x1,[sp,#-160]!
    stp x2,x3,[sp,#16]
    stp x4,x5,[sp,#32]
    stp x6,x7,[sp,#48]
    stp x8,x9,[sp,#64]
    stp x10,x11,[sp,#80]
    stp x12,x13,[sp,#96]
    stp x14,x15,[sp,#112]
    stp x17,x30,[sp,#128]
    mrs x16,nzcv
    str x16,[sp,#144]
    mov x0,x25
    mov x1,x28
    mov x2,x19
    bl choose_reference
    ldr x16,[sp,#144]
    msr nzcv,x16
    ldp x17,x30,[sp,#128]
    ldp x14,x15,[sp,#112]
    ldp x12,x13,[sp,#96]
    ldp x10,x11,[sp,#80]
    ldp x8,x9,[sp,#64]
    ldp x6,x7,[sp,#48]
    ldp x4,x5,[sp,#32]
    ldp x2,x3,[sp,#16]
    ldp x0,x1,[sp],#160
    ldrh w4,[x21,#0x1a1e]
    mov x10,#0x1a20
    add x1,x25,#0x42
    add x0,x25,#0x40
    movz x16,#0xd790
    movk x16,#0xe12d,lsl #16
    br x16
.size pre_shift,.-pre_shift
