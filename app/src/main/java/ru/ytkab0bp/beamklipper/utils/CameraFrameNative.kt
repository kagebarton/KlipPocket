package ru.ytkab0bp.beamklipper.utils

import java.nio.ByteBuffer

object CameraFrameNative {
    init {
        System.loadLibrary("camera_frame")
    }

    // Writes a YUV_420_888 frame into [out] as tight NV21, turned clockwise by [rotation]
    // (0, 90, 180 or 270); 90 and 270 swap the output's width and height. The planes must be direct
    // buffers, which an ImageReader's are, and are read by their strides, not their positions.
    // False, with [out] untouched, when a buffer is not direct, [out] is shorter than
    // width * height * 3 / 2, the size is odd, or the rotation or a plane doesn't fit.
    @JvmStatic external fun toNv21(
        y: ByteBuffer, u: ByteBuffer, v: ByteBuffer,
        yRowStride: Int, uvRowStride: Int, uvPixelStride: Int,
        width: Int, height: Int, rotation: Int, out: ByteArray
    ): Boolean
}
