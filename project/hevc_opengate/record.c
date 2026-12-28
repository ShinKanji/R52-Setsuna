#include "record.h"

int og_profile_valid(const OgProfile *p)
{
    if (!p || (p->chroma != 1 && p->chroma != 2)) return 0;
    return (p->duration == 1 && (p->timescale == 24 || p->timescale == 25)) ||
           (p->duration == 1001 && (p->timescale == 24000 || p->timescale == 30000));
}

int og_profile(OgProfile *out, unsigned requested, StockMenuContext codec, StockRecordFunction route,
               unsigned crop, const OgSizeFacts *size, unsigned width, unsigned height, unsigned bits)
{
    if (!out || requested != 1 || route != STOCK_RECORD_STANDARD || crop ||
        (codec != STOCK_HEVC_422_10 && codec != STOCK_HEVC_420_10) || !size ||
        size->decoded_ok != 1 || size->raw_size != 3 || width != OG_WIDTH || height != OG_HEIGHT || bits != 10)
        return 0;
    /* Native DCI main descriptor, low-rate group only. The two 24p rates differ. */
    static const uint16_t rates[][4] = {
        {3000, 2997, 30000, 1001}, {2500, 2500, 25, 1},
        {2400, 2400, 24, 1}, {2400, 2398, 24000, 1001},
    };
    for (unsigned i = 0; i < sizeof rates / sizeof rates[0]; ++i) {
        if (size->nominal_rate == rates[i][0] && size->native_rate == rates[i][1]) {
            *out = (OgProfile){rates[i][2], rates[i][3], codec == STOCK_HEVC_422_10 ? 2u : 1u};
            return 1;
        }
    }
    return 0;
}

/* Only the first part of a single-layer SPS is needed. Read RBSP fields
 * from a private bounded prefix and keep the original EBSP for hvcC. */
typedef struct { uint8_t data[48]; unsigned bit, bits; } Reader;

static unsigned bit(Reader *r)
{
    if (r->bit >= r->bits) {
        r->bit = r->bits + 1;
        return 0;
    }
    unsigned n = r->bit++;
    return r->data[n >> 3] >> (7 - n % 8) & 1;
}

static unsigned ue(Reader *r)
{
    unsigned n = 0, v = 1;
    while (!bit(r)) {
        if (++n > 15) {
            r->bit = r->bits + 1;
            return UINT32_MAX;
        }
    }
    while (n--) v = 2 * v + bit(r);
    return v - 1;
}

static int sps(const OgNal *nal, unsigned chroma, Reader *r)
{
    unsigned zeros = 0, n = 0;
    for (unsigned i = 2; i < nal->size && n < sizeof r->data; ++i) {
        uint8_t b = nal->p[i];
        if (zeros == 2 && b == 3) {
            if (i + 1 == nal->size || nal->p[i+1] > 3) return 0;
            zeros = 0;
            continue;
        }
        r->data[n++] = b;
        zeros = b ? 0 : zeros + 1;
    }
    /* No sublayers. 4096 x 2720 exceeds MaxLumaPs at every level below 6. */
    if (n < 14 || (r->data[0] & 15) != 1 ||
        (r->data[12] != 180 && r->data[12] != 183 && r->data[12] != 186)) return 0;
    if ((r->data[1] & 0xdf) != (chroma == 1 ? 2 : 4)) return 0;
    r->bit = 104;
    r->bits = n * 8;
    if (ue(r) > 15 || ue(r) != chroma || ue(r) != OG_WIDTH || ue(r) != OG_HEIGHT) return 0;
    if (bit(r))
        for (unsigned i = 0; i < 4; ++i) if (ue(r)) return 0;
    return ue(r) == 2 && ue(r) == 2 && r->bit <= r->bits;
}

/* A single-frame fragment can be written sequentially. No allocation,
 * file seeking or growing sample table in the camera task. */
typedef struct { uint8_t *p; uint32_t n; } Box;
static void u8(Box *b, unsigned v) { b->p[b->n++] = (uint8_t)v; }
static void u16(Box *b, unsigned v) { u8(b, v >> 8); u8(b, v); }
static void u32(Box *b, unsigned v) { u16(b, v >> 16); u16(b, v); }
static void put(Box *b, const void *s, unsigned n)
{
    const uint8_t *p = s;
    while (n--) u8(b, *p++);
}
static void zero(Box *b, unsigned n) { while (n--) u8(b, 0); }
static unsigned box(Box *b, const char *type)
{
    unsigned start = b->n;
    u32(b, 0);
    put(b, type, 4);
    return start;
}
static void end(Box *b, unsigned start)
{
    Box size = {b->p, start};
    u32(&size, b->n - start);
}
static void matrix(Box *b)
{
    u32(b, 65536); zero(b, 12);
    u32(b, 65536); zero(b, 12);
    u32(b, 0x40000000);
}
static int emit(OgTrack *t, const void *data, uint32_t n)
{
    const uint8_t *p = data;
    while (n) {
        int64_t written = t->write(t->ctx, p, n);
        if (written <= 0 || written > n) {
            t->write = NULL;
            return 0;
        }
        p += written;
        n -= (uint32_t)written;
    }
    return 1;
}

static int type(const OgNal *n)
{
    if (!n->p || n->size < 3 || (n->p[0] & 0x81) || n->p[1] != 1) return -1;
    return n->p[0] >> 1;
}

int og_start(OgTrack *t, const OgProfile *v, const OgNal h[3], OgWrite write, void *ctx)
{
    Reader r;
    if (!t || t->write || !write || !h || !og_profile_valid(v)) return 0;
    for (int i = 0; i < 3; ++i)
        if (h[i].size > 256 || type(&h[i]) != 32 + i) return 0;
    if (!sps(h+1, v->chroma, &r)) return 0;

    /* Fixed overhead below 768 bytes, plus at most 3 x 256 bytes of parameter sets. */
    uint8_t buf[1536];
    Box b = {buf, 0};
    unsigned ftyp = box(&b, "ftyp");
    put(&b, "iso6", 4); u32(&b, 1); put(&b, "iso6mp41hvc1", 12); end(&b, ftyp);
    unsigned moov = box(&b, "moov");
    unsigned mvhd = box(&b, "mvhd");
    zero(&b, 12); u32(&b, v->timescale); u32(&b, 0);
    u32(&b, 65536); u16(&b, 256); zero(&b, 10); matrix(&b); zero(&b, 24); u32(&b, 2);
    end(&b, mvhd);
    unsigned trak = box(&b, "trak");
    unsigned tkhd = box(&b, "tkhd");
    u32(&b, 3); zero(&b, 8); u32(&b, 1); zero(&b, 24); matrix(&b);
    u32(&b, OG_WIDTH << 16); u32(&b, OG_HEIGHT << 16); end(&b, tkhd);
    unsigned mdia = box(&b, "mdia");
    unsigned mdhd = box(&b, "mdhd");
    zero(&b, 12); u32(&b, v->timescale); u32(&b, 0);
    u16(&b, 0x55c4); u16(&b, 0); end(&b, mdhd);
    unsigned hdlr = box(&b, "hdlr");
    zero(&b, 8); put(&b, "vide", 4); zero(&b, 12); put(&b, "Open Gate", 10); end(&b, hdlr);
    unsigned minf = box(&b, "minf");
    unsigned vmhd = box(&b, "vmhd");
    u32(&b, 1); zero(&b, 8); end(&b, vmhd);
    unsigned dinf = box(&b, "dinf");
    unsigned dref = box(&b, "dref");
    u32(&b, 0); u32(&b, 1);
    unsigned url = box(&b, "url ");
    u32(&b, 1); end(&b, url); end(&b, dref); end(&b, dinf);
    unsigned stbl = box(&b, "stbl");
    unsigned stsd = box(&b, "stsd");
    u32(&b, 0); u32(&b, 1);
    unsigned hvc1 = box(&b, "hvc1");
    zero(&b, 6); u16(&b, 1); zero(&b, 16); u16(&b, OG_WIDTH); u16(&b, OG_HEIGHT);
    u32(&b, 72 << 16); u32(&b, 72 << 16); u32(&b, 0); u16(&b, 1);
    zero(&b, 32); u16(&b, 24); u16(&b, 0xffff);
    unsigned hvcc = box(&b, "hvcC");
    u8(&b, 1); put(&b, r.data + 1, 12);
    u16(&b, 0xf000); u8(&b, 0xfc); u8(&b, 0xfc | v->chroma);
    u8(&b, 0xfa); u8(&b, 0xfa); u16(&b, 0); u8(&b, 0x0f); u8(&b, 3);
    for (int i = 0; i < 3; ++i) {
        u8(&b, 0x80 | (32+i)); u16(&b, 1); u16(&b, h[i].size); put(&b, h[i].p, h[i].size);
    }
    end(&b, hvcc); end(&b, hvc1); end(&b, stsd);
    for (unsigned i = 0; i < 4; ++i) {
        unsigned empty = box(&b, &"sttsstscstszstco"[i*4]);
        zero(&b, i == 2 ? 12 : 8); end(&b, empty);
    }
    end(&b, stbl); end(&b, minf); end(&b, mdia); end(&b, trak);
    unsigned mvex = box(&b, "mvex");
    unsigned trex = box(&b, "trex");
    u32(&b, 0); u32(&b, 1); u32(&b, 1); u32(&b, v->duration); zero(&b, 8);
    end(&b, trex); end(&b, mvex); end(&b, moov);
    *t = (OgTrack){*v, write, ctx, 0};
    return emit(t, buf, b.n);
}

int og_sample(OgTrack *t, uint64_t pts, uint64_t dts, const OgNal *n, unsigned count)
{
    if (!t || !t->write) return 0;
    if (!n || !count || count > 256 || t->frames == UINT32_MAX ||
        pts != dts || pts != (uint64_t)t->frames * t->video.duration) goto fail;
    int vcl = -1;
    uint32_t bytes = 8;
    for (unsigned i = 0; i < count; ++i) {
        int k = type(n+i);
        if (k < 0 || bytes > UINT32_MAX - 4 || n[i].size > UINT32_MAX - 4 - bytes) goto fail;
        if (k == 19 || k == 20 || k == 1 || k == 0 || k == 21) {
            /* first_slice_segment_in_pic_flag must occur exactly once. */
            if ((n[i].p[2] >> 7) != (vcl < 0) || (vcl >= 0 && vcl != k)) goto fail;
            vcl = k;
        } else if (k != 35 && k != 39 && k != 40) goto fail;
        bytes += 4 + n[i].size;
    }
    if (vcl < 0 || (!t->frames && vcl != 19 && vcl != 20)) goto fail;
    uint8_t buf[128];
    Box b = {buf, 0};
    unsigned moof = box(&b, "moof");
    unsigned mfhd = box(&b, "mfhd");
    u32(&b, 0); u32(&b, t->frames + 1); end(&b, mfhd);
    unsigned traf = box(&b, "traf");
    unsigned tfhd = box(&b, "tfhd");
    u32(&b, 0x020000); u32(&b, 1); end(&b, tfhd);
    unsigned tfdt = box(&b, "tfdt");
    u32(&b, 0x01000000); u32(&b, dts >> 32); u32(&b, (uint32_t)dts); end(&b, tfdt);
    unsigned trun = box(&b, "trun");
    u32(&b, 0x701); u32(&b, 1);
    u32(&b, b.n + 16 + 8); u32(&b, t->video.duration); u32(&b, bytes - 8);
    u32(&b, vcl >= 19 ? 0x02000000 : 0x01010000);
    end(&b, trun); end(&b, traf); end(&b, moof);
    u32(&b, bytes); put(&b, "mdat", 4);
    if (!emit(t, buf, b.n)) return 0;
    for (unsigned i = 0; i < count; ++i) {
        b.n = 0;
        u32(&b, n[i].size);
        if (!emit(t, buf, 4) || !emit(t, n[i].p, n[i].size)) return 0;
    }
    ++t->frames;
    return 1;
fail:
    t->write = NULL;
    return 0;
}

int og_finish(OgTrack *t)
{
    if (!t || !t->write) return 0;
    t->write = NULL;
    return t->frames != 0;
}
