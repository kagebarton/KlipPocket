#ifndef CAMERA_FRAME_H
#define CAMERA_FRAME_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// A frame's size in bytes as tight NV21 (Y, then interleaved V and U).
#define CAMERA_FRAME_NV21_SIZE(width, height) ((int64_t)(width) * (height) * 3 / 2)

// 1 when camera_frame_to_nv21 can read the three planes (sizes in bytes, counted from the pointer
// each is passed as) and write a frame of this size turned by rotation, else 0: odd or non-positive
// size, a rotation other than 0, 90, 180 or 270, a stride too small for the row, or a plane too
// short for the strides.
int camera_frame_check(int64_t y_size, int64_t u_size, int64_t v_size, int y_row_stride,
                       int uv_row_stride, int uv_pixel_stride, int width, int height,
                       int rotation);

// Writes the camera's YUV_420_888 frame, turned clockwise by rotation (0, 90, 180 or 270), as
// tight NV21 in out, which holds CAMERA_FRAME_NV21_SIZE bytes. A quarter turn swaps the output's
// width and height. Reads each plane by its row and pixel stride, so padded rows and planar
// chroma work. Call camera_frame_check first.
void camera_frame_to_nv21(const uint8_t *y, const uint8_t *u, const uint8_t *v, int y_row_stride,
                          int uv_row_stride, int uv_pixel_stride, int width, int height,
                          int rotation, uint8_t *out);

// Writes the camera's YUV_420_888 frame, not turned, as tight I420 in out, which holds
// CAMERA_FRAME_NV21_SIZE bytes (the same size): Y with a row stride of width, then U, then V, each
// with a row stride of width / 2. The values are scaled from the camera's full range to the
// limited range H.264 is taken as (Y 16-235, U and V 16-240). Reads the planes as
// camera_frame_to_nv21 does. Call camera_frame_check (rotation 0) first.
void camera_frame_to_i420(const uint8_t *y, const uint8_t *u, const uint8_t *v, int y_row_stride,
                          int uv_row_stride, int uv_pixel_stride, int width, int height,
                          uint8_t *out);

#ifdef __cplusplus
}
#endif

#endif
