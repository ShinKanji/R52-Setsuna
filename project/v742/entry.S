/* FW 1.3.2, V7.4.1 Dev. Only entered from the existing photo SET
 * dispatcher's phase-zero path, after the LUT id comparison failed.
 * Keep DGO and every Canon menu on the original continuation. */
.section .text.sound_set_gate,"ax",%progbits
.global snd_set_gate
.type snd_set_gate,%function
snd_set_gate:
    add w9, w9, #4
    cmp x8, x9
    b.ne snd_other_action
    bl snd_picker_start
    b snd_action_result
.size snd_set_gate, .-snd_set_gate

/* Copy the extension out of the checked unused tails of the existing
 * two early file regions. The photo loop remains responsible for the
 * contiguous cache clean and the existing barrier/IC ordering. Only
 * x8-x11 are used, all four are re-initialized by that loop. */
.section .early_sound,"ax",%progbits
.global snd_prepare
.type snd_prepare,%function
snd_prepare:
    movz x9, #:abs_g0_nc:snd_bank
    movk x9, #:abs_g1_nc:snd_bank
    adr x8, snd_part0
    mov x10, #0x1800
1:  ldr x11, [x8], #8
    str x11, [x9], #8
    subs x10, x10, #8
    b.ne 1b
    adr x8, snd_part1
    mov x10, #0x1800
2:  ldr x11, [x8], #8
    str x11, [x9], #8
    subs x10, x10, #8
    b.ne 2b
    mov x10, #0x1000
3:  str xzr, [x9], #8
    subs x10, x10, #8
    b.ne 3b
    movz x8, #0x8000
    b snd_resume_copy
.size snd_prepare, .-snd_prepare
