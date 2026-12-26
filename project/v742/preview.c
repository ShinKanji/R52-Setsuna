/* FW132 ABeep. Only the private audition gets a replacement request.
 * AudioSE_GetDataInfo remains the source of channel, routing and volume.
 * OGSettings is the sole producer. PlayStartPwm is the sole consumer. */
#include <stdint.h>
#include <stddef.h>
typedef uint32_t u;
typedef uint64_t up;
enum { SHUTTER=4, MIN_PCM=5400, MAX_PCM=96000, BAD=0x11 };
#define WORD(p) (*(volatile u *)(up)(p))
#define PTR(p) (*(volatile up *)(up)(p))
#define LOAD(x) __atomic_load_n(&(x),__ATOMIC_ACQUIRE)
#define STORE(x,v) __atomic_store_n(&(x),(v),__ATOMIC_RELEASE)
#define CTRL PTR(0x27af00)
#define TABLE PTR(0x27af10)
#define KIND 0x53000000u
#define SEQ 0x00ffffffu

typedef struct {
    u type, event;
    up pcm, bytes, reserved[2];
    uint8_t volume, pad[3];
    u device, route, extra, khz, bits, channels, endian, spare[4];
} Request;
_Static_assert(offsetof(Request,volume)==40 && offsetof(Request,khz)==56 &&
               sizeof(Request)==88,"FW132 AudioSE request");
#define INFO ((int(*)(u,Request *))(up)0xe0b4c2d0)
#define POST ((int(*)(up,up,u,up,u))(up)0xe14a21f0)
#define ALLOC ((void *(*)(up))(up)0xe144ba00)
#define FREE ((void(*)(void *))(up)0xe144ba20)
extern int sound_preview_valid(u token);
volatile u snd_preview_installed;

typedef struct {
    up pcm, owner;
    u bytes, token;
} Ticket;
static Ticket tickets[2];
static u issued, consumed, wait_ticks;
static up silence;

static int ram(up p) {
    return p>=0x10000 && p<0x5ffff000 && !(p&7);
}
/* FW132 task/state objects may be only four-byte aligned. Read their
 * immutable 64-bit identities as two words, without an aligned u64 lvalue.
 * CTRL and TABLE retain their separate eight-byte alignment requirement. */
static int native_object(up p) {
    return p>=0x10000 && p<0x5ffff000 && !(p&3);
}
static up object_identity(up p) {
    u lo=WORD(p),hi=WORD(p+4);
    return (up)lo | ((up)hi<<32);
}
static int playable(const Request *r) {
    return r->type==1 && r->event==SHUTTER && r->volume &&
           r->khz==24 && r->bits==16 && r->channels==1;
}
static int idle(up c) {
    /* No active/queued PWM. Never stop a real shot to play a preview. */
    return !WORD(c+0xbc) && !WORD(c+0xc0) && WORD(c+0xc8)==3 &&
           !WORD(c+0x60) && !PTR(c+0xd0);
}

/* Called at most once per worker tick. 1 accepted, 0 busy, -1 unavailable.
 * A queued notification carries a number, never an address. The task's
 * first queue indexes by message kind and its PWM ring by channel only.
 * A preview which was superseded before dequeue becomes silence. */
int snd_preview_play(up pcm, u bytes, u token) {
    if (LOAD(snd_preview_installed)!=1 || !token || !sound_preview_valid(token) ||
        pcm<0x10000 || pcm>0x60000000ull-bytes || (pcm&3) ||
        bytes<MIN_PCM || bytes>MAX_PCM || (bytes&3)) return -1;
    up c=CTRL;
    if (!ram(c) || !ram(TABLE)) return -1;
    up task=PTR(c), state=PTR(c+8);
    if (!native_object(task) || !native_object(state) || object_identity(task)!=0xe2cea880 ||
        object_identity(state)!=0xe2d470f0 || object_identity(state+0x20)!=0xe17f37b0) return -1;
    u status=WORD(state+0x30);
    if (status==0 || status>4) return -1;
    if (status>=3 || !idle(c)) return 0;
    u last=LOAD(issued);
    if (last!=LOAD(consumed) && wait_ticks++<3) return 0;
    /* INFO fills every field inspected below on successful event 4. */
    Request req;
    if (INFO(SHUTTER,&req)!=0 || !playable(&req)) return -1;
    if (!silence) {
        /* A canceled, already posted PWM must complete through the same
         * state path. Its zero buffer is never shorter than the factory clip. */
        volatile u *p=ALLOC(MIN_PCM);
        if (!p) return -1;
        if ((up)p&3) { FREE((void *)p);return -1; }
        for (u i=0;i<MIN_PCM/4;i++) p[i]=0;
        silence=(up)p;
    }
    if (CTRL!=c || PTR(c)!=task || PTR(c+8)!=state || !sound_preview_valid(token))
        return -1;
    if (!idle(c)) return 0;
    u tag=KIND | ((last+1)&SEQ);
    Ticket *r=&tickets[tag&1];
    STORE(r->pcm,pcm); STORE(r->bytes,bytes); STORE(r->owner,c);
    STORE(r->token,token);
    wait_ticks=0;
    STORE(issued,tag);
    if (!sound_preview_valid(token) || POST(task,c,1,tag,1)) {
        STORE(consumed,tag);
        return -1;
    }
    return 1;
}

/* Consumed in ABeep, on the native task stack. No allocations, application
 * state changes or I/O here. Normal events retain the entire native path. */
int snd_preview_info(u event,Request *out) {
    if ((event & ~SEQ)!=KIND) return INFO(event,out);
    u latest=LOAD(issued);
    if (!silence || !ram(TABLE)) return BAD;
    int rc=INFO(SHUTTER,out);
    if (!rc && playable(out)) {
        const Ticket *r=&tickets[event&1];
        u token=LOAD(r->token), bytes=LOAD(r->bytes);
        up pcm=LOAD(r->pcm);
        int live=event==latest && LOAD(consumed)!=event &&
                 LOAD(r->owner)==CTRL && sound_preview_valid(token) &&
                 LOAD(issued)==event;
        out->pcm=live?pcm:silence;
        out->bytes=live?bytes:MIN_PCM;
    } else if (!rc) rc=BAD;
    if (event==latest && LOAD(issued)==event) STORE(consumed,event);
    return rc;
}
