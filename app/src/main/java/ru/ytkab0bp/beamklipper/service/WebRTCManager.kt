// Ported from octo4a (github.com/kagebarton/octo4a, WebRTCManager.kt; base by yulonger, AGPL-3.0).
package ru.ytkab0bp.beamklipper.service

import android.content.Context
import android.net.wifi.WifiManager
import android.util.Log
import ru.ytkab0bp.beamklipper.utils.LingeringHold
import ru.ytkab0bp.beamklipper.utils.WebRtcSignal
import org.webrtc.*
import java.nio.ByteBuffer
import java.util.UUID
import java.util.concurrent.Callable
import java.util.concurrent.ExecutionException
import java.util.concurrent.Executors
import java.util.concurrent.RejectedExecutionException
import java.util.concurrent.ScheduledFuture
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.coroutines.resume
import kotlin.coroutines.suspendCoroutine

// Threading: the factory, the track and every PeerConnection are only used on peerEvents, where
// peers are looked up by id, so a disposed peer is never touched again. libwebrtc callbacks only
// post to peerEvents: a peer can't be disposed inside its own callback, and anything a callback
// throws aborts the process.
class WebRTCManager(private val context: Context) {
    companion object {
        private const val TAG = "WebRTCManager"
        // Browsers only expose a track in ontrack's streams if it was added with a stream id
        private const val STREAM_ID = "klippocket"
        // ICE reports DISCONNECTED on brief network drops and often recovers by itself
        private const val DISCONNECT_GRACE_SECONDS = 15L
        // Setup only gathers host candidates, which takes well under a second
        private const val SETUP_TIMEOUT_SECONDS = 10L
        // ICE can wait forever on a client that never answers our offer, or whose candidates
        // can't be reached
        private const val CONNECT_TIMEOUT_SECONDS = 30L
        // Each peer runs its own encoder
        private const val MAX_PEERS = 3
        // What the encoder sends once the browser's bandwidth estimate allows it. The hardware
        // encoder is CBR, so it fills this whole ceiling whatever the scene; a lower one saves
        // CPU in libwebrtc's send path for every viewer. MAINTAIN_RESOLUTION (keepResolution),
        // not this ceiling, keeps the picture size.
        private const val MAX_BITRATE_BPS = 3_000_000
        // Where each peer's bandwidth estimate starts, in place of libwebrtc's 300 kbit/s. The start-up
        // probe fails whenever the viewer's first feedback is late (Wi-Fi power save at either end:
        // about a third of starts with the camera already open), and the estimate then climbs only
        // about 8 % a second. Near the ceiling a failed probe costs little. Below about 0.5 Mbit/s the
        // phone's hardware encoder also sends only about half its target, and the estimate never rises
        // above 1.5x what was sent, so a session could stay at 0.2-0.35 Mbit/s for good.
        private const val START_BITRATE_BPS = 2_500_000
        // How long the Wi-Fi lock stays after the last peer closes, so a viewer that reloads finds
        // power save still off
        private const val WIFI_LOCK_GRACE_SECONDS = 30L
    }

    private class Peer(val pc: PeerConnection) {
        // Set once ICE connects, and kept during the disconnect grace period
        var connected = false
        var disconnectTimer: ScheduledFuture<*>? = null
    }

    private val peerEvents = Executors.newSingleThreadScheduledExecutor { Thread(it, "WebRTCPeerEvents") }
    private var factory: PeerConnectionFactory? = null
    // pushFrame runs on the camera thread, so release swaps the source out under frameLock
    private val frameLock = Any()
    private var videoSource: VideoSource? = null
    private var localVideoTrack: VideoTrack? = null
    // Oldest first, for eviction
    private val peers = LinkedHashMap<String, Peer>()
    @Volatile private var streaming = false
    // Whether a peer is connected, so frames are wanted
    val isStreaming: Boolean get() = streaming
    // Keeps Wi-Fi power save off while a viewer is connected (and a little after). Power save
    // delays the viewer's first feedback, which fails the start-up probe, so it must already be
    // off when video starts. The camera service's WIFI_MODE_FULL_LOW_LATENCY locks do nothing
    // with the screen off. Used only on peerEvents, like peers.
    private var wifiLock: WifiManager.WifiLock? = null
    private val wifiHold = LingeringHold(WIFI_LOCK_GRACE_SECONDS, ::acquireWifiLock, ::releaseWifiLock) { delay, block ->
        val future = schedule(delay, block)
        if (future == null) null else ({ future.cancel(false); Unit })
    }

    // Called on peerEvents when isStreaming flips, and when release ends it. It must not
    // block: the camera service uses it to open or close the camera.
    @Volatile var onStreamingChanged: (() -> Unit)? = null

    // Runs block on peerEvents after delaySeconds, or returns null once released. What block
    // throws is logged, as the executor would swallow it.
    private fun schedule(delaySeconds: Long, block: () -> Unit): ScheduledFuture<*>? = try {
        peerEvents.schedule(Runnable {
            try {
                block()
            } catch (e: Throwable) {
                Log.e(TAG, "WebRTC peer event failed", e)
            }
        }, delaySeconds, TimeUnit.SECONDS)
    } catch (e: RejectedExecutionException) {
        null
    }

    private fun post(block: () -> Unit) = schedule(0, block)

    private fun updateStreaming() {
        val now = peers.values.any { it.connected }
        if (now == streaming) return
        streaming = now
        onStreamingChanged?.invoke()
    }

    @Suppress("DEPRECATION")
    private fun acquireWifiLock() {
        try {
            val lock = wifiLock ?: (context.applicationContext.getSystemService(Context.WIFI_SERVICE) as WifiManager)
                .createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "BeamKlipper::WebRtcHiPerfLock")
                .apply { setReferenceCounted(false) }
            wifiLock = lock
            lock.acquire()
            Log.i(TAG, "Acquired the Wi-Fi high-performance lock")
        } catch (t: Throwable) {
            Log.e(TAG, "Failed to acquire the Wi-Fi high-performance lock", t)
        }
    }

    private fun releaseWifiLock() {
        try {
            if (wifiLock?.isHeld == true) {
                wifiLock?.release()
                Log.i(TAG, "Released the Wi-Fi high-performance lock")
            }
        } catch (t: Throwable) {
            Log.e(TAG, "Failed to release the Wi-Fi high-performance lock", t)
        }
    }

    // Lets the Wi-Fi lock go once no peer is left
    private fun releaseWifiLockIfIdle() {
        if (peers.isEmpty()) wifiHold.idle()
    }

    private fun closePeer(id: String, reason: String) {
        val peer = peers.remove(id) ?: return
        Log.i(TAG, "Closing WebRTC peer $id: $reason")
        peer.disconnectTimer?.cancel(false)
        // Closes it too
        peer.pc.dispose()
        updateStreaming()
        releaseWifiLockIfIdle()
    }

    // Makes room for a new peer by closing the oldest one that isn't streaming, else the oldest
    private fun evictIfFull() {
        if (peers.size < MAX_PEERS) return
        val idle = peers.entries.firstOrNull { !it.value.connected || it.value.disconnectTimer != null }
        closePeer((idle ?: peers.entries.first()).key, "too many peers")
    }

    // Loads libwebrtc and makes the factory, on peerEvents, and waits for it: a library
    // that fails to load (UnsatisfiedLinkError) throws here, to the caller, instead of
    // leaving a manager without a factory.
    fun init() {
        val done = try {
            peerEvents.submit(Callable { initOnPeerEvents() })
        } catch (e: RejectedExecutionException) {
            throw IllegalStateException("WebRTC manager already released", e)
        }
        try {
            done.get()
        } catch (e: ExecutionException) {
            // This manager is not used again: let its thread end.
            peerEvents.shutdown()
            throw e.cause ?: e
        }
    }

    private fun initOnPeerEvents() {
        // WebRTC registers its network monitor's receiver on this context. A service context
        // drops it when the service is destroyed, and release's unregister then aborts.
        PeerConnectionFactory.initialize(
            PeerConnectionFactory.InitializationOptions.builder(context.applicationContext)
                .createInitializationOptions()
        )

        // Frames arrive as NV21 arrays, not GL textures, so neither factory needs an EGL
        // context. Nothing is decoded, but codec negotiation still lists the decoders.
        val noEglContext: EglBase.Context? = null
        factory = PeerConnectionFactory.builder()
            .setVideoEncoderFactory(DefaultVideoEncoderFactory(
                noEglContext,  /* enableIntelVp8Encoder */ true,  /* enableH264HighProfile */ true))
            .setVideoDecoderFactory(DefaultVideoDecoderFactory(noEglContext))
            .createPeerConnectionFactory()

        val source = factory?.createVideoSource(false)
        localVideoTrack = factory?.createVideoTrack("100", source)
        synchronized(frameLock) { videoSource = source }
    }

    // Closes every peer and frees libwebrtc's objects. The manager can't be used afterwards.
    fun release() {
        post {
            for (peer in peers.values) {
                peer.disconnectTimer?.cancel(false)
                peer.pc.dispose()
            }
            peers.clear()
            wifiHold.close()
            val wasStreaming = streaming
            streaming = false
            if (wasStreaming) onStreamingChanged?.invoke()
            val source = synchronized(frameLock) { videoSource.also { videoSource = null } }
            localVideoTrack?.dispose()
            source?.dispose()
            factory?.dispose()
            localVideoTrack = null
            factory = null
        }
        // Tasks already queued or delayed still run, and find no peers
        peerEvents.shutdown()
    }

    // Sends a frame to the connected peers: [frame] is a direct buffer holding tight I420
    // (Y, U, V), which libwebrtc encodes as it is. release runs once libwebrtc is done with it,
    // which can be after pushFrame returns, and runs even when the frame can't be wrapped.
    fun pushFrame(frame: ByteBuffer, width: Int, height: Int, rotation: Int, release: () -> Unit = {}) {
        val ySize = width * height
        val chromaSize = ySize / 4
        val buffer = try {
            JavaI420Buffer.wrap(
                width, height,
                plane(frame, 0, ySize), width,
                plane(frame, ySize, chromaSize), width / 2,
                plane(frame, ySize + chromaSize, chromaSize), width / 2,
                Runnable { release() })
        } catch (e: Exception) {
            Log.w(TAG, "Could not wrap a frame", e)
            release()
            return
        }
        try {
            if (streaming) {
                synchronized(frameLock) {
                    videoSource?.capturerObserver?.onFrameCaptured(VideoFrame(buffer, rotation, System.nanoTime()))
                }
            }
        } catch (e: Exception) {
            Log.w(TAG, "Could not push a frame", e)
        } finally {
            buffer.release()
        }
    }

    // A view of [length] bytes of [frame] from [offset], sharing its memory; frame's own
    // position and limit stay as they are.
    private fun plane(frame: ByteBuffer, offset: Int, length: Int): ByteBuffer {
        val view = frame.duplicate()
        view.position(offset)
        view.limit(offset + length)
        return view.slice()
    }

    // Posts a peer's ICE events to peerEvents. onGatheringComplete runs once its local
    // description has all ICE candidates, so it can be returned in one response.
    private fun peerObserver(id: String, onGatheringComplete: () -> Unit) = object : PeerConnection.Observer {
        override fun onSignalingChange(p0: PeerConnection.SignalingState?) {}
        override fun onIceConnectionChange(state: PeerConnection.IceConnectionState?) {
            post { onIceConnectionState(id, state) }
        }
        override fun onIceConnectionReceivingChange(p0: Boolean) {}
        override fun onIceGatheringChange(state: PeerConnection.IceGatheringState?) {
            if (state == PeerConnection.IceGatheringState.COMPLETE) post(onGatheringComplete)
        }
        override fun onIceCandidate(p0: IceCandidate?) {}
        override fun onIceCandidatesRemoved(p0: Array<out IceCandidate>?) {}
        override fun onAddStream(p0: MediaStream?) {}
        override fun onRemoveStream(p0: MediaStream?) {}
        override fun onDataChannel(p0: DataChannel?) {}
        override fun onRenegotiationNeeded() {}
        override fun onAddTrack(p0: RtpReceiver?, p1: Array<out MediaStream>?) {}
    }

    // A DISCONNECTED peer gets time to recover before it's closed: ICE often recovers from a brief
    // Wi-Fi drop by itself, and Mainsail and Fluidd retry on their own only after a longer one.
    private fun onIceConnectionState(id: String, state: PeerConnection.IceConnectionState?) {
        val peer = peers[id] ?: return
        when (state) {
            PeerConnection.IceConnectionState.CONNECTED,
            PeerConnection.IceConnectionState.COMPLETED -> {
                peer.disconnectTimer?.cancel(false)
                peer.disconnectTimer = null
                peer.connected = true
                updateStreaming()
            }
            PeerConnection.IceConnectionState.DISCONNECTED -> {
                if (peer.disconnectTimer == null) {
                    peer.disconnectTimer = schedule(DISCONNECT_GRACE_SECONDS) {
                        closePeer(id, "disconnected for ${DISCONNECT_GRACE_SECONDS}s")
                    }
                }
            }
            PeerConnection.IceConnectionState.FAILED,
            PeerConnection.IceConnectionState.CLOSED -> closePeer(id, "ICE $state")
            else -> {}
        }
    }

    // SdpObserver for one create or set call on peer id. Its callbacks run on peerEvents, and
    // onSuccess only while the peer is open. onSuccess gets the created description, or null after a set.
    private inner class SdpCallback(
        private val id: String,
        private val onFailure: (String?) -> Unit,
        private val onSuccess: (SessionDescription?) -> Unit
    ) : SdpObserver {
        override fun onCreateSuccess(sdp: SessionDescription?) = succeed(sdp)
        override fun onSetSuccess() = succeed(null)
        override fun onCreateFailure(error: String?) = fail(error)
        override fun onSetFailure(error: String?) = fail(error)

        private fun succeed(sdp: SessionDescription?) {
            post {
                if (!peers.containsKey(id)) {
                    onFailure("peer closed")
                } else {
                    try {
                        onSuccess(sdp)
                    } catch (e: Throwable) {
                        onFailure(e.toString())
                    }
                }
            }
        }

        private fun fail(error: String?) {
            post { onFailure(error) }
        }
    }

    // Runs block on peerEvents and suspends until it calls finish. Gives up with failed if block
    // throws, after SETUP_TIMEOUT_SECONDS, or once released; later finish calls are ignored.
    private suspend fun <T> awaitPeerEvents(failed: T, block: (finish: (T) -> Unit) -> Unit): T =
        suspendCoroutine { cont ->
            val done = AtomicBoolean(false)
            val finish: (T) -> Unit = { result -> if (done.compareAndSet(false, true)) cont.resume(result) }
            val timeout = schedule(SETUP_TIMEOUT_SECONDS) { finish(failed) }
            val started = post {
                try {
                    block(finish)
                } catch (e: Throwable) {
                    Log.w(TAG, "WebRTC setup failed", e)
                    finish(failed)
                }
            }
            if (timeout == null || started == null) finish(failed)
        }

    // Creates a peer, lets negotiate start its SDP exchange, and returns (id, local SDP) once ICE
    // gathering is done, or ("", "") on failure. negotiate's callbacks report errors to fail.
    private suspend fun newPeer(
        config: PeerConnection.RTCConfiguration,
        negotiate: (id: String, pc: PeerConnection, fail: (String?) -> Unit) -> Unit
    ): Pair<String, String> {
        val id = UUID.randomUUID().toString()
        val sdp = awaitPeerEvents<String?>(null) { finish ->
            // Before the peer connection exists: video starts 150-400 ms after ICE connects
            wifiHold.want()
            val fail: (String?) -> Unit = { error ->
                Log.w(TAG, "WebRTC setup failed: $error")
                finish(null)
            }
            val pc = factory?.createPeerConnection(config, peerObserver(id) {
                finish(peers[id]?.pc?.localDescription?.description)
            })
            if (pc == null) {
                fail("could not create peer connection")
            } else {
                if (!pc.setBitrate(null, START_BITRATE_BPS, null)) {
                    Log.w(TAG, "WebRTC peer $id: could not set the start bitrate")
                }
                evictIfFull()
                peers[id] = Peer(pc)
                schedule(CONNECT_TIMEOUT_SECONDS) {
                    if (peers[id]?.connected == false) closePeer(id, "not connected after ${CONNECT_TIMEOUT_SECONDS}s")
                }
                negotiate(id, pc, fail)
            }
        }
        if (sdp.isNullOrEmpty()) {
            post {
                closePeer(id, "setup failed")
                // The peer may never have been added, so closePeer found nothing to close
                releaseWifiLockIfIdle()
            }
            return Pair("", "")
        }
        return Pair(id, sdp)
    }

    // When bandwidth or CPU runs short, the encoder lowers the frame rate and keeps the camera's
    // resolution instead of scaling the picture down. Called once the local description is set,
    // where the sender's encodings exist. On peerEvents.
    private fun keepResolution(id: String, pc: PeerConnection) {
        for (sender in pc.senders) {
            if (sender.track()?.kind() != MediaStreamTrack.VIDEO_TRACK_KIND) continue
            val parameters = sender.parameters
            if (parameters.encodings.isEmpty()) {
                Log.w(TAG, "WebRTC peer $id: the sender has no encodings, resolution not pinned")
                continue
            }
            parameters.degradationPreference = RtpParameters.DegradationPreference.MAINTAIN_RESOLUTION
            for (encoding in parameters.encodings) encoding.maxBitrateBps = MAX_BITRATE_BPS
            if (!sender.setParameters(parameters)) {
                Log.w(TAG, "WebRTC peer $id: could not pin the resolution")
            }
        }
    }

    // Browsers speak Unified Plan SDP; this library defaults to Plan B
    private fun rtcConfiguration() = PeerConnection.RTCConfiguration(emptyList()).apply {
        sdpSemantics = PeerConnection.SdpSemantics.UNIFIED_PLAN
    }

    // Creates an offer (server is the offerer, matching camera-streamer API).
    // Returns a pair of (id, offerSdp). Waits for ICE gathering to complete.
    suspend fun createOffer(): Pair<String, String> =
        newPeer(rtcConfiguration()) { id, pc, fail ->
            pc.addTrack(localVideoTrack, listOf(STREAM_ID))
            pc.createOffer(SdpCallback(id, fail) { offer ->
                pc.setLocalDescription(SdpCallback(id, fail) {
                    keepResolution(id, pc)
                    // ICE gathering starts; newPeer returns once it's complete
                }, offer)
            }, MediaConstraints())
        }

    // What a browser's SDP becomes before libwebrtc sees it: H.264 first, and no RTX for Firefox,
    // which ignores our RTX packets (see WebRtcSignal.withoutRtx)
    private fun forPeer(sdp: String): String =
        WebRtcSignal.preferH264(sdp).let { if (WebRtcSignal.isFirefox(it)) WebRtcSignal.withoutRtx(it) else it }

    // Answers a client's offer (client is the offerer, as OctoPrint's webrtc:// webcam does).
    // Returns a pair of (id, answerSdp). Waits for ICE gathering to complete.
    suspend fun answerOffer(offerSdp: String): Pair<String, String> =
        newPeer(rtcConfiguration()) { id, pc, fail ->
            pc.setRemoteDescription(SdpCallback(id, fail) {
                // Reuses the recvonly video transceiver from the offer; its audio one stays inactive
                pc.addTrack(localVideoTrack, listOf(STREAM_ID))
                pc.createAnswer(SdpCallback(id, fail) { answer ->
                    if (answer == null) {
                        fail("empty answer")
                    } else {
                        pc.setLocalDescription(SdpCallback(id, fail) {
                            keepResolution(id, pc)
                            // ICE gathering starts; newPeer returns once it's complete
                        }, answer)
                    }
                }, MediaConstraints())
            }, SessionDescription(SessionDescription.Type.OFFER, forPeer(offerSdp)))
        }

    // Sets the client's answer SDP as remote description for the given peer connection id. The
    // phone sends with the answer's first codec, and browsers answer in our offer's order, which
    // lists VP8 first, so H.264 is moved up as in offers we answer.
    suspend fun processAnswer(id: String, answerSdp: String): Boolean = awaitPeerEvents(false) { finish ->
        val pc = peers[id]?.pc
        if (pc == null) {
            finish(false)
        } else {
            pc.setRemoteDescription(SdpCallback(id, { finish(false) }) { finish(true) },
                SessionDescription(SessionDescription.Type.ANSWER, forPeer(answerSdp)))
        }
    }

    // Adds a remote ICE candidate from the client to the given peer connection.
    fun addIceCandidate(id: String, candidate: IceCandidate) {
        post { peers[id]?.pc?.addIceCandidate(candidate) }
    }
}
