#include <jni.h>

#include "camera_frame.h"

// CameraFrameNative.toNv21. False, with nothing written, when a buffer is not direct, out is too
// short, or camera_frame_check refuses the frame. The planes are read by address, so the buffers'
// positions don't matter.
JNIEXPORT jboolean JNICALL
Java_ru_ytkab0bp_beamklipper_utils_CameraFrameNative_toNv21(
        JNIEnv *env, jclass clazz, jobject y_buffer, jobject u_buffer, jobject v_buffer,
        jint y_row_stride, jint uv_row_stride, jint uv_pixel_stride, jint width, jint height,
        jint rotation, jbyteArray out) {
    const uint8_t *y = (*env)->GetDirectBufferAddress(env, y_buffer);
    const uint8_t *u = (*env)->GetDirectBufferAddress(env, u_buffer);
    const uint8_t *v = (*env)->GetDirectBufferAddress(env, v_buffer);
    if (y == NULL || u == NULL || v == NULL) return JNI_FALSE;

    if (!camera_frame_check((*env)->GetDirectBufferCapacity(env, y_buffer),
                            (*env)->GetDirectBufferCapacity(env, u_buffer),
                            (*env)->GetDirectBufferCapacity(env, v_buffer), y_row_stride,
                            uv_row_stride, uv_pixel_stride, width, height, rotation)) {
        return JNI_FALSE;
    }
    if ((*env)->GetArrayLength(env, out) < CAMERA_FRAME_NV21_SIZE(width, height)) return JNI_FALSE;

    uint8_t *dst = (*env)->GetPrimitiveArrayCritical(env, out, NULL);
    if (dst == NULL) return JNI_FALSE;
    camera_frame_to_nv21(y, u, v, y_row_stride, uv_row_stride, uv_pixel_stride, width, height,
                         rotation, dst);
    (*env)->ReleasePrimitiveArrayCritical(env, out, dst, 0);
    return JNI_TRUE;
}

// CameraFrameNative.toI420. False, with nothing written, when a buffer is not direct, out is too
// short, or camera_frame_check refuses the frame. Every buffer is read or written by address, so
// positions and limits don't matter.
JNIEXPORT jboolean JNICALL
Java_ru_ytkab0bp_beamklipper_utils_CameraFrameNative_toI420(
        JNIEnv *env, jclass clazz, jobject y_buffer, jobject u_buffer, jobject v_buffer,
        jint y_row_stride, jint uv_row_stride, jint uv_pixel_stride, jint width, jint height,
        jobject out) {
    const uint8_t *y = (*env)->GetDirectBufferAddress(env, y_buffer);
    const uint8_t *u = (*env)->GetDirectBufferAddress(env, u_buffer);
    const uint8_t *v = (*env)->GetDirectBufferAddress(env, v_buffer);
    uint8_t *dst = (*env)->GetDirectBufferAddress(env, out);
    if (y == NULL || u == NULL || v == NULL || dst == NULL) return JNI_FALSE;

    if (!camera_frame_check((*env)->GetDirectBufferCapacity(env, y_buffer),
                            (*env)->GetDirectBufferCapacity(env, u_buffer),
                            (*env)->GetDirectBufferCapacity(env, v_buffer), y_row_stride,
                            uv_row_stride, uv_pixel_stride, width, height, 0)) {
        return JNI_FALSE;
    }
    if ((*env)->GetDirectBufferCapacity(env, out) < CAMERA_FRAME_NV21_SIZE(width, height)) {
        return JNI_FALSE;
    }

    camera_frame_to_i420(y, u, v, y_row_stride, uv_row_stride, uv_pixel_stride, width, height, dst);
    return JNI_TRUE;
}
