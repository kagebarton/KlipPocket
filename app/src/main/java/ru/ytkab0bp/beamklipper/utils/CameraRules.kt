package ru.ytkab0bp.beamklipper.utils

import android.hardware.camera2.CaptureResult
import java.io.InputStream
import kotlin.math.sqrt

// Camera choices and math, free of Camera2 types so they can be unit-tested.
object CameraRules {
    // The camera the server really opens: a pinned id if it still exists;
    // with none pinned, a USB (external) webcam if one is plugged in, else the
    // first camera. A pinned id that vanished falls back to the first one.
    fun resolveId(ids: List<String>, pinned: String?, isExternal: (String) -> Boolean): String? {
        if (ids.isEmpty()) return null
        if (pinned != null && ids.contains(pinned)) return pinned
        if (pinned == null) {
            ids.firstOrNull { isExternal(it) }?.let { return it }
        }
        return ids[0]
    }

    // Next zoom step in the list the current camera offers (wraps around).
    fun nextZoom(current: Float, options: List<Float>): Float {
        if (options.size <= 1) return current
        val snapped = CameraZoom.clamp(current, options)
        return options[(options.indexOf(snapped) + 1) % options.size]
    }

    // 43.27mm is the diagonal of a 36x24mm full-frame sensor: the standard
    // "35mm equivalent" reference. Returns null without usable sensor data.
    fun equivalentFocalLength35mm(focalMm: Float, sensorWidthMm: Float, sensorHeightMm: Float): Int? {
        val diagonal = sqrt(sensorWidthMm * sensorWidthMm + sensorHeightMm * sensorHeightMm)
        if (diagonal <= 0f) return null
        return Math.round(focalMm * (43.27f / diagonal))
    }
}

// What a change of camera settings asks of the running camera.
enum class SettingsChange { NONE, ZOOM, REOPEN }

// The four settings the camera server follows, as one value that can travel
// from the app to the ":camera" process. [cameraId] null means "auto".
data class CameraSettings(
    val cameraId: String?,
    val rotation: Int,
    val width: Int,
    val height: Int,
    val zoom: Float
) {
    companion object {
        // A new camera or size needs the camera opened again; a zoom step only
        // a new request; the rotation is read for every frame, so it needs
        // nothing beyond the new value.
        fun change(old: CameraSettings, new: CameraSettings): SettingsChange = when {
            old.cameraId != new.cameraId || old.width != new.width || old.height != new.height -> SettingsChange.REOPEN
            old.zoom != new.zoom -> SettingsChange.ZOOM
            else -> SettingsChange.NONE
        }
    }
}

// Where a tap on the live preview lands on the sensor, for tap-to-focus.
object FocusRegion {
    // Side of the metering square, as a fraction of the active array's short side.
    const val REGION_FRACTION = 0.12f

    data class Box(val left: Int, val top: Int, val side: Int)

    // (nx, ny) is a point in 0..1 over the frame as served (already rotated
    // clockwise by [rotation] and zoomed); the result is in sensor
    // active-array coordinates.
    fun compute(
        activeLeft: Int, activeTop: Int, activeRight: Int, activeBottom: Int,
        zoom: Float, rotation: Int, nx: Float, ny: Float
    ): Box {
        val width = activeRight - activeLeft
        val height = activeBottom - activeTop
        // Undo the clockwise rotation applied to the served frame.
        val (sx, sy) = when (rotation) {
            90 -> ny to 1f - nx
            180 -> 1f - nx to 1f - ny
            270 -> 1f - ny to nx
            else -> nx to ny
        }
        // The visible area is the centred crop that zoom leaves.
        val z = zoom.coerceAtLeast(1f)
        val viewW = width / z
        val viewH = height / z
        val cx = activeLeft + (width - viewW) / 2f + sx.coerceIn(0f, 1f) * viewW
        val cy = activeTop + (height - viewH) / 2f + sy.coerceIn(0f, 1f) * viewH
        val side = (minOf(width, height) * REGION_FRACTION).toInt().coerceAtLeast(8)
        val left = (cx - side / 2f).toInt().coerceIn(activeLeft, activeRight - side)
        val top = (cy - side / 2f).toInt().coerceIn(activeTop, activeBottom - side)
        return Box(left, top, side)
    }
}

// Shrinks JPEG frames when viewers' connections cannot keep up and restores
// quality when they recover. Fed the time each frame write took.
//
// A per-call streak does not work on real hardware: the OS socket send buffer
// absorbs a burst almost instantly even while the client is starved, so write
// times come back bimodal (near 0ms, then one very long one). An EWMA over
// all samples still converges to the true sustained rate.
class JpegQualityController(
    private val base: Int = 75,
    private val min: Int = 35,
    // ~25fps-equivalent slack over the 33ms a true 30fps frame allows.
    private val frameBudgetMs: Long = 40L
) {
    var quality: Int = base
        private set

    private var ewmaMs = frameBudgetMs.toDouble()
    private var framesSinceAdjust = 0

    // A fresh camera session starts at the base quality again.
    @Synchronized
    fun reset() {
        quality = base
        ewmaMs = frameBudgetMs.toDouble()
        framesSinceAdjust = 0
    }

    // Returns the quality to use for the next frame.
    @Synchronized
    fun onWriteTiming(elapsedMs: Long): Int {
        ewmaMs = ewmaMs * 0.8 + elapsedMs * 0.2
        framesSinceAdjust++
        // Let a handful of samples fold into the average before acting on
        // it, so one adjustment does not immediately chase the next.
        if (framesSinceAdjust < 5) return quality
        if (ewmaMs > frameBudgetMs * 1.5 && quality > min) {
            quality = (quality - 10).coerceAtLeast(min)
            framesSinceAdjust = 0
        } else if (ewmaMs < frameBudgetMs * 0.5 && quality < base) {
            quality = (quality + 5).coerceAtMost(base)
            framesSinceAdjust = 0
        }
        return quality
    }
}

// A small pool of frame-sized buffers (arrays, or direct ByteBuffers), so a frame costs
// no allocation at 30 fps. Buffers come back from several threads, libwebrtc's among
// them, sometimes after the call that took them has returned.
class FrameBufferPool<T : Any>(
    private val max: Int = 3,
    private val allocate: (Int) -> T,
    private val sizeOf: (T) -> Int
) {
    private val free = ArrayDeque<T>()

    // A pooled buffer of exactly [size] bytes, else a new one. Buffers of any other
    // size are left over from another resolution and are dropped.
    @Synchronized
    fun take(size: Int): T {
        free.removeAll { sizeOf(it) != size }
        return if (free.isEmpty()) allocate(size) else free.removeLast()
    }

    // Keeps at most [max] buffers; the rest are left to the garbage collector.
    @Synchronized
    fun give(buffer: T) {
        if (free.size < max) free.addLast(buffer)
    }
}

// A JPEG's output stream that lends out its backing array, so a frame is not
// copied again to be sent. The frame is the first size() bytes of [bytes].
class JpegOutput(initial: Int) : java.io.ByteArrayOutputStream(initial) {
    val bytes: ByteArray get() = buf
}

// A few JPEG outputs to reuse, so a frame costs no new array (it grew from 256 KB
// to the frame's size every time). Outputs come back from several threads, the
// viewers' among them, sometimes after the call that took them has returned.
class JpegOutputPool(private val max: Int = 2) {
    private val free = ArrayDeque<JpegOutput>()

    // An empty pooled output, else a new one.
    @Synchronized
    fun take(): JpegOutput {
        val out = if (free.isEmpty()) JpegOutput(INITIAL_BYTES) else free.removeLast()
        out.reset()
        return out
    }

    // Keeps at most [max] outputs; the rest are left to the garbage collector.
    @Synchronized
    fun give(out: JpegOutput) {
        if (free.size < max) free.addLast(out)
    }

    private companion object {
        const val INITIAL_BYTES = 256 * 1024
    }
}

// How long the camera stays open after the last viewer leaves. A stream viewer
// that reconnects soon, or the next page load, finds it still open; periodic
// snapshots (timelapse, Obico, OctoEverywhere) keep it open between them, so
// each one does not pay for a cold open.
object CameraDemand {
    const val STREAM_GRACE_MS = 10_000L
    const val SNAPSHOT_GRACE_MS = 60_000L

    // Whether someone watches: a stream or snapshot client, a WebRTC peer, or the
    // torch on. The torch counts only on a camera with a flash: the pref can be
    // set for one without (a macro, or the app while the server is down), and
    // would keep the camera open with nothing lit. [hasFlash] is asked only then.
    fun isWanted(clients: Boolean, webRtcStreaming: Boolean, torchOn: Boolean, hasFlash: () -> Boolean): Boolean =
        clients || webRtcStreaming || (torchOn && hasFlash())

    // [lastSnapshotAt] is on the same clock as [now]; null when there was none.
    // A snapshot "in the future" (clock quirk) counts as just taken.
    fun closeDelayMs(now: Long, lastSnapshotAt: Long?): Long {
        if (lastSnapshotAt == null) return STREAM_GRACE_MS
        val snapshotLeft = (lastSnapshotAt + SNAPSHOT_GRACE_MS - now).coerceAtMost(SNAPSHOT_GRACE_MS)
        return maxOf(STREAM_GRACE_MS, snapshotLeft)
    }

    // A camera that failed (refused, lost, or in error) while someone watches is
    // opened again at once, then after 5 s, the wait doubling up to 60 s. Once it
    // has run for RETRY_RESET_MS, the next failure starts over at once.
    const val RETRY_FIRST_WAIT_MS = 5_000L
    const val RETRY_MAX_WAIT_MS = 60_000L
    const val RETRY_RESET_MS = 10_000L

    // [failuresBefore] counts the failures before this one since the last reset.
    fun retryDelayMs(failuresBefore: Int): Long =
        if (failuresBefore <= 0) 0L
        else minOf(RETRY_MAX_WAIT_MS, RETRY_FIRST_WAIT_MS shl (failuresBefore - 1).coerceAtMost(4))

    // A snapshot that gets no frame within this long is answered 503 instead of
    // waiting for good. A cold open with its exposure wait takes under 3 s.
    const val SNAPSHOT_TIMEOUT_MS = 10_000L

    // A snapshot of a camera that has just opened would be dark: auto-exposure
    // takes a few seconds to converge, and the first frames show the sensor's
    // starting guess. A snapshot waits until the camera reports a settled
    // exposure, or this long after the session started, whichever is first.
    const val EXPOSURE_WAIT_MAX_MS = 2000L

    // [aeState] is CONTROL_AE_STATE of a capture result; null when the camera does
    // not report it (some USB webcams), which cannot be waited for.
    fun exposureSettled(aeState: Int?, msSinceConfigured: Long): Boolean = when (aeState) {
        null,
        CaptureResult.CONTROL_AE_STATE_CONVERGED,
        CaptureResult.CONTROL_AE_STATE_FLASH_REQUIRED,
        CaptureResult.CONTROL_AE_STATE_LOCKED -> true
        else -> msSinceConfigured >= EXPOSURE_WAIT_MAX_MS
    }
}

// A value made on first use and kept. A create that throws (such as an
// UnsatisfiedLinkError from a native library) leaves it null for good, and is
// not tried again.
class OnceOrNull<T : Any>(private val create: () -> T) {
    @Volatile private var value: T? = null
    private var tried = false

    // The value, made by the first caller; the others wait for it.
    @Synchronized
    fun get(): T? {
        if (!tried) {
            tried = true
            value = try { create() } catch (_: Throwable) { null }
        }
        return value
    }

    // The value if it was made, else null. Never makes it, and never waits for
    // a make in progress: the per-frame check must not stall the camera thread.
    fun peek(): T? = value
}

// The HTTP the camera server speaks: an MJPEG stream, single snapshots and the
// WebRTC signaling.
object CameraHttp {
    private val PATH = Regex("GET ([^\\r\\n]+) HTTP/1\\.[0-1]")
    private val REQUEST = Regex("([A-Z]+) ([^\\r\\n ]+) HTTP/1\\.[0-1]")
    private const val CORS = "Access-Control-Allow-Origin: *\r\n"

    // Fluidd/Mainsail's webcam viewer runs on another origin (their own
    // port), so CORS headers are required.
    const val STREAM_HEADERS = "HTTP/1.0 200 OK\r\nConnection: close\r\nMax-Age: 0\r\nExpires: 0\r\nCache-Control: no-cache, private\r\nPragma: no-cache\r\n" +
        CORS + "Content-Type: multipart/x-mixed-replace; boundary=camera-frame\r\n\r\n"

    // A snapshot is a single raw JPEG, so its Content-Type must not claim
    // multipart: Fluidd validates the snapshot URL with it.
    fun snapshotHeaders(size: Int): String =
        "HTTP/1.0 200 OK\r\nConnection: close\r\nCache-Control: no-cache, private\r\nPragma: no-cache\r\n" +
            CORS + "Content-Type: image/jpeg\r\nContent-Length: $size\r\n\r\n"

    fun framePartHeader(size: Int): String =
        "--camera-frame\r\nContent-Type: image/jpeg\r\nContent-Length: $size\r\n\r\n"

    const val MAX_LINE = 2048

    // One line of the request, read a byte at a time so nothing past it is
    // consumed: the headers and body stay in the socket for whoever handles
    // the request. Bytes map to chars one to one. Null for end of stream
    // before any byte, or a line longer than [MAX_LINE]; a stalled or broken
    // socket throws its IOException.
    fun readLine(input: InputStream): String? {
        val sb = StringBuilder()
        while (true) {
            val c = input.read()
            if (c < 0) return if (sb.isEmpty()) null else sb.toString().trimEnd('\r')
            if (c == '\n'.code) return sb.toString().trimEnd('\r')
            if (sb.length >= MAX_LINE) return null
            sb.append(c.toChar())
        }
    }

    const val MAX_HEADERS = 8 * 1024

    // The headers after the request line, names lower-cased, read up to the
    // blank line and no further, so the body stays in the socket. Null when
    // they run past [MAX_HEADERS] or a line past [MAX_LINE], or the stream ends
    // before the blank line.
    fun readHeaders(input: InputStream): Map<String, String>? {
        val headers = HashMap<String, String>()
        var total = 0
        while (true) {
            val line = readLine(input) ?: return null
            if (line.isEmpty()) return headers
            total += line.length + 2
            if (total > MAX_HEADERS) return null
            val colon = line.indexOf(':')
            if (colon > 0) headers[line.substring(0, colon).trim().lowercase()] = line.substring(colon + 1).trim()
        }
    }

    // The method of a request line, e.g. "POST"; null if it is not one.
    fun requestMethod(requestLine: String?): String? {
        if (requestLine == null) return null
        return REQUEST.find(requestLine)?.groupValues?.get(1)
    }

    // A request for the WebRTC signaling, whatever its method, so that a stray
    // GET can be answered with a 405 instead of getting the MJPEG stream.
    fun isWebRtcRequest(requestLine: String?): Boolean {
        val target = REQUEST.find(requestLine ?: return false)?.groupValues?.get(2) ?: return false
        return target.substringBefore('?') == "/webrtc"
    }

    // One frame is requested by "GET /snapshot ..." or by the webcam-style
    // "GET /webcam/?action=snapshot"; anything else ("/", "/webcam/?action=stream",
    // ...) gets the stream. A request with no line at all is closed before it
    // gets here.
    fun isSnapshotRequest(requestLine: String?): Boolean {
        if (requestLine == null) return false
        val target = PATH.find(requestLine)?.groupValues?.get(1) ?: return false
        if (target.startsWith("/snapshot")) return true
        if (!target.startsWith("/webcam")) return false
        val query = target.substringAfter('?', "")
        return query.split('&').any { it == "action=snapshot" }
    }

    // A "/torch" request: the phone's flash as a switch Moonraker's http power
    // device can drive (and so Fluidd/Mainsail). null for any other request.
    enum class TorchAction { ON, OFF, TOGGLE, STATUS }

    fun torchAction(requestLine: String?): TorchAction? {
        if (requestLine == null) return null
        val target = PATH.find(requestLine)?.groupValues?.get(1) ?: return null
        return when (target.substringBefore('?')) {
            "/torch", "/torch/status" -> TorchAction.STATUS
            "/torch/on" -> TorchAction.ON
            "/torch/off" -> TorchAction.OFF
            "/torch/toggle" -> TorchAction.TOGGLE
            else -> null
        }
    }

    // The state the flash ends up in after [action].
    fun nextTorchState(action: TorchAction, current: Boolean): Boolean = when (action) {
        TorchAction.ON -> true
        TorchAction.OFF -> false
        TorchAction.TOGGLE -> !current
        TorchAction.STATUS -> current
    }

    // Reads {"state":"on"|"off",...}; null when it is not such an answer.
    fun parseTorchState(json: String?): Boolean? {
        val state = Regex("\"state\"\\s*:\\s*\"(on|off)\"").find(json ?: return null)?.groupValues?.get(1) ?: return null
        return state == "on"
    }

    // Complete HTTP answer with a small JSON body: {"state":"on"|"off","supported":bool}.
    fun torchResponse(code: Int, state: Boolean, supported: Boolean): String {
        val reason = when (code) { 200 -> "OK"; 403 -> "Forbidden"; 409 -> "Conflict"; else -> "Error" }
        val body = "{\"state\":\"${if (state) "on" else "off"}\",\"supported\":$supported}"
        return "HTTP/1.0 $code $reason\r\nConnection: close\r\nCache-Control: no-cache, private\r\n" +
            CORS + "Content-Type: application/json\r\nContent-Length: ${body.length}\r\n\r\n" + body
    }

    private fun reason(code: Int) = when (code) {
        200 -> "OK"
        204 -> "No Content"
        400 -> "Bad Request"
        404 -> "Not Found"
        405 -> "Method Not Allowed"
        411 -> "Length Required"
        413 -> "Payload Too Large"
        503 -> "Service Unavailable"
        else -> "Internal Server Error"
    }

    // A complete answer. The CORS header is on every one, errors included:
    // without it a browser cannot read the status (Mainsail's STUN fallback
    // depends on reading a 500). Content-Length counts bytes, not characters.
    private fun answer(code: Int, contentType: String?, extraHeaders: String, body: String): ByteArray {
        val bytes = body.toByteArray(Charsets.UTF_8)
        val type = if (contentType == null) "" else "Content-Type: $contentType\r\n"
        val head = "HTTP/1.0 $code ${reason(code)}\r\nConnection: close\r\nCache-Control: no-cache, private\r\n" +
            CORS + extraHeaders + type + "Content-Length: ${bytes.size}\r\n\r\n"
        return head.toByteArray(Charsets.ISO_8859_1) + bytes
    }

    fun jsonResponse(body: String): ByteArray = answer(200, "application/json", "", body)

    // A plain-text answer: an error, with the reason as its text.
    fun statusResponse(code: Int): ByteArray = answer(code, "text/plain", "", reason(code))

    // The answer to a browser's CORS preflight for the signaling POSTs.
    fun preflightResponse(): ByteArray =
        answer(204, null, "Access-Control-Allow-Methods: POST, OPTIONS\r\nAccess-Control-Allow-Headers: *\r\n", "")
}
