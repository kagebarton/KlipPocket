// Host test for camera_frame.c; app/src/test/python/test_camera_frame.py builds and runs it.
// Every case prints its name on failure and the program exits non-zero if any failed.

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "camera_frame.h"

static int failures;

#define EXPECT(cond, ...)                                      \
    do {                                                       \
        if (!(cond)) {                                         \
            failures++;                                        \
            printf("FAIL %s:%d: ", __func__, __LINE__);        \
            printf(__VA_ARGS__);                               \
            printf("\n");                                      \
        }                                                      \
    } while (0)

static void expect_bytes(const char *what, const uint8_t *got, const uint8_t *want, size_t n) {
    if (memcmp(got, want, n) == 0) return;
    failures++;
    printf("FAIL %s\n  want:", what);
    for (size_t i = 0; i < n; i++) printf(" %d", want[i]);
    printf("\n  got: ");
    for (size_t i = 0; i < n; i++) printf(" %d", got[i]);
    printf("\n");
}

// A frame as the camera hands it over, in one of the layouts the converter reads.
enum layout {
    TIGHT_NV21,    // pixel stride 2, U one byte after V, rows as wide as the picture
    PADDED_NV21,   // the same with padding after every row
    NV12,          // pixel stride 2, U first, with padding
    PLANAR,        // pixel stride 1, separate U and V planes, with padding
    LAYOUTS
};

static const char *layout_name[LAYOUTS] = {"tight NV21", "padded NV21", "NV12", "planar"};

struct frame {
    uint8_t *y, *u, *v;       // exact-size allocations, so a stray read trips AddressSanitizer
    uint8_t *y_mem, *c_mem, *v_mem;
    int64_t y_size, u_size, v_size;
    int y_stride, uv_stride, uv_pixel;
};

// The tight NV21 frame (width * height Y, then V and U pairs) as a camera frame of this layout.
// Padding bytes are 0xEE, which no test frame uses.
static struct frame make_frame(const uint8_t *nv21, int width, int height, enum layout layout) {
    struct frame f;
    int cw = width / 2, ch = height / 2;
    int pad = layout == TIGHT_NV21 ? 0 : 3;
    f.y_stride = width + pad;
    f.y_size = (int64_t)(height - 1) * f.y_stride + width;
    f.y_mem = malloc(f.y_size);
    memset(f.y_mem, 0xEE, f.y_size);
    for (int r = 0; r < height; r++) memcpy(f.y_mem + (size_t)r * f.y_stride, nv21 + (size_t)r * width, width);
    f.y = f.y_mem;

    const uint8_t *vu = nv21 + (size_t)width * height;
    if (layout == PLANAR) {
        f.uv_pixel = 1;
        f.uv_stride = cw + 2;
        f.u_size = f.v_size = (int64_t)(ch - 1) * f.uv_stride + cw;
        f.c_mem = malloc(f.u_size);
        f.v_mem = malloc(f.v_size);
        memset(f.c_mem, 0xEE, f.u_size);
        memset(f.v_mem, 0xEE, f.v_size);
        for (int r = 0; r < ch; r++) {
            for (int c = 0; c < cw; c++) {
                f.v_mem[r * f.uv_stride + c] = vu[(r * cw + c) * 2];
                f.c_mem[r * f.uv_stride + c] = vu[(r * cw + c) * 2 + 1];
            }
        }
        f.u = f.c_mem;
        f.v = f.v_mem;
        return f;
    }

    // One buffer holds both interleaved planes; the V and U views start one byte apart.
    f.uv_pixel = 2;
    f.uv_stride = width + (layout == TIGHT_NV21 ? 0 : 4);
    int64_t size = (int64_t)(ch - 1) * f.uv_stride + width;
    f.c_mem = malloc(size);
    f.v_mem = NULL;
    memset(f.c_mem, 0xEE, size);
    for (int r = 0; r < ch; r++) {
        for (int c = 0; c < cw; c++) {
            int first = layout == NV12;  // NV12 stores U before V
            f.c_mem[r * f.uv_stride + c * 2 + first] = vu[(r * cw + c) * 2];
            f.c_mem[r * f.uv_stride + c * 2 + !first] = vu[(r * cw + c) * 2 + 1];
        }
    }
    f.v = layout == NV12 ? f.c_mem + 1 : f.c_mem;
    f.u = layout == NV12 ? f.c_mem : f.c_mem + 1;
    // A view's size runs to the end of the shared buffer, as Android's plane buffers do (they
    // only drop the one byte the other plane owns at the very end).
    f.v_size = size - (f.v - f.c_mem);
    f.u_size = size - (f.u - f.c_mem);
    return f;
}

static void free_frame(struct frame *f) {
    free(f->y_mem);
    free(f->c_mem);
    free(f->v_mem);
}

// Runs the converter on frame f; the result is checked for guard bytes after the frame.
static uint8_t *convert(const struct frame *f, int width, int height, int rotation) {
    size_t n = (size_t)CAMERA_FRAME_NV21_SIZE(width, height);
    uint8_t *out = malloc(n + 8);
    memset(out, 0x55, n + 8);
    if (!camera_frame_check(f->y_size, f->u_size, f->v_size, f->y_stride, f->uv_stride,
                            f->uv_pixel, width, height, rotation)) {
        failures++;
        printf("FAIL camera_frame_check refused a good %dx%d frame, rotation %d\n", width, height, rotation);
        return out;
    }
    camera_frame_to_nv21(f->y, f->u, f->v, f->y_stride, f->uv_stride, f->uv_pixel, width, height,
                         rotation, out);
    for (int i = 0; i < 8; i++) {
        if (out[n + i] != 0x55) {
            failures++;
            printf("FAIL write past the end of the %dx%d frame, rotation %d\n", width, height, rotation);
            break;
        }
    }
    return out;
}

static uint8_t *convert_tight(const uint8_t *nv21, int width, int height, int rotation) {
    struct frame f = make_frame(nv21, width, height, TIGHT_NV21);
    uint8_t *out = convert(&f, width, height, rotation);
    free_frame(&f);
    return out;
}

// Y bytes 0..7 and four chroma pairs apart: V is 100 + n, U is 200 + n.
static const uint8_t SRC_4X2[12] = {0, 1, 2, 3, 4, 5, 6, 7, 100, 200, 101, 201};
static const uint8_t SRC_2X4[12] = {0, 1, 2, 3, 4, 5, 6, 7, 100, 200, 101, 201};

static void check_all_layouts(const char *name, const uint8_t *src, int w, int h, int rotation,
                              const uint8_t *want) {
    size_t n = (size_t)CAMERA_FRAME_NV21_SIZE(w, h);
    for (int l = 0; l < LAYOUTS; l++) {
        struct frame f = make_frame(src, w, h, l);
        uint8_t *got = convert(&f, w, h, rotation);
        char what[96];
        snprintf(what, sizeof what, "%s, rotation %d, %s", name, rotation, layout_name[l]);
        expect_bytes(what, got, want, n);
        free(got);
        free_frame(&f);
    }
}

static void test_hand_written_4x2(void) {
    // Y rows [0 1 2 3] [4 5 6 7], chroma pixels c0 = (100,200), c1 = (101,201).
    static const uint8_t r0[12] = {0, 1, 2, 3, 4, 5, 6, 7, 100, 200, 101, 201};
    static const uint8_t r90[12] = {4, 0, 5, 1, 6, 2, 7, 3, 100, 200, 101, 201};
    static const uint8_t r180[12] = {7, 6, 5, 4, 3, 2, 1, 0, 101, 201, 100, 200};
    static const uint8_t r270[12] = {3, 7, 2, 6, 1, 5, 0, 4, 101, 201, 100, 200};
    check_all_layouts("4x2", SRC_4X2, 4, 2, 0, r0);
    check_all_layouts("4x2", SRC_4X2, 4, 2, 90, r90);
    check_all_layouts("4x2", SRC_4X2, 4, 2, 180, r180);
    check_all_layouts("4x2", SRC_4X2, 4, 2, 270, r270);
}

static void test_hand_written_2x4(void) {
    // Y rows [0 1] [2 3] [4 5] [6 7], chroma pixels c0 above c1.
    static const uint8_t r0[12] = {0, 1, 2, 3, 4, 5, 6, 7, 100, 200, 101, 201};
    static const uint8_t r90[12] = {6, 4, 2, 0, 7, 5, 3, 1, 101, 201, 100, 200};
    static const uint8_t r180[12] = {7, 6, 5, 4, 3, 2, 1, 0, 101, 201, 100, 200};
    static const uint8_t r270[12] = {1, 3, 5, 7, 0, 2, 4, 6, 100, 200, 101, 201};
    check_all_layouts("2x4", SRC_2X4, 2, 4, 0, r0);
    check_all_layouts("2x4", SRC_2X4, 2, 4, 90, r90);
    check_all_layouts("2x4", SRC_2X4, 2, 4, 180, r180);
    check_all_layouts("2x4", SRC_2X4, 2, 4, 270, r270);
}

static void test_hand_written_4x4(void) {
    // Chroma is 2x2: [a b] over [c d], a = (100,200), b = (101,201), c = (102,202), d = (103,203).
    static const uint8_t src[24] = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15,
                                    100, 200, 101, 201, 102, 202, 103, 203};
    static const uint8_t r90[24] = {12, 8, 4, 0, 13, 9, 5, 1, 14, 10, 6, 2, 15, 11, 7, 3,
                                    102, 202, 100, 200, 103, 203, 101, 201};
    static const uint8_t r180[24] = {15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 0,
                                     103, 203, 102, 202, 101, 201, 100, 200};
    static const uint8_t r270[24] = {3, 7, 11, 15, 2, 6, 10, 14, 1, 5, 9, 13, 0, 4, 8, 12,
                                     101, 201, 103, 203, 100, 200, 102, 202};
    check_all_layouts("4x4", src, 4, 4, 0, src);
    check_all_layouts("4x4", src, 4, 4, 90, r90);
    check_all_layouts("4x4", src, 4, 4, 180, r180);
    check_all_layouts("4x4", src, 4, 4, 270, r270);
}

// A frame of w x h with every Y byte distinct (mod 256, at sizes below 256 pixels), V in 100..127
// and U in 128..155 so the two can't be mistaken for each other or for Y.
static uint8_t *make_source(int w, int h) {
    uint8_t *src = malloc((size_t)CAMERA_FRAME_NV21_SIZE(w, h));
    for (int i = 0; i < w * h; i++) src[i] = (uint8_t)(i * 7 + 1);
    for (int i = 0; i < w * h / 4; i++) {
        src[w * h + i * 2] = (uint8_t)(100 + i % 28);
        src[w * h + i * 2 + 1] = (uint8_t)(128 + i % 28);
    }
    return src;
}

// Reference turn, pixel by pixel from the definition: output (x, y) of a frame turned clockwise.
static uint8_t *reference_turn(const uint8_t *src, int w, int h, int rotation) {
    int ow = rotation == 90 || rotation == 270 ? h : w;
    int oh = rotation == 90 || rotation == 270 ? w : h;
    uint8_t *out = malloc((size_t)CAMERA_FRAME_NV21_SIZE(w, h));
    for (int y = 0; y < oh; y++) {
        for (int x = 0; x < ow; x++) {
            int sx, sy;
            switch (rotation) {
                case 90: sx = y; sy = h - 1 - x; break;
                case 180: sx = w - 1 - x; sy = h - 1 - y; break;
                case 270: sx = w - 1 - y; sy = x; break;
                default: sx = x; sy = y; break;
            }
            out[y * ow + x] = src[sy * w + sx];
        }
    }
    for (int y = 0; y < oh / 2; y++) {
        for (int x = 0; x < ow / 2; x++) {
            int cw = w / 2, ch = h / 2, sx, sy;
            switch (rotation) {
                case 90: sx = y; sy = ch - 1 - x; break;
                case 180: sx = cw - 1 - x; sy = ch - 1 - y; break;
                case 270: sx = cw - 1 - y; sy = x; break;
                default: sx = x; sy = y; break;
            }
            for (int k = 0; k < 2; k++) {
                out[ow * oh + (y * (ow / 2) + x) * 2 + k] = src[w * h + (sy * cw + sx) * 2 + k];
            }
        }
    }
    return out;
}

static void test_against_reference(void) {
    static const int sizes[][2] = {{2, 2}, {4, 2}, {2, 4}, {6, 4}, {4, 6}, {8, 6}, {16, 10}, {2, 16}, {16, 2}};
    static const int rotations[] = {0, 90, 180, 270};
    for (size_t s = 0; s < sizeof sizes / sizeof sizes[0]; s++) {
        int w = sizes[s][0], h = sizes[s][1];
        uint8_t *src = make_source(w, h);
        for (size_t r = 0; r < 4; r++) {
            uint8_t *want = reference_turn(src, w, h, rotations[r]);
            check_all_layouts("reference", src, w, h, rotations[r], want);
            free(want);
        }
        free(src);
    }
}

static void test_round_trips(void) {
    int w = 8, h = 6;
    uint8_t *src = make_source(w, h);
    size_t n = (size_t)CAMERA_FRAME_NV21_SIZE(w, h);

    uint8_t *a = convert_tight(src, w, h, 90);
    uint8_t *b = convert_tight(a, h, w, 270);
    expect_bytes("90 then 270", b, src, n);
    free(a);
    free(b);

    a = convert_tight(src, w, h, 270);
    b = convert_tight(a, h, w, 90);
    expect_bytes("270 then 90", b, src, n);
    free(a);
    free(b);

    a = convert_tight(src, w, h, 180);
    b = convert_tight(a, w, h, 180);
    expect_bytes("180 twice", b, src, n);
    free(a);
    free(b);
    free(src);
}

static void test_v_and_u_stay_paired(void) {
    int w = 16, h = 10;
    uint8_t *src = make_source(w, h);
    static const int rotations[] = {0, 90, 180, 270};
    for (int r = 0; r < 4; r++) {
        uint8_t *out = convert_tight(src, w, h, rotations[r]);
        for (int i = w * h; i < w * h * 3 / 2; i += 2) {
            int slot = (i - w * h) / 2;
            EXPECT(out[i] >= 100 && out[i] < 128, "slot %d of rotation %d holds %d, not a V", slot, rotations[r], out[i]);
            EXPECT(out[i + 1] == out[i] + 28, "slot %d of rotation %d: U %d does not belong to V %d", slot,
                   rotations[r], out[i + 1], out[i]);
        }
        free(out);
    }
    free(src);
}

// The range scaling from its definition (camera_frame.c's arithmetic is checked against it).
static uint8_t limited_y(int y) { return (uint8_t)(16 + (438 * y + 255) / 510); }
static uint8_t limited_c(int c) {
    int d = c - 128;
    int scaled = (448 * (d < 0 ? -d : d) + 255) / 510;
    return (uint8_t)(128 + (d < 0 ? -scaled : scaled));
}

// Runs the I420 converter on frame f; the result is checked for guard bytes after the frame.
static uint8_t *convert_i420(const struct frame *f, int width, int height) {
    size_t n = (size_t)CAMERA_FRAME_NV21_SIZE(width, height);
    uint8_t *out = malloc(n + 8);
    memset(out, 0x55, n + 8);
    if (!camera_frame_check(f->y_size, f->u_size, f->v_size, f->y_stride, f->uv_stride,
                            f->uv_pixel, width, height, 0)) {
        failures++;
        printf("FAIL camera_frame_check refused a good %dx%d frame\n", width, height);
        return out;
    }
    camera_frame_to_i420(f->y, f->u, f->v, f->y_stride, f->uv_stride, f->uv_pixel, width, height,
                         out);
    for (int i = 0; i < 8; i++) {
        if (out[n + i] != 0x55) {
            failures++;
            printf("FAIL write past the end of the %dx%d I420 frame\n", width, height);
            break;
        }
    }
    return out;
}

// The I420 frame a tight NV21 frame should give: planes Y, U, V, each value scaled.
static uint8_t *reference_i420(const uint8_t *nv21, int w, int h) {
    uint8_t *out = malloc((size_t)CAMERA_FRAME_NV21_SIZE(w, h));
    int n = w * h, cn = n / 4;
    for (int i = 0; i < n; i++) out[i] = limited_y(nv21[i]);
    for (int i = 0; i < cn; i++) {
        out[n + i] = limited_c(nv21[n + i * 2 + 1]);       // U plane
        out[n + cn + i] = limited_c(nv21[n + i * 2]);      // V plane
    }
    return out;
}

static void test_i420_matches_the_scaled_frame(void) {
    static const int sizes[][2] = {{2, 2}, {4, 2}, {2, 4}, {6, 4}, {4, 6}, {8, 6}, {16, 10}, {2, 16}, {16, 2}};
    for (size_t s = 0; s < sizeof sizes / sizeof sizes[0]; s++) {
        int w = sizes[s][0], h = sizes[s][1];
        uint8_t *src = make_source(w, h);
        uint8_t *want = reference_i420(src, w, h);
        for (int l = 0; l < LAYOUTS; l++) {
            struct frame f = make_frame(src, w, h, l);
            uint8_t *got = convert_i420(&f, w, h);
            char what[96];
            snprintf(what, sizeof what, "I420 %dx%d, %s", w, h, layout_name[l]);
            expect_bytes(what, got, want, (size_t)CAMERA_FRAME_NV21_SIZE(w, h));
            free(got);
            free_frame(&f);
        }
        free(want);
        free(src);
    }
}

static void test_i420_range_scaling(void) {
    // 32x32: Y runs 0..255 four times, and the 256 chroma pixels hold every value as V, with U
    // the other way round, so each of the 256 inputs of the Y and the chroma scaling is read.
    // Every layout: tight and NV12 take the paired chroma loop (V first, U first), padded NV21
    // too, planar the general one.
    int w = 32, h = 32;
    uint8_t *src = malloc((size_t)CAMERA_FRAME_NV21_SIZE(w, h));
    for (int i = 0; i < w * h; i++) src[i] = (uint8_t)i;
    for (int i = 0; i < w * h / 4; i++) {
        src[w * h + i * 2] = (uint8_t)i;
        src[w * h + i * 2 + 1] = (uint8_t)(255 - i);
    }
    int n = w * h, cn = n / 4;
    for (int l = 0; l < LAYOUTS; l++) {
        struct frame f = make_frame(src, w, h, l);
        uint8_t *got = convert_i420(&f, w, h);
        const char *name = layout_name[l];
        EXPECT(got[0] == 16 && got[255] == 235, "%s: Y 0 and 255 give %d and %d", name, got[0], got[255]);
        EXPECT(got[n] == limited_c(255) && got[n + 255] == 16 && got[n + 127] == 128,
               "%s: U ends: %d %d", name, got[n], got[n + 255]);
        EXPECT(got[n + cn] == 16 && got[n + cn + 255] == 240 && got[n + cn + 128] == 128,
               "%s: V ends: %d %d %d", name, got[n + cn], got[n + cn + 255], got[n + cn + 128]);
        for (int i = 0; i < 256; i++) {
            EXPECT(got[i] == limited_y(i), "%s: Y %d gives %d, not %d", name, i, got[i], limited_y(i));
            EXPECT(got[n + cn + i] == limited_c(i), "%s: V %d gives %d, not %d", name, i, got[n + cn + i],
                   limited_c(i));
            EXPECT(got[n + i] == limited_c(255 - i), "%s: U %d gives %d, not %d", name, 255 - i, got[n + i],
                   limited_c(255 - i));
            if (i > 0) {
                EXPECT(got[i] >= got[i - 1], "%s: Y scaling decreases at %d", name, i);
                EXPECT(got[n + cn + i] >= got[n + cn + i - 1], "%s: chroma scaling decreases at %d", name, i);
            }
        }
        free(got);
        free_frame(&f);
    }
    free(src);
}

// The I420 loops that scale a whole row are written with NEON on arm64, 16 output pixels a pass,
// with scalar code for the tail. These widths give luma passes with and without a tail (16, 32, 34,
// 48, 1282) and chroma rows of 8, 16, 17, 24 and 641 pixels (a pass needs 16). Y runs through
// every value at every position over the 256 shifts, and so do V and U (going the other way, so the
// two differ). Every layout: padded and tight Y rows, interleaved chroma in both orders, planar.
// On x86 this runs the scalar code only; on arm64 it is the one that runs the NEON body.
static void test_i420_vector_widths(void) {
    static const int widths[] = {16, 32, 34, 48, 1282};
    static const int heights[] = {2, 4};
    for (size_t wi = 0; wi < sizeof widths / sizeof widths[0]; wi++) {
        for (size_t hi = 0; hi < sizeof heights / sizeof heights[0]; hi++) {
            int w = widths[wi], h = heights[hi];
            int n = w * h, cn = n / 4;
            uint8_t *src = malloc((size_t)CAMERA_FRAME_NV21_SIZE(w, h));
            for (int shift = 0; shift < 256; shift++) {
                for (int i = 0; i < n; i++) src[i] = (uint8_t)(i * 7 + shift);
                for (int i = 0; i < cn; i++) {
                    src[n + i * 2] = (uint8_t)(shift + i * 3);
                    src[n + i * 2 + 1] = (uint8_t)(255 - shift - i * 5);
                }
                uint8_t *want = reference_i420(src, w, h);
                for (int l = 0; l < LAYOUTS; l++) {
                    struct frame f = make_frame(src, w, h, l);
                    uint8_t *got = convert_i420(&f, w, h);
                    char what[96];
                    snprintf(what, sizeof what, "I420 %dx%d shift %d, %s", w, h, shift, layout_name[l]);
                    if (memcmp(got, want, (size_t)CAMERA_FRAME_NV21_SIZE(w, h)) != 0) {
                        // Say where, not the whole frame
                        int at = 0;
                        while (got[at] == want[at]) at++;
                        failures++;
                        printf("FAIL %s: first difference at byte %d (plane %s), want %d got %d\n", what, at,
                               at < n ? "Y" : at < n + cn ? "U" : "V", want[at], got[at]);
                    }
                    free(got);
                    free_frame(&f);
                }
                free(want);
            }
            free(src);
        }
    }
}

static void test_nv21_is_not_scaled(void) {
    // The MJPEG feed is full range like JFIF: a frame with 0 and 255 keeps them.
    static const uint8_t src[12] = {0, 255, 0, 255, 0, 255, 0, 255, 0, 255, 255, 0};
    check_all_layouts("full range", src, 4, 2, 0, src);
}

static void test_check_refuses_bad_frames(void) {
    // A 4x2 frame: Y needs 8 bytes at stride 4; chroma needs 3 per plane at pixel stride 2 (the
    // second pair starts 2 bytes in).
    EXPECT(camera_frame_check(8, 3, 3, 4, 4, 2, 4, 2, 0), "exact planes are refused");
    EXPECT(!camera_frame_check(8, 3, 3, 4, 4, 2, 3, 2, 0), "odd width accepted");
    EXPECT(!camera_frame_check(8, 3, 3, 4, 4, 2, 4, 3, 0), "odd height accepted");
    EXPECT(!camera_frame_check(8, 3, 3, 4, 4, 2, 0, 2, 0), "zero width accepted");
    EXPECT(!camera_frame_check(8, 3, 3, 4, 4, 2, 4, 2, 45), "rotation 45 accepted");
    EXPECT(!camera_frame_check(8, 3, 3, 4, 4, 2, 4, 2, -90), "rotation -90 accepted");
    EXPECT(!camera_frame_check(8, 3, 3, 4, 4, 2, 4, 2, 360), "rotation 360 accepted");
    EXPECT(!camera_frame_check(7, 3, 3, 4, 4, 2, 4, 2, 0), "short Y accepted");
    EXPECT(!camera_frame_check(8, 2, 3, 4, 4, 2, 4, 2, 0), "short U accepted");
    EXPECT(!camera_frame_check(8, 3, 2, 4, 4, 2, 4, 2, 0), "short V accepted");
    EXPECT(!camera_frame_check(8, 3, 3, 3, 4, 2, 4, 2, 0), "Y stride below the width accepted");
    EXPECT(!camera_frame_check(8, 3, 3, 4, 4, 0, 4, 2, 0), "chroma pixel stride 0 accepted");
    EXPECT(!camera_frame_check(8, 3, 3, 4, 1, 2, 4, 2, 0), "chroma row stride below a row accepted");
    // Two chroma rows: the second starts one stride in.
    EXPECT(camera_frame_check(16, 7, 7, 4, 4, 2, 4, 4, 0), "exact two-row planes are refused");
    EXPECT(!camera_frame_check(16, 6, 7, 4, 4, 2, 4, 4, 0), "short second chroma row accepted");
}

int main(void) {
    test_hand_written_4x2();
    test_hand_written_2x4();
    test_hand_written_4x4();
    test_against_reference();
    test_round_trips();
    test_v_and_u_stay_paired();
    test_i420_matches_the_scaled_frame();
    test_i420_range_scaling();
    test_i420_vector_widths();
    test_nv21_is_not_scaled();
    test_check_refuses_bad_frames();
    if (failures) {
        printf("%d check(s) failed\n", failures);
        return 1;
    }
    printf("all camera_frame checks passed\n");
    return 0;
}
