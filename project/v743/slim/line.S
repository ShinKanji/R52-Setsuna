/* One 8192-pixel active row in RAW14, source width 8480, left edge 272.
 * Native byte order, no intensity arithmetic. Select one 28-bit pair for
 * each output Bayer cell. Every 18 pairs, advance by 64 input pairs,
 * so the horizontal phase repeats with both streams at a byte boundary. */
.section .line,"ax",%progbits
.p2align 2
.global line
.type line,%function

/* A 28-bit pair starts at bit 0 or 4. Two successive outputs occupy 7
 * bytes. BFI replaces the unused high nibble from the first load.
 * Overlapping stores are confined to the active payload. The final
 * pair of words in each cycle writes exactly seven bytes. */
.macro grab out, k
    .set col\@, (((2 * (\k) + 1) * 16) / 9)
    ldur \out, [x1, #((col\@ * 7) / 2)]
    .if (col\@ & 1)
    lsr \out, \out, #4
    .endif
.endm

.macro emit k
    grab w2, \k
    grab w3, (\k + 1)
    bfi x2, x3, #28, #28
    .if \k == 16
    stur w2, [x0, #56]
    lsr x2, x2, #24
    stur w2, [x0, #59]
    .else
    stur x2, [x0, #((\k / 2) * 7)]
    .endif
.endm

line:
    add x1, x1, #476
    mov w4, #64
1:
    .irp k,0,2,4,6,8,10,12,14,16
    emit \k
    .endr
    add x0, x0, #63
    add x1, x1, #224
    subs w4, w4, #1
    b.ne 1b
    ret
.size line, .-line
