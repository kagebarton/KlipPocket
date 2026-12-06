# Host side of the DWIN (Ender-3 V2 class) screen on the Voxelab Aquila.
#
# Needs the firmware built by scripts/build_aquila_dwin_firmware.sh, which adds
# the dwin_* commands that pass bytes through to USART3 (PB10/PB11).
# Plan: docs/dev/dwin-ui-plan.md.
import logging
import time

from . import screens, state
from .link import Link
from .screen import TAIL, Screen

# ProUI waits this long after power-up before it talks to the screen.
STARTUP_DELAY = 0.75
# Status fields are refreshed this often (seconds).
TICK = 1.0
# Drawing errors in a row before the screen is given up on.
MAX_FAILURES = 5


class DwinDisplay:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        # Not mcu.get_printer_mcu: Klipper and Kalico import that module
        # differently, and this extra ships to both.
        mcu_name = config.get("mcu", "mcu")
        mcu = self.printer.lookup_object(
            "mcu" if mcu_name == "mcu" else "mcu " + mcu_name
        )
        baud = config.getint("baud", 115200, minval=9600)
        self.link = Link(self.printer, mcu, baud)
        self._greeted = False
        # What the screen shows: the page, and the snapshot its fields came
        # from. No page means the next tick draws everything.
        self._page = None
        self._snap = None
        self._failures = 0
        self.printer.register_event_handler("klippy:ready", self._on_ready)

    def _on_ready(self):
        self.reactor.register_timer(
            self._tick, self.reactor.monotonic() + STARTUP_DELAY
        )

    def _tick(self, eventtime):
        # Any exception, not just command_error: one that reaches the reactor
        # shuts the printer down, and a screen is not worth a failed print.
        try:
            screen = Screen()
            if not self._greeted:
                if not self._greet(screen):
                    return self.reactor.NEVER
            self._refresh(screen, eventtime)
            self._greeted = True
            self._failures = 0
        except Exception:
            self._failures += 1
            # The screen may hold half a draw: start the next one from scratch.
            self._page = None
            if self._failures >= MAX_FAILURES:
                logging.exception(
                    "dwin_display: drawing failed %d times, screen stopped", self._failures
                )
                return self.reactor.NEVER
            logging.exception("dwin_display: drawing failed, will redraw")
        return eventtime + TICK

    def _greet(self, screen):
        """Handshake; queue the portrait frame so it shares the first flush."""
        screen.handshake()
        if not self.link.request(screen.take(), 0x00):
            logging.warning("dwin_display: no handshake reply from screen")
            return False
        logging.info("dwin_display: handshake ok")
        screen.set_portrait()
        return True

    def _refresh(self, screen, eventtime):
        """Bring the screen up to date: a whole page, or just what changed.

        If the MCU dropped a write, all of it is sent once more, led by a
        bare TAIL: the drop may have cut a frame short, and the screen would
        read the redraw's first frame as that frame's end. A delta is safe to
        repeat, since every field is drawn absolutely.
        """
        t0 = time.monotonic()
        snap = state.read(self.printer, eventtime)
        page = screens.page_for(snap)
        whole = page != self._page
        if whole:
            screens.draw_page(screen, page, snap)
        else:
            screens.changes(screen, page, snap, self._snap)
            if screen.pending:
                screen.update()
        data = screen.take()
        t1 = time.monotonic()
        if data:
            ok = self.link.flush(data)
            # Whole pages are rare and worth seeing; updates run every second.
            logging.log(
                logging.INFO if whole else logging.DEBUG,
                "dwin_display: %s%s: %d bytes, built in %.0f ms, sent in %.0f ms",
                page, "" if whole else " update", len(data),
                (t1 - t0) * 1000, (time.monotonic() - t1) * 1000,
            )
            if not ok and not self.link.flush(TAIL + data):
                logging.error("dwin_display: %s still incomplete after a redraw", page)
                self._page = None
                return
        self._page, self._snap = page, snap


def load_config(config):
    return DwinDisplay(config)
