package ru.ytkab0bp.beamklipper.utils

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class LingeringHoldTest {
    // A clock the test moves by hand: scheduled blocks run when it passes their time, unless
    // cancelled. A cancelled block still queued is dropped, as ScheduledFuture.cancel does.
    private class Clock {
        var now = 0L
        val delays = mutableListOf<Long>()
        var cancels = 0
        var accepting = true
        private class Task(val at: Long, val block: () -> Unit) { var cancelled = false }
        private val tasks = mutableListOf<Task>()

        fun schedule(delay: Long, block: () -> Unit): (() -> Unit)? {
            if (!accepting) return null
            delays += delay
            val task = Task(now + delay, block)
            tasks += task
            return { task.cancelled = true; cancels++ }
        }

        fun advance(seconds: Long) {
            now += seconds
            for (task in tasks.filter { !it.cancelled && it.at <= now }) {
                tasks -= task
                task.block()
            }
        }
    }

    private val clock = Clock()
    private var acquires = 0
    private var releases = 0
    private val hold = LingeringHold(30, { acquires++ }, { releases++ }, clock::schedule)

    @Test
    fun `wanting acquires once, however often`() {
        hold.want()
        hold.want()
        assertTrue(hold.isHeld)
        assertEquals(1, acquires)
    }

    @Test
    fun `it is released only after the grace period`() {
        hold.want()
        hold.idle()
        clock.advance(29)
        assertTrue(hold.isHeld)
        assertEquals(0, releases)
        clock.advance(1)
        assertFalse(hold.isHeld)
        assertEquals(1, releases)
    }

    @Test
    fun `wanting again within the grace period cancels the release`() {
        hold.want()
        hold.idle()
        clock.advance(20)
        hold.want()
        clock.advance(60)
        assertTrue(hold.isHeld)
        assertEquals(1, acquires)
        assertEquals(0, releases)
    }

    @Test
    fun `the grace period starts over after it was cancelled`() {
        hold.want()
        hold.idle()
        clock.advance(20)
        hold.want()
        hold.idle()
        clock.advance(29)
        assertTrue(hold.isHeld)
        clock.advance(1)
        assertFalse(hold.isHeld)
        assertEquals(1, releases)
    }

    @Test
    fun `a release already pending keeps its time`() {
        hold.want()
        hold.idle()
        clock.advance(20)
        hold.idle()
        assertEquals(listOf(30L), clock.delays)
        clock.advance(10)
        assertFalse(hold.isHeld)
    }

    @Test
    fun `being idle when nothing is held does nothing`() {
        hold.idle()
        assertEquals(emptyList<Long>(), clock.delays)
        assertEquals(0, releases)
    }

    @Test
    fun `it can be acquired again after a release`() {
        hold.want()
        hold.idle()
        clock.advance(30)
        hold.want()
        assertTrue(hold.isHeld)
        assertEquals(2, acquires)
    }

    @Test
    fun `a release already queued when the viewer returns does not run`() {
        hold.want()
        hold.idle()
        // The scheduler had the release due, but the block that wants the hold ran first
        clock.now += 30
        hold.want()
        clock.advance(0)
        assertTrue(hold.isHeld)
        assertEquals(0, releases)
    }

    @Test
    fun `closing releases at once and cancels the pending release`() {
        hold.want()
        hold.idle()
        hold.close()
        assertFalse(hold.isHeld)
        assertEquals(1, releases)
        assertEquals(1, clock.cancels)
        clock.advance(60)
        assertEquals(1, releases)
    }

    @Test
    fun `a closed hold is not acquired again`() {
        hold.close()
        hold.want()
        assertFalse(hold.isHeld)
        assertEquals(0, acquires)
        assertEquals(0, releases)
    }

    @Test
    fun `when nothing can be scheduled it is released at once`() {
        clock.accepting = false
        hold.want()
        hold.idle()
        assertFalse(hold.isHeld)
        assertEquals(1, releases)
    }
}
