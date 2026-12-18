package ru.ytkab0bp.beamklipper.service

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import ru.ytkab0bp.beamklipper.utils.CameraStreams
import java.io.File

class MoonrakerWebcamTest {
    @get:Rule
    val tmp = TemporaryFolder()

    private val webrtc = CameraStreams.Service.WEBRTC

    @Test
    fun `it creates the directory and the include file`() {
        val dir = File(tmp.root, "public/config")
        MoonrakerWebcam.write(dir, webrtc, "192.168.1.3")
        assertEquals(
            MoonrakerConfig.webcamConfig(webrtc, "192.168.1.3"),
            File(dir, "klippocket_webcam.conf").readText()
        )
    }

    @Test
    fun `it adds the include to an existing moonraker conf`() {
        val conf = tmp.newFile("moonraker.conf").apply { writeText("[server]\nport: 7125\n") }
        MoonrakerWebcam.write(tmp.root, webrtc, "192.168.1.3")
        assertEquals("[server]\nport: 7125\n\n[include klippocket_webcam.conf]\n", conf.readText())
    }

    @Test
    fun `a missing moonraker conf stays missing`() {
        MoonrakerWebcam.write(tmp.root, webrtc, "192.168.1.3")
        assertFalse(File(tmp.root, "moonraker.conf").exists())
    }

    @Test
    fun `a moonraker conf that already includes the file is not rewritten`() {
        val conf = tmp.newFile("moonraker.conf").apply { writeText("[server]\n[include klippocket_webcam.conf]\n") }
        conf.setLastModified(1_000_000L)
        MoonrakerWebcam.write(tmp.root, webrtc, "192.168.1.3")
        assertEquals(1_000_000L, conf.lastModified())
    }

    @Test
    fun `an unchanged include file is not rewritten`() {
        MoonrakerWebcam.write(tmp.root, webrtc, "192.168.1.3")
        val include = File(tmp.root, "klippocket_webcam.conf").apply { setLastModified(1_000_000L) }
        MoonrakerWebcam.write(tmp.root, webrtc, "192.168.1.3")
        assertEquals(1_000_000L, include.lastModified())
    }

    @Test
    fun `a new camera replaces the include file's contents`() {
        MoonrakerWebcam.write(tmp.root, webrtc, "192.168.1.3")
        MoonrakerWebcam.write(tmp.root, null, "192.168.1.3")
        assertEquals(MoonrakerConfig.webcamConfig(null, "192.168.1.3"), File(tmp.root, "klippocket_webcam.conf").readText())
    }

    @Test
    fun `the users file keeps its bytes whatever the encoding`() {
        val original = "[server]\n# caf\u00e9 \u2713\n".toByteArray(Charsets.UTF_8) + byteArrayOf(0xFF.toByte(), 0xFE.toByte(), '\n'.code.toByte())
        val conf = tmp.newFile("moonraker.conf").apply { writeBytes(original) }
        MoonrakerWebcam.write(tmp.root, webrtc, "192.168.1.3")
        val after = conf.readBytes()
        assertArrayEquals(original, after.copyOf(original.size))
        assertEquals("\n[include klippocket_webcam.conf]\n", String(after.copyOfRange(original.size, after.size), Charsets.US_ASCII))
    }

    @Test
    fun `write says whether the include file changed`() {
        assertTrue(MoonrakerWebcam.write(tmp.root, webrtc, "192.168.1.3"))
        assertFalse(MoonrakerWebcam.write(tmp.root, webrtc, "192.168.1.3"))
        assertTrue(MoonrakerWebcam.write(tmp.root, webrtc, "192.168.1.50"))
    }

    @Test
    fun `a missing include file is created empty`() {
        val dir = File(tmp.root, "config")
        MoonrakerWebcam.ensureIncludeFile(dir)
        assertEquals("", File(dir, "klippocket_webcam.conf").readText())
    }

    @Test
    fun `an existing include file is left as it is`() {
        MoonrakerWebcam.write(tmp.root, webrtc, "192.168.1.3")
        MoonrakerWebcam.ensureIncludeFile(tmp.root)
        assertEquals(MoonrakerConfig.webcamConfig(webrtc, "192.168.1.3"), File(tmp.root, "klippocket_webcam.conf").readText())
    }

    @Test
    fun `no temp file is left behind`() {
        tmp.newFile("moonraker.conf").writeText("[server]\n")
        MoonrakerWebcam.write(tmp.root, webrtc, "192.168.1.3")
        MoonrakerWebcam.write(tmp.root, null, "192.168.1.3")
        assertTrue(tmp.root.list()!!.none { it.endsWith(".tmp") })
    }
}
