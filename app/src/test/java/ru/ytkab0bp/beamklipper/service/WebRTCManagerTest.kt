package ru.ytkab0bp.beamklipper.service

import org.junit.Assert.assertEquals
import org.junit.Test

class WebRTCManagerTest {
    @Test
    fun `a side the encoder would refuse is rounded down to a multiple of 16`() {
        assertEquals(1072, WebRTCManager.encodableSize(1080))
        assertEquals(352, WebRTCManager.encodableSize(360))
    }

    @Test
    fun `a multiple of 16 is kept`() {
        for (size in listOf(480, 640, 720, 960, 1280, 1440, 1920)) {
            assertEquals(size, WebRTCManager.encodableSize(size))
        }
    }
}
