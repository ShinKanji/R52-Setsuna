/* FW132. Extend the same single-threaded photo publication used by the
 * FINE icons. The slot on the original ROM remains untouched. */
#include <stdint.h>
typedef uint32_t u;
typedef uintptr_t p;
typedef struct {p block,slot,old,table; u prior,hashes[3];} Root;
extern void snd_existing_publish(u);
extern void snd_preview_gate(void);
extern volatile u snd_preview_installed;
#define RAM 0x3ae000ul
#define ROM 0xe0b49000ul
static inline void clean(p a){
    __asm__ volatile("dc civac,%0"::"r"(a):"memory");
}
static __attribute__((noinline)) void install_preview(void){
    Root *r=(Root *)0x772ad0+2;
    u mode=*(volatile u *)0x793008;
    if (mode>5 || r->block!=0xe0a00000 || r->slot!=0xdffc7828 || r->table!=0x74c000)return;
    volatile p *leaf=(volatile p *)(r->table+0x149*8);
    p before=*leaf;
    if ((before & ~4095ul)!=ROM || (before & 3)!=3)return;
    const volatile u *src=(const volatile u *)ROM;
    if(src[0xe14/4]!=0xb94047e0 || src[0xe18/4]!=0x9101e3e1 ||
       src[0xe1c/4]!=0x9400092d || src[0xe20/4]!=0x2a0003f4)return;
    volatile u *page=(volatile u *)RAM;
    for(u i=0;i<1024;i++)page[i]=src[i];
    page[0xe14/4]=0x58000050;page[0xe18/4]=0xd61f0200;
    page[0xe1c/4]=(u)(p)snd_preview_gate;page[0xe20/4]=0;
    for(p i=RAM;i<RAM+4096;i+=64)clean(i);
    *leaf=RAM|(before&4095);
    clean((p)leaf);
    const volatile u *table=(const volatile u *)r->table;
    u hash=2166136261u;
    for(u i=0;i<1024;i++)hash=(hash^table[i])*16777619u;
    r->hashes[mode>>1]=hash;
    __atomic_store_n(&snd_preview_installed,1,__ATOMIC_RELEASE);
    clean((p)&snd_preview_installed);
}
void snd_preview_publish(u on){
    if(on)install_preview();
    snd_existing_publish(on);
}
