/* FW132 Main, private shot data. Use only the confirmed low-Sv reference
 * in the statistical window. Keep all image and WB preset data intact. */
#include <stdint.h>
#include "edits.h"

typedef uint32_t u;
typedef uintptr_t p;
typedef struct { p block,slot,old,table;u prior,hashes[3]; } Root;
typedef struct { p job,ctx; u seq,idx,ob[4]; } Ticket;
typedef struct { u ready,captured,corrected,mode; Ticket slots[6]; } Receipts;
_Static_assert(sizeof(Receipts)==256,"AWB receipt layout");
extern volatile Receipts record;
extern void dgo_publish(u);
extern int prepare_pair(void);
extern u photo_dispatch(p,u,p*,const p*);
#define SEC(n) __attribute__((section(n),noinline))
#define W(a) (*(volatile u *)(p)(a))
#define Q(a) (*(volatile p *)(p)(a))
#define LOAD(v) __atomic_load_n(&(v),__ATOMIC_ACQUIRE)
#define PUT(v,x) __atomic_store_n(&(v),x,__ATOMIC_RELEASE)
#define CTX Q(0x2c4170)
#define JOB Q(0x2c4200)
#define FRAME(i) (0x3bfa70u+176u*(i))
#define VA 0xe12d9000ul
#define PAGE 0x3aa000ul
static inline void clean(p a){ __asm__ volatile("dc civac,%0"::"r"(a):"memory"); }

SEC(".page") int prepare(void){
    const volatile u *src=(const volatile u *)VA;
    volatile u *dst=(volatile u *)PAGE;
    u hash=2166136261u;
    for(u i=0;i<1024;i++){
        u val=src[i];
        hash=(hash^val)*16777619u;
        dst[i]=val;
    }
    if(hash!=AWB_PIN)return 0;
    for(u i=0;i<sizeof(edits)/sizeof(edits[0]);i++)dst[edits[i].index]=edits[i].word;
    for(u i=0;i<sizeof(record);i+=4)W((p)&record+i)=0;
    PUT(record.ready,1);
    for(p a=PAGE;a<PAGE+4096+sizeof(record);a+=64)clean(a);
    return 1;
}

SEC(".install") void publish_awb(u on){
    dgo_publish(on);
    if(!on)return;
    volatile Root *r=(volatile Root *)0x772ad0+6;
    u mode=W(0x793008);
    if(mode>5 || W(0x3bf770+20)!=1 || r->block!=0xe1200000 ||
       r->slot!=0xdffc7848 || r->table!=0x745000)return;
    volatile p *leaf=(volatile p *)0x7456c8;
    p orig=*leaf;
    if((orig&~4095ul)!=VA || (orig&3)!=3)return;
    if(!prepare_pair())return;
    *leaf=PAGE|(orig&4095);
    clean((p)leaf);
    u hash=2166136261u;
    for(u i=0;i<1024;i++)hash=(hash^W(0x745000+4*i))*16777619u;
    r->hashes[mode>>1]=hash;
    clean((p)&r->hashes[mode>>1]);
}

static SEC(".lookup") volatile Ticket *slot(p ctx, p job) {
    if (!job || !ctx || ctx != CTX || LOAD(record.ready) != 1)
        return 0;
    for (u i = 0; i < 6; i++) {
        p f = FRAME(i);
        if (LOAD(Q(f + 136)) == job && W(f + 156) == 1 && W(f + 160) < 28)
            return &record.slots[i];
    }
    return 0;
}
SEC(".capture") u capture(p site, u phase, p *regs, const p *prior) {
    u raw[4] = {(u)regs[3], (u)regs[4], (u)regs[5], (u)regs[6]};
    u rc = photo_dispatch(site, phase, regs, prior);
    p job = JOB, ctx = regs[19];
    volatile Ticket *t = slot(ctx, job);
    if (!t)
        return rc;
    PUT(t->job, 0);
    p f = FRAME(t - record.slots);
    u idx = W(f + 160);
    /* Match the red output here and the complete quartet at use time. */
    if (rc || regs[3] != (idx < 6 ? 866 : 2048u - (idx == 27)))
        return rc;
    for (u i = 0; i < 4; i++) {
        if (raw[i] < 1500 || raw[i] > 2400)
            return rc;
        t->ob[i] = raw[i];
    }
    t->ctx = ctx;
    t->seq = W(f + 148);
    t->idx = idx;
    PUT(t->job, job);
    return rc;
}

/* Point x28 to a stack quartet only for the ten original statistics
 * operations. No shared native context is swapped, even transiently. */
SEC(".select") const volatile u *select_ob(p ctx, u *local, u reference) {
    const volatile u *current = (const volatile u *)(ctx + 0x200);
    u mode = W(ctx + 0x3c);
    if (reference != 512 || (mode && mode != 23))
        return current;
    p job = JOB;
    volatile Ticket *t = slot(ctx, job);
    if (!t || LOAD(t->job) != job || t->ctx != ctx)
        return current;
    p f = FRAME(t - record.slots);
    u seq = W(f + 148), idx = W(f + 160);
    if (idx >= 6 || t->seq != seq || t->idx != idx || current[0] != 866 || current[1] != 839 ||
        current[2] != 839 || current[3] != 890u + (idx >= 4))
        return current;
    /* The ordinary low-ISO still path uses 512, confirmed by both the
     * native table and the OFF controls. Passing the same value on each
     * channel makes the original additive correction exactly zero. The
     * stored sensor quartet is diagnostic only, never a WB coefficient. */
    for (u i = 0; i < 4; i++)
        local[i] = reference;
    if (LOAD(t->job) != job || LOAD(Q(f + 136)) != job || W(f + 148) != seq)
        return current;
    return local;
}
