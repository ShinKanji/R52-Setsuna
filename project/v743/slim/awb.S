/* The previous BL returned w0, x1:x2 have just been loaded from the
 * native stack. The ten non-variadic helpers take at most seven arguments.
 * The caller's outgoing argument space [sp+16,sp+32) is dead until after
 * the last statistics call. x28 is rebuilt from x19 before that call. */
.section .gate,"ax",%progbits
.global awb_gate
.type awb_gate,%function
awb_gate:
    stp x0, x1, [sp,#-32]!
    stp x2, x30, [sp,#16]
    mov x0, x27
    add x1, sp, #48
    mov w2, w22     /* FW132 reference selected by the native WB routine */
    bl select_ob
    mov x28, x0
    ldp x2, x30, [sp,#16]
    ldp x0, x1, [sp],#32
    mov w9, w0
    ldr x3, [x28,#8]
    add x7, sp, #0x190
    mov w4, w22
    movz x16, #0x9810
    movk x16, #0xe12d, lsl #16
    br x16
.size awb_gate, .-awb_gate
