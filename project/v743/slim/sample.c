/* EOS R5 Mark II FW 1.3.2. Preserve the 48-row Tw transport and all
 * margins. The DgoMap worker is the only owner of the two scratch
 * planes until make() completes. Nothing is published on failure. */
#include <stdint.h>
typedef uint64_t up;
typedef uint32_t u;
typedef uint8_t byte;
enum { H_PITCH=14840, T_PITCH=4088, BAND=237440 };
extern int transfer(void*,up,u,u);
extern void rows(byte*,u,u,u);
extern void line(byte*,const byte*);

_Static_assert(2*H_PITCH<=BAND && 2*H_PITCH%16==0, "two-row transfer");
_Static_assert(64*63==4032 && 49+4032+7==T_PITCH, "Tw row extent");
_Static_assert(64*224==8192*14/8, "full RAW row extent");

__attribute__((section(".render"),noinline))
int render_band(byte *dst,u y,u n,u index,up high){
    if(index>=9 && (index<12 || index>=16)){
        rows(dst,y,n,index);
        return 1;
    }
    byte *src=*(byte *volatile *)(up)0x3bff60;
    if((up)src!=(up)dst+BAND)return 0;
    for(u j=0;j<n;j++,dst+=T_PITCH){
        u row=y+j-3;
        if(row>=1536)continue;
        /* Each new pair starts on R/Gr. The following Gb/B row can
         * start the next band. Only the first scratch is used for
         * outbound Tw and inbound border data between those calls.
         * Each shot begins its active region at row 0 with a fresh read. */
        if(!(row&1)){
            u first=176+2*(((row+1)*683)/384);
            if(!transfer(src,high+first*H_PITCH,2*H_PITCH,0))return 0;
        }
        line(dst+49,src+(row&1)*H_PITCH);
    }
    return 1;
}
