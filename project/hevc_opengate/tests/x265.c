/* Host integration test. Run from the repository root with 10-bit x265 support.
 * cc -Iproject/v66_release/main/runtime project/hevc_opengate/{capture,record}.c project/hevc_opengate/tests/x265.c -lx265 -o /tmp/og-test
 * /tmp/og-test 2 2997 10 /tmp/og-test.mp4
 * The arguments select chroma (1=420, 2=422), rate in hundredths, frame count and a new output file. */
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <x265.h>
#include "../capture.h"

typedef struct {
    const x265_api *api;
    x265_encoder *encoder;
    x265_param *params;
    x265_picture *in, *out;
    OgNal nals[32];
} Encoder;

static int unpack(x265_nal n, OgNal *out)
{
    const uint8_t *p = n.payload;
    if (n.sizeBytes < 7 || n.sizeBytes - 4 !=
        ((uint32_t)p[0] << 24 | p[1] << 16 | p[2] << 8 | p[3])) return 0;
    *out = (OgNal){p + 4, n.sizeBytes - 4};
    return 1;
}

static int finish(void *data)
{
    Encoder *e = data;
    const x265_api *a = e->api;
    int ok = 0;
    if (e->encoder) {
        x265_nal *unused;
        uint32_t count;
        ok = a->encoder_encode(e->encoder, &unused, &count, NULL, e->out) == 0;
        a->encoder_close(e->encoder);
    }
    if (e->in) a->picture_free(e->in);
    if (e->out) a->picture_free(e->out);
    if (e->params) a->param_free(e->params);
    *e = (Encoder){0};
    return ok;
}

static int prepare(void *data, const OgProfile *v, OgNal headers[3])
{
    Encoder *e = data;
    const x265_api *a = e->api = x265_api_get(10);
    if (!a || a->bit_depth != 10 || a->sizeof_param != sizeof(x265_param) ||
        a->sizeof_picture != sizeof(x265_picture)) return 0;
    x265_param *p = e->params = a->param_alloc();
    if (!p || a->param_default_preset(p, "ultrafast", "zerolatency")) goto fail;
    p->internalCsp = v->chroma == 1 ? X265_CSP_I420 : X265_CSP_I422;
    p->sourceWidth = OG_WIDTH;
    p->sourceHeight = OG_HEIGHT;
    p->fpsNum = v->timescale;
    p->fpsDenom = v->duration;
    p->internalBitDepth = 10;
    p->bAnnexB = p->bRepeatHeaders = p->bEmitInfoSEI = p->bOpenGOP = p->bframes = 0;
    p->keyframeMax = 8;
    p->frameNumThreads = 1;
    p->rc.rfConstant = 16;
    p->logLevel = X265_LOG_ERROR;
    if (a->param_parse(p, "pools", "none") || a->param_parse(p, "sar", "1:1")) goto fail;
    e->in = a->picture_alloc();
    e->out = a->picture_alloc();
    if (!e->in || !e->out) goto fail;
    a->picture_init(p, e->in);
    a->picture_init(p, e->out);
    e->encoder = a->encoder_open(p);
    x265_nal *nals;
    uint32_t count;
    if (!e->encoder || a->encoder_headers(e->encoder, &nals, &count) <= 0 || count != 3) goto fail;
    for (unsigned i = 0; i < 3; ++i)
        if (!unpack(nals[i], headers + i)) goto fail;
    return 1;
fail:
    finish(e);
    return 0;
}

static int encode(void *data, const OgFrame *f, uint64_t pts, OgPacket *packet)
{
    Encoder *e = data;
    for (unsigned i = 0; i < 3; ++i) {
        if (f->pitch[i] > INT_MAX) return 0;
        e->in->stride[i] = (int)f->pitch[i];
        e->in->planes[i] = (void *)f->plane[i];
    }
    e->in->pts = pts;
    x265_nal *nals;
    uint32_t count;
    if (e->api->encoder_encode(e->encoder, &nals, &count, e->in, e->out) != 1 ||
        count > sizeof e->nals / sizeof *e->nals) return 0;
    for (unsigned i = 0; i < count; ++i)
        if (!unpack(nals[i], e->nals + i)) return 0;
    *packet = (OgPacket){e->nals, count, e->out->pts, e->out->dts};
    return 1;
}

static int64_t file_write(void *file, const void *data, uint32_t bytes)
{
    return fwrite(data, 1, bytes, file);
}

int main(int argc, char **argv)
{
    if (argc != 5) return 2;
    unsigned chroma = atoi(argv[1]), rate = atoi(argv[2]), count = atoi(argv[3]);
    StockMenuContext codec = chroma == 1 ? STOCK_HEVC_420_10 : STOCK_HEVC_422_10;
    OgSizeFacts size = {1, 3, rate, rate == 2997 ? 3000 : rate == 2398 ? 2400 : rate};
    OgProfile profile;
    if (!count || (chroma != 1 && chroma != 2) ||
        !og_profile(&profile, 1, codec, STOCK_RECORD_STANDARD, 0, &size, OG_WIDTH, OG_HEIGHT, 10)) return 2;
    Encoder cpu = {0};
    OgEncoder encoder = {&cpu, prepare, encode, finish};
    OgRecording recording = {0};
    OgFrame f = {.width=OG_WIDTH, .height=OG_HEIGHT, .bits=10, .chroma=chroma};
    FILE *fp = fopen(argv[4], "wbx");
    if (!fp) return 1;
    int ok = 1;
    for (unsigned i = 0; i < 3; ++i) {
        f.pitch[i] = (i ? OG_WIDTH : OG_WIDTH * 2) + 64;
        f.bytes[i] = f.pitch[i] * (i && chroma == 1 ? OG_HEIGHT / 2 : OG_HEIGHT);
        f.plane[i] = calloc(1, f.bytes[i]);
        if (!f.plane[i]) ok = 0;
    }
    for (unsigned j = 0; j < count && ok; ++j) {
        f.number = 100 + j;
        for (unsigned i = 0; i < 3; ++i) {
            unsigned rows = f.bytes[i] / f.pitch[i];
            unsigned w = i ? OG_WIDTH / 2 : OG_WIDTH;
            for (unsigned y = 0; y < rows; ++y) {
                uint16_t *row = (uint16_t *)f.plane[i] + y*f.pitch[i]/2;
                for (unsigned x = 0; x < w; ++x)
                    row[x] = i ? (i == 1 ? 400 + y%128 : 610 - x%128) :
                        y < 48 ? 145 : y >= rows-48 ? 922 : x < 48 ? 380 : x >= w-48 ? 710 :
                        x >= w/2-96 && x < w/2+96 && y >= rows/2-96 && y < rows/2+96 ?
                        160 + (j%12)*60 : (x/32 + y/16 + j*4)%700 + 128;
            }
        }
        ok = j ? og_capture(&recording, &f) : og_begin(&recording, &profile, &encoder, file_write, fp, &f);
    }
    ok = og_stop(&recording) && ok;
    for (unsigned i = 0; i < 3; ++i) free((void *)f.plane[i]);
    return fclose(fp) || !ok;
}
