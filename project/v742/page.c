/* FW 1.3.2 photo tab. The native row builder owns the seven-row RAM page.
 * The inherited dispatcher still supplies Photo LUT, DGO and the movie menu. */
#include "../v72_dgo_rc2_15/native_ui.h"
#include "picker.h"

enum { SOUND_FUNC = 0x4c550005u, SOUND_RESOURCE = 245u, SHOOT_PAGE = 6u };
typedef struct { uint32_t func; uint16_t widget, pad; } SoundRow;
_Static_assert(sizeof(SoundRow) == 8 && sizeof(LutOption) == 24, "FW132 menu ABI");

/* E1795770 = group 0, page 6. The photos and movies share this page number.
 * E083A630 compacts applicable rows and gives them consecutive widgets 9..15.
 * Insert only after the exact photo prefix, never into a gap or a movie page. */
static void add_sound_row(void)
{
    volatile SoundRow *rows = (volatile SoundRow *)(uintptr_t)0x265140;
    if (rows[0].func != 226) return;
    unsigned slot;
    if (rows[1].func == 330 && rows[2].func == 39 && rows[3].func == 413)
        slot = 4;
    else if (rows[1].func == 413 && rows[2].func == 18)
        slot = 3;
    else
        return;
    for (unsigned i = 0; i < slot; ++i)
        if (rows[i].widget != 9 + i || rows[i].pad) return;
    for (unsigned i = slot; i < 7; ++i)
        if (rows[i].func != 1 || rows[i].widget || rows[i].pad) return;
    rows[slot].widget = (uint16_t)(9 + slot);
    rows[slot].func = SOUND_FUNC;
}

static uint64_t describe(uintptr_t out, uint64_t capacity)
{
    if (!out || capacity < 32) return 1;
    uint32_t *v = (uint32_t *)out;
    v[0] = SOUND_FUNC;
    v[1] = 23; /* Native text-summary row, as used by Photo LUT. */
    v[2] = 6;  /* Action, serviced by the picker; no stock property. */
    for (unsigned i = 3; i < 8; ++i) v[i] = 0;
    return 0;
}

static uint64_t summary(uintptr_t view, uint16_t widget)
{
    if (!view) return 1;
    const char *value = snd_picker_value();
    if (!value) return 1;
    unsigned n = 0;
    while (n < 64 && value[n]) ++n;
    if (n == 64) return 1;
    photo_ui_note_parent(view, widget);
    typedef uint64_t (*Submit)(uintptr_t, uint32_t, const char *, uint32_t, uint32_t);
    return ((Submit)(uintptr_t)0xe0b85a80)(view, 0x010c5100, value, n + 1, widget);
}

/* A branch from photo_gui_dispatch calls this wrapper at the original BL.
 * The distinct SET/factory callbacks are handled in the picker dispatcher. */
uint32_t sound_menu(uint64_t site, uint32_t phase, NativeFrame *f, const NativeFrame *entry)
{
    if (site == 0xe083a630 && phase == 2 && entry && entry->x[0] == SHOOT_PAGE)
        add_sound_row();
    if (phase || !f) return photo_menu(site, phase, f, entry);

    uint32_t id = (uint32_t)f->x[0];
    switch (site) {
    case 0xe0837720:
        if ((uint32_t)f->x[1] != SOUND_FUNC) break;
        f->result = (id == SHOOT_PAGE || id == 53) ? 6 : 3;
        return 1;
    case 0xe0838620:
        if ((uint32_t)f->x[2] != SOUND_FUNC) break;
        if (!f->x[0]) { f->result = 1; return 1; }
        ((void (*)(uintptr_t, uint16_t, const char *))(uintptr_t)0xe064d8d0)
            (f->x[0], (uint16_t)f->x[1], snd_picker_title());
        f->result = 0;
        return 1;
    case 0xe083e240:
        if ((uint32_t)f->x[2] != SOUND_FUNC) break;
        f->result = summary(f->x[0], (uint16_t)f->x[1]);
        return 1;
    case 0xe0839620:
    case 0xe08396b0:
        if (id != (site == 0xe0839620 ? SOUND_RESOURCE : SOUND_FUNC)) break;
        f->result = describe(f->x[1], f->x[2]);
        return 1;
    case 0xe0839750:
        if (id != SOUND_FUNC) break;
        f->result = SOUND_RESOURCE;
        return 1;
    case 0xe08397b0:
        if (id != SOUND_FUNC) break;
        f->result = 6;
        return 1;
    case 0xe0837680:
    case 0xe08376e0:
    case 0xe0839d50:
        if (id != SOUND_FUNC) break;
        f->result = 0;
        return 1;
    case 0xe088b9b0: {
        /* Only a summary in the parent, never a second generic popup. */
        static LutOption shown;
        if (id != SOUND_FUNC) break;
        if (f->x[2] && f->x[3]) {
            shown.text = snd_picker_value();
            *(const LutOption **)(uintptr_t)f->x[2] = &shown;
            *(uint32_t *)(uintptr_t)f->x[3] = 1;
            f->result = (uintptr_t)&shown;
        } else f->result = 0;
        return 1;
    }
    case 0xe083ab40:
        if (id != SOUND_FUNC) break;
        /* The picker alone owns confirmation. Never invoke a stock setter. */
        f->result = 1;
        return 1;
    }
    return photo_menu(site, phase, f, entry);
}
