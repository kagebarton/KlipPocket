package ru.ytkab0bp.beamklipper.utils

// Holds something (a Wi-Fi lock) while it is wanted, and for graceSeconds after it stops being
// wanted, so a viewer that reconnects soon finds it still held. Free of Android so it can be
// unit-tested: acquire and release do the holding, schedule runs a block after a delay and
// returns a way to cancel it, or null when it can't (nothing is held then for longer than needed).
// Not thread-safe: every call, and every scheduled block, must run on one thread.
class LingeringHold(
    private val graceSeconds: Long,
    private val acquire: () -> Unit,
    private val release: () -> Unit,
    private val schedule: (delaySeconds: Long, block: () -> Unit) -> (() -> Unit)?
) {
    private var held = false
    private var closed = false
    private var cancelPending: (() -> Unit)? = null
    // Tells a pending release from one that was cancelled after it was already queued
    private var generation = 0

    val isHeld: Boolean get() = held

    // Something needs the hold: cancel a pending release, and acquire if it isn't held.
    fun want() {
        if (closed) return
        cancelRelease()
        if (!held) {
            held = true
            acquire()
        }
    }

    // Nothing needs the hold now: release it after the grace period, unless want comes first.
    // A release that is already pending keeps its time.
    fun idle() {
        if (!held || cancelPending != null) return
        val mine = ++generation
        val cancel = schedule(graceSeconds) {
            if (generation == mine) {
                cancelPending = null
                releaseNow()
            }
        }
        if (cancel == null) releaseNow() else cancelPending = cancel
    }

    // Releases at once and refuses to hold again
    fun close() {
        closed = true
        cancelRelease()
        releaseNow()
    }

    private fun cancelRelease() {
        generation++
        cancelPending?.invoke()
        cancelPending = null
    }

    private fun releaseNow() {
        if (!held) return
        held = false
        release()
    }
}
