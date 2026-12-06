# Host side of the DWIN (Ender-3 V2 class) screen on the Voxelab Aquila.
#
# Needs the firmware built by scripts/build_aquila_dwin_firmware.sh, which adds
# the dwin_* commands that pass bytes through to USART3 (PB10/PB11).
# Plan: docs/dev/dwin-ui-plan.md.
import logging
import time

from . import screens
from .link import Link
from .screen import Screen

# ProUI waits this long after power-up before it talks to the screen.
STARTUP_DELAY = 0.75
# One redraw is allowed if the MCU reports it dropped part of a draw.
REDRAW_TRIES = 2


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
        self.printer.register_event_handler("klippy:ready", self._on_ready)

    def _on_ready(self):
        self.reactor.register_timer(
            self._start, self.reactor.monotonic() + STARTUP_DELAY
        )

    def _start(self, eventtime):
        try:
            screen = Screen()
            screen.handshake()
            self.link.flush(screen.take())
            if not self.link.wait_for_ok(0x00):
                logging.warning("dwin_display: no handshake reply from screen")
                return self.reactor.NEVER
            logging.info("dwin_display: handshake ok")
            screen.set_portrait()
            self.link.flush(screen.take())
            self._draw(screen, screens.main_menu)
        except self.printer.command_error:
            logging.exception("dwin_display: drawing failed")
        return self.reactor.NEVER

    def _draw(self, screen, draw_screen):
        """Build and send one full screen, redrawing if the MCU dropped bytes."""
        for _ in range(REDRAW_TRIES):
            t0 = time.monotonic()
            draw_screen(screen)
            data = screen.take()
            t1 = time.monotonic()
            ok = self.link.flush(data)
            t2 = time.monotonic()
            logging.info(
                "dwin_display: %s: %d bytes, built in %.0f ms, sent in %.0f ms",
                draw_screen.__name__, len(data), (t1 - t0) * 1000, (t2 - t1) * 1000,
            )
            if ok:
                return
        logging.error("dwin_display: %s still incomplete after a redraw", draw_screen.__name__)


def load_config(config):
    return DwinDisplay(config)
