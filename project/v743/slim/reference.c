/* FW 1.3.2 AWB C4. Use only the current fused frame's own reference before the user shift.
 * Input and output are pre-shift inverse coefficients, not AsShot gains. */
#include <stdint.h>
typedef uint32_t u;
typedef uintptr_t p;
typedef struct {
    p job, ctx;
    u seq, idx, ob[4];
} Ticket;
typedef struct {
    u magic, seen, applied, reason, kind, mode, seq, idx;
    u r, b, k, ref_r, ref_b, ref_k, g1, g2;
} Trace;
_Static_assert(sizeof(Trace) == 64 && sizeof(Ticket) == 40, "layout");
extern volatile Trace receipt;
extern volatile Ticket tickets[];
extern int prepare_stats(void);
extern volatile Ticket *ticket_for(p ctx, p job);
extern void pre_shift(void);
#define MAGIC 0x33425741u
#define W(a) (*(volatile u *)(p)(a))
#define Q(a) (*(volatile p *)(p)(a))
#define LOAD(v) __atomic_load_n(&(v), __ATOMIC_ACQUIRE)
#define JOB Q(0x2c4200)
#define CTX Q(0x2c4170)
#define REFVA 0xe12dd000u
extern volatile u page_data[];
#define REFPA ((p)page_data)
static inline void clean(p a) { __asm__ volatile("dc civac,%0" ::"r"(a) : "memory"); }

/* Called inside the existing publisher. The old installer writes the C2
 * leaf and recomputes the mode hash over the final table on return. */
int prepare_pair(void) {
    if (!prepare_stats())
        return 0;
    volatile p *leaf = (volatile p *)0x7456e8;
    p orig = *leaf;
    if (orig != 0xe12dd703u)
        return 1;
    volatile u *dst = (volatile u *)REFPA;
    const volatile u *src = (const volatile u *)REFVA;
    u h = 2166136261u;
    for (u i = 0; i < 1024; i++) {
        u w = src[i];
        h = (h ^ w) * 16777619u;
        dst[i] = w;
    }
    if (h != 0xb711775au)
        return 1;
    dst[0x780 / 4] = 0x58000050;
    dst[0x784 / 4] = 0xd61f0200;
    dst[0x788 / 4] = (u)(p)pre_shift;
    dst[0x78c / 4] = 0;
    receipt.magic = MAGIC;
    for (u i = 4; i < sizeof(receipt); i += 4)
        W((p)&receipt + i) = 0;
    clean((p)&receipt);
    for (p a = REFPA; a < REFPA + 4096; a += 64)
        clean(a);
    *leaf = REFPA | (orig & 4095);
    clean((p)leaf);
    return 1;
}

/* Allow a material divergence from ordinary Auto only. A large jump can
 * indicate a different illuminant between preview and actuation. */
static __attribute__((always_inline)) inline int pair_ok(u a, u b) {
    return a >= 192 && a <= 2048 && b >= 192 && b <= 2048 && a * 2 <= b * 3 && b * 2 <= a * 3;
}
static __attribute__((always_inline)) inline int changed(u a, u b) {
    return (a > b ? a - b : b - a) * 32 > a;
}

void choose_reference(p ctx, p work, volatile u *pick) {
    if (!work || (p)pick != work + 0x1c || receipt.magic != MAGIC)
        return;
    p job = JOB;
    volatile Ticket *t = ticket_for(ctx, job);
    if (!t || LOAD(t->job) != job || t->ctx != ctx)
        return;
    p f = 0x3bfa70u + 176u * (t - tickets);
    u idx = t->idx, seq = t->seq;
    if (idx >= 28 || idx != W(f + 160) || seq != W(f + 148))
        return;
    /* Match the four per-channel levels installed by this frame's color
     * dispatcher. ISO 25600..40000 and 51200 have a different blue level. */
    u gr, red, blue;
    if (idx < 6) {
        gr = 839;
        red = 866;
        blue = 890u + (idx >= 4);
    } else {
        gr = 2048;
        red = 2048u - (idx == 27);
        blue = red - (idx >= 24);
    }
    if ((W(ctx + 0x200) ^ red) | (W(ctx + 0x204) ^ gr) | (W(ctx + 0x208) ^ gr) |
        (W(ctx + 0x20c) ^ blue))
        return;
    u mode = W(ctx + 0x3c), kind = W(ctx + 0x218);
    if (mode != 0 || (kind != 1 && kind != 3 && kind != 4) || W(ctx + 0xe8) == 0x3a)
        return;

    /* Both copies were made for this invocation by FW132 before selection.
     * Reject a different native choice (including a special override). */
    const u *v = (const u *)(work + 0x314);
    for (unsigned i = 0; i < 5; i++)
        if (pick[i] != W(work + 0xa8 + 4 * i) || v[i] != W(work + 0x80 + 4 * i)) {
            return;
        }
    u r = pick[0], b = pick[3], rr = v[0], bb = v[3], k = v[4];
    if (v[1] != 1024 || v[2] != 1024 || k < 1800 || k > 15000 || !pair_ok(r, rr) || !pair_ok(b, bb))
        return;
    if (!changed(r, rr) && !changed(b, bb)) {
        return;
    }
    if (LOAD(t->job) != job || LOAD(Q(f + 136)) != job || W(f + 148) != seq || W(f + 156) != 1 ||
        W(f + 160) != idx || JOB != job || CTX != ctx)
        return;
    pick[0] = rr;
    pick[1] = 1024;
    pick[2] = 1024;
    pick[3] = bb;
    pick[4] = k;
}
