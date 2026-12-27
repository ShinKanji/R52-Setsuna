.syntax unified
.cpu cortex-a9
.thumb

// Within receive.S, after validating command 10 and the 16-byte packet.
// Preserve the existing dispatcher's stack, owner (r6) and packet (r4).
.section .receive_photo,"ax"
.global receive_photo
.thumb_func
receive_photo:
    ldr r0, [r4, #12]
    ldr r1, =0x50484431
    cmp r0, r1
    bne 1f
    ldr r0, [r4, #8]
    cmp r0, #6
    bhi 2f
    ldr r1, =photo_index
    dmb ish
    str r0, [r1]
2:  b.w release_packet
1:  ldr r1, =clip_state
    str r3, [r1, #56]
    b.w fine_continue
.ltorg

// Enter from the two tails of the existing display-isolation helpers.
// All unclaimed calls retain the original arguments and continuations.
.section .lookup,"ax"
.global photo_lookup, photo_frame
.thumb_func
photo_lookup:
    push {r0-r4,lr}
    ldr r4, =0xe017a9a5
    cmp r3, r4
    beq 1f
    ldr r4, =0xe017aa2f
    cmp r3, r4
    beq 2f
    ldr r4, =0xe017a919
    cmp r3, r4
    bne 3f
2:  mov r1, r2
1:  bl photo_pick
    cbz r0, 3f
    str r0, [sp]
    pop {r0-r4,pc}
3:  pop.w {r0-r4,lr}
    b.w movie_lookup
.ltorg
.section .photo,"ax"

.thumb_func
photo_frame:
    push {r0-r4,lr}
    bl photo_pick
    cbz r0, 1f
    // Only the three vertical fields of the caller's private frame copy.
    ldr r1, [sp]
    ldr r2, [r0, #20]
    ldr r3, [r0, #44]
    str r2, [r1, #20]
    str r2, [r1, #28]
    str r3, [r1, #44]
    dmb ish
    pop {r0-r4,pc}
1:  pop.w {r0-r4,lr}
    b.w movie_frame
.ltorg
