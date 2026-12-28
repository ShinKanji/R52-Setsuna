#include "capture.h"

static int fits(const OgProfile *profile, const OgFrame *f)
{
    if (!f || f->width != OG_WIDTH || f->height != OG_HEIGHT || f->bits != 10 ||
        f->chroma != profile->chroma || (f->chroma != 1 && f->chroma != 2))
        return 0;
    for (unsigned i = 0; i < 3; ++i) {
        unsigned rows = (i && f->chroma == 1) ? OG_HEIGHT / 2 : OG_HEIGHT;
        unsigned row = i ? OG_WIDTH : 2 * OG_WIDTH;
        uint64_t span = (uint64_t)(rows - 1) * f->pitch[i] + row;
        uintptr_t p = (uintptr_t)f->plane[i];
        if (!p || (p & 1) || (f->pitch[i] & 1) || f->pitch[i] < row || span > f->bytes[i] ||
            p > UINTPTR_MAX - span) return 0;
    }
    return 1;
}

static int release(OgRecording *r, int complete)
{
    int (*close)(void *) = r->encoder.close;
    r->encoder.close = NULL;
    int good = og_finish(&r->track);
    return close(r->encoder.ctx) && good && complete;
}

int og_capture(OgRecording *r, const OgFrame *f)
{
    if (!r || !r->encoder.close) return 0;
    OgTrack *t = &r->track;
    uint64_t pts = (uint64_t)t->frames * t->video.duration;
    OgPacket packet = {0};
    if (!fits(&t->video, f) || f->number != r->next ||
        !r->encoder.encode(r->encoder.ctx, f, pts, &packet) ||
        !og_sample(t, packet.pts, packet.dts, packet.nal, packet.count))
        return release(r, 0);
    ++r->next;
    return 1;
}

int og_begin(OgRecording *r, const OgProfile *p, const OgEncoder *e, OgWrite write, void *sink,
             const OgFrame *first)
{
    if (!r || r->encoder.close || r->track.write || !og_profile_valid(p) || !e || !e->open ||
        !e->encode || !e->close || !write || !fits(p, first)) return 0;
    OgNal headers[3] = {0};
    if (!e->open(e->ctx, p, headers)) return 0;
    r->encoder = *e;
    r->next = first->number;
    if (!og_start(&r->track, p, headers, write, sink)) return release(r, 0);
    return og_capture(r, first);
}

int og_stop(OgRecording *r)
{
    return r && r->encoder.close && release(r, 1);
}
