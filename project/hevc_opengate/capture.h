/* Experimental video-only core. FW 1.3.2 sensor and HEVC bindings are still
 * missing. This module is not linked into the card build. Zero-initialize
 * OgRecording before first use. og_begin consumes the first frame. */
#ifndef R52_OG_CAPTURE_H
#define R52_OG_CAPTURE_H
#include "record.h"

/* Three borrowed low-10-bit little-endian planes. Pitches and extents are in
 * bytes, starting at the first active pixel. The caller owns the frame until
 * og_capture returns. Packed or opaque surfaces require a separate binding. */
typedef struct {
    const uint16_t *plane[3];
    uint32_t pitch[3], bytes[3];
    unsigned width, height, bits, chroma;
    uint64_t number;
} OgFrame;

typedef struct {
    const OgNal *nal;
    unsigned count;
    uint64_t pts, dts;
} OgPacket;

/* Synchronous, single owner. open publishes VPS/SPS/PPS on success, and
 * releases its own resources on failure. encode returns one borrowed AU.
 * close must report failure if the encoder still has undelivered pictures. */
typedef struct {
    void *ctx;
    int (*open)(void *, const OgProfile *, OgNal headers[3]);
    int (*encode)(void *, const OgFrame *, uint64_t pts, OgPacket *);
    int (*close)(void *);
} OgEncoder;
typedef struct {
    OgTrack track;
    OgEncoder encoder;
    uint64_t next;
} OgRecording;

int og_begin(OgRecording *, const OgProfile *, const OgEncoder *, OgWrite, void *sink,
             const OgFrame *first);
int og_capture(OgRecording *, const OgFrame *);
int og_stop(OgRecording *);
#endif
