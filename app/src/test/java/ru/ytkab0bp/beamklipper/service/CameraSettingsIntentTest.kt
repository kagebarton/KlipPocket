package ru.ytkab0bp.beamklipper.service

import android.content.Intent
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import ru.ytkab0bp.beamklipper.testing.TestApp
import ru.ytkab0bp.beamklipper.utils.CameraSettings

// The camera settings as the broadcast the app sends to the ":camera" process.
@RunWith(RobolectricTestRunner::class)
@Config(application = TestApp::class, sdk = [34])
class CameraSettingsIntentTest {
    @Test
    fun `a pinned camera's settings survive the broadcast`() {
        val settings = CameraSettings("1", 270, 1280, 960, 2f)
        val intent = CameraService.settingsIntent(settings)
        assertEquals(CameraService.ACTION_CAMERA_SETTINGS, intent.action)
        assertEquals(settings, CameraService.settingsFrom(intent))
    }

    @Test
    fun `auto leaves the camera id out and reads back as null`() {
        val settings = CameraSettings(null, 0, 640, 480, 1f)
        val intent = CameraService.settingsIntent(settings)
        assertFalse(intent.hasExtra("camera_id"))
        assertEquals(settings, CameraService.settingsFrom(intent))
    }

    @Test
    fun `a zoom below 1x is kept`() {
        val settings = CameraSettings(null, 90, 1920, 1080, 0.5f)
        assertEquals(settings, CameraService.settingsFrom(CameraService.settingsIntent(settings)))
    }

    @Test
    fun `a broadcast missing a number is ignored`() {
        assertNull(CameraService.settingsFrom(Intent(CameraService.ACTION_CAMERA_SETTINGS)))
        val intent = CameraService.settingsIntent(CameraSettings(null, 0, 640, 480, 1f)).also { it.removeExtra("width") }
        assertNull(CameraService.settingsFrom(intent))
        assertTrue(CameraService.settingsFrom(CameraService.settingsIntent(CameraSettings("0", 0, 640, 480, 1f))) != null)
    }
}
