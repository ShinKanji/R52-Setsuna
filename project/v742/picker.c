/* FW 1.3.2. Page 6 borrows the V7.4.1 PhotoUI ListView, including the
 * real SET, MENU, front/rear dials, touch rows, scrollbar and owner cleanup.
 * No file I/O runs on this thread. Names are display-only, never file keys.
 */
#include <stdint.h>
#include <stddef.h>
#include "audio.h"
#include "picker.h"

typedef uint32_t u;
typedef uintptr_t ptr;
enum { PAGE_SOUND = 6, LIMIT = 8 };
typedef struct {
    ptr shell, list, bar;
    u page, building, theme, palette, focus, count, return_page, look_focus;
    u detail_slot, field, operation, awaiting;
    u row_value[35], row_slot[35];
    char names[35][64];
} UI;
_Static_assert(offsetof(UI,page)==24 && offsetof(UI,count)==44 &&
               offsetof(UI,awaiting)==68 && offsetof(UI,names)==352,"PhotoUI ABI");

#define UI_PTR ((UI *)0x3fe068)
#define WORD(a) (*(volatile u *)(ptr)(a))
#define BYTE(a) (*(volatile uint8_t *)(ptr)(a))
#define PTR(a) (*(volatile ptr *)(ptr)(a))
enum { CONTEXT=0x10f0e8, SAVED=0x3fedfc, HAS_SAVED=0x3fee04, ROUTING=0x3fee08 };
static volatile u opening;
static u previous_focus;
extern u snd_existing_focus(void);
static char caption[48];

static u language(void) {
    ptr slot=PTR(0x255650);
    if (!slot || (slot&1)) return 0;
    ptr model=PTR(slot);
    if (!model || (model&1)) return 0;
    u code=BYTE(model+0xa58);
    return code==12 ? 1 : code==13 ? 2 : 0;
}

enum { TITLE, DEFAULT_SOUND, EMPTY, BAD_FILE, SAVE_FAILED, BUSY };
static const char *label(u id) {
    static const char *const labels[][3]={
        {"E-shutter sound","电子快门声","電子快門聲"},
        {"Default","原厂","原廠"},
        {"No WAV files","无WAV文件","無WAV檔案"},
        {"Cannot read WAV","无法读取WAV","無法讀取WAV"},
        {"Save failed","保存失败","儲存失敗"},
        {"Loading...","正在读取...","正在讀取..."}
    };
    return labels[id][language()];
}

/* Reserve at most 42 bytes for the native one-column row, allowing a
 * separate prefix. The native font subsets use BMP code points only.
 * Reject malformed UTF-8 and controls, never split a multibyte character. */
static void name_text(char *out,const char *s,u cells,u byte_limit,int stem) {
    const uint8_t *p=(const uint8_t *)s;
    u n=0,w=0;
    while (*p) {
        if (stem && p[0]=='.' && p[1] && p[2] && p[3] && !p[4]) break;
        u k=1,valid=*p>=32 && *p<127;
        if (*p>=0xc2 && *p<0xf0 && (p[1]&0xc0)==0x80) {
            if (*p<0xe0) k=2;
            else if ((p[2]&0xc0)==0x80 && !(*p==0xe0 && p[1]<0xa0)
                     && !(*p==0xed && p[1]>=0xa0)) k=3;
            valid=k>1;
        }
        u width=k==1 ? 1 : 2;
        if (w+width>cells || n+k>byte_limit) {
            /* Three bytes and three cells become the ellipsis. */
            while (n && (n+3>byte_limit || w+3>cells)) {
                do { --n; } while (n && ((uint8_t)out[n]&0xc0)==0x80);
                w-=(uint8_t)out[n]<128 ? 1 : 2;
            }
            out[n++]='.';out[n++]='.';out[n++]='.';
            break;
        }
        if (valid) for (u j=0;j<k;j++) out[n++]=(char)p[j];
        else out[n++]='?';
        p+=k;w+=width;
    }
    out[n]=0;
}

const char *snd_picker_title(void) {
    return label(TITLE);
}

const char *snd_picker_value(void) {
    u i=sound_display();
    if (i && i<=LIMIT && i<=sound_count()) {
        name_text(caption,sound_name(i),14,sizeof(caption)-1,1);
        if (*caption) return caption;
    }
    return label(DEFAULT_SOUND);
}

int snd_picker_start(void) {
    /* Share the synchronous private factory transaction, without requiring
     * the LUT catalogue or taking the PictureStyle setter path. */
    if (WORD((ptr)&UI_PTR->page) || WORD((ptr)&UI_PTR->building) ||
        BYTE(ROUTING) || BYTE(HAS_SAVED) || opening || sound_busy()) return 0;
    WORD(SAVED)=WORD(CONTEXT);WORD(SAVED+4)=WORD(CONTEXT+4);
    BYTE(HAS_SAVED)=1;
    opening=1;
    BYTE(ROUTING)=1;
    ((uint64_t(*)(uint64_t))(ptr)0xe0860020)(0x62);
    BYTE(ROUTING)=0;
    opening=0;
    if (WORD((ptr)&UI_PTR->page)==PAGE_SOUND) return 1;
    if (!WORD((ptr)&UI_PTR->page) && BYTE(HAS_SAVED)) {
        WORD(CONTEXT)=WORD(SAVED);WORD(CONTEXT+4)=WORD(SAVED+4);
        BYTE(HAS_SAVED)=0;
    }
    return 0;
}

extern int snd_existing_build(u page,u focus);
int snd_picker_factory(void) {
    if (!opening) return ((int(*)(void))(ptr)0x3fb038)();
    opening=0;
    if (UI_PTR->page || sound_busy()) return 0;
    UI_PTR->awaiting=0;
    u i=sound_current();
    /* Opening directly on a previously confirmed row is not a preview. */
    previous_focus=i<=LIMIT && i<=sound_count() ? i : 0;
    return snd_existing_build(PAGE_SOUND,previous_focus);
}

/* build() owns the same GUI critical section as the import list. */
void snd_picker_rows(ptr shell) {
    u n=sound_count(),current=sound_current(),err=sound_error();
    if (n>LIMIT) n=0;
    if (current>n) current=0;
    u title=sound_busy()? BUSY : err==10 ? SAVE_FAILED : err ? BAD_FILE : n ? TITLE : EMPTY;
    ((uint64_t(*)(ptr,u,const char *))(ptr)0xe064d8d0)(shell,2,label(title));
    UI_PTR->count=n+1;
    for (u i=0;i<=n;i++) {
        char *dst=UI_PTR->names[i];
        *dst++=i==current ? '*' : ' ';
        *dst++=' ';
        if (i) {
            *dst++=(char)('0'+i);*dst++='.';*dst++=' ';
            name_text(dst,sound_name(i),30,37,0);
        } else name_text(dst,label(DEFAULT_SOUND),30,40,0);
    }
}

int snd_picker_commit(u index) {
    if (UI_PTR->page!=PAGE_SOUND || index>=UI_PTR->count ||
        index>LIMIT || index>sound_count() || sound_busy()) return 0;
    /* No selectable file, including an unbound boot volume. Let SET
     * dismiss the information page without queueing a card write. */
    if (UI_PTR->count==1) return index==0;
    return sound_select(index);
}

/* WinSys has finished applying the complete dial movement (possibly many
 * steps), arrow or touch gesture by the time it refreshes the footer. The
 * ListView contains the absolute selection, independent of scroll offset.
 * A redraw, duplicate touch and an end-stop key must never queue a repeat. */
void snd_picker_changed(void) {
    if (UI_PTR->page!=PAGE_SOUND || UI_PTR->building || !UI_PTR->list) return;
    u i=snd_existing_focus();
    if (i==previous_focus || i>=UI_PTR->count || i>LIMIT || i>sound_count()) return;
    previous_focus=i;
    (void)sound_preview(i);
}

/* Called while the page id still identifies the owner, including the
 * system teardown which bypasses normal close_ui(). */
void snd_picker_depart(void) {
    if (UI_PTR->page==PAGE_SOUND) sound_preview_cancel();
}
