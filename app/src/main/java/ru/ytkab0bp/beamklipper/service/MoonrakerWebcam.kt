package ru.ytkab0bp.beamklipper.service

import ru.ytkab0bp.beamklipper.utils.CameraStreams
import java.io.File
import java.io.FileOutputStream
import java.io.IOException

// Tells Fluidd and Mainsail about the camera by writing Moonraker's webcam
// include file next to moonraker.conf. Runs in the main process before each
// printer start: a :moonraker_N process can outlive a stop, and so may not
// see the current switches.
object MoonrakerWebcam {
    private const val MOONRAKER_CONF = "moonraker.conf"

    // Writes the include file for [service] (null: no camera) and makes sure an
    // existing moonraker.conf includes it. A moonraker.conf that does not exist
    // yet gets the include from the bundled template. Throws IOException.
    fun write(configDir: File, service: CameraStreams.Service?, host: String) {
        if (!configDir.isDirectory && !configDir.mkdirs()) throw IOException("Cannot create $configDir")
        writeIfChanged(File(configDir, MoonrakerConfig.WEBCAM_INCLUDE), MoonrakerConfig.webcamConfig(service, host))
        val conf = File(configDir, MOONRAKER_CONF)
        if (conf.exists()) writeIfChanged(conf, MoonrakerConfig.withWebcamInclude(read(conf)))
    }

    // Latin-1 maps bytes to chars one to one, so the user's file survives a
    // round trip byte for byte whatever its encoding.
    private fun read(file: File) = String(file.readBytes(), Charsets.ISO_8859_1)

    // Skips identical content (the modification time stays), otherwise writes a
    // temp file, forces it to disk and renames it over the target, so a reset
    // leaves the old file or the new one, never an empty one.
    private fun writeIfChanged(target: File, text: String) {
        val bytes = text.toByteArray(Charsets.ISO_8859_1)
        if (target.exists() && target.readBytes().contentEquals(bytes)) return
        val tmp = File(target.parentFile, target.name + ".tmp")
        try {
            FileOutputStream(tmp).use {
                it.write(bytes)
                it.fd.sync()
            }
            if (!tmp.renameTo(target)) throw IOException("Cannot replace $target")
        } finally {
            tmp.delete()
        }
    }
}
