package ru.ytkab0bp.beamklipper.service

import ru.ytkab0bp.beamklipper.utils.CameraStreams
import java.util.regex.Pattern

// Rules for the moonraker.conf each instance gets, free of Android.
object MoonrakerConfig {
    const val DEFAULT_PORT = 7125

    // The file KlipPocket writes the camera's [webcam] section to, and that
    // moonraker.conf includes.
    const val WEBCAM_INCLUDE = "klippocket_webcam.conf"
    private const val WEBCAM_INCLUDE_LINE = "[include $WEBCAM_INCLUDE]"

    // "port: 7125" as written by the bundled template.
    @JvmField
    val PORT_PATTERN: Pattern = Pattern.compile("port: (\\d+)")

    fun portOf(configText: String): Int? {
        val m = PORT_PATTERN.matcher(configText)
        return if (m.find()) m.group(1).toIntOrNull() else null
    }

    // Every instance runs its own Moonraker, so each needs its own port: the
    // first one from 7125 up that no other instance's config already uses.
    fun nextFreePort(used: Set<Int>, start: Int = DEFAULT_PORT): Int {
        var port = start
        while (port in used) port++
        return port
    }

    fun render(
        template: String,
        klippyUds: String,
        port: Int,
        timelapseFramePath: String,
        timelapseOutput: String
    ): String = template
        .replace("\${KLIPPY_UDS}", klippyUds)
        .replace("\${MOONRAKER_PORT}", port.toString())
        .replace("\${TIMELAPSE_FRAME_PATH}", timelapseFramePath)
        .replace("\${TIMELAPSE_OUTPUT}", timelapseOutput)

    // The contents of the include file. [host] is the phone's LAN address: a
    // relative URL would resolve to Moonraker's own port, not the camera's. The
    // name "klippocket" keeps the webcam's uid stable when the stream changes.
    // Rotation is left at 0 because the phone already turns the picture.
    fun webcamConfig(service: CameraStreams.Service?, host: String, port: Int = CameraService.PORT): String {
        val header = "# Written by KlipPocket before every printer start, from Settings > Camera.\n" +
            "# Changes made here are lost. To hide the camera, turn off its streams in the app.\n"
        if (service == null) return header
        val stream = when (service) {
            CameraStreams.Service.WEBRTC -> "http://$host:$port/webrtc"
            CameraStreams.Service.MJPEG -> "http://$host:$port/webcam/?action=stream"
        }
        return header + "[webcam klippocket]\n" +
            "service: ${service.moonrakerName}\n" +
            "stream_url: $stream\n" +
            "snapshot_url: http://$host:$port/webcam/?action=snapshot\n"
    }

    // [text] with the include line for the webcam file added at the end, unless
    // a line equal to it is already there. Nothing else changes.
    fun withWebcamInclude(text: String): String {
        if (text.lineSequence().any { it.trim().equals(WEBCAM_INCLUDE_LINE, ignoreCase = true) }) return text
        val separator = if (text.isEmpty() || text.endsWith("\n")) "" else "\n"
        return "$text$separator\n$WEBCAM_INCLUDE_LINE\n"
    }
}
