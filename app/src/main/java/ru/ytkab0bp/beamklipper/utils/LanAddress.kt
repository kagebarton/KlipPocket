package ru.ytkab0bp.beamklipper.utils

import java.net.Inet4Address
import java.net.NetworkInterface
import java.net.SocketException

// The phone's address on the home LAN, which is what other devices must use to
// reach the camera. Free of Android except [candidates] and [resolve].
object LanAddress {
    data class Candidate(val interfaceName: String, val address: String)

    // The address to put in a URL: the best one on an interface, else the one
    // found last time, else none. Never loopback: other devices cannot reach it.
    fun pick(candidates: List<Candidate>, lastKnown: String?): String? =
        onInterfaces(candidates) ?: lastKnown

    // Wi-Fi first, then Ethernet, then any other private address that is not
    // the mobile network's. Loopback and link-local addresses never count.
    fun onInterfaces(candidates: List<Candidate>): String? =
        candidates.mapNotNull { c -> rank(c)?.let { it to c.address } }.minByOrNull { it.first }?.second

    private fun rank(c: Candidate): Int? {
        val o = octets(c.address) ?: return null
        if (o[0] == 0 || o[0] == 127 || (o[0] == 169 && o[1] == 254)) return null
        return when {
            c.interfaceName.startsWith("wlan") -> 0
            c.interfaceName.startsWith("eth") -> 1
            isCellular(c.interfaceName) -> null
            isPrivate(o) -> 2
            else -> null
        }
    }

    private fun isCellular(name: String) = name.startsWith("rmnet") || name.startsWith("ccmni")

    private fun isPrivate(o: List<Int>) =
        o[0] == 10 || (o[0] == 172 && o[1] in 16..31) || (o[0] == 192 && o[1] == 168)

    private fun octets(address: String): List<Int>? {
        val parts = address.split('.')
        if (parts.size != 4) return null
        val values = parts.map { it.toIntOrNull() ?: return null }
        return if (values.all { it in 0..255 }) values else null
    }

    // The IPv4 addresses of the interfaces that are up.
    fun candidates(): List<Candidate> = try {
        NetworkInterface.getNetworkInterfaces()?.toList().orEmpty()
            .filter { it.isUp && !it.isLoopback }
            .flatMap { nif ->
                nif.inetAddresses.toList().filterIsInstance<Inet4Address>()
                    .mapNotNull { a -> a.hostAddress?.let { Candidate(nif.name, it) } }
            }
    } catch (_: SocketException) {
        emptyList()
    }

    // The address now, remembered for the next time Wi-Fi is not up yet. Null
    // when there is none and none was ever found.
    fun resolve(): String? {
        val found = onInterfaces(candidates())
        if (found != null) {
            if (found != Prefs.lastLanHost) Prefs.lastLanHost = found
            return found
        }
        return pick(emptyList(), Prefs.lastLanHost)
    }
}
