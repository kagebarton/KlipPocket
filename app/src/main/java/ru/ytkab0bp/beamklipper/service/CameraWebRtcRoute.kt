package ru.ytkab0bp.beamklipper.service

import android.util.Log
import kotlinx.coroutines.runBlocking
import org.webrtc.IceCandidate
import ru.ytkab0bp.beamklipper.utils.CameraHttp
import ru.ytkab0bp.beamklipper.utils.WebRtcSignal
import java.io.DataInputStream
import java.io.IOException
import java.net.Socket

private const val TAG = "beam_camera"
private const val MAX_BODY_BYTES = 64 * 1024

// Answers one /webrtc request (the signaling in WebRtcSignal) on the request's
// own thread, which may block for the seconds a WebRTC setup takes. [webRtc] is
// null when WebRTC is not available, which makes the route a 404. The caller
// closes the socket. The request line has been read; the headers and body are
// still in the socket.
internal fun answerWebRtc(sock: Socket, requestLine: String, webRtc: WebRTCManager?) {
    val out = sock.getOutputStream()
    val reply = try {
        signalingAnswer(sock, requestLine, webRtc)
    } catch (e: Throwable) {
        // A native failure or a broken socket must not escape the pool thread:
        // an uncaught throwable would kill the whole :camera process.
        Log.w(TAG, "WebRTC signaling failed: $e")
        CameraHttp.statusResponse(500)
    }
    try {
        out.write(reply)
        out.flush()
    } catch (e: IOException) {
        Log.w(TAG, "WebRTC reply not sent: $e")
    }
}

private fun signalingAnswer(sock: Socket, requestLine: String, webRtc: WebRTCManager?): ByteArray {
    val input = sock.getInputStream()
    // Always read the headers: closing a socket with request bytes unread
    // resets the connection, and the browser may then never see the answer.
    val headers = CameraHttp.readHeaders(input) ?: return CameraHttp.statusResponse(400)
    if (webRtc == null) return CameraHttp.statusResponse(404)
    when (CameraHttp.requestMethod(requestLine)) {
        "OPTIONS" -> return CameraHttp.preflightResponse()
        "POST" -> {}
        else -> return CameraHttp.statusResponse(405)
    }
    val length = headers["content-length"]?.toIntOrNull() ?: return CameraHttp.statusResponse(411)
    if (length > MAX_BODY_BYTES) return CameraHttp.statusResponse(413)
    if (length < 0) return CameraHttp.statusResponse(400)
    val body = ByteArray(length)
    try {
        DataInputStream(input).readFully(body)
    } catch (e: IOException) {
        return CameraHttp.statusResponse(400)
    }
    return when (val message = WebRtcSignal.parse(String(body, Charsets.UTF_8))) {
        null -> CameraHttp.statusResponse(400)
        WebRtcSignal.Message.Request -> {
            val (id, sdp) = runBlocking { webRtc.createOffer() }
            if (id.isEmpty()) CameraHttp.statusResponse(500) else CameraHttp.jsonResponse(WebRtcSignal.offerReply(id, sdp))
        }
        is WebRtcSignal.Message.Offer -> {
            val (id, sdp) = runBlocking { webRtc.answerOffer(message.sdp) }
            if (id.isEmpty()) CameraHttp.statusResponse(500) else CameraHttp.jsonResponse(WebRtcSignal.answerReply(id, sdp))
        }
        is WebRtcSignal.Message.Answer ->
            if (runBlocking { webRtc.processAnswer(message.id, message.sdp) }) {
                CameraHttp.jsonResponse(WebRtcSignal.EMPTY_REPLY)
            } else {
                CameraHttp.statusResponse(500)
            }
        is WebRtcSignal.Message.Candidates -> {
            // One that arrives before the answer is applied fails in libwebrtc.
            // That is harmless: the browser's checks against our host
            // candidates find it as peer-reflexive. Not buffered.
            for (c in message.candidates) webRtc.addIceCandidate(message.id, IceCandidate(c.sdpMid, c.sdpMLineIndex, c.candidate))
            CameraHttp.jsonResponse(WebRtcSignal.EMPTY_REPLY)
        }
    }
}
