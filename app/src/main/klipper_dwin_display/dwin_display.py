# Minimal host side of the DWIN (Ender-3 V2 class) screen on the Voxelab Aquila.
#
# Needs the firmware built by scripts/build_aquila_dwin_firmware.sh, which adds
# the dwin_* commands that pass bytes through to USART3 (PB10/PB11).
# On klippy:ready it handshakes with the screen and draws one test screen.
import collections
import logging

TAIL = b"\xcc\x33\xc3\x3c"
# One dwin_write holds at most 48 bytes; the MCU ring holds 512.
CHUNK = 48
WHITE, BLACK = 0xFFFF, 0x0000
ICON_LIB_ID = 9  # MRiscoC DWIN_SET (9.ICO), as ProUI's drawIcon uses
ICON_LOGO = 0
# ProUI waits this long after power-up before it talks to the screen.
STARTUP_DELAY = 0.75
HANDSHAKE_TIMEOUT = 1.0
WRITE_TIMEOUT = 1.0


def _frame(cmd, *args):
    return b"\xaa" + bytes([cmd]) + b"".join(args) + TAIL


def _word(value):
    return value.to_bytes(2, "big")


def handshake_frame():
    return _frame(0x00)


def direction_frame():
    # Portrait, 272x480, as ProUI sets it.
    return _frame(0x34, b"\x5a\xa5\x01")


def clear_frame(color):
    return _frame(0x01, _word(color))


def string_frame(font, color, bg, x, y, text):
    # 0x40 asks the screen to fill the text background.
    return _frame(
        0x11,
        bytes([0x40 | font]),
        _word(color),
        _word(bg),
        _word(x),
        _word(y),
        text.encode("ascii"),
    )


def icon_frame(x, y, icon_id):
    # Bit 5 (BFI) of the library byte is what ProUI sets for every icon.
    return _frame(
        0x23, _word(x), _word(y), bytes([0x20 | ICON_LIB_ID, icon_id])
    )


def update_frame():
    return _frame(0x3D)


class DwinDisplay:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        # Not mcu.get_printer_mcu: Klipper and Kalico import that module
        # differently, and this extra ships to both.
        mcu_name = config.get("mcu", "mcu")
        self.mcu = self.printer.lookup_object(
            "mcu" if mcu_name == "mcu" else "mcu " + mcu_name
        )
        baud = config.getint("baud", 115200, minval=9600)
        self.oid = self.mcu.create_oid()
        self.mcu.add_config_cmd("config_dwin oid=%d baud=%d" % (self.oid, baud))
        self.mcu.register_response(self._on_received, "dwin_received", self.oid)
        self.mcu.register_config_callback(self._build_config)
        self.write_cmd = self.query_cmd = None
        # Filled on the serial thread, drained on the reactor.
        self.rx_chunks = collections.deque()
        self.printer.register_event_handler("klippy:ready", self._on_ready)

    def _build_config(self):
        # One queue for both, so a write is never reordered past its query.
        cq = self.mcu.alloc_command_queue()
        self.write_cmd = self.mcu.lookup_command(
            "dwin_write oid=%c data=%*s", cq=cq
        )
        self.query_cmd = self.mcu.lookup_query_command(
            "dwin_query oid=%c",
            "dwin_state oid=%c free=%hu overflow=%c",
            oid=self.oid,
            cq=cq,
        )

    def _on_received(self, params):
        self.rx_chunks.append(bytes(params["data"]))

    def _on_ready(self):
        self.reactor.register_timer(
            self._draw_test_screen, self.reactor.monotonic() + STARTUP_DELAY
        )

    def _send(self, data):
        """Write bytes, each piece only once the MCU ring has room for it."""
        for i in range(0, len(data), CHUNK):
            piece = data[i:i + CHUNK]
            deadline = self.reactor.monotonic() + WRITE_TIMEOUT
            while self.query_cmd.send([self.oid])["free"] < len(piece):
                if self.reactor.monotonic() > deadline:
                    raise self.printer.command_error(
                        "dwin_display: screen buffer stayed full"
                    )
                self.reactor.pause(self.reactor.monotonic() + 0.005)
            self.write_cmd.send([self.oid, piece])

    def _send_logged(self, frame):
        logging.info("dwin_display: send %s", frame.hex(" "))
        self._send(frame)

    def _wait_for_reply(self, cmd):
        """Wait for the screen's reply to cmd; replies end in TAIL."""
        rx = b""
        deadline = self.reactor.monotonic() + HANDSHAKE_TIMEOUT
        while self.reactor.monotonic() < deadline:
            while self.rx_chunks:
                rx += self.rx_chunks.popleft()
            while TAIL in rx:
                reply, _, rx = rx.partition(TAIL)
                if reply[:2] == bytes([0xAA, cmd]) and reply[2:4] == b"OK":
                    return True
            self.reactor.pause(self.reactor.monotonic() + 0.02)
        return False

    def _draw_test_screen(self, eventtime):
        try:
            self._send_logged(handshake_frame())
            if not self._wait_for_reply(0x00):
                logging.warning("dwin_display: no handshake reply from screen")
                return self.reactor.NEVER
            logging.info("dwin_display: handshake ok")
            frames = [
                direction_frame(),
                clear_frame(BLACK),
                string_frame(3, WHITE, BLACK, 40, 300, "KlipPocket"),
                icon_frame(71, 52, ICON_LOGO),
                update_frame(),
            ]
            for frame in frames:
                self._send_logged(frame)
        except self.printer.command_error:
            logging.exception("dwin_display: drawing failed")
        return self.reactor.NEVER


def load_config(config):
    return DwinDisplay(config)
