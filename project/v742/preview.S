/* FW132 PlayStartPwm 0xE0B49E14. The outer function saved LR, x19,
 * x20, x21 and x22. Preserve its SP when creating the local request.
 * Return to its native cbnz w0 with the displaced mov w20,w0 restored. */
.section .text.snd_preview_gate,"ax",%progbits
.p2align 2
.global snd_preview_gate
.type snd_preview_gate,%function
snd_preview_gate:
    ldr w0, [sp, #0x44]
    add x1, sp, #0x78
    bl snd_preview_info
    mov w20, w0
    movz x16, #0x9e24
    movk x16, #0xe0b4, lsl #16
    br x16
.size snd_preview_gate, .-snd_preview_gate
