/* Only the private V7.4.1 PhotoUI paths branch here. The other pages
 * replay the exact displaced instructions and preserve their NZCV inputs. */
.section .text.snd_picker,"ax"
.p2align 2
.global snd_picker_rows_gate
snd_picker_rows_gate:
    /* Native-style build() has created the list and footer. x0 is the
     * shell; w29 contains the page. Other pages use the original labels. */
    cmp w29, #6
    b.eq 1f
    adrp x21, snd_existing_ui_text
    b snd_existing_rows
1:  bl snd_picker_rows
    b snd_existing_rows_done

.global snd_picker_back_gate
snd_picker_back_gate:
    cmp w8, #6
    b.ne 1f
    b snd_existing_back_close
1:  cmp w8, #5
    b snd_existing_back

.global snd_picker_accept_gate
snd_picker_accept_gate:
    /* Original accept() saved x30/x19 and called focus() into w0. */
    cmp w8, #6
    b.ne 2f
    bl snd_picker_commit
    cbnz w0, 1f
    b snd_existing_accept_end
1:  mov w0, #1
    ldp x30, x19, [sp], #16
    b snd_existing_close
2:  cmp w8, #2
    b snd_existing_accept

/* footer_sync() has saved its caller's LR. For ordinary PhotoUI pages
 * replay cmp w8,#1, then resume on the original conditional branch. */
.global snd_picker_focus_gate
snd_picker_focus_gate:
    cmp w8, #6
    b.ne 3f
    bl snd_picker_changed
    b snd_existing_footer_done
3:  cmp w8, #1
    b snd_existing_footer_test

/* Both call sites are after the stack save and before the page is cleared.
 * All live inputs for the remaining teardown are in saved registers. Restore
 * the exact ADRP originally used to access the parent and menu context. */
.global snd_picker_close_gate
snd_picker_close_gate:
    bl snd_picker_depart
    adrp x8, snd_existing_ui_page
    b snd_existing_close_resume

.global snd_picker_teardown_gate
snd_picker_teardown_gate:
    bl snd_picker_depart
    adrp x8, snd_existing_ui_page
    b snd_existing_teardown_resume
