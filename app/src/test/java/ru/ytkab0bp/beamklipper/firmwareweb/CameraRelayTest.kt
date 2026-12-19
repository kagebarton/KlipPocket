package ru.ytkab0bp.beamklipper.firmwareweb

import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Test
import ru.ytkab0bp.beamklipper.utils.CameraHttp
import java.io.DataInputStream
import java.net.ServerSocket
import kotlin.concurrent.thread

/** The dashboard's relay to the camera server, against a stand-in for it on a local port. */
class CameraRelayTest {
    private val servers = ArrayList<ServerSocket>()

    private class Seen(@Volatile var requestLine: String? = null, @Volatile var headers: Map<String, String>? = null, @Volatile var body: ByteArray? = null)

    // Answers the first connection with [reply] (read after the request), or with nothing for [silent], and remembers what it was sent.
    private fun camera(reply: ByteArray, silent: Boolean = false): Pair<Int, Seen> {
        val server = ServerSocket(0).also { servers += it }
        val seen = Seen()
        thread(isDaemon = true) {
            try {
                server.accept().use { sock ->
                    val input = sock.getInputStream()
                    seen.requestLine = CameraHttp.readLine(input)
                    val headers = CameraHttp.readHeaders(input)
                    seen.headers = headers
                    val body = ByteArray(headers?.get("content-length")?.toIntOrNull() ?: 0)
                    DataInputStream(input).readFully(body)
                    seen.body = body
                    if (silent) Thread.sleep(2000) else sock.getOutputStream().apply { write(reply); flush() }
                }
            } catch (_: Exception) {
            }
        }
        return server.localPort to seen
    }

    @After fun close() { servers.forEach { it.close() } }

    @Test fun thePostGoesToWebrtcWithTheBodyByteForByte() {
        val (port, seen) = camera(CameraHttp.jsonResponse("{}"))
        val body = "{\"type\":\"request\",\"name\":\"caf\u00e9\"}"
        assertNotNull(relayWebRtcSignal(port, body))
        assertEquals("POST /webrtc HTTP/1.0", seen.requestLine)
        assertEquals("application/json", seen.headers!!["content-type"])
        assertEquals(body.toByteArray(Charsets.UTF_8).size.toString(), seen.headers!!["content-length"])
        assertEquals(body, String(seen.body!!, Charsets.UTF_8))
    }

    @Test fun theAnswerComesBackWithItsStatusTypeAndBody() {
        val answer = "{\"type\":\"offer\",\"sdp\":\"v=0\\r\\n\",\"id\":\"p1\",\"iceServers\":[]}"
        val (port, _) = camera(CameraHttp.jsonResponse(answer))
        assertEquals(CameraReply(200, "application/json", answer), relayWebRtcSignal(port, "{}"))
        val (port404, _) = camera(CameraHttp.statusResponse(404))
        assertEquals(CameraReply(404, "text/plain", "Not Found"), relayWebRtcSignal(port404, "{}"))
        val (port500, _) = camera(CameraHttp.statusResponse(500))
        assertEquals(500, relayWebRtcSignal(port500, "{}")!!.status)
    }

    @Test fun anAnswerWithoutALengthIsReadToTheEnd() {
        val (port, _) = camera("HTTP/1.0 200 OK\r\nContent-Type: application/json\r\n\r\n{\"a\":1}".toByteArray())
        assertEquals(CameraReply(200, "application/json", "{\"a\":1}"), relayWebRtcSignal(port, "{}"))
    }

    @Test fun nothingIsReturnedWhenTheCameraServerCannotAnswer() {
        val closed = ServerSocket(0).use { it.localPort }
        assertNull("nobody listens", relayWebRtcSignal(closed, "{}"))
        val (silent, _) = camera(ByteArray(0), silent = true)
        assertNull("no answer in time", relayWebRtcSignal(silent, "{}", readMs = 200))
        val (junk, _) = camera("not http at all\r\n\r\n".toByteArray())
        assertNull("not HTTP", relayWebRtcSignal(junk, "{}"))
        val (cut, _) = camera("HTTP/1.0 200 OK\r\nContent-Length: 50\r\n\r\nabc".toByteArray())
        assertNull("cut off before the length it promised", relayWebRtcSignal(cut, "{}"))
        val (huge, _) = camera("HTTP/1.0 200 OK\r\nContent-Length: 10000000\r\n\r\n".toByteArray())
        assertNull("a body over the cap", relayWebRtcSignal(huge, "{}"))
    }
}
