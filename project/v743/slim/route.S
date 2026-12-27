.syntax unified
.cpu cortex-a9
.thumb
.section .route,"ax"
.global route
.thumb_func
route:
    /* The fifth argument is the physical payload size, r3 is Ctrl.
     * Only inspect the extension after confirming size and both words.
     * r1 is dead on the inherited path. The wide load keeps all following
     * symbols at their checked addresses. accept() validates DGOB/DGOX,
     * the frame id, both Sv values and the exposure delta before any store. */
    ldr.w r1,[sp]
    cmp r1,#24
    bne 5f
    ldr r1,[r2]
    cmp r1,#6
    bne 5f
    ldr r1,[r2,#4]
    cmp r1,#8
    bne 5f
    push {r3-r7,lr}
    mov r6,r0
    mov r4,r2
    mov r0,r2
    bl accept
    b.w release
5:  b.w inherited
