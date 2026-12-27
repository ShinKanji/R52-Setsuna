/* Still Live View, EOS R5 Mark II 1.3.2. Only full-width LCD records.
 * The two source heights round to the same even result for modes 2..5. */
#pragma once
#include <stdint.h>
#include "../v66_release/v66_monitor/monitor.h"

#define LCD(h) {1024, 682, 1024, 682, 1024, (h), 1024, (h), 0, 0, 0, (682 - (h)) / 2}
#define PHOTO_TAG 0x50484431u /* PHD1, fourth word in the private MVP packet */

typedef MonitorDisplayRecord Record;
_Static_assert(sizeof(Record) == 48 && MONITOR_MODE_COUNT == 7, "display ABI");

static inline int lcd_source(const Record *r)
{
    uint32_t h = r->visible_h;
    return (h == 680 || h == 682) && r->canvas_w == 1024 && r->canvas_h == 682 &&
           r->area_w == 1024 && r->area_h == 682 && r->scaled_w == 1024 && r->scaled_h == h &&
           r->visible_w == 1024 && !r->crop_x && !r->crop_y && !r->screen_x &&
           r->screen_y == (682 - h) / 2;
}
