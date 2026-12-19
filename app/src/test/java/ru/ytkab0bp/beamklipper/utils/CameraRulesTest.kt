package ru.ytkab0bp.beamklipper.utils

import android.hardware.camera2.CaptureResult
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.concurrent.CountDownLatch
import java.util.concurrent.atomic.AtomicInteger

class CameraRulesTest {
    @Test
    fun `a pinned camera is used when it still exists`() {
        assertEquals("2", CameraRules.resolveId(listOf("0", "1", "2"), "2") { it == "1" })
    }

    @Test
    fun `a pinned camera that disappeared falls back to the first`() {
        assertEquals("0", CameraRules.resolveId(listOf("0", "1"), "5") { it == "1" })
    }

    @Test
    fun `with nothing pinned a usb webcam is preferred`() {
        assertEquals("3", CameraRules.resolveId(listOf("0", "1", "3"), null) { it == "3" })
    }

    @Test
    fun `with nothing pinned and no usb webcam the first camera is used`() {
        assertEquals("0", CameraRules.resolveId(listOf("0", "1"), null) { false })
    }

    @Test
    fun `a pinned camera wins over a usb webcam`() {
        assertEquals("0", CameraRules.resolveId(listOf("0", "3"), "0") { it == "3" })
    }

    @Test
    fun `no cameras means none is chosen`() {
        assertNull(CameraRules.resolveId(emptyList(), null) { true })
        assertNull(CameraRules.resolveId(emptyList(), "1") { true })
    }

    @Test
    fun `zoom cycles through the steps and wraps around`() {
        val options = listOf(1f, 2f, 4f)
        assertEquals(2f, CameraRules.nextZoom(1f, options), 0f)
        assertEquals(4f, CameraRules.nextZoom(2f, options), 0f)
        assertEquals(1f, CameraRules.nextZoom(4f, options), 0f)
    }

    @Test
    fun `a saved zoom between steps snaps down before advancing`() {
        assertEquals(4f, CameraRules.nextZoom(2.6f, listOf(1f, 2f, 4f)), 0f)
    }

    @Test
    fun `a camera with a single zoom step stays where it is`() {
        assertEquals(1f, CameraRules.nextZoom(1f, listOf(1f)), 0f)
    }

    @Test
    fun `the 35mm equivalent of a typical phone main camera`() {
        // 4.25mm lens on a 1/2.55" sensor (5.6 x 4.2mm) is about 26mm
        assertEquals(26, CameraRules.equivalentFocalLength35mm(4.25f, 5.6f, 4.2f))
    }

    @Test
    fun `a full frame sensor has the same focal length`() {
        assertEquals(50, CameraRules.equivalentFocalLength35mm(50f, 36f, 24f))
    }

    @Test
    fun `a sensor without a size has no equivalent`() {
        assertNull(CameraRules.equivalentFocalLength35mm(4f, 0f, 0f))
    }
}

class FocusRegionTest {
    // A 4000x3000 sensor: the metering square is 12% of the short side = 360
    private fun region(zoom: Float = 1f, rotation: Int = 0, nx: Float, ny: Float) =
        FocusRegion.compute(0, 0, 4000, 3000, zoom, rotation, nx, ny)

    @Test
    fun `the centre of the frame is the centre of the sensor`() {
        val r = region(nx = 0.5f, ny = 0.5f)
        assertEquals(360, r.side)
        assertEquals(2000 - 180, r.left)
        assertEquals(1500 - 180, r.top)
    }

    @Test
    fun `the square is a fixed fraction of the short side`() {
        assertEquals((3000 * FocusRegion.REGION_FRACTION).toInt(), region(nx = .5f, ny = .5f).side)
    }

    @Test
    fun `a tap near a corner keeps the square inside the sensor`() {
        val tl = region(nx = 0f, ny = 0f)
        assertEquals(0, tl.left)
        assertEquals(0, tl.top)
        val br = region(nx = 1f, ny = 1f)
        assertEquals(4000 - 360, br.left)
        assertEquals(3000 - 360, br.top)
    }

    @Test
    fun `taps outside the frame are clamped`() {
        val r = region(nx = -3f, ny = 9f)
        assertEquals(0, r.left)
        assertEquals(3000 - 360, r.top)
    }

    @Test
    fun `zoom narrows the area a tap can reach`() {
        // at 2x only the centre half (1000..3000 x 750..2250) is visible
        val topLeft = region(zoom = 2f, nx = 0f, ny = 0f)
        assertEquals(1000 - 180, topLeft.left)
        assertEquals(750 - 180, topLeft.top)
    }

    @Test
    fun `a zoom below 1x is treated as 1x`() {
        assertEquals(region(zoom = 1f, nx = .2f, ny = .8f), region(zoom = 0.3f, nx = .2f, ny = .8f))
    }

    @Test
    fun `a frame served rotated 90 degrees maps taps back to the sensor`() {
        // served frame rotated clockwise 90: its top-left is the sensor's bottom-left
        val r = region(rotation = 90, nx = 0f, ny = 0f)
        assertEquals(0, r.left)
        assertEquals(3000 - 360, r.top)
    }

    @Test
    fun `a frame served rotated 180 degrees is mirrored`() {
        val r = region(rotation = 180, nx = 0f, ny = 0f)
        assertEquals(4000 - 360, r.left)
        assertEquals(3000 - 360, r.top)
    }

    @Test
    fun `a frame served rotated 270 degrees maps taps back to the sensor`() {
        val r = region(rotation = 270, nx = 0f, ny = 0f)
        assertEquals(4000 - 360, r.left)
        assertEquals(0, r.top)
    }

    @Test
    fun `a tiny sensor still gets a usable square`() {
        assertEquals(8, FocusRegion.compute(0, 0, 40, 30, 1f, 0, .5f, .5f).side)
    }

    @Test
    fun `an offset active array is respected`() {
        val r = FocusRegion.compute(100, 200, 4100, 3200, 1f, 0, 0.5f, 0.5f)
        assertEquals(100 + 2000 - 180, r.left)
        assertEquals(200 + 1500 - 180, r.top)
    }
}

class JpegQualityControllerTest {
    private fun feed(c: JpegQualityController, ms: Long, times: Int) = repeat(times) { c.onWriteTiming(ms) }

    @Test
    fun `it starts at the base quality`() {
        assertEquals(75, JpegQualityController().quality)
    }

    @Test
    fun `fast writes keep the base quality`() {
        val c = JpegQualityController()
        feed(c, 5, 50)
        assertEquals(75, c.quality)
    }

    @Test
    fun `a single slow write does not change anything`() {
        val c = JpegQualityController()
        c.onWriteTiming(500)
        assertEquals(75, c.quality)
    }

    @Test
    fun `sustained slow writes lower the quality`() {
        val c = JpegQualityController()
        feed(c, 200, 30)
        assertTrue(c.quality < 75)
    }

    @Test
    fun `quality never goes below the minimum`() {
        val c = JpegQualityController()
        feed(c, 1000, 500)
        assertEquals(35, c.quality)
    }

    @Test
    fun `quality steps down by ten`() {
        val c = JpegQualityController()
        var last = c.quality
        val seen = mutableListOf<Int>()
        repeat(200) {
            c.onWriteTiming(1000)
            if (c.quality != last) { seen += last - c.quality; last = c.quality }
        }
        assertTrue(seen.dropLast(1).all { it == 10 })
    }

    @Test
    fun `recovery raises the quality back gradually up to the base`() {
        val c = JpegQualityController()
        feed(c, 1000, 200)
        assertEquals(35, c.quality)
        feed(c, 1, 200)
        assertEquals(75, c.quality)
    }

    @Test
    fun `quality comes back in steps of five while it drops in steps of ten`() {
        val c = JpegQualityController()
        val drops = mutableListOf<Int>()
        var last = c.quality
        repeat(100) { c.onWriteTiming(1000); if (c.quality != last) { drops += last - c.quality; last = c.quality } }
        val rises = mutableListOf<Int>()
        repeat(200) { c.onWriteTiming(1); if (c.quality != last) { rises += c.quality - last; last = c.quality } }
        assertTrue(drops.isNotEmpty() && drops.all { it == 10 })
        assertTrue(rises.isNotEmpty() && rises.all { it == 5 })
    }

    @Test
    fun `a new camera session starts at the base quality again`() {
        val c = JpegQualityController()
        feed(c, 1000, 100)
        assertTrue(c.quality < 75)
        c.reset()
        assertEquals(75, c.quality)
        feed(c, 5, 20)
        assertEquals(75, c.quality)
    }

    @Test
    fun `the latest quality is returned for the next frame`() {
        val c = JpegQualityController()
        var returned = 75
        repeat(50) { returned = c.onWriteTiming(1000) }
        assertEquals(c.quality, returned)
    }
}

class CameraHttpTest {
    @Test
    fun `a snapshot path is recognised`() {
        assertTrue(CameraHttp.isSnapshotRequest("GET /snapshot HTTP/1.1"))
        assertTrue(CameraHttp.isSnapshotRequest("GET /snapshot?cb=123 HTTP/1.0"))
        assertTrue(CameraHttp.isSnapshotRequest("GET /webcam/?action=snapshot HTTP/1.1"))
        assertTrue(CameraHttp.isSnapshotRequest("GET /webcam?action=snapshot&cb=1 HTTP/1.1"))
    }

    @Test
    fun `the stream path and everything else is not a snapshot`() {
        assertFalse(CameraHttp.isSnapshotRequest("GET / HTTP/1.1"))
        assertFalse(CameraHttp.isSnapshotRequest("GET /webcam/?action=stream HTTP/1.1"))
        assertFalse(CameraHttp.isSnapshotRequest("GET /stream HTTP/1.1"))
        assertFalse(CameraHttp.isSnapshotRequest("POST /snapshot HTTP/1.1"))
    }

    @Test
    fun `a request line ends at LF or CRLF`() {
        assertEquals("GET / HTTP/1.1", CameraHttp.readLine("GET / HTTP/1.1\r\n".byteInputStream()))
        assertEquals("GET / HTTP/1.1", CameraHttp.readLine("GET / HTTP/1.1\n".byteInputStream()))
    }

    @Test
    fun `no bytes at all is no request line`() {
        assertNull(CameraHttp.readLine("".byteInputStream()))
    }

    @Test
    fun `a line cut off by the end of the stream is returned as it is`() {
        assertEquals("GET /sn", CameraHttp.readLine("GET /sn".byteInputStream()))
    }

    @Test
    fun `a line longer than the limit is refused`() {
        assertNull(CameraHttp.readLine("G".repeat(CameraHttp.MAX_LINE + 1).plus("\n").byteInputStream()))
        assertEquals("G".repeat(CameraHttp.MAX_LINE), CameraHttp.readLine("G".repeat(CameraHttp.MAX_LINE).plus("\n").byteInputStream()))
    }

    @Test
    fun `the bytes after the request line stay unread`() {
        val input = "POST /x HTTP/1.1\r\nContent-Length: 2\r\n\r\n{}".byteInputStream()
        assertEquals("POST /x HTTP/1.1", CameraHttp.readLine(input))
        assertEquals("Content-Length: 2", CameraHttp.readLine(input))
        assertEquals("", CameraHttp.readLine(input))
        assertEquals("{}", CameraHttp.readLine(input))
    }

    @Test
    fun `non-ascii bytes do not throw`() {
        val line = CameraHttp.readLine(byteArrayOf(0x47, 0xC3.toByte(), 0xA9.toByte(), 0xFF.toByte(), 0x0A).inputStream())
        assertEquals("G\u00C3\u00A9\u00FF", line)
    }

    @Test
    fun `no request line is not a snapshot`() {
        assertFalse(CameraHttp.isSnapshotRequest(null))
        assertFalse(CameraHttp.isSnapshotRequest(""))
        assertFalse(CameraHttp.isSnapshotRequest("hello"))
    }

    @Test
    fun `the stream is multipart with cors and no caching`() {
        val h = CameraHttp.STREAM_HEADERS
        assertTrue(h.startsWith("HTTP/1.0 200 OK\r\n"))
        assertTrue(h.contains("Access-Control-Allow-Origin: *\r\n"))
        assertTrue(h.contains("Content-Type: multipart/x-mixed-replace; boundary=camera-frame\r\n"))
        assertTrue(h.contains("Cache-Control: no-cache, private\r\n"))
        assertTrue(h.endsWith("\r\n\r\n"))
    }

    @Test
    fun `a snapshot is a plain jpeg with its length`() {
        val h = CameraHttp.snapshotHeaders(1234)
        assertTrue(h.contains("Content-Type: image/jpeg\r\n"))
        assertTrue(h.contains("Content-Length: 1234\r\n"))
        assertTrue(h.contains("Access-Control-Allow-Origin: *\r\n"))
        assertFalse(h.contains("multipart"))
        assertTrue(h.endsWith("\r\n\r\n"))
    }

    @Test
    fun `each stream frame starts with the boundary`() {
        val part = CameraHttp.framePartHeader(77)
        assertEquals("--camera-frame\r\nContent-Type: image/jpeg\r\nContent-Length: 77\r\n\r\n", part)
    }

    @Test
    fun `the torch routes are recognised`() {
        fun a(path: String) = CameraHttp.torchAction("GET $path HTTP/1.1")
        assertEquals(CameraHttp.TorchAction.ON, a("/torch/on"))
        assertEquals(CameraHttp.TorchAction.OFF, a("/torch/off"))
        assertEquals(CameraHttp.TorchAction.TOGGLE, a("/torch/toggle"))
        assertEquals(CameraHttp.TorchAction.STATUS, a("/torch/status"))
        assertEquals(CameraHttp.TorchAction.STATUS, a("/torch"))
        assertEquals(CameraHttp.TorchAction.ON, a("/torch/on?x=1"))
    }

    @Test
    fun `other requests are not torch requests`() {
        assertNull(CameraHttp.torchAction(null))
        assertNull(CameraHttp.torchAction("GET / HTTP/1.1"))
        assertNull(CameraHttp.torchAction("GET /webcam/?action=stream HTTP/1.1"))
        assertNull(CameraHttp.torchAction("GET /torchlight HTTP/1.1"))
        assertNull(CameraHttp.torchAction("GET /torch/on/extra HTTP/1.1"))
        assertNull(CameraHttp.torchAction("POST /torch/on HTTP/1.1"))
        assertNull(CameraHttp.torchAction("garbage"))
    }

    @Test
    fun `a torch request is not taken for a snapshot or a stream`() {
        assertFalse(CameraHttp.isSnapshotRequest("GET /torch/on HTTP/1.1"))
    }

    @Test
    fun `the flash state follows the action`() {
        for (current in listOf(false, true)) {
            assertTrue(CameraHttp.nextTorchState(CameraHttp.TorchAction.ON, current))
            assertFalse(CameraHttp.nextTorchState(CameraHttp.TorchAction.OFF, current))
            assertEquals(!current, CameraHttp.nextTorchState(CameraHttp.TorchAction.TOGGLE, current))
            assertEquals(current, CameraHttp.nextTorchState(CameraHttp.TorchAction.STATUS, current))
        }
    }

    @Test
    fun `the torch answer is json Moonraker can read`() {
        val on = CameraHttp.torchResponse(200, true, true)
        assertTrue(on.startsWith("HTTP/1.0 200 OK\r\n"))
        assertTrue(on.endsWith("\r\n\r\n{\"state\":\"on\",\"supported\":true}"))
        assertTrue(on.contains("Content-Type: application/json\r\n"))
        assertTrue(on.contains("Content-Length: ${"{\"state\":\"on\",\"supported\":true}".length}\r\n"))
        assertTrue(CameraHttp.torchResponse(200, false, true).endsWith("{\"state\":\"off\",\"supported\":true}"))
        assertTrue(CameraHttp.torchResponse(409, false, false).startsWith("HTTP/1.0 409 Conflict\r\n"))
        assertTrue(CameraHttp.torchResponse(403, false, true).startsWith("HTTP/1.0 403 Forbidden\r\n"))
    }

    @Test
    fun `the torch state is read back from the answer`() {
        assertEquals(true, CameraHttp.parseTorchState("{\"state\":\"on\",\"supported\":true}"))
        assertEquals(false, CameraHttp.parseTorchState("{\"state\": \"off\",\"supported\":true}"))
        assertNull(CameraHttp.parseTorchState("{\"state\":\"maybe\"}"))
        assertNull(CameraHttp.parseTorchState("not json"))
        assertNull(CameraHttp.parseTorchState(null))
        val sent = CameraHttp.torchResponse(200, true, true).substringAfter("\r\n\r\n")
        assertEquals(true, CameraHttp.parseTorchState(sent))
    }

    @Test
    fun `headers are read up to the blank line with lower-cased names`() {
        val input = "Content-Length: 2\r\nContent-Type:  application/json \r\nno colon here\r\n\r\n{}".byteInputStream()
        val headers = CameraHttp.readHeaders(input)
        assertEquals(mapOf("content-length" to "2", "content-type" to "application/json"), headers)
        // the body is still there
        assertEquals("{}", CameraHttp.readLine(input))
    }

    @Test
    fun `headers over the limit are refused`() {
        val line = "X-Pad: " + "a".repeat(1000) + "\r\n"
        assertNull(CameraHttp.readHeaders((line.repeat(9) + "\r\n").byteInputStream()))
        assertNotNull(CameraHttp.readHeaders((line.repeat(8) + "\r\n").byteInputStream()))
    }

    @Test
    fun `headers cut off before the blank line are refused`() {
        assertNull(CameraHttp.readHeaders("Content-Length: 2\r\n".byteInputStream()))
        assertNull(CameraHttp.readHeaders("".byteInputStream()))
    }

    @Test
    fun `the webrtc route matches by path whatever the method`() {
        assertTrue(CameraHttp.isWebRtcRequest("POST /webrtc HTTP/1.1"))
        assertTrue(CameraHttp.isWebRtcRequest("OPTIONS /webrtc HTTP/1.1"))
        assertTrue(CameraHttp.isWebRtcRequest("POST /webrtc?x=1 HTTP/1.1"))
        assertTrue(CameraHttp.isWebRtcRequest("GET /webrtc HTTP/1.0"))
        assertFalse(CameraHttp.isWebRtcRequest("POST /webrtcx HTTP/1.1"))
        assertFalse(CameraHttp.isWebRtcRequest("POST /webcam/webrtc HTTP/1.1"))
        assertFalse(CameraHttp.isWebRtcRequest("GET /snapshot HTTP/1.1"))
        assertFalse(CameraHttp.isWebRtcRequest(null))
        assertFalse(CameraHttp.isWebRtcRequest("hello"))
    }

    @Test
    fun `the request method is read from the request line`() {
        assertEquals("POST", CameraHttp.requestMethod("POST /webrtc HTTP/1.1"))
        assertEquals("OPTIONS", CameraHttp.requestMethod("OPTIONS /webrtc HTTP/1.1"))
        assertNull(CameraHttp.requestMethod("hello"))
        assertNull(CameraHttp.requestMethod(null))
    }

    @Test
    fun `a webrtc request is neither a snapshot nor a torch request`() {
        assertFalse(CameraHttp.isSnapshotRequest("POST /webrtc HTTP/1.1"))
        assertNull(CameraHttp.torchAction("POST /webrtc HTTP/1.1"))
    }

    private fun text(bytes: ByteArray) = String(bytes, Charsets.ISO_8859_1)

    @Test
    fun `a json answer has cors, its type and the exact byte length`() {
        val body = "{\"sdp\":\"caf\u00E9 \u4E2D\"}"
        val bytes = CameraHttp.jsonResponse(body)
        val answer = text(bytes)
        assertTrue(answer.startsWith("HTTP/1.0 200 OK\r\n"))
        assertTrue(answer.contains("Access-Control-Allow-Origin: *\r\n"))
        assertTrue(answer.contains("Content-Type: application/json\r\n"))
        assertTrue(answer.contains("Connection: close\r\n"))
        val bodyBytes = body.toByteArray(Charsets.UTF_8)
        assertTrue(bodyBytes.size > body.length)
        assertTrue(answer.contains("Content-Length: ${bodyBytes.size}\r\n\r\n"))
        assertEquals(bodyBytes.toList(), bytes.takeLast(bodyBytes.size))
    }

    @Test
    fun `an error answer still has cors`() {
        val answer = text(CameraHttp.statusResponse(500))
        assertTrue(answer.startsWith("HTTP/1.0 500 Internal Server Error\r\n"))
        assertTrue(answer.contains("Access-Control-Allow-Origin: *\r\n"))
        assertTrue(answer.contains("Content-Type: text/plain\r\n"))
        assertTrue(answer.endsWith("\r\n\r\nInternal Server Error"))
        assertTrue(text(CameraHttp.statusResponse(405)).startsWith("HTTP/1.0 405 Method Not Allowed\r\n"))
        assertTrue(text(CameraHttp.statusResponse(404)).startsWith("HTTP/1.0 404 Not Found\r\n"))
        assertTrue(text(CameraHttp.statusResponse(411)).startsWith("HTTP/1.0 411 Length Required\r\n"))
        assertTrue(text(CameraHttp.statusResponse(413)).startsWith("HTTP/1.0 413 Payload Too Large\r\n"))
        assertTrue(text(CameraHttp.statusResponse(503)).startsWith("HTTP/1.0 503 Service Unavailable\r\n"))
    }

    @Test
    fun `the preflight is a 204 that allows the signaling POST`() {
        val answer = text(CameraHttp.preflightResponse())
        assertTrue(answer.startsWith("HTTP/1.0 204 No Content\r\n"))
        assertTrue(answer.contains("Access-Control-Allow-Origin: *\r\n"))
        assertTrue(answer.contains("Access-Control-Allow-Methods: POST, OPTIONS\r\n"))
        assertTrue(answer.contains("Access-Control-Allow-Headers: *\r\n"))
        assertTrue(answer.contains("Content-Length: 0\r\n\r\n"))
        assertTrue(answer.endsWith("\r\n\r\n"))
    }
}

class FrameBufferPoolTest {
    @Test
    fun `a given array of the right size comes back`() {
        val pool = FrameBufferPool<ByteArray>(allocate = { ByteArray(it) }, sizeOf = { it.size })
        val a = pool.take(10)
        pool.give(a)
        assertTrue(pool.take(10) === a)
    }

    @Test
    fun `an empty pool allocates`() {
        val pool = FrameBufferPool<ByteArray>(allocate = { ByteArray(it) }, sizeOf = { it.size })
        assertEquals(10, pool.take(10).size)
    }

    @Test
    fun `arrays of another size are dropped, not handed out`() {
        val pool = FrameBufferPool<ByteArray>(allocate = { ByteArray(it) }, sizeOf = { it.size })
        val old = ByteArray(10)
        pool.give(old)
        val fresh = pool.take(20)
        assertEquals(20, fresh.size)
        assertFalse(fresh === old)
        // the old one is gone for good
        assertFalse(pool.take(10) === old)
    }

    @Test
    fun `it keeps at most the limit`() {
        val pool = FrameBufferPool<ByteArray>(max = 2, allocate = { ByteArray(it) }, sizeOf = { it.size })
        val arrays = List(3) { ByteArray(10) }
        arrays.forEach { pool.give(it) }
        val taken = List(3) { pool.take(10) }
        assertEquals(2, taken.count { t -> arrays.any { it === t } })
    }

    @Test
    fun `a pool of direct buffers reuses the same capacity and drops another`() {
        val pool = FrameBufferPool<java.nio.ByteBuffer>(allocate = { java.nio.ByteBuffer.allocateDirect(it) }, sizeOf = { it.capacity() })
        val a = pool.take(16)
        assertTrue(a.isDirect)
        pool.give(a)
        assertTrue(pool.take(16) === a)
        pool.give(a)
        val b = pool.take(32)
        assertEquals(32, b.capacity())
        assertFalse(b === a)
        assertFalse(pool.take(16) === a)
    }

    @Test
    fun `a given jpeg output comes back empty`() {
        val pool = JpegOutputPool()
        val a = pool.take()
        a.write(ByteArray(10))
        pool.give(a)
        val b = pool.take()
        assertTrue(b === a)
        assertEquals(0, b.size())
    }

    @Test
    fun `a jpeg output keeps at most the limit`() {
        val pool = JpegOutputPool(max = 2)
        val outs = List(3) { pool.take() }
        outs.forEach { pool.give(it) }
        val taken = List(3) { pool.take() }
        assertEquals(2, taken.count { t -> outs.any { it === t } })
    }

    @Test
    fun `a jpeg output lends the bytes written to it`() {
        val out = JpegOutput(4)
        val data = ByteArray(10) { it.toByte() }
        out.write(data)
        assertEquals(10, out.size())
        assertArrayEquals(data, out.bytes.copyOf(out.size()))
    }

    private val settings = CameraSettings("0", 90, 1280, 720, 1f)

    @Test
    fun `a new camera or size reopens the camera`() {
        assertEquals(SettingsChange.REOPEN, CameraSettings.change(settings, settings.copy(cameraId = "1")))
        assertEquals(SettingsChange.REOPEN, CameraSettings.change(settings, settings.copy(width = 1920, height = 1080)))
        assertEquals(SettingsChange.REOPEN, CameraSettings.change(settings, settings.copy(height = 960)))
    }

    @Test
    fun `auto to a pinned camera and back reopens the camera`() {
        val auto = settings.copy(cameraId = null)
        assertEquals(SettingsChange.REOPEN, CameraSettings.change(auto, settings))
        assertEquals(SettingsChange.REOPEN, CameraSettings.change(settings, auto))
    }

    @Test
    fun `a zoom step alone is applied in place`() {
        assertEquals(SettingsChange.ZOOM, CameraSettings.change(settings, settings.copy(zoom = 2f)))
    }

    @Test
    fun `a rotation alone, or no change, needs nothing`() {
        assertEquals(SettingsChange.NONE, CameraSettings.change(settings, settings.copy(rotation = 270)))
        assertEquals(SettingsChange.NONE, CameraSettings.change(settings, settings.copy()))
    }

    @Test
    fun `a new camera together with a zoom step reopens the camera`() {
        assertEquals(SettingsChange.REOPEN, CameraSettings.change(settings, settings.copy(cameraId = "1", zoom = 2f)))
    }

    @Test
    fun `a once value is made on the first get and kept`() {
        var made = 0
        val once = OnceOrNull { made++; Any() }
        val first = once.get()
        assertNotNull(first)
        assertTrue(first === once.get())
        assertEquals(1, made)
    }

    @Test
    fun `threads racing for a once value get the same object and make it once`() {
        val made = AtomicInteger()
        val once = OnceOrNull { made.incrementAndGet(); Thread.sleep(50); Any() }
        val start = CountDownLatch(1)
        val results = Array<Any?>(8) { null }
        val threads = List(8) { i ->
            Thread { start.await(); results[i] = once.get() }.also { it.start() }
        }
        start.countDown()
        threads.forEach { it.join() }
        assertEquals(1, made.get())
        assertTrue(results.all { it === results[0] && it != null })
    }

    @Test
    fun `a once value whose make throws stays null and is not made again`() {
        var made = 0
        val once = OnceOrNull<Any> { made++; throw UnsatisfiedLinkError("no library") }
        assertNull(once.get())
        assertNull(once.get())
        assertEquals(1, made)
    }

    @Test
    fun `peek does not make the value`() {
        var made = 0
        val once = OnceOrNull { made++; Any() }
        assertNull(once.peek())
        assertEquals(0, made)
        val value = once.get()
        assertTrue(value === once.peek())
    }

    private val now = 1_000_000L

    @Test
    fun `a client or a webrtc peer is a viewer`() {
        assertTrue(CameraDemand.isWanted(clients = true, webRtcStreaming = false, torchOn = false) { false })
        assertTrue(CameraDemand.isWanted(clients = false, webRtcStreaming = true, torchOn = false) { false })
        assertFalse(CameraDemand.isWanted(clients = false, webRtcStreaming = false, torchOn = false) { true })
    }

    @Test
    fun `the torch is a viewer only on a camera with a flash`() {
        assertTrue(CameraDemand.isWanted(clients = false, webRtcStreaming = false, torchOn = true) { true })
        assertFalse(CameraDemand.isWanted(clients = false, webRtcStreaming = false, torchOn = true) { false })
    }

    @Test
    fun `the flash is not looked up when another viewer or no torch decides`() {
        var asked = 0
        CameraDemand.isWanted(clients = true, webRtcStreaming = false, torchOn = true) { asked++; true }
        CameraDemand.isWanted(clients = false, webRtcStreaming = false, torchOn = false) { asked++; true }
        assertEquals(0, asked)
    }

    @Test
    fun `a failed camera is opened again at once the first time`() {
        assertEquals(0L, CameraDemand.retryDelayMs(0))
    }

    @Test
    fun `later tries wait 5 s, doubling`() {
        assertEquals(listOf(5_000L, 10_000L, 20_000L, 40_000L), (1..4).map { CameraDemand.retryDelayMs(it) })
    }

    @Test
    fun `the wait stops growing at 60 s`() {
        assertEquals(CameraDemand.RETRY_MAX_WAIT_MS, CameraDemand.retryDelayMs(5))
        assertEquals(CameraDemand.RETRY_MAX_WAIT_MS, CameraDemand.retryDelayMs(1_000))
    }

    @Test
    fun `a snapshot waits for a cold open and its exposure before it times out`() {
        assertTrue(CameraDemand.SNAPSHOT_TIMEOUT_MS > CameraDemand.EXPOSURE_WAIT_MAX_MS + 1_000)
    }

    @Test
    fun `with no snapshot the camera closes after the stream grace`() {
        assertEquals(10_000L, CameraDemand.closeDelayMs(now, null))
    }

    @Test
    fun `a recent snapshot keeps the camera open for the rest of its grace`() {
        assertEquals(55_000L, CameraDemand.closeDelayMs(now, now - 5_000))
    }

    @Test
    fun `an old snapshot no longer holds the camera past the stream grace`() {
        assertEquals(10_000L, CameraDemand.closeDelayMs(now, now - 55_000))
        assertEquals(10_000L, CameraDemand.closeDelayMs(now, now - 70_000))
    }

    @Test
    fun `a snapshot in the future holds the camera for at most the snapshot grace`() {
        assertEquals(60_000L, CameraDemand.closeDelayMs(now, now + 30_000))
    }

    @Test
    fun `a camera that does not report its exposure state is not waited for`() {
        assertTrue(CameraDemand.exposureSettled(null, 0))
    }

    @Test
    fun `a converged, flash-required or locked exposure is settled at once`() {
        assertTrue(CameraDemand.exposureSettled(CaptureResult.CONTROL_AE_STATE_CONVERGED, 0))
        assertTrue(CameraDemand.exposureSettled(CaptureResult.CONTROL_AE_STATE_FLASH_REQUIRED, 0))
        assertTrue(CameraDemand.exposureSettled(CaptureResult.CONTROL_AE_STATE_LOCKED, 0))
    }

    @Test
    fun `a searching exposure is waited for up to two seconds`() {
        for (state in listOf(
            CaptureResult.CONTROL_AE_STATE_SEARCHING,
            CaptureResult.CONTROL_AE_STATE_PRECAPTURE,
            CaptureResult.CONTROL_AE_STATE_INACTIVE
        )) {
            assertFalse(CameraDemand.exposureSettled(state, 0))
            assertFalse(CameraDemand.exposureSettled(state, 1_999))
            assertTrue(CameraDemand.exposureSettled(state, 2_000))
        }
    }
}
