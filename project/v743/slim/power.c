/* FW 1.3.2 Main. One OGSettings writer. No property changes, no power-on
 * request and no new card I/O. Only the original manager owns its counters.
 * The two notifications are asynchronous. Never retry an unconfirmed post. */
#include "../../v72_dgo_rc2_15/dgo.h"
typedef uint32_t u32;
typedef uintptr_t up;
#define WORD(p) (*(const volatile u32 *)(up)(p))
#define ROOT (*(const volatile up *)0x21b9f0)
#define AUX __attribute__((section(".aux"),noinline))
enum { IDLE, ACQUIRING, HELD, RELEASING, STOP };
enum { CLIENT=0xfe, PROHIBIT=0xe052b2b0, PERMIT=0xe052b2c0 };
typedef struct {
    u32 phase, owner, acquired, released;
    u32 ticks, state, total, client;
    u32 requested, posts[2], lost;
} Receipt;
_Static_assert(sizeof(Receipt)==48 && offsetof(DgoState,prepared)==504 &&
               offsetof(DgoState,load_error)==512,"C2 RAM ABI");
__attribute__((section(".receipt"))) volatile Receipt wake;

static AUX unsigned wanted(void){
    return dgo.magic==DGO_MAGIC && dgo.abi==DGO_ABI && dgo.installed==1 &&
        __atomic_load_n(&dgo.pending,__ATOMIC_ACQUIRE)==1 &&
        __atomic_load_n(&dgo.prepared,__ATOMIC_ACQUIRE)==1 && !dgo.load_error;
}
static AUX void post(up p, unsigned take){
    if(ROOT!=p || WORD(p+24)!=1) return;
    if(take && (WORD(0x21b54c) || WORD(0x21b558)))return;
    wake.owner=p;
    wake.phase=take?ACQUIRING:RELEASING;
    unsigned rc=((unsigned(*)(unsigned))(up)(take?PROHIBIT:PERMIT))(CLIENT);
    if(rc&1)wake.phase=STOP;
}

void wake_tick(void){
    dgo_storage_tick(); /* preserved call, exactly once, before our state sample */
    unsigned want=wanted();
    unsigned phase=wake.phase;
    if(phase>=STOP)return;
    up p=ROOT;
    if(phase && p!=wake.owner)goto stop;
    if(p<0x100000 || p>0x44000000-0xa80 || (p&3))return;
    /* Both FW132 handles must have a nonzero low word. */
    if(!WORD(p+8) || !WORD(p+16))return;
    unsigned state=WORD(p+24), n=WORD(p+0x5c+4*CLIENT), total=WORD(p+32);
    if(state!=1 && (phase || state>=3))wake.lost=1;
    if(phase==RELEASING){
        if(!n){
            wake.phase=IDLE;
        }
        return;
    }
    if(state!=1)return;
    if(!phase){
        if(want && !wake.lost && !n && total<16)post(p,1);
        return;
    }
    if(!n && phase==ACQUIRING)return;
    if(n!=1 || !total || total>32)goto stop;
    if(phase==ACQUIRING){
        wake.phase=HELD;
    }
    /* Only relinquish at shutdown once the native owner 0x8a is visible.
     * If the worker is stopped, the volatile reference expires with RAM. */
    if(WORD(0x21b54c) || WORD(0x21b558)){
        if(!WORD(p+0x5c+4*0x8a) || total<2)return;
    }else if((want && !wake.lost) || WORD(0x22a74c) ||
             WORD(0x22a938) || WORD(0x22a93c))return;
    post(p,0);
    return;
stop:
    wake.phase=STOP;
}
