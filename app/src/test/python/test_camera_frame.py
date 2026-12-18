"""Builds the camera frame converter for this machine and runs its C test under AddressSanitizer and UBSan.

app/src/main/jni/camera_frame.c turns a camera frame while copying it out of the camera's buffers, and the
phone is the only place Kotlin could run it, so app/src/test/native/camera_frame_test.c checks it here: hand-written
frames at all four rotations, padded rows, planar chroma, and an exact-size allocation for every plane, so a stray read
fails the run. Skipped when no C compiler is found.
"""
import os
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
MAIN_JNI = os.path.join(HERE, "..", "..", "main", "jni")
NATIVE_TEST = os.path.join(HERE, "..", "native", "camera_frame_test.c")


def find_compiler() -> str | None:
    for name in ("cc", "gcc", "clang"):
        path = shutil.which(name)
        if path:
            return path
    return None


class CameraFrameNativeTest(unittest.TestCase):
    def test_converter(self):
        cc = find_compiler()
        if cc is None:
            self.skipTest("no C compiler is installed")
        with tempfile.TemporaryDirectory() as tmp:
            exe = os.path.join(tmp, "camera_frame_test")
            build = subprocess.run(
                [cc, "-std=c99", "-Wall", "-Wextra", "-Werror", "-g", "-O1",
                 "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                 "-I", MAIN_JNI, "-o", exe, NATIVE_TEST, os.path.join(MAIN_JNI, "camera_frame.c")],
                capture_output=True, text=True)
            self.assertEqual(build.returncode, 0, build.stderr)
            run = subprocess.run([exe], capture_output=True, text=True, timeout=60)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn("all camera_frame checks passed", run.stdout)


if __name__ == "__main__":
    unittest.main()
