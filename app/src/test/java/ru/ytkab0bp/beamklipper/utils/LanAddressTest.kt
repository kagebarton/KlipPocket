package ru.ytkab0bp.beamklipper.utils

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import ru.ytkab0bp.beamklipper.utils.LanAddress.Candidate

class LanAddressTest {
    private fun c(name: String, address: String) = Candidate(name, address)

    @Test
    fun `wifi beats cellular and ethernet`() {
        val list = listOf(c("rmnet_data0", "10.20.30.40"), c("eth0", "192.168.1.9"), c("wlan0", "192.168.1.3"))
        assertEquals("192.168.1.3", LanAddress.pick(list, null))
    }

    @Test
    fun `ethernet beats another private address`() {
        val list = listOf(c("tun0", "10.8.0.2"), c("eth0", "192.168.1.9"))
        assertEquals("192.168.1.9", LanAddress.pick(list, null))
    }

    @Test
    fun `another private address is used when it is not cellular`() {
        assertEquals("172.16.5.5", LanAddress.pick(listOf(c("ap0", "172.16.5.5")), null))
        assertEquals("10.8.0.2", LanAddress.pick(listOf(c("rmnet0", "10.1.1.1"), c("tun0", "10.8.0.2")), null))
    }

    @Test
    fun `loopback and link-local addresses are ignored`() {
        val list = listOf(c("wlan0", "127.0.0.1"), c("wlan1", "169.254.7.7"), c("eth0", "0.0.0.0"), c("wlan2", "not an address"))
        assertNull(LanAddress.onInterfaces(list))
        assertEquals("192.168.1.3", LanAddress.pick(list + c("eth1", "192.168.1.3"), null))
    }

    @Test
    fun `a public address on another interface is not a LAN address`() {
        assertNull(LanAddress.onInterfaces(listOf(c("tun0", "8.8.8.8"), c("ccmni1", "192.168.43.1"))))
    }

    @Test
    fun `cellular only falls back to the last known address`() {
        val list = listOf(c("rmnet_data0", "10.20.30.40"), c("ccmni0", "192.168.9.9"))
        assertEquals("192.168.1.3", LanAddress.pick(list, "192.168.1.3"))
    }

    @Test
    fun `nothing at all gives no address, never loopback`() {
        assertNull(LanAddress.pick(emptyList(), null))
        assertNull(LanAddress.pick(listOf(c("lo", "127.0.0.1")), null))
    }

    @Test
    fun `an address on an interface beats the last known one`() {
        assertEquals("192.168.1.50", LanAddress.pick(listOf(c("wlan0", "192.168.1.50")), "192.168.1.3"))
    }
}
