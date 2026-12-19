#include "camera_frame.h"

#include <string.h>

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
static const uint8_t LUMA_TO_LIMITED[256] = {
    16, 17, 18, 19, 19, 20, 21, 22, 23, 24, 25, 25, 26, 27, 28, 29,
    30, 31, 31, 32, 33, 34, 35, 36, 37, 37, 38, 39, 40, 41, 42, 43,
    43, 44, 45, 46, 47, 48, 49, 49, 50, 51, 52, 53, 54, 55, 56, 56,
    57, 58, 59, 60, 61, 62, 62, 63, 64, 65, 66, 67, 68, 68, 69, 70,
    71, 72, 73, 74, 74, 75, 76, 77, 78, 79, 80, 80, 81, 82, 83, 84,
    85, 86, 86, 87, 88, 89, 90, 91, 92, 92, 93, 94, 95, 96, 97, 98,
    98, 99, 100, 101, 102, 103, 104, 104, 105, 106, 107, 108, 109, 110, 110, 111,
    112, 113, 114, 115, 116, 116, 117, 118, 119, 120, 121, 122, 122, 123, 124, 125,
    126, 127, 128, 129, 129, 130, 131, 132, 133, 134, 135, 135, 136, 137, 138, 139,
    140, 141, 141, 142, 143, 144, 145, 146, 147, 147, 148, 149, 150, 151, 152, 153,
    153, 154, 155, 156, 157, 158, 159, 159, 160, 161, 162, 163, 164, 165, 165, 166,
    167, 168, 169, 170, 171, 171, 172, 173, 174, 175, 176, 177, 177, 178, 179, 180,
    181, 182, 183, 183, 184, 185, 186, 187, 188, 189, 189, 190, 191, 192, 193, 194,
    195, 195, 196, 197, 198, 199, 200, 201, 202, 202, 203, 204, 205, 206, 207, 208,
    208, 209, 210, 211, 212, 213, 214, 214, 215, 216, 217, 218, 219, 220, 220, 221,
    222, 223, 224, 225, 226, 226, 227, 228, 229, 230, 231, 232, 232, 233, 234, 235,
};

static const uint8_t CHROMA_TO_LIMITED[256] = {
    16, 16, 17, 18, 19, 20, 21, 22, 23, 23, 24, 25, 26, 27, 28, 29,
    30, 30, 31, 32, 33, 34, 35, 36, 37, 38, 38, 39, 40, 41, 42, 43,
    44, 45, 45, 46, 47, 48, 49, 50, 51, 52, 52, 53, 54, 55, 56, 57,
    58, 59, 59, 60, 61, 62, 63, 64, 65, 66, 67, 67, 68, 69, 70, 71,
    72, 73, 74, 74, 75, 76, 77, 78, 79, 80, 81, 81, 82, 83, 84, 85,
    86, 87, 88, 88, 89, 90, 91, 92, 93, 94, 95, 95, 96, 97, 98, 99,
    100, 101, 102, 103, 103, 104, 105, 106, 107, 108, 109, 110, 110, 111, 112, 113,
    114, 115, 116, 117, 117, 118, 119, 120, 121, 122, 123, 124, 124, 125, 126, 127,
    128, 129, 130, 131, 132, 132, 133, 134, 135, 136, 137, 138, 139, 139, 140, 141,
    142, 143, 144, 145, 146, 146, 147, 148, 149, 150, 151, 152, 153, 153, 154, 155,
    156, 157, 158, 159, 160, 161, 161, 162, 163, 164, 165, 166, 167, 168, 168, 169,
    170, 171, 172, 173, 174, 175, 175, 176, 177, 178, 179, 180, 181, 182, 182, 183,
    184, 185, 186, 187, 188, 189, 189, 190, 191, 192, 193, 194, 195, 196, 197, 197,
    198, 199, 200, 201, 202, 203, 204, 204, 205, 206, 207, 208, 209, 210, 211, 211,
    212, 213, 214, 215, 216, 217, 218, 218, 219, 220, 221, 222, 223, 224, 225, 226,
    226, 227, 228, 229, 230, 231, 232, 233, 233, 234, 235, 236, 237, 238, 239, 240,
};

// Writes the Y plane turned by rotation into out (tight, out_width per row). lut, when not NULL,
// maps every byte.
static void convert_luma(const uint8_t *y, int y_row_stride, int width, int height, int rotation,
                         uint8_t *out, const uint8_t *lut) {
    int quarter_turn = rotation == 90 || rotation == 270;
    int out_width = quarter_turn ? height : width;
    int out_height = quarter_turn ? width : height;

    for (int row = 0; row < out_height; ++row) {
        struct row_walk w = walk_row(rotation, row, width, height, y_row_stride, 1);
        uint8_t *dst = out + (size_t)out_width * row;
        const uint8_t *src = y + w.start;
        if (lut != NULL) {
            for (int x = 0; x < out_width; ++x, src += w.step) {
                dst[x] = lut[*src];
            }
        } else if (rotation == 0) {
            memcpy(dst, src, out_width);
        } else {
            for (int x = 0; x < out_width; ++x, src += w.step) {
                dst[x] = *src;
            }
        }
    }
}

// Writes the chroma planes turned by rotation: each output pixel puts V at vdst[x * step] and U
// at udst[x * step], and a row of them is out_width / 2 * step bytes. NV21 is V at base, U at
// base + 1, step 2; I420 is two separate planes, step 1. lut, when not NULL, maps every byte.
static void convert_chroma(const uint8_t *u, const uint8_t *v, int uv_row_stride,
                           int uv_pixel_stride, int width, int height, int rotation,
                           uint8_t *vdst, uint8_t *udst, int step, const uint8_t *lut) {
    int quarter_turn = rotation == 90 || rotation == 270;
    int out_width = quarter_turn ? height : width;
    int out_height = quarter_turn ? width : height;
    int pixels = out_width / 2;
    // Many cameras already lay chroma out as NV21, with U one byte after V, so unturned rows copy
    // whole. (Unturned Y rows do the same above.)
    int whole_rows = lut == NULL && rotation == 0 && step == 2 && udst == vdst + 1 &&
                     uv_pixel_stride == 2 && u == v + 1;
    for (int row = 0; row < out_height / 2; ++row) {
        struct row_walk w = walk_row(rotation, row, width / 2, height / 2, uv_row_stride,
                                     uv_pixel_stride);
        if (whole_rows) {
            memcpy(vdst, v + w.start, out_width);
        } else {
            int in = w.start;
            if (lut != NULL) {
                for (int x = 0; x < pixels; ++x, in += w.step) {
                    vdst[x * step] = lut[v[in]];
                    udst[x * step] = lut[u[in]];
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

    convert_luma(y, y_row_stride, width, height, rotation, out, NULL);
    uint8_t *vu = out + (size_t)out_width * out_height;
    convert_chroma(u, v, uv_row_stride, uv_pixel_stride, width, height, rotation, vu, vu + 1, 2,
                   NULL);
}

void camera_frame_to_i420(const uint8_t *y, const uint8_t *u, const uint8_t *v, int y_row_stride,
                          int uv_row_stride, int uv_pixel_stride, int width, int height,
                          uint8_t *out) {
    convert_luma(y, y_row_stride, width, height, 0, out, LUMA_TO_LIMITED);
    uint8_t *u_plane = out + (size_t)width * height;
    uint8_t *v_plane = u_plane + (size_t)(width / 2) * (height / 2);
    convert_chroma(u, v, uv_row_stride, uv_pixel_stride, width, height, 0, v_plane, u_plane, 1,
                   CHROMA_TO_LIMITED);
}
