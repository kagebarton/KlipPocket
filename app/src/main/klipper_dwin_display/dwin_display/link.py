# Transport to the screen through the MCU's USART3 passthrough.
#
# Needs the firmware from scripts/build_aquila_dwin_firmware.sh (dwin_* commands).
import collections
import logging

from .screen import TAIL

# One dwin_write holds at most 48 bytes; the MCU ring holds 512.
CHUNK = 48
# How long to wait for the ring to drain, and for the screen to answer.
WRITE_TIMEOUT = 1.0
REPLY_TIMEOUT = 1.0
POLL = 0.005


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
        mcu.register_response(self._on_received, "dwin_received", self.oid)
        mcu.register_config_callback(self._build_config)
        self.write_cmd = self.query_cmd = None
        self.free = 0
        self._overflowed = False
        # Filled on the serial thread, drained on the reactor.
        self._rx_chunks = collections.deque()
        self._rx = b""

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
        self._rx_chunks.append(bytes(params["data"]))

    def _query(self):
        state = self.query_cmd.send([self.oid])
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
            self.write_cmd.send([self.oid, piece])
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

    def wait_for_ok(self, cmd):
        """Wait for the screen's AA <cmd> 'O' 'K' reply."""
        deadline = self.reactor.monotonic() + REPLY_TIMEOUT
        while True:
            for reply in self._replies():
                if reply[:4] == bytes([0xAA, cmd]) + b"OK":
                    return True
            if self.reactor.monotonic() > deadline:
                return False
            self.reactor.pause(self.reactor.monotonic() + 0.02)
