#include "display.h"

#define READ(a) (*(volatile const uint32_t *)(uintptr_t)(a))
extern const volatile uint32_t photo_index;
extern int movie_controller(uintptr_t controller);
extern int movie_owns_panel(const Record *);
extern const Record fitted_waveform_rows[MONITOR_MODE_COUNT];
static const Record extra[] __attribute__((section(".extra"))) = {LCD(546), LCD(342)};

/* Controller+E4/E8 carry the input dimensions, independently of the
 * display row. Reject movie and playback owners before considering a
 * 3:2 source. The controller is supplied only by known native callers. */
const Record *photo_pick(const Record *row, uintptr_t ctrl)
{
    uint32_t index = photo_index;
    if (index == 0 || index >= MONITOR_MODE_COUNT || !ctrl || !row ||
        ((ctrl | (uintptr_t)row) & 3) || READ(0x2131404) != 1 || READ(0x213abc0) != 0x50424732 ||
        movie_controller(ctrl) || !lcd_source(row) || movie_owns_panel(row))
        return 0;
    uint32_t w = READ(ctrl + 0xe4), h = READ(ctrl + 0xe8);
    if (w < 1024 || w > 16384 || h < 640 || h > 16384)
        return 0;
    /* Accommodate 1024x680, 2048x1360 and native rounding. */
    if (h * 1024 < w * 679 || h * 1024 > w * 686)
        return 0;
    __asm__ volatile("dmb ish" ::: "memory");
    if (index != photo_index || READ(ctrl + 0xe4) != w || READ(ctrl + 0xe8) != h ||
        movie_controller(ctrl))
        return 0;
    if (row->visible_h == 682 && (index == 1 || index == 6))
        return &extra[index == 6];
    return &fitted_waveform_rows[index];
}
