# Transport to the screen through the MCU's USART3 passthrough.
#
# Needs firmware built with dwin_uart.c (the dwin_* commands).
import collections
import logging

from .screen import TAIL

# One dwin_write holds at most 48 bytes; the MCU ring holds 512.
CHUNK = 48
# How long to wait for the ring to drain, and for the screen to answer.
WRITE_TIMEOUT = 1.0
REPLY_TIMEOUT = 1.0
POLL = 0.005
# Sent only when no timed message is due, as Klipper's own displays do, so a
# screen burst never holds back a beep-off, a step or a homing timeout.
BACKGROUND_PRIORITY_CLOCK = 0x7fffffff00000000


class Link:
    """Writes to the screen, tracking the MCU ring's free space locally.

    A query costs a round trip, so one is made only when the next chunk does
    not fit in the credit already known. The ring only drains between queries,
    so the local count is a lower bound and never over-spends.
    """

    def __init__(self, printer, mcu, baud):
        self.printer = printer
        self.reactor = printer.get_reactor()
        self.mcu = mcu
        self.oid = mcu.create_oid()
        mcu.add_config_cmd("config_dwin oid=%d baud=%d" % (self.oid, baud))
        # Klipper takes the response's whole format, Kalico its name.
        if hasattr(mcu, "register_serial_response"):
            mcu.register_serial_response(
                self._on_received, "dwin_received oid=%c data=%*s", self.oid)
        else:
            mcu.register_response(self._on_received, "dwin_received", self.oid)
        mcu.register_config_callback(self._build_config)
        self.write_cmd = self.query_cmd = self.knob_cmd = None
        self._knob_pins = None
        self.free = 0
        self._overflowed = False
        # Filled on the serial thread, only while a request waits for its
        # reply, so nothing piles up between requests. Drained on the reactor.
        self._listening = False
        self._rx_chunks = collections.deque()
        self._rx = b""

    def add_knob(self, pins):
        """Have the firmware read the knob after a shutdown, on `pins` (as
        parse_pin gives them: encoder a, encoder b, click). Call before the MCU
        is configured."""
        self._knob_pins = pins

    @property
    def reads_knob(self):
        """Whether read_knob works: known once the MCU is configured."""
        return self.knob_cmd is not None

    def read_knob(self):
        """The firmware's running (steps, clicks) counts; it counts only while
        it is shut down."""
        params = self.knob_cmd.send([self.oid])
        return params["steps"], params["clicks"]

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
        if self._knob_pins:
            self._build_knob(cq)

    def _build_knob(self, cq):
        # Looked up first: firmware from before the knob reader would refuse
        # the config command, and klippy would not start.
        if self.mcu.try_lookup_command("dwin_knob_query oid=%c") is None:
            logging.info("dwin_display: the firmware cannot read the knob after a shutdown")
            return
        pull_up = sum(1 << i for i, pin in enumerate(self._knob_pins) if pin["pullup"] > 0)
        invert = sum(1 << i for i, pin in enumerate(self._knob_pins) if pin["invert"])
        a_pin, b_pin, click_pin = (pin["pin"] for pin in self._knob_pins)
        self.mcu.add_config_cmd(
            "config_dwin_knob oid=%d a_pin=%s b_pin=%s click_pin=%s pull_up=%d invert=%d"
            % (self.oid, a_pin, b_pin, click_pin, pull_up, invert))
        self.knob_cmd = self.mcu.lookup_query_command(
            "dwin_knob_query oid=%c",
            "dwin_knob oid=%c steps=%hi clicks=%c",
            oid=self.oid,
            cq=cq,
        )

    def _on_received(self, params):
        if self._listening:
            self._rx_chunks.append(bytes(params["data"]))

    def _query(self):
        state = self.query_cmd.send([self.oid],
                                    reqclock=BACKGROUND_PRIORITY_CLOCK)
        self.free = state["free"]
        if state["overflow"]:
            self._overflowed = True

    def _reserve(self, need):
        deadline = self.reactor.monotonic() + WRITE_TIMEOUT
        while self.free < need:
            self._query()
            if self.free >= need:
                return
            if self.reactor.monotonic() > deadline:
                raise self.printer.command_error(
                    "dwin_display: screen buffer stayed full"
                )
            self.reactor.pause(self.reactor.monotonic() + POLL)

    def flush(self, data):
        """Send data in order, packed into 48-byte writes.

        Frames are not aligned to writes: the MCU ring keeps byte order, so a
        frame may span two writes. Ends with a query, which also reports
        whether the MCU dropped a write. Returns False if it did, in which
        case the screen is missing part of what was sent.
        """
        self._overflowed = False
        for i in range(0, len(data), CHUNK):
            piece = data[i:i + CHUNK]
            self._reserve(len(piece))
            self.write_cmd.send([self.oid, piece],
                                reqclock=BACKGROUND_PRIORITY_CLOCK)
            self.free -= len(piece)
        self._query()
        if self._overflowed:
            logging.warning("dwin_display: MCU ring overflowed, a write was dropped")
        return not self._overflowed

    def _replies(self):
        """Pop complete replies from the receive buffer; keep a partial tail."""
        while self._rx_chunks:
            self._rx += self._rx_chunks.popleft()
        replies = []
        while TAIL in self._rx:
            reply, _, self._rx = self._rx.partition(TAIL)
            replies.append(reply)
        return replies

    def request(self, data, cmd):
        """Send data and wait for the screen's AA <cmd> 'O' 'K' reply.

        Listening starts before the send, since the reply can arrive while
        the flush is still querying; bytes from before the request are
        dropped.
        """
        self._rx_chunks.clear()
        self._rx = b""
        self._listening = True
        try:
            self.flush(data)
            ok = bytes([0xAA, cmd]) + b"OK"
            deadline = self.reactor.monotonic() + REPLY_TIMEOUT
            while True:
                # Searched for, not matched at the start: like Marlin, skip
                # noise before the reply.
                if any(ok in reply for reply in self._replies()):
                    return True
                if self.reactor.monotonic() > deadline:
                    return False
                self.reactor.pause(self.reactor.monotonic() + 0.02)
        finally:
            self._listening = False
