package ru.ytkab0bp.beamklipper.service

import ru.ytkab0bp.beamklipper.utils.CameraStreams
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

// Tells Fluidd and Mainsail about the camera by writing Moonraker's webcam
// include file next to moonraker.conf. [write] runs in the main process, before
// each printer start and when the phone's LAN address changes: a
// :moonraker_N process can outlive a stop, and so may not see the current
// switches. [ensureIncludeFile] runs before every Moonraker start.
object MoonrakerWebcam {
    private const val MOONRAKER_CONF = "moonraker.conf"

    // Writes the include file for [service] (null: no camera) at [host] (null:
    // no LAN address yet, so no camera either) and makes sure an existing
    // moonraker.conf includes it. A moonraker.conf that does not exist yet gets
    // the include from the bundled template. True when the include file
    // changed. Throws IOException.
    fun write(configDir: File, service: CameraStreams.Service?, host: String?): Boolean {
        if (!configDir.isDirectory && !configDir.mkdirs()) throw IOException("Cannot create $configDir")
        val changed = writeIfChanged(File(configDir, MoonrakerConfig.WEBCAM_INCLUDE), MoonrakerConfig.webcamConfig(service, host))
        val conf = File(configDir, MOONRAKER_CONF)
        if (conf.exists()) writeIfChanged(conf, MoonrakerConfig.withWebcamInclude(read(conf)))
        return changed
    }

    // Moonraker will not start when a file its config includes is missing, so
    // every Moonraker start makes sure this one exists: empty, with no camera,
    // if it has to. The main process writes the real entry, with the current
    // switches, before each printer start; creating the file only when it is
    // missing can never replace that entry. Throws IOException.
    fun ensureIncludeFile(configDir: File) {
        if (!configDir.isDirectory && !configDir.mkdirs()) throw IOException("Cannot create $configDir")
        File(configDir, MoonrakerConfig.WEBCAM_INCLUDE).createNewFile()
    }

    // Asks the Moonraker that reads [configDir]'s moonraker.conf to restart, so
    // it reads the camera entry again. Moonraker restarts inside its process,
    // so the watchdog does not see it. Not while a print is printing or paused:
    // false then, and when Moonraker cannot be reached. Blocks: not on the
    // main thread.
    fun restartMoonrakerUnlessPrinting(configDir: File): Boolean {
        val port = try {
            MoonrakerConfig.portOf(read(File(configDir, MOONRAKER_CONF)))
        } catch (_: IOException) {
            null
        } ?: MoonrakerConfig.DEFAULT_PORT
        val base = "http://127.0.0.1:$port"
        val state = try {
            request("$base/printer/objects/query?print_stats", "GET")
                ?.let { Regex("\"state\"\\s*:\\s*\"(\\w+)\"").find(it)?.groupValues?.get(1) }
        } catch (_: IOException) {
            return false
        }
        if (state == "printing" || state == "paused") return false
        return try {
            request("$base/server/restart", "POST") != null
        } catch (_: IOException) {
            false
        }
    }

    // The body of a 200 answer, else null. Moonraker trusts loopback clients.
    private fun request(url: String, method: String): String? {
        val conn = URL(url).openConnection() as HttpURLConnection
        try {
            conn.requestMethod = method
            conn.connectTimeout = 3000
            conn.readTimeout = 3000
            if (method == "POST") {
                conn.doOutput = true
                conn.outputStream.close()
            }
            if (conn.responseCode != HttpURLConnection.HTTP_OK) return null
            return conn.inputStream.bufferedReader().use { it.readText() }
        } finally {
            conn.disconnect()
        }
    }

    // Latin-1 maps bytes to chars one to one, so the user's file survives a
    // round trip byte for byte whatever its encoding.
    private fun read(file: File) = String(file.readBytes(), Charsets.ISO_8859_1)

    // Skips identical content (the modification time stays), otherwise writes a
    // temp file, forces it to disk and renames it over the target, so a reset
    // leaves the old file or the new one, never an empty one. The temp file's
    // name is its own, as the main and :moonraker_N processes can both write.
    // True when it wrote.
    private fun writeIfChanged(target: File, text: String): Boolean {
        val bytes = text.toByteArray(Charsets.ISO_8859_1)
        if (target.exists() && target.readBytes().contentEquals(bytes)) return false
        val tmp = File.createTempFile(target.name + ".", ".tmp", target.parentFile)
        try {
            FileOutputStream(tmp).use {
                it.write(bytes)
                it.fd.sync()
            }
            if (!tmp.renameTo(target)) throw IOException("Cannot replace $target")
            return true
        } finally {
            tmp.delete()
        }
    }
}
