#ifndef R52_OG_HEVC_H
#define R52_OG_HEVC_H
#include "../v68_fine_summary_c1/main/stock_recording_menu.h"

/* Active 4K gate shared with movie_raw_summary. Sensor guard rows are excluded. */
enum { OG_WIDTH = 4096, OG_HEIGHT = 2720 };
typedef struct {
    uint32_t timescale, duration;
    unsigned chroma; /* HEVC chroma_format_idc, 1 = 420, 2 = 422 */
} OgProfile;
typedef struct {
    const uint8_t *p;
    uint32_t size;
} OgNal; /* NAL header + EBSP, no length or start code */
typedef int64_t (*OgWrite)(void *context, const void *data, uint32_t bytes);
typedef struct {
    OgProfile video;
    OgWrite write;
    void *ctx;
    uint32_t frames;
} OgTrack;

/* An explicit request and the actual recording surface are both required.
 * A RAW readout preference alone must never select a different main codec. */
int og_profile_valid(const OgProfile *);
int og_profile(OgProfile *, unsigned requested, StockMenuContext codec, StockRecordFunction route,
               unsigned crop, const OgSizeFacts *, unsigned width, unsigned height, unsigned bits);
/* One video track. Supply the encoder's actual VPS, SPS, PPS, in that order.
 * The output owner provides an empty sink, closes it and discards failed takes. */
int og_start(OgTrack *, const OgProfile *, const OgNal headers[3], OgWrite, void *ctx);
/* Exactly one access unit per call. No frame reordering or parameter changes. */
int og_sample(OgTrack *, uint64_t pts, uint64_t dts, const OgNal *, unsigned count);
int og_finish(OgTrack *);
#endif
