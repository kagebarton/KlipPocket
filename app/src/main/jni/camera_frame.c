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

void camera_frame_to_nv21(const uint8_t *y, const uint8_t *u, const uint8_t *v, int y_row_stride,
                          int uv_row_stride, int uv_pixel_stride, int width, int height,
                          int rotation, uint8_t *out) {
    int quarter_turn = rotation == 90 || rotation == 270;
    int out_width = quarter_turn ? height : width;
    int out_height = quarter_turn ? width : height;

    for (int row = 0; row < out_height; ++row) {
        struct row_walk w = walk_row(rotation, row, width, height, y_row_stride, 1);
        uint8_t *dst = out + (size_t)out_width * row;
        if (rotation == 0) {
            memcpy(dst, y + w.start, out_width);
            continue;
        }
        const uint8_t *src = y + w.start;
        for (int x = 0; x < out_width; ++x, src += w.step) {
            dst[x] = *src;
        }
    }

    uint8_t *vu = out + (size_t)out_width * out_height;
    // Many cameras already lay chroma out as NV21, with U one byte after V, so unturned rows copy
    // whole. (Unturned Y rows do the same above.)
    int interleaved_vu = uv_pixel_stride == 2 && u == v + 1;
    for (int row = 0; row < out_height / 2; ++row) {
        struct row_walk w = walk_row(rotation, row, width / 2, height / 2, uv_row_stride,
                                     uv_pixel_stride);
        if (rotation == 0 && interleaved_vu) {
            memcpy(vu, v + w.start, out_width);
            vu += out_width;
            continue;
        }
        int in = w.start;
        for (int x = 0; x < out_width / 2; ++x, in += w.step) {
            *vu++ = v[in];
            *vu++ = u[in];
        }
    }
}
