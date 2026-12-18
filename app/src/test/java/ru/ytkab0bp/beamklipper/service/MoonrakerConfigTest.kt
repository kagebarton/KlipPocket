package ru.ytkab0bp.beamklipper.service

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import ru.ytkab0bp.beamklipper.utils.CameraStreams
import java.io.File

class MoonrakerConfigTest {
    // The template the app really ships, so a renamed placeholder breaks a test
    private val template = File("src/main/assets/moonraker/default.conf").readText()

    private fun render(port: Int = 7125) = MoonrakerConfig.render(
        template, "/data/instance/x/klippy_uds", port, "/data/instance/x/frames", "/data/public/timelapses"
    )

    @Test
    fun `the bundled template has every placeholder the renderer fills`() {
        listOf("\${KLIPPY_UDS}", "\${MOONRAKER_PORT}", "\${TIMELAPSE_FRAME_PATH}", "\${TIMELAPSE_OUTPUT}")
            .forEach { assertTrue("$it missing from default.conf", template.contains(it)) }
    }

    @Test
    fun `rendering leaves no placeholder behind`() {
        assertFalse(render().contains("\${"))
    }

    @Test
    fun `rendering writes the instance's paths and port`() {
        val out = render(7127)
        assertTrue(out.contains("port: 7127"))
        assertTrue(out.contains("klippy_uds_address: /data/instance/x/klippy_uds"))
        assertTrue(out.contains("output_path: /data/public/timelapses"))
        assertTrue(out.contains("frame_path: /data/instance/x/frames"))
    }

    @Test
    fun `the rendered port can be read back`() {
        assertEquals(7127, MoonrakerConfig.portOf(render(7127)))
    }

    @Test
    fun `no port in the config reads as null`() {
        assertNull(MoonrakerConfig.portOf("[server]\nhost: 0.0.0.0\n"))
    }

    @Test
    fun `the first port starts at 7125`() {
        assertEquals(7125, MoonrakerConfig.nextFreePort(emptySet()))
    }

    @Test
    fun `the next free port skips the ones in use`() {
        assertEquals(7126, MoonrakerConfig.nextFreePort(setOf(7125)))
        assertEquals(7128, MoonrakerConfig.nextFreePort(setOf(7125, 7126, 7127)))
    }

    @Test
    fun `a gap left by a deleted instance is reused`() {
        assertEquals(7126, MoonrakerConfig.nextFreePort(setOf(7125, 7127)))
    }

    @Test
    fun `ports outside the range do not matter`() {
        assertEquals(7125, MoonrakerConfig.nextFreePort(setOf(8000, 9000)))
    }

    @Test
    fun `the bundled template includes the webcam file`() {
        assertTrue(template.lines().any { it.trim() == "[include ${MoonrakerConfig.WEBCAM_INCLUDE}]" })
        assertEquals(template, MoonrakerConfig.withWebcamInclude(template))
    }

    @Test
    fun `the WebRTC camera is written with its stream and snapshot addresses`() {
        assertEquals(
            "# Written by KlipPocket before every printer start, from Settings > Camera.\n" +
                "# Changes made here are lost. To hide the camera, turn off its streams in the app.\n" +
                "[webcam klippocket]\n" +
                "service: webrtc-camerastreamer\n" +
                "stream_url: http://192.168.1.3:8889/webrtc\n" +
                "snapshot_url: http://192.168.1.3:8889/webcam/?action=snapshot\n",
            MoonrakerConfig.webcamConfig(CameraStreams.Service.WEBRTC, "192.168.1.3")
        )
    }

    @Test
    fun `the MJPEG camera is written with the MJPEG stream address`() {
        assertEquals(
            "# Written by KlipPocket before every printer start, from Settings > Camera.\n" +
                "# Changes made here are lost. To hide the camera, turn off its streams in the app.\n" +
                "[webcam klippocket]\n" +
                "service: mjpegstreamer\n" +
                "stream_url: http://192.168.1.3:8889/webcam/?action=stream\n" +
                "snapshot_url: http://192.168.1.3:8889/webcam/?action=snapshot\n",
            MoonrakerConfig.webcamConfig(CameraStreams.Service.MJPEG, "192.168.1.3")
        )
    }

    @Test
    fun `no camera writes the two comment lines only`() {
        val out = MoonrakerConfig.webcamConfig(null, "192.168.1.3")
        assertEquals(2, out.lines().filter { it.isNotEmpty() }.size)
        assertTrue(out.lines().filter { it.isNotEmpty() }.all { it.startsWith("#") })
    }

    @Test
    fun `the include line is added once`() {
        val once = MoonrakerConfig.withWebcamInclude("[server]\nport: 7125\n")
        assertEquals("[server]\nport: 7125\n\n[include klippocket_webcam.conf]\n", once)
        assertEquals(once, MoonrakerConfig.withWebcamInclude(once))
    }

    @Test
    fun `an include line Moonraker reads counts as present`() {
        listOf(
            "  [include klippocket_webcam.conf]  ",
            "[include klippocket_webcam.conf]\r",
            "[include  klippocket_webcam.conf ]",
            "[include klippocket_webcam.conf]  # camera",
            "[include klippocket_webcam.conf] ; camera",
            "\t[include klippocket_webcam.conf]"
        ).forEach {
            val text = "[server]\n$it\n[history]\n"
            assertEquals(it, text, MoonrakerConfig.withWebcamInclude(text))
        }
    }

    @Test
    fun `an include line Moonraker does not read is not counted`() {
        listOf(
            "[server]\n[Include klippocket_webcam.conf]\n",
            "[server]\n[include Klippocket_Webcam.conf]\n",
            "[server]\n; [include klippocket_webcam.conf]\n",
            "[server]\n[include other.conf]\n",
            // indented past an option: part of that option's value
            "[server]\nhost: 0.0.0.0\n  [include klippocket_webcam.conf]\n"
        ).forEach {
            assertTrue(it, MoonrakerConfig.withWebcamInclude(it).endsWith("\n[include klippocket_webcam.conf]\n"))
            assertFalse(it, MoonrakerConfig.includesWebcamFile(it))
        }
    }

    @Test
    fun `an include after an indented value is read again`() {
        val text = "[authorization]\ntrusted_clients:\n    10.0.0.0/8\n[include klippocket_webcam.conf]\n"
        assertTrue(MoonrakerConfig.includesWebcamFile(text))
    }

    @Test
    fun `no host leaves the camera out`() {
        assertEquals(MoonrakerConfig.webcamConfig(null, null), MoonrakerConfig.webcamConfig(CameraStreams.Service.WEBRTC, null))
    }

    @Test
    fun `a commented out include line does not count`() {
        val text = "#[include klippocket_webcam.conf]\n"
        assertTrue(MoonrakerConfig.withWebcamInclude(text).endsWith("\n[include klippocket_webcam.conf]\n"))
    }

    @Test
    fun `the rest of the file is kept as it was`() {
        val noNewline = "[server]\nport: 7125 # my port\r\n[history]"
        val out = MoonrakerConfig.withWebcamInclude(noNewline)
        assertTrue(out.startsWith(noNewline + "\n"))
        assertEquals("[include klippocket_webcam.conf]\n", out.removePrefix(noNewline + "\n\n"))
    }
}
