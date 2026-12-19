package ru.ytkab0bp.beamklipper.service

import android.annotation.SuppressLint
import android.app.Notification
import android.app.NotificationManager
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.graphics.ImageFormat
import android.graphics.Rect
import android.graphics.YuvImage
import android.hardware.camera2.CameraAccessException
import android.hardware.camera2.CameraCaptureSession
import android.hardware.camera2.CameraCharacteristics
import android.hardware.camera2.CameraDevice
import android.hardware.camera2.CameraManager
import android.hardware.camera2.CaptureRequest
import android.hardware.camera2.CaptureResult
import android.hardware.camera2.TotalCaptureResult
import android.media.Image
import android.media.ImageReader
import android.net.wifi.WifiManager
import android.os.Binder
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.content.pm.ServiceInfo
import android.os.IBinder
import android.os.PowerManager
import android.os.Process
import android.os.SystemClock
import android.util.Log
import android.util.Range
import android.view.Surface
import ru.ytkab0bp.beamklipper.BuildConfig
import ru.ytkab0bp.beamklipper.KlipperApp
import ru.ytkab0bp.beamklipper.R
import ru.ytkab0bp.beamklipper.utils.CameraFocus
import ru.ytkab0bp.beamklipper.utils.CameraZoom
import ru.ytkab0bp.beamklipper.utils.CameraFlash
import ru.ytkab0bp.beamklipper.utils.CameraDemand
import ru.ytkab0bp.beamklipper.utils.CameraFrameNative
import ru.ytkab0bp.beamklipper.utils.CameraHttp
import ru.ytkab0bp.beamklipper.utils.CameraRules
import ru.ytkab0bp.beamklipper.utils.CameraSettings
import ru.ytkab0bp.beamklipper.utils.FrameBufferPool
import ru.ytkab0bp.beamklipper.utils.JpegOutput
import ru.ytkab0bp.beamklipper.utils.JpegOutputPool
import ru.ytkab0bp.beamklipper.utils.JpegQualityController
import ru.ytkab0bp.beamklipper.utils.OnceOrNull
import ru.ytkab0bp.beamklipper.utils.Prefs
import ru.ytkab0bp.beamklipper.utils.SettingsChange
import ru.ytkab0bp.beamklipper.utils.ViewUtils
import java.io.BufferedOutputStream
import java.io.IOException
import java.io.OutputStream
import java.net.ServerSocket
import java.net.Socket
import java.nio.ByteBuffer
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger
import java.util.regex.Pattern

@SuppressLint("MissingPermission")
class CameraService : Service() {
    companion object {
        const val ACTION_TOGGLE_FLASHLIGHT = "${BuildConfig.APPLICATION_ID}.action.TOGGLE_FLASHLIGHT"
        const val ACTION_TOGGLE_FOCUS = "${BuildConfig.APPLICATION_ID}.action.TOGGLE_FOCUS"
        const val KEY_FLASHLIGHT = "flashlight"
        const val ACTION_TAP_FOCUS = "${BuildConfig.APPLICATION_ID}.action.TAP_FOCUS"
        const val ACTION_RESET_FOCUS = "${BuildConfig.APPLICATION_ID}.action.RESET_FOCUS"
        const val KEY_TAP_X = "tap_x"
        const val KEY_TAP_Y = "tap_y"
        const val KEY_AUTOFOCUS = "autofocus"
        const val KEY_FOCUS = "focus"
        const val ACTION_CAMERA_SETTINGS = "${BuildConfig.APPLICATION_ID}.action.CAMERA_SETTINGS"
        private const val KEY_CAMERA_ID = "camera_id"
        private const val KEY_ROTATION = "rotation"
        private const val KEY_WIDTH = "width"
        private const val KEY_HEIGHT = "height"
        private const val KEY_ZOOM = "zoom"
        private const val TAG = "beam_camera"
        private const val DESCRIPTOR = "ru.ytkab0bp.beamklipper.ICameraService"
        const val PORT = 8889
        private const val ID = 400000
        private const val WRITE_TIMEOUT_MS = 4000L
        private val IO_POOL = Executors.newSingleThreadExecutor()
        private const val REQUEST_TIMEOUT_MS = 5000
        // One task per connection, so a client that stalls while sending its
        // request line holds only its own thread, not the accept loop.
        private val REQUEST_POOL = Executors.newCachedThreadPool { r ->
            Thread(r, "beam_camera_request").apply { isDaemon = true }
        }
        // Only used to force-close a socket whose write() has been blocking
        // past WRITE_TIMEOUT_MS (a client on a bad/dead connection) — plain
        // java.net.Socket has no write timeout of its own, and without this a
        // single stalled viewer parks its handler thread forever.
        private val WRITE_WATCHDOG = Executors.newSingleThreadScheduledExecutor { r ->
            Thread(r, "beam_camera_watchdog").apply { isDaemon = true }
        }
        private val handlerThreads = CopyOnWriteArrayList<CameraHandlerThread>()

        // The camera settings as a broadcast for the ":camera" process. The
        // camera id is left out for "auto".
        fun settingsIntent(s: CameraSettings): Intent = Intent(ACTION_CAMERA_SETTINGS).apply {
            if (s.cameraId != null) putExtra(KEY_CAMERA_ID, s.cameraId)
            putExtra(KEY_ROTATION, s.rotation)
            putExtra(KEY_WIDTH, s.width)
            putExtra(KEY_HEIGHT, s.height)
            putExtra(KEY_ZOOM, s.zoom)
        }

        // Null for a broadcast that lacks one of the numbers.
        fun settingsFrom(intent: Intent): CameraSettings? {
            if (!intent.hasExtra(KEY_ROTATION) || !intent.hasExtra(KEY_WIDTH) ||
                !intent.hasExtra(KEY_HEIGHT) || !intent.hasExtra(KEY_ZOOM)) return null
            return CameraSettings(
                intent.getStringExtra(KEY_CAMERA_ID),
                intent.getIntExtra(KEY_ROTATION, 0),
                intent.getIntExtra(KEY_WIDTH, 0),
                intent.getIntExtra(KEY_HEIGHT, 0),
                intent.getFloatExtra(KEY_ZOOM, 1f)
            )
        }
    }

    private var notificationManager: NotificationManager? = null
    private var serverThread: ServerThread? = null
    // Made by the first /webrtc request, so users who never use WebRTC never load
    // libwebrtc. It stays loaded until this process ends. A failed load is logged
    // once and /webrtc answers 404 from then on.
    private val webRtc = OnceOrNull {
        try {
            WebRTCManager(applicationContext).also {
                it.onStreamingChanged = { onDemandChanged() }
                it.init()
            }
        } catch (t: Throwable) {
            Log.w(TAG, "WebRTC is not available: $t")
            throw t
        }
    }
    // Frame buffers for the encoders: NV21 arrays for JPEG, I420 direct buffers for WebRTC,
    // which hands its own back from its threads.
    private val framePool = FrameBufferPool<ByteArray>(allocate = { ByteArray(it) }, sizeOf = { it.size })
    private val i420Pool = FrameBufferPool<ByteBuffer>(allocate = { ByteBuffer.allocateDirect(it) }, sizeOf = { it.capacity() })
    private val jpegPool = JpegOutputPool()
    // Reset on each camera open, so a camera the converter refuses is logged once, not per frame.
    private val frameRefusedLogged = AtomicBoolean(false)
    private lateinit var cameraManager: CameraManager
    private var cameraThread: HandlerThread? = null
    private var cameraHandler: Handler? = null
    private var captureSession: CameraCaptureSession? = null
    private var captureRequestBuilder: CaptureRequest.Builder? = null
    private var openCameraDevice: CameraDevice? = null
    private var imageReader: ImageReader? = null
    private var activeCameraId: String? = null
    // Counts camera opens. A camera callback of an earlier open is stale: its device
    // is one this service already closed or replaced.
    private var openGeneration = 0
    // When the last snapshot client arrived, on SystemClock.elapsedRealtime. Keeps
    // the camera open longer, so periodic snapshots do not each reopen it.
    @Volatile private var lastSnapshotAt: Long? = null
    private val closeIfIdle = Runnable {
        if (stoppedByUser.get() || isWanted() || activeCameraId == null) return@Runnable
        Log.i(TAG, "Nobody is watching, closing the camera")
        closeActiveCamera()
        activeCameraId = null
        openFailures = 0
    }
    // Failed opens and lost cameras since the camera last ran for a while: sets the
    // wait before the next try (CameraDemand.retryDelayMs). Camera thread only.
    private var openFailures = 0
    private val retryOpen = Runnable {
        if (stoppedByUser.get() || activeCameraId != null || !isWanted()) return@Runnable
        Log.i(TAG, "Opening the camera again")
        openSelectedCamera()
    }
    private var availabilityCallback: CameraManager.AvailabilityCallback? = null
    private var wakeLock: PowerManager.WakeLock? = null
    private var wifiLock: WifiManager.WifiLock? = null
    // The camera settings this process runs with. Prefs are cached per process
    // and the app's writes never reach them, so everything in here reads this
    // copy, which the app's broadcasts replace (see applySettings).
    @Volatile private lateinit var settings: CameraSettings
    private val stoppedByUser = java.util.concurrent.atomic.AtomicBoolean(false)

    // Shrinks new frames automatically when a viewer's network can't keep
    // up (e.g. a congested 2.4GHz network) instead of leaving the frame size
    // fixed and letting the per-viewer backpressure in deliverFrame() just
    // drop whichever frames miss the send-timing window. Read from the
    // IO_POOL encode thread, written from client handler threads.
    private val jpegQualityController = JpegQualityController()
    private val jpegQuality: Int get() = jpegQualityController.quality

    private fun onFrameWriteTiming(elapsedMs: Long) {
        val before = jpegQualityController.quality
        val after = jpegQualityController.onWriteTiming(elapsedMs)
        if (after < before) {
            Log.i(TAG, "Sustained slow client writes, lowering JPEG quality to $after")
        } else if (after > before) {
            Log.i(TAG, "Client writes fast again, raising JPEG quality to $after")
        }
    }

    // A USB UVC webcam shows up through Camera2 as a regular camera ID with
    // LENS_FACING_EXTERNAL once the OS/HAL enumerates it (standard since API 28
    // on devices whose camera HAL implements the external-camera provider).
    // When the user hasn't pinned a specific camera (settings.cameraId == null),
    // we prefer that external webcam over the built-in camera for monitoring.
    private fun isExternal(id: String): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.P) return false
        return try {
            cameraManager.getCameraCharacteristics(id)
                .get(CameraCharacteristics.LENS_FACING) == CameraCharacteristics.LENS_FACING_EXTERNAL
        } catch (_: CameraAccessException) {
            false
        }
    }

    private fun resolveCameraId(): String? {
        val ids = try { cameraManager.cameraIdList } catch (_: CameraAccessException) { return null }
        return CameraRules.resolveId(ids.toList(), settings.cameraId) { isExternal(it) }
    }

    private val serviceBinder = object : Binder() {
        override fun getInterfaceDescriptor(): String = DESCRIPTOR
    }

    private val receiver: BroadcastReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            when (intent.action) {
                ACTION_TOGGLE_FLASHLIGHT -> {
                    val flashlight = intent.getBooleanExtra(KEY_FLASHLIGHT, false)
                    Prefs.isFlashlightEnabled = flashlight
                    // The camera can close while this runs, on its own thread.
                    try {
                        captureRequestBuilder?.set(CaptureRequest.FLASH_MODE,
                            if (flashlight) CaptureRequest.FLASH_MODE_TORCH else CaptureRequest.FLASH_MODE_OFF)
                        captureSession?.setRepeatingRequest(captureRequestBuilder!!.build(), captureCallback, cameraHandler)
                    } catch (e: Exception) {
                        Log.e(TAG, "Failed to update camera settings", e)
                    }
                    // A lit torch counts as a viewer; with the camera closed, this opens it.
                    onDemandChanged()
                }
                ACTION_CAMERA_SETTINGS -> settingsFrom(intent)?.let { new -> cameraHandler?.post { applySettings(new) } }
                ACTION_TAP_FOCUS -> focusAt(
                    intent.getFloatExtra(KEY_TAP_X, 0.5f),
                    intent.getFloatExtra(KEY_TAP_Y, 0.5f)
                )
                ACTION_RESET_FOCUS -> resetFocus()
                ACTION_TOGGLE_FOCUS -> {
                    Prefs.clearSavedFocus()
                    val autofocus = intent.getBooleanExtra(KEY_AUTOFOCUS, false)
                    Prefs.isAutofocusEnabled = autofocus
                    val focus = intent.getFloatExtra(KEY_FOCUS, 0f)
                    Prefs.focusDistance = focus
                    try {
                        captureRequestBuilder?.set(CaptureRequest.CONTROL_AF_MODE,
                            if (autofocus) CaptureRequest.CONTROL_AF_MODE_AUTO else CaptureRequest.CONTROL_AF_MODE_OFF)
                        captureRequestBuilder?.set(CaptureRequest.LENS_FOCUS_DISTANCE, focus)
                        captureSession?.setRepeatingRequest(captureRequestBuilder!!.build(), captureCallback, cameraHandler)
                    } catch (e: Exception) {
                        Log.e(TAG, "Failed to update camera settings", e)
                    }
                }
            }
        }
    }

    // One-shot AF at a point of the served frame: AUTO mode + region, then
    // CANCEL -> START -> IDLE so the lens focuses once and holds. Silently
    // ignored on cameras that can't do it (see CameraFocus.isSupported).
    private fun focusAt(nx: Float, ny: Float) {
        val id = activeCameraId ?: return
        val builder = captureRequestBuilder ?: return
        val session = captureSession ?: return
        try {
            val chars = cameraManager.getCameraCharacteristics(id)
            if (!CameraFocus.isSupported(chars)) return
            val zoom = CameraZoom.clamp(settings.zoom, CameraZoom.options(chars))
            val region = CameraFocus.region(chars, zoom, settings.rotation, nx, ny) ?: return
            builder.set(CaptureRequest.CONTROL_AF_MODE, CaptureRequest.CONTROL_AF_MODE_AUTO)
            builder.set(CaptureRequest.CONTROL_AF_REGIONS, arrayOf(region))
            builder.set(CaptureRequest.CONTROL_AF_TRIGGER, CaptureRequest.CONTROL_AF_TRIGGER_CANCEL)
            session.capture(builder.build(), null, null)
            builder.set(CaptureRequest.CONTROL_AF_TRIGGER, CaptureRequest.CONTROL_AF_TRIGGER_START)
            session.capture(builder.build(), null, null)
            builder.set(CaptureRequest.CONTROL_AF_TRIGGER, CaptureRequest.CONTROL_AF_TRIGGER_IDLE)
            pendingFocusTap = floatArrayOf(nx, ny)
            focusTapAt = SystemClock.elapsedRealtime()
            sawFocusScan = false
            session.setRepeatingRequest(builder.build(), captureCallback, cameraHandler)
        } catch (e: Exception) {
            Log.e(TAG, "Failed to focus at $nx,$ny", e)
        }
    }

    // Tap-to-focus that is waiting for the lens to settle so it can be saved.
    private var pendingFocusTap: FloatArray? = null
    private var focusTapAt = 0L
    private var sawFocusScan = false

    // False from a camera's open until its exposure has settled (or EXPOSURE_WAIT_MAX_MS
    // have passed), so a snapshot of a cold camera is not a dark frame.
    @Volatile private var exposureReady = false
    @Volatile private var configuredAt = 0L

    // The one callback of every repeating request: it follows the exposure and saves the
    // focus of a tap. Passing another callback would stop both.
    private val captureCallback = object : CameraCaptureSession.CaptureCallback() {
        override fun onCaptureCompleted(session: CameraCaptureSession, request: CaptureRequest, result: TotalCaptureResult) {
            // A result of a closed session says nothing about the camera open now. Both
            // run on cameraHandler, so the check cannot race a close.
            if (session !== captureSession) return
            if (openFailures > 0 &&
                SystemClock.elapsedRealtime() - configuredAt >= CameraDemand.RETRY_RESET_MS) {
                openFailures = 0
            }
            if (!exposureReady && CameraDemand.exposureSettled(
                    result.get(CaptureResult.CONTROL_AE_STATE), SystemClock.elapsedRealtime() - configuredAt)) {
                exposureReady = true
            }
            saveFocusOf(result)
        }
    }

    private fun saveFocusOf(result: TotalCaptureResult) {
        val tap = pendingFocusTap ?: return
        val state = result.get(CaptureResult.CONTROL_AF_STATE) ?: return
        if (state == CaptureResult.CONTROL_AF_STATE_ACTIVE_SCAN) {
            sawFocusScan = true
            return
        }
        if (state != CaptureResult.CONTROL_AF_STATE_FOCUSED_LOCKED &&
            state != CaptureResult.CONTROL_AF_STATE_NOT_FOCUSED_LOCKED) return
        // A lock reported before any scan is the previous one, unless the
        // HAL simply focused instantly.
        if (!sawFocusScan && SystemClock.elapsedRealtime() - focusTapAt < 800) return
        pendingFocusTap = null
        if (state == CaptureResult.CONTROL_AF_STATE_NOT_FOCUSED_LOCKED) return
        val id = activeCameraId ?: return
        Prefs.savedFocusCamera = id
        Prefs.savedFocusX = tap[0]
        Prefs.savedFocusY = tap[1]
        Prefs.savedFocusDistance = result.get(CaptureResult.LENS_FOCUS_DISTANCE) ?: -1f
        Log.i(TAG, "Saved focus for camera $id: distance=${Prefs.savedFocusDistance}")
    }

    // Forgets the saved focus and goes back to the configured focus mode.
    private fun resetFocus() {
        Prefs.clearSavedFocus()
        pendingFocusTap = null
        val builder = captureRequestBuilder ?: return
        val session = captureSession ?: return
        try {
            builder.set(CaptureRequest.CONTROL_AF_MODE,
                if (Prefs.isAutofocusEnabled) CaptureRequest.CONTROL_AF_MODE_AUTO else CaptureRequest.CONTROL_AF_MODE_OFF)
            builder.set(CaptureRequest.LENS_FOCUS_DISTANCE, Prefs.focusDistance)
            builder.set(CaptureRequest.CONTROL_AF_REGIONS, null)
            builder.set(CaptureRequest.CONTROL_AF_TRIGGER, CaptureRequest.CONTROL_AF_TRIGGER_CANCEL)
            session.capture(builder.build(), null, null)
            builder.set(CaptureRequest.CONTROL_AF_TRIGGER, CaptureRequest.CONTROL_AF_TRIGGER_IDLE)
            session.setRepeatingRequest(builder.build(), captureCallback, cameraHandler)
        } catch (e: Exception) {
            Log.e(TAG, "Failed to reset focus", e)
        }
    }

    // Puts the focus saved by tap-to-focus back when a session starts.
    // Returns the tap point to re-run AF at when the lens position wasn't
    // saved (some HALs never report it); null otherwise.
    private fun applySavedFocus(builder: CaptureRequest.Builder, chars: CameraCharacteristics, id: String): FloatArray? {
        val savedId = Prefs.savedFocusCamera ?: return null
        if (savedId != id) {
            // A different camera than the one that was focused: start over.
            Prefs.clearSavedFocus()
            return null
        }
        val minDistance = chars.get(CameraCharacteristics.LENS_INFO_MINIMUM_FOCUS_DISTANCE) ?: 0f
        val distance = Prefs.savedFocusDistance
        if (distance >= 0f && minDistance > 0f) {
            builder.set(CaptureRequest.CONTROL_AF_MODE, CaptureRequest.CONTROL_AF_MODE_OFF)
            builder.set(CaptureRequest.LENS_FOCUS_DISTANCE, distance.coerceAtMost(minDistance))
            Log.i(TAG, "Restored saved focus for camera $id: distance=$distance")
            return null
        }
        val x = Prefs.savedFocusX
        val y = Prefs.savedFocusY
        return if (x in 0f..1f && y in 0f..1f && CameraFocus.isSupported(chars)) floatArrayOf(x, y) else null
    }

    override fun onBind(intent: Intent?): IBinder? {
        acquireLocks()
        notificationManager = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val not = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O)
            Notification.Builder(this, KlipperApp.SERVICES_CHANNEL)
        else
            Notification.Builder(this)
        not.setContentTitle(getString(R.string.CameraTitle))
            .setContentText(getString(R.string.CameraDescription))
            .setSmallIcon(R.drawable.ic_notification)
            .setOngoing(true)
        notificationManager!!.notify(ID, not.build())
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            startForeground(ID, not.build(), ServiceInfo.FOREGROUND_SERVICE_TYPE_CAMERA)
        } else {
            startForeground(ID, not.build())
        }
        return serviceBinder
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int = START_REDELIVER_INTENT

    override fun onTaskRemoved(rootIntent: Intent?) {
        if (stoppedByUser.get()) return
    }

    private fun acquireLocks() {
        try {
            if (wakeLock?.isHeld != true) {
                val powerManager = getSystemService(POWER_SERVICE) as PowerManager
                wakeLock = powerManager.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "BeamKlipper::CameraWakeLock").apply {
                    setReferenceCounted(false)
                    acquire(10 * 24 * 60 * 60 * 1000L)
                }
            }
        } catch (t: Throwable) {
            Log.e(TAG, "Failed to acquire wakelock", t)
        }
        try {
            if (wifiLock?.isHeld != true) {
                val wm = applicationContext.getSystemService(Context.WIFI_SERVICE) as WifiManager
                wifiLock = wm.createWifiLock(
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) WifiManager.WIFI_MODE_FULL_LOW_LATENCY else WifiManager.WIFI_MODE_FULL,
                    "BeamKlipper::CameraWiFiLock"
                ).apply {
                    setReferenceCounted(false)
                    acquire()
                }
            }
        } catch (t: Throwable) {
            Log.e(TAG, "Failed to acquire wifilock", t)
        }
    }

    private fun releaseLocks() {
        try {
            if (wakeLock?.isHeld == true) wakeLock?.release()
        } catch (_: Throwable) {}
        wakeLock = null
        try {
            if (wifiLock?.isHeld == true) wifiLock?.release()
        } catch (_: Throwable) {}
        wifiLock = null
    }

    @SuppressLint("UnspecifiedRegisterReceiverFlag", "WakelockTimeout")
    override fun onCreate() {
        super.onCreate()
        // Registered before the settings are read, so a settings broadcast the app sends
        // while this process starts is not lost. It is handled on the main thread, so
        // only after onCreate returns.
        val filter = IntentFilter(ACTION_TOGGLE_FLASHLIGHT).apply {
            addAction(ACTION_TOGGLE_FOCUS); addAction(ACTION_TAP_FOCUS); addAction(ACTION_RESET_FOCUS); addAction(ACTION_CAMERA_SETTINGS)
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            registerReceiver(receiver, filter, KlipperApp.PERMISSION, ViewUtils.getUiHandler(), Context.RECEIVER_EXPORTED)
        } else {
            registerReceiver(receiver, filter, KlipperApp.PERMISSION, ViewUtils.getUiHandler())
        }
        settings = Prefs.cameraSettings
        acquireLocks()

        cameraManager = getSystemService(Context.CAMERA_SERVICE) as CameraManager
        cameraThread = HandlerThread("camera").also { it.start() }
        cameraHandler = Handler(cameraThread!!.looper)
        cameraHandler?.post { Process.setThreadPriority(-10) }

        // Started once cameraManager is set: a client's request opens the camera from the
        // camera thread.
        serverThread = ServerThread({ webRtc.get() }, { settings }, { onDemandChanged(it) }).also { it.start() }

        availabilityCallback = object : CameraManager.AvailabilityCallback() {
            override fun onCameraAvailable(cameraId: String) {
                // Only auto-switch in "auto" mode (no camera pinned by the user):
                // when a USB webcam is plugged in, prefer it for monitoring.
                if (settings.cameraId != null) return
                if (cameraId == activeCameraId) return
                if (!isExternal(cameraId)) return
                cameraHandler?.post {
                    // With the camera closed, the next open picks the webcam up.
                    if (activeCameraId == null) return@post
                    Log.i(TAG, "USB webcam $cameraId attached, switching to it")
                    openSelectedCamera()
                }
            }
        }
        try {
            cameraManager.registerAvailabilityCallback(availabilityCallback!!, cameraHandler)
        } catch (t: Throwable) {
            Log.e(TAG, "Failed to register camera availability callback", t)
        }
        // The camera opens with the first viewer; a torch left on counts as one.
        onDemandChanged()
    }

    private fun deliverFrame(data: ByteArray, size: Int, onRelease: () -> Unit) {
        // A viewer that hasn't finished writing the previous frame yet (slow
        // client, backgrounded tab, congested WiFi) is skipped instead of
        // queued: without this, every new frame just piles another Runnable
        // onto that viewer's Handler, and a viewer that can't keep up in
        // real time never catches up — the backlog (and the lag) only grows.
        // This caps every viewer to at most one frame in flight; oneShot
        // (snapshot) requests always get delivered since there's only ever one,
        // once the exposure of a freshly opened camera has settled: until then
        // they wait for a later frame, while stream viewers get every frame.
        val recipients = handlerThreads.filter { if (it.oneShot) exposureReady else it.framesInFlight.compareAndSet(false, true) }
        if (recipients.isEmpty()) {
            onRelease()
            return
        }
        val done = AtomicInteger()
        val total = recipients.size
        for (t in recipients) {
            val posted = t.handler.post {
                val watchdog = WRITE_WATCHDOG.schedule({
                    Log.w(TAG, "Client write stalled past ${WRITE_TIMEOUT_MS}ms, dropping it")
                    try { t.socket.close() } catch (_: Exception) {}
                }, WRITE_TIMEOUT_MS, TimeUnit.MILLISECONDS)
                var failed = false
                val writeStart = System.nanoTime()
                try {
                    val out = t.out
                    if (!t.oneShot) {
                        out.write(CameraHttp.framePartHeader(size).toByteArray())
                    } else {
                        out.write(CameraHttp.snapshotHeaders(size).toByteArray())
                    }
                    out.write(data, 0, size)
                    if (!t.oneShot) {
                        out.write("\r\n\r\n".toByteArray())
                    }
                    out.flush()
                } catch (e: Exception) {
                    failed = true
                } finally {
                    watchdog.cancel(false)
                }
                // Any failure (not just an already-observed closed socket —
                // a broken pipe from a remote disconnect throws without ever
                // marking the local Socket as closed) must tear this client
                // down. Leaving it in handlerThreads otherwise leaks a dead
                // HandlerThread that keeps "receiving" (and re-failing on)
                // every future frame forever.
                if (t.oneShot || failed) {
                    t.quit()
                } else {
                    t.framesInFlight.set(false)
                    // Snapshot (oneShot) fetches aren't part of the
                    // continuous stream cadence — only feed live-stream
                    // write timing into the adaptive quality controller.
                    onFrameWriteTiming((System.nanoTime() - writeStart) / 1_000_000)
                }
                if (done.incrementAndGet() == total) {
                    onRelease()
                }
            }
            // A viewer whose thread has quit never runs its post; it counts as done
            // so the frame is still released once the others are through.
            if (!posted && done.incrementAndGet() == total) {
                onRelease()
            }
        }
    }

    // Someone watches: a stream or snapshot client (the preview tab and the
    // dashboard's relay among them), a connected WebRTC peer, or the torch on
    // a camera that has a flash.
    private fun isWanted(): Boolean = CameraDemand.isWanted(
        handlerThreads.isNotEmpty(), webRtc.peek()?.isStreaming == true, Prefs.isFlashlightEnabled
    ) { CameraFlash.isSupportedForSelectedCamera(this, settings.cameraId) }

    // Called when a viewer may have come or gone, from any thread. [snapshotJoined]
    // is a snapshot client arriving.
    private fun onDemandChanged(snapshotJoined: Boolean = false) {
        if (snapshotJoined) lastSnapshotAt = SystemClock.elapsedRealtime()
        cameraHandler?.post { updateDemand() }
    }

    // On cameraHandler, the only place that opens or closes the camera for demand:
    // opens it for a viewer, and closes it a grace time after the last one left.
    // A viewer that arrives while a failed camera waits for its retry tries at once.
    private fun updateDemand() {
        if (stoppedByUser.get()) return
        val handler = cameraHandler ?: return
        handler.removeCallbacks(closeIfIdle)
        if (isWanted()) {
            if (activeCameraId == null) {
                handler.removeCallbacks(retryOpen)
                openSelectedCamera()
            }
        } else {
            handler.removeCallbacks(retryOpen)
            if (activeCameraId != null) {
                handler.postDelayed(closeIfIdle, CameraDemand.closeDelayMs(SystemClock.elapsedRealtime(), lastSnapshotAt))
            }
        }
    }

    // On cameraHandler, when an open failed or the open camera was lost or failed:
    // closes it and, while someone watches, tries again. At once the first time (a USB
    // webcam unplugged, a passing error), then after a growing wait, so a lasting refusal
    // such as CAMERA_DISABLED does not loop, and the viewers already watching get a
    // picture again without having to reconnect.
    private fun onCameraFailed() {
        closeActiveCamera()
        activeCameraId = null
        val handler = cameraHandler ?: return
        handler.removeCallbacks(retryOpen)
        if (stoppedByUser.get() || !isWanted()) return
        val delay = CameraDemand.retryDelayMs(openFailures++)
        Log.i(TAG, "Opening the camera again in $delay ms")
        handler.postDelayed(retryOpen, delay)
    }

    // On cameraHandler. A new camera or size opens the camera again (if someone
    // watches), a zoom step goes into the running request, and a rotation only
    // becomes the value the encoders read for the next frame.
    private fun applySettings(new: CameraSettings) {
        val change = CameraSettings.change(settings, new)
        settings = new
        when (change) {
            SettingsChange.REOPEN -> {
                closeActiveCamera()
                activeCameraId = null
                updateDemand()
            }
            SettingsChange.ZOOM -> applyZoom()
            SettingsChange.NONE -> {}
        }
    }

    private fun applyZoom() {
        val id = activeCameraId ?: return
        val builder = captureRequestBuilder ?: return
        val session = captureSession ?: return
        try {
            CameraZoom.apply(builder, cameraManager.getCameraCharacteristics(id), settings.zoom)
            session.setRepeatingRequest(builder.build(), captureCallback, cameraHandler)
        } catch (e: Exception) {
            Log.e(TAG, "Failed to change the zoom", e)
        }
    }

    @SuppressLint("MissingPermission")
    private fun openSelectedCamera() {
        val id = resolveCameraId()
        if (id == null) {
            Log.e(TAG, "No camera available to open")
            onCameraFailed()
            return
        }
        if (id == activeCameraId && openCameraDevice != null) return
        closeActiveCamera()
        activeCameraId = id
        // Start each fresh session at the base quality rather than
        // carrying over whatever a previous, possibly-congested session
        // had throttled down to.
        jpegQualityController.reset()
        try {
            cameraManager.openCamera(id, CaptureStateCallback(++openGeneration), cameraHandler)
        } catch (e: Exception) {
            // CameraAccessException, or SecurityException when the camera is refused.
            Log.e(TAG, "Failed to open camera $id", e)
            onCameraFailed()
        }
    }

    private fun closeActiveCamera() {
        try { captureSession?.close() } catch (_: Exception) {}
        captureSession = null
        captureRequestBuilder = null
        // A tap that had not locked yet belongs to this camera: the next session, maybe
        // of another camera, must not save it.
        pendingFocusTap = null
        sawFocusScan = false
        exposureReady = false
        try { openCameraDevice?.close() } catch (_: Exception) {}
        openCameraDevice = null
        // IO_POOL may still be converting a frame of this reader, and closing the reader
        // frees that frame's buffers under the native converter. IO_POOL has one thread,
        // so the close queued there runs after that frame. Frames the reader still reports
        // are not taken: its listener only serves the current reader.
        imageReader?.let { reader ->
            IO_POOL.execute { try { reader.close() } catch (_: Exception) {} }
        }
        imageReader = null
    }

    // The frame as a tight NV21 array, turned clockwise by [rotation], taken from the
    // pool; whoever ends up done with it gives it back. Null, and the frame should be
    // dropped, when the converter refuses it.
    private fun nv21Of(img: Image, rotation: Int): ByteArray? {
        val buffer = framePool.take(img.width * img.height * 3 / 2)
        val planes = img.planes
        if (!CameraFrameNative.toNv21(
                planes[0].buffer, planes[1].buffer, planes[2].buffer,
                planes[0].rowStride, planes[1].rowStride, planes[1].pixelStride,
                img.width, img.height, rotation, buffer)) {
            framePool.give(buffer)
            if (frameRefusedLogged.compareAndSet(false, true)) {
                Log.w(TAG, "Frame refused by the converter: ${img.width}x${img.height}, rotation $rotation, " +
                    "strides ${planes[0].rowStride}/${planes[1].rowStride}/${planes[1].pixelStride}")
            }
            return null
        }
        return buffer
    }

    // The frame as tight I420, not turned (WebRTC carries the rotation as frame metadata),
    // in a pooled direct buffer; whoever ends up done with it gives it back to i420Pool.
    // Null, and the frame should be dropped, when the converter refuses it.
    private fun i420Of(img: Image): ByteBuffer? {
        val buffer = i420Pool.take(img.width * img.height * 3 / 2)
        val planes = img.planes
        if (!CameraFrameNative.toI420(
                planes[0].buffer, planes[1].buffer, planes[2].buffer,
                planes[0].rowStride, planes[1].rowStride, planes[1].pixelStride,
                img.width, img.height, buffer)) {
            i420Pool.give(buffer)
            if (frameRefusedLogged.compareAndSet(false, true)) {
                Log.w(TAG, "Frame refused by the converter: ${img.width}x${img.height}, " +
                    "strides ${planes[0].rowStride}/${planes[1].rowStride}/${planes[1].pixelStride}")
            }
            return null
        }
        return buffer
    }

    // A JPEG of the frame in a pooled output, turned by the rotation setting, or null when
    // the converter refuses the frame. Give the output back to jpegPool when done with it.
    // The converter turns the frame as it copies it out of the camera, so a rotation costs
    // no extra pass. WebRTC carries the rotation as frame metadata instead.
    private fun jpegOf(img: Image): JpegOutput? {
        val rotation = settings.rotation
        val buffer = nv21Of(img, rotation) ?: return null
        val quarterTurn = rotation == 90 || rotation == 270
        val width = if (quarterTurn) img.height else img.width
        val height = if (quarterTurn) img.width else img.height
        val yuvImage = YuvImage(buffer, ImageFormat.NV21, width, height, null)
        val conv = jpegPool.take()
        // Base quality 75 rather than 85: this feed can be
        // relayed through OctoEverywhere's cloud connection,
        // not just served over LAN — see the
        // cameraWidth/cameraHeight comment in Prefs.kt for
        // the measured bandwidth reasoning. jpegQuality can
        // drop further (down to MIN_JPEG_QUALITY) on its own
        // when a viewer's network is struggling — see
        // onFrameWriteTiming().
        yuvImage.compressToJpeg(Rect(0, 0, width, height), jpegQuality, conv)
        framePool.give(buffer)
        return conv
    }

    private inner class CaptureStateCallback(private val generation: Int) : CameraDevice.StateCallback() {
        // At most one frame is encoded at a time. Encoding a full-size YUV frame
        // is slower than the sensor delivers them, so queueing every image on
        // IO_POOL left all of the reader's buffers held by pending tasks and the
        // next acquireLatestImage() threw "maxImages (4) has already been
        // acquired", killing the :camera process. Extra frames are just dropped.
        private val encoding = java.util.concurrent.atomic.AtomicBoolean(false)

        override fun onOpened(camera: CameraDevice) {
            // openCamera() is async: a rapid hot-plug (webcam attached then
            // immediately detached, or two openSelectedCamera() calls in a row)
            // can let this fire after activeCameraId has already moved on to a
            // different id, or the camera was closed or opened again meanwhile. Close the
            // now-unwanted device instead of adopting it.
            if (generation != openGeneration || camera.id != activeCameraId) {
                try { camera.close() } catch (_: Exception) {}
                return
            }
            openCameraDevice = camera
            frameRefusedLogged.set(false)
            exposureReady = false
            try {
                var width = settings.width
                var height = settings.height
                val chars = cameraManager.getCameraCharacteristics(camera.id)
                val map = chars.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP)
                val sizes = map?.getOutputSizes(ImageFormat.YUV_420_888) ?: emptyArray()
                if (sizes.isNotEmpty()) {
                    val best = sizes.minByOrNull {
                        val dw = it.width - width
                        val dh = it.height - height
                        dw * dw + dh * dh
                    }
                    if (best != null) {
                        width = best.width
                        height = best.height
                    }
                }
                val targets = ArrayList<Surface>()
                val reader = ImageReader.newInstance(width, height, ImageFormat.YUV_420_888, 4)
                imageReader = reader
                reader.setOnImageAvailableListener({ r ->
                    // A closed reader's frame, reported before the close: its close is
                    // queued on IO_POOL, and a frame taken now would be converted after it.
                    // Both run on cameraHandler, so this check cannot race the close.
                    if (r !== imageReader) return@setOnImageAvailableListener
                    val img = try {
                        r.acquireLatestImage()
                    } catch (e: IllegalStateException) {
                        Log.w(TAG, "Image buffers exhausted, dropping frame", e)
                        null
                    } ?: return@setOnImageAvailableListener
                    // Frames nobody watches are not encoded.
                    val toWebRtc = webRtc.peek()?.isStreaming == true
                    val toJpeg = handlerThreads.any { !it.oneShot || exposureReady }
                    if ((!toWebRtc && !toJpeg) || !encoding.compareAndSet(false, true)) {
                        img.close()
                        return@setOnImageAvailableListener
                    }
                    try {
                        IO_POOL.submit {
                          try {
                        // WebRTC first: the picture should not wait for a JPEG.
                        // libwebrtc gives its buffer back when it is done with it.
                        if (toWebRtc) {
                            val frame = i420Of(img)
                            if (frame != null) {
                                val manager = webRtc.peek()
                                if (manager == null) {
                                    i420Pool.give(frame)
                                } else {
                                    manager.pushFrame(frame, img.width, img.height, settings.rotation) { i420Pool.give(frame) }
                                }
                            }
                        }
                        if (toJpeg) {
                            jpegOf(img)?.let { out -> deliverFrame(out.bytes, out.size()) { jpegPool.give(out) } }
                        }
                          } catch (e: Exception) {
                              Log.e(TAG, "Frame encode failed", e)
                          } finally {
                              img.close()
                              encoding.set(false)
                          }
                        }
                    } catch (e: java.util.concurrent.RejectedExecutionException) {
                        img.close()
                        encoding.set(false)
                    }
                }, cameraHandler)
                targets.add(reader.surface)
                camera.createCaptureSession(targets, object : CameraCaptureSession.StateCallback() {
                    override fun onConfigured(session: CameraCaptureSession) {
                        Log.d(TAG, "Configured")
                        // The camera was closed while this was configuring.
                        if (openCameraDevice !== camera) {
                            try { session.close() } catch (_: Exception) {}
                            return
                        }
                        captureSession = session
                        configuredAt = SystemClock.elapsedRealtime()
                        try {
                            captureRequestBuilder = camera.createCaptureRequest(CameraDevice.TEMPLATE_PREVIEW)
                            // Not every UVC webcam reports AE target FPS ranges — unlike the
                            // built-in camera path this used to assume one always exists and
                            // crashed the :camera process otherwise. Just skip it if absent.
                            val rangeArray = chars.get(CameraCharacteristics.CONTROL_AE_AVAILABLE_TARGET_FPS_RANGES)
                            if (rangeArray != null && rangeArray.isNotEmpty()) {
                                // Fastest range that still caps at a sane
                                // ceiling for a remote-monitoring feed — not
                                // the sensor's absolute max, which can be
                                // 60fps+ and would undo the bandwidth work in
                                // cameraWidth/cameraHeight (Prefs.kt). Falls
                                // back to the slowest available range if
                                // every one exceeds the cap.
                                val targetFpsCap = 30
                                val selectedRange = rangeArray.filter { it.upper <= targetFpsCap }.maxByOrNull { it.upper }
                                    ?: rangeArray.minByOrNull { it.upper }
                                    ?: rangeArray[0]
                                captureRequestBuilder!!.set(CaptureRequest.CONTROL_AE_TARGET_FPS_RANGE, selectedRange)
                            }
                            captureRequestBuilder!!.set(CaptureRequest.FLASH_MODE,
                                if (Prefs.isFlashlightEnabled) CaptureRequest.FLASH_MODE_TORCH else CaptureRequest.FLASH_MODE_OFF)
                            captureRequestBuilder!!.set(CaptureRequest.LENS_FOCUS_DISTANCE, Prefs.focusDistance)
                            captureRequestBuilder!!.set(CaptureRequest.CONTROL_AF_MODE,
                                if (Prefs.isAutofocusEnabled) CaptureRequest.CONTROL_AF_MODE_AUTO else CaptureRequest.CONTROL_AF_MODE_OFF)
                            val refocus = applySavedFocus(captureRequestBuilder!!, chars, camera.id)
                            CameraZoom.apply(captureRequestBuilder!!, chars, settings.zoom)
                            captureRequestBuilder!!.addTarget(reader.surface)
                            session.setRepeatingRequest(captureRequestBuilder!!.build(), captureCallback, cameraHandler)
                            if (refocus != null) {
                                // Let the stream warm up before triggering AF. Skipped if
                                // the camera closed or opened again meanwhile.
                                cameraHandler?.postDelayed({
                                    if (captureSession === session) focusAt(refocus[0], refocus[1])
                                }, 1500)
                            }
                        } catch (e: CameraAccessException) {
                            Log.e(TAG, "Failed to start repeating request", e)
                            if (openCameraDevice === camera) onCameraFailed()
                        }
                    }

                    override fun onConfigureFailed(session: CameraCaptureSession) {
                        Log.w(TAG, "Configure failed")
                        if (openCameraDevice === camera) onCameraFailed()
                    }
                }, cameraHandler)
            } catch (e: CameraAccessException) {
                Log.e(TAG, "Failed to configure opened camera ${camera.id}", e)
                if (openCameraDevice === camera) onCameraFailed()
            }
        }

        override fun onDisconnected(camera: CameraDevice) {
            Log.d(TAG, "Disconnected: ${camera.id}")
            if (generation == openGeneration && camera.id == activeCameraId) {
                // Opens again, with the camera that is now selected, only if someone watches.
                onCameraFailed()
            }
        }

        override fun onError(camera: CameraDevice, error: Int) {
            Log.w(TAG, "Camera ${camera.id} failed with error $error, closing it")
            if (generation == openGeneration && camera.id == activeCameraId) onCameraFailed()
        }
    }

    override fun onDestroy() {
        stoppedByUser.set(true)
        super.onDestroy()
        try { availabilityCallback?.let { cameraManager.unregisterAvailabilityCallback(it) } } catch (_: Throwable) {}
        closeActiveCamera()
        for (h in handlerThreads) h.quit()
        handlerThreads.clear()
        // The process is killed below before this finishes, and does not need
        // to; it is here so the code stays right if the kill ever goes.
        webRtc.peek()?.release()
        serverThread?.interrupt()
        cameraThread?.quit()
        cameraHandler = null
        stopForeground(true)
        notificationManager?.cancel(ID)
        unregisterReceiver(receiver)
        releaseLocks()
        android.os.Process.killProcess(android.os.Process.myPid())
    }

    private class ServerThread(
        private val webRtc: () -> WebRTCManager?,
        private val settings: () -> CameraSettings,
        private val onDemand: (snapshotJoined: Boolean) -> Unit
    ) : Thread() {
        init {
            name = "beam_camera_server"
            isDaemon = true
        }

        override fun run() {
            Process.setThreadPriority(-10)
            try {
                val socket = ServerSocket(PORT)
                while (!isInterrupted) {
                    val sock = socket.accept()
                    // Reading the request line blocks on a silent client, so
                    // it happens off the accept loop.
                    REQUEST_POOL.execute { handleRequest(sock) }
                }
                socket.close()
            } catch (e: Exception) {
                throw RuntimeException(e)
            }
        }

        // Reads the request line and headers and routes the socket: a /torch
        // or /webrtc request is answered here, anything else becomes a stream
        // or snapshot handler. The headers are read for every route: closing a
        // socket with request bytes unread resets the connection, which throws
        // away any reply still being sent, such as a snapshot's JPEG.
        // A client that sends no line within REQUEST_TIMEOUT_MS, or closes
        // first, is just closed. Nothing may escape: an uncaught throwable on
        // a pool thread would kill the whole :camera process.
        private fun handleRequest(sock: Socket) {
            var handedOver = false
            try {
                // Nagle's algorithm batches small writes to wait for an ACK,
                // adding latency to every single frame (headers + JPEG body
                // are separate write() calls) — not needed on a streaming
                // connection like this one.
                sock.tcpNoDelay = true
                sock.soTimeout = REQUEST_TIMEOUT_MS
                val input = sock.getInputStream()
                val requestLine = CameraHttp.readLine(input) ?: return
                // Null when they are cut off or too long: only /webrtc needs
                // them, the other routes are served as before.
                val headers = CameraHttp.readHeaders(input)
                val torch = CameraHttp.torchAction(requestLine)
                if (torch != null) {
                    answerTorch(sock, torch, settings().cameraId)
                } else if (CameraHttp.isWebRtcRequest(requestLine)) {
                    answerWebRtc(sock, requestLine, headers, webRtc())
                } else {
                    CameraHandlerThread(sock, requestLine, onDemand)
                    handedOver = true
                }
            } catch (e: Exception) {
                Log.w(TAG, "Dropped a camera request: $e")
            } finally {
                if (!handedOver) try { sock.close() } catch (_: IOException) {}
            }
        }
    }

    private class CameraHandlerThread(
        sock: Socket,
        requestLine: String,
        private val onDemand: (snapshotJoined: Boolean) -> Unit
    ) : HandlerThread("beam_camera_handler", -10) {
        val socket: Socket = sock
        // Buffered so the boundary/headers/JPEG-body writes for one frame
        // coalesce into a single flush() instead of 3-4 separate small
        // writes (each its own TCP segment without Nagle) — fewer syscalls,
        // less latency variance. 64KB comfortably covers a whole frame at
        // any of the resolution presets, so the buffer is rarely bypassed.
        val out: OutputStream = BufferedOutputStream(sock.outputStream, 64 * 1024)
        val oneShot: Boolean
        val handler: Handler
        val framesInFlight = AtomicBoolean(false)

        init {
            oneShot = CameraHttp.isSnapshotRequest(requestLine)

            start()
            handler = Handler(looper)
            handler.post {
                try {
                    // The snapshot response's headers need Content-Length, so
                    // they're written once the frame size is known, in
                    // deliverFrame() below — not here.
                    if (!oneShot) {
                        out.write(CameraHttp.STREAM_HEADERS.toByteArray())
                        out.flush()
                    }
                    handlerThreads.add(this@CameraHandlerThread)
                    onDemand(oneShot)
                    // Delivering the frame quits this thread, which drops the timeout.
                    if (oneShot) handler.postDelayed({ answerUnavailable() }, CameraDemand.SNAPSHOT_TIMEOUT_MS)
                } catch (e: Exception) {
                    Log.e(name, "Failed to write headers", e)
                    quit()
                }
            }
        }

        // A snapshot that got no frame in time (the camera is refused, or failed and
        // waits for its retry) is answered 503, not held open for good.
        private fun answerUnavailable() {
            Log.w(name, "No frame for a snapshot within ${CameraDemand.SNAPSHOT_TIMEOUT_MS} ms, answering 503")
            try {
                out.write(CameraHttp.statusResponse(503))
                out.flush()
            } catch (_: Exception) {}
            quit()
        }

        override fun quit(): Boolean {
            try { socket.close() } catch (_: Exception) {}
            if (handlerThreads.remove(this@CameraHandlerThread)) onDemand(false)
            return super.quit()
        }
    }
}

// The flash as an on/off switch for Moonraker's http power device. Only
// the phone itself (Moonraker runs on it) may use it: the stream is open
// to the LAN, a light switch should not be.
private fun answerTorch(sock: Socket, action: CameraHttp.TorchAction, pinnedId: String?) {
    try {
        sock.use {
            val supported = CameraFlash.isSupportedForSelectedCamera(KlipperApp.INSTANCE, pinnedId)
            val current = Prefs.isFlashlightEnabled
            val next = CameraHttp.nextTorchState(action, current)
            val reply = when {
                !sock.inetAddress.isLoopbackAddress -> CameraHttp.torchResponse(403, current, supported)
                next && !supported -> CameraHttp.torchResponse(409, false, false)
                else -> {
                    if (next != current) {
                        // Prefs now, so a status request right after already sees it
                        Prefs.isFlashlightEnabled = next
                        KlipperApp.INSTANCE.sendBroadcast(
                            Intent(CameraService.ACTION_TOGGLE_FLASHLIGHT).putExtra(CameraService.KEY_FLASHLIGHT, next),
                            KlipperApp.PERMISSION)
                    }
                    CameraHttp.torchResponse(200, next, supported)
                }
            }
            sock.getOutputStream().apply { write(reply.toByteArray()); flush() }
        }
    } catch (e: Exception) {
        Log.e("beam_camera", "Failed to answer a torch request", e)
    }
}
