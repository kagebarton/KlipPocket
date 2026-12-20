#include "camera_frame.h"

#include <string.h>

#if defined(__aarch64__)
#include <arm_neon.h>
#endif

// Where row out_row of a plane turned clockwise by rotation starts in the unturned plane, and how
// far apart that row's pixels are there. width and height are the unturned plane's.
struct row_walk {
    int start;
    int step;
};

static struct row_walk walk_row(int rotation, int out_row, int width, int height, int row_stride,
                                int pixel_stride) {
    struct row_walk w;
    switch (rotation) {
        case 90:
            // Column out_row, bottom to top
            w.start = (height - 1) * row_stride + out_row * pixel_stride;
            w.step = -row_stride;
            break;
        case 180:
            // Rows bottom to top, each right to left
            w.start = (height - 1 - out_row) * row_stride + (width - 1) * pixel_stride;
            w.step = -pixel_stride;
            break;
        case 270:
            // Columns right to left, each top to bottom
            w.start = (width - 1 - out_row) * pixel_stride;
            w.step = row_stride;
            break;
        default:
            w.start = out_row * row_stride;
            w.step = pixel_stride;
            break;
    }
    return w;
}

int camera_frame_check(int64_t y_size, int64_t u_size, int64_t v_size, int y_row_stride,
                       int uv_row_stride, int uv_pixel_stride, int width, int height,
                       int rotation) {
    if (width <= 0 || height <= 0 || width % 2 != 0 || height % 2 != 0) return 0;
    if (rotation != 0 && rotation != 90 && rotation != 180 && rotation != 270) return 0;
    int cw = width / 2;
    int ch = height / 2;
    if (y_row_stride < width || uv_pixel_stride < 1 || uv_row_stride < (cw - 1) * uv_pixel_stride + 1) {
        return 0;
    }
    int64_t y_needed = (int64_t)(height - 1) * y_row_stride + width;
    int64_t uv_needed = (int64_t)(ch - 1) * uv_row_stride + (int64_t)(cw - 1) * uv_pixel_stride + 1;
    return y_size >= y_needed && u_size >= uv_needed && v_size >= uv_needed;
}

// The camera's frames are full range (JFIF: Y, U and V all 0-255), and H.264 is taken as limited
// range (Y 16-235, U and V 16-240), so I420 output is scaled on the way. Y' = 16 + round(Y * 219
// / 255) and C' = 128 + round((C - 128) * 224 / 255), so 0-255 becomes 16-235 and 16-240 and 128
// stays 128. NV21 output (the MJPEG feed) is full range like JFIF and is not scaled.
//
// This is arithmetic, not a lookup table: a table makes every byte a scalar load, and the loops
// below then can't be vectorized or turned into memcpy. round_div255(n) is n / 255 rounded to
// nearest, exact for every n the two formulas reach, and everything fits in 16 bits:
//   Y' = 16 + round_div255(219 * Y)        (219 * 255 = 55845)
//   C' = round_div255(224 * C + 3968)      (128 + (C - 128) * 224 / 255, 224 * 255 + 3968 = 61088)
// camera_frame_test checks all 256 inputs of both against the definition.
static inline uint16_t round_div255(uint16_t n) {
    uint16_t t = (uint16_t)(n + 128);
    return (uint16_t)((t + (t >> 8)) >> 8);
}

static inline uint8_t luma_limited(uint8_t y) {
    return (uint8_t)(16 + round_div255((uint16_t)(219 * y)));
}

static inline uint8_t chroma_limited(uint8_t c) {
    return (uint8_t)round_div255((uint16_t)(224 * c + 3968));
}

// On arm64 the two loops that scale a whole row (luma below, paired chroma further down) are
// written with NEON intrinsics, 16 output pixels a pass, and the scalar loops finish the tail. The
// Android build uses NDK 23's clang 12, which widens these loops to 32-bit lanes and reloads their
// constants every pass: 2.3 times the instructions of the 16-bit lanes used here. The results are
// the scalar ones byte for byte: t = 219 * Y + 128 (or 224 * C + 4096, which is 224 * C + 3968 + 128)
// fits in 16 bits, and vaddhn of t and t >> 8 is (t + (t >> 8)) >> 8, as round_div255 has it.

// Writes the Y plane turned by rotation into out (tight, out_width per row). limited, when not 0,
// scales every byte to limited range.
static void convert_luma(const uint8_t *y, int y_row_stride, int width, int height, int rotation,
                         uint8_t *out, int limited) {
    int quarter_turn = rotation == 90 || rotation == 270;
    int out_width = quarter_turn ? height : width;
    int out_height = quarter_turn ? width : height;

    for (int row = 0; row < out_height; ++row) {
        struct row_walk w = walk_row(rotation, row, width, height, y_row_stride, 1);
        uint8_t *dst = out + (size_t)out_width * row;
        const uint8_t *src = y + w.start;
        if (rotation == 0) {
            if (limited) {
                // Contiguous rows, so the compiler can do this a vector at a time
                const uint8_t *restrict s = src;
                uint8_t *restrict d = dst;
                int x = 0;
#if defined(__aarch64__)
                const uint8x16_t scale = vdupq_n_u8(219);
                const uint16x8_t rounding = vdupq_n_u16(128);
                const uint8x16_t offset = vdupq_n_u8(16);
                for (; x + 16 <= out_width; x += 16) {
                    uint8x16_t in = vld1q_u8(s + x);
                    uint16x8_t lo = vmlal_u8(rounding, vget_low_u8(in), vget_low_u8(scale));
                    uint16x8_t hi = vmlal_high_u8(rounding, in, scale);
                    uint8x8_t lo8 = vaddhn_u16(lo, vshrq_n_u16(lo, 8));
                    uint8x16_t out16 = vaddhn_high_u16(lo8, hi, vshrq_n_u16(hi, 8));
                    vst1q_u8(d + x, vaddq_u8(out16, offset));
                }
#endif
                for (; x < out_width; ++x) d[x] = luma_limited(s[x]);
            } else {
                memcpy(dst, src, out_width);
            }
        } else if (limited) {
            for (int x = 0; x < out_width; ++x, src += w.step) dst[x] = luma_limited(*src);
        } else {
            for (int x = 0; x < out_width; ++x, src += w.step) dst[x] = *src;
        }
    }
}

// Writes the chroma planes turned by rotation: each output pixel puts V at vdst[x * step] and U
// at udst[x * step], and a row of them is out_width / 2 * step bytes. NV21 is V at base, U at
// base + 1, step 2; I420 is two separate planes, step 1. limited, when not 0, scales every byte to
// limited range.
static void convert_chroma(const uint8_t *u, const uint8_t *v, int uv_row_stride,
                           int uv_pixel_stride, int width, int height, int rotation,
                           uint8_t *vdst, uint8_t *udst, int step, int limited) {
    int quarter_turn = rotation == 90 || rotation == 270;
    int out_width = quarter_turn ? height : width;
    int out_height = quarter_turn ? width : height;
    int pixels = out_width / 2;
    // Many cameras already lay chroma out as NV21, with U one byte after V, so unturned rows copy
    // whole. (Unturned Y rows do the same above.)
    int whole_rows = !limited && rotation == 0 && step == 2 && udst == vdst + 1 &&
                     uv_pixel_stride == 2 && u == v + 1;
    // The same layout (or NV12's, U first) going to two planes, scaled: the pairs are read at a
    // constant stride of 2, which vectorizes where the general loop's variable stride does not.
    int pairs = limited && rotation == 0 && step == 1 && uv_pixel_stride == 2 &&
                (u == v + 1 || v == u + 1);
    for (int row = 0; row < out_height / 2; ++row) {
        struct row_walk w = walk_row(rotation, row, width / 2, height / 2, uv_row_stride,
                                     uv_pixel_stride);
        if (whole_rows) {
            memcpy(vdst, v + w.start, out_width);
        } else if (pairs) {
            int v_first = u == v + 1;
            const uint8_t *restrict s = (v_first ? v : u) + w.start;
            uint8_t *restrict first = v_first ? vdst : udst;
            uint8_t *restrict second = v_first ? udst : vdst;
            int x = 0;
#if defined(__aarch64__)
            const uint8x8_t scale = vdup_n_u8(224);
            const uint16x8_t rounding = vdupq_n_u16(4096);
            for (; x + 16 <= pixels; x += 16) {
                uint8x16x2_t in = vld2q_u8(s + 2 * x);
                uint16x8_t a_lo = vmlal_u8(rounding, vget_low_u8(in.val[0]), scale);
                uint16x8_t a_hi = vmlal_u8(rounding, vget_high_u8(in.val[0]), scale);
                uint16x8_t b_lo = vmlal_u8(rounding, vget_low_u8(in.val[1]), scale);
                uint16x8_t b_hi = vmlal_u8(rounding, vget_high_u8(in.val[1]), scale);
                uint8x8_t a8 = vaddhn_u16(a_lo, vshrq_n_u16(a_lo, 8));
                uint8x8_t b8 = vaddhn_u16(b_lo, vshrq_n_u16(b_lo, 8));
                vst1q_u8(first + x, vaddhn_high_u16(a8, a_hi, vshrq_n_u16(a_hi, 8)));
                vst1q_u8(second + x, vaddhn_high_u16(b8, b_hi, vshrq_n_u16(b_hi, 8)));
            }
#endif
            for (; x < pixels; ++x) {
                first[x] = chroma_limited(s[2 * x]);
                second[x] = chroma_limited(s[2 * x + 1]);
            }
        } else {
            int in = w.start;
            if (limited) {
                for (int x = 0; x < pixels; ++x, in += w.step) {
                    vdst[x * step] = chroma_limited(v[in]);
                    udst[x * step] = chroma_limited(u[in]);
                }
            } else {
                for (int x = 0; x < pixels; ++x, in += w.step) {
                    vdst[x * step] = v[in];
                    udst[x * step] = u[in];
                }
            }
        }
        vdst += pixels * step;
        udst += pixels * step;
    }
}

void camera_frame_to_nv21(const uint8_t *y, const uint8_t *u, const uint8_t *v, int y_row_stride,
                          int uv_row_stride, int uv_pixel_stride, int width, int height,
                          int rotation, uint8_t *out) {
    int quarter_turn = rotation == 90 || rotation == 270;
    int out_width = quarter_turn ? height : width;
    int out_height = quarter_turn ? width : height;

    convert_luma(y, y_row_stride, width, height, rotation, out, 0);
    uint8_t *vu = out + (size_t)out_width * out_height;
    convert_chroma(u, v, uv_row_stride, uv_pixel_stride, width, height, rotation, vu, vu + 1, 2,
                   0);
}

void camera_frame_to_i420(const uint8_t *y, const uint8_t *u, const uint8_t *v, int y_row_stride,
                          int uv_row_stride, int uv_pixel_stride, int width, int height,
                          uint8_t *out) {
    convert_luma(y, y_row_stride, width, height, 0, out, 1);
    uint8_t *u_plane = out + (size_t)width * height;
    uint8_t *v_plane = u_plane + (size_t)(width / 2) * (height / 2);
    convert_chroma(u, v, uv_row_stride, uv_pixel_stride, width, height, 0, v_plane, u_plane, 1,
                   1);
}
