/* V7.4.2 Slim extension. The selection lives in plugin RAM and starts off.
 * Neither the movie setting nor the configuration journal is used. */
#include "../v72_dgo_rc2_15/lut.h"
#include "display.h"

typedef uint32_t u32;
typedef struct {
    u32 func;
    uint16_t widget, pad;
} MenuRow;
enum { PHOTO = 0x4c550006, RESOURCE = 246, MOVIE = 0x48510003 };
#define WORD(a) (*(volatile const u32 *)(uintptr_t)(a))
#define POINTER(a) (*(volatile const uintptr_t *)(uintptr_t)(a))
extern u32 sound_menu(uint64_t, u32, NativeFrame *, const NativeFrame *);
extern u32 original_menu(uint64_t, u32, NativeFrame *, const NativeFrame *);
extern const Record *prepare_display(const Record *, uintptr_t, uintptr_t);
static u32 selected;
static u32 mode(void) { return __atomic_load_n(&selected, __ATOMIC_ACQUIRE); }

static int still(void)
{
    uintptr_t gui = POINTER(0x232ec0);
    return gui && WORD(gui + 0x960) == 1;
}

/* Same sender and completion as v731_fine_icons_c3/send.S. The tag is
 * distinct from both FINE states. No file, frame or pointer crosses CPUs. */
static __attribute__((noinline)) void publish(u32 index)
{
    u32 packet[4] = {10, sizeof packet, index, PHOTO_TAG};
    typedef int (*Send)(u32, const void *, u32, uintptr_t, uintptr_t, uintptr_t);
    ((Send)0xe1435750)(0x11611034, packet, sizeof packet, 0xe1005f50, 0, 0);
    __atomic_store_n(&selected, index, __ATOMIC_RELEASE);
}

/* Observe the same validated scalar envelope as waku_message.c. Clear on
 * leaving stills, even if the independent movie monitor is switched off. */
static void on_message(uintptr_t msg)
{
    if (!msg || WORD(msg) != 4 || WORD(msg + 4))
        return;
    uintptr_t p = POINTER(msg + 8), pool = POINTER(0x2559f0);
    if (pool && p - pool < 0x6018 && (p - pool) % 24 == 0 && WORD(p) == 0x8004001c &&
        POINTER(p + 8) == p + 16 && !WORD(p + 20)) {
        u32 value = WORD(p + 16);
        if (value == 0 || value == 2)
            publish(0);
    }
}

static void insert_row(void)
{
    static const u32 prefix[] = {10, 12, 25, 230, 0x4c550001, 0x4c550004};
    volatile MenuRow *rows = (volatile MenuRow *)0x265140;
    for (unsigned i = 0; i < 6; ++i)
        if (rows[i].func != prefix[i] || rows[i].widget != 9 + i || rows[i].pad)
            return;
    if (rows[6].func != 1 || rows[6].widget || rows[6].pad)
        return;
    rows[6].widget = 15;
    rows[6].func = PHOTO;
}

u32 photo_monitor_menu(uint64_t site, u32 phase, NativeFrame *f, const NativeFrame *entry)
{
    u32 rc = sound_menu(site, phase, f, entry);
    if (rc || WORD(0x784b10) != 1)
        return rc;
    if (site == 0xe083a630 && phase == 2 && entry && entry->x[0] == 0)
        insert_row();
    if (phase || !f)
        return 0;
    u32 id = f->x[0];
    switch (site) {
    case 0xe06adc08:
        if (mode())
            on_message(f->x[28]);
        return 0;
    case 0xe08396b0:
    case 0xe0839620: {
        if (id != (site == 0xe0839620 ? RESOURCE : PHOTO))
            return 0;
        u32 *out = (u32 *)f->x[1];
        f->result = 1;
        if (out && f->x[2] >= 32) {
            out[0] = PHOTO;
            out[1] = 7;
            out[2] = 1;
            for (unsigned i = 3; i < 8; ++i)
                out[i] = 0;
            f->result = 0;
        }
        return 1;
    }
    case 0xe0839750:
        if (id != PHOTO)
            return 0;
        f->result = RESOURCE;
        return 1;
    case 0xe08397b0:
        if (id != PHOTO)
            return 0;
        f->result = 1;
        return 1;
    case 0xe0837720:
        if (f->x[1] != PHOTO)
            return 0;
        f->result = (id == 0 || id == 53) ? 6 : 3;
        return 1;
    case 0xe0837680:
    case 0xe08376e0:
    case 0xe0839d50:
        if (id != PHOTO)
            return 0;
        f->result = 0;
        return 1;
    case 0xe0838620:
    case 0xe088b9b0: {
        /* Borrow only the translated caption and option list. Never pass a
         * still SET or summary to the persistent movie handler. */
        unsigned slot = site == 0xe0838620 ? 2 : 0;
        if (f->x[slot] != PHOTO)
            return 0;
        if (slot == 2 && !f->x[0]) {
            f->result = 1;
            return 1;
        }
        f->x[slot] = MOVIE;
        rc = original_menu(site, phase, f, entry);
        f->x[slot] = PHOTO;
        return rc;
    }
    case 0xe083e240:
        if (f->x[2] != PHOTO)
            return 0;
        f->result = 1;
        if (f->x[0]) {
            ((void (*)(uintptr_t, uint16_t, uint16_t))0xe064dd50)(f->x[0], f->x[1], mode());
            f->result = 0;
        }
        return 1;
    case 0xe083ab40:
        if (id != PHOTO)
            return 0;
        f->result = 1;
        if (f->x[1] < MONITOR_MODE_COUNT && (!f->x[1] || still())) {
            publish(f->x[1]);
            f->result = 0;
        }
        return 1;
    default:
        return 0;
    }
}

/* Keep returned records immutable for the whole native call. The firmware
 * immediately copies 48 bytes. A second pass rejects an already-fitted row. */
static const Record middle[]
    __attribute__((section(".middle"))) = {LCD(512), LCD(454), LCD(426), LCD(378)};
static const Record edges[]
    __attribute__((section(".edges"))) = {LCD(544), LCD(340), LCD(546), LCD(342)};

const Record *photo_monitor_display(const Record *r, uintptr_t ctx, uintptr_t caller)
{
    u32 index = mode();
    uintptr_t addr = (uintptr_t)r;
    /* Row zero of the LCD table, five records before the known DCI row.
     * Both this address and still-context mode 0 are hardware hypotheses. */
    if (index && index < MONITOR_MODE_COUNT && addr == 0x1180f0 && ctx && !(ctx & 3) &&
        WORD(ctx) == 0 && WORD(0x793000) == 0x4f474253 && WORD(0x793004) == 4 && lcd_source(r)) {
        if (still() && mode() == index && WORD(ctx) == 0) {
            if (index == 1 || index == 6)
                return &edges[(r->visible_h - 680) + (index == 6)];
            return &middle[index - 2];
        }
    }
    return prepare_display(r, ctx, caller);
}
