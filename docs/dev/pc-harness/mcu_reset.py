"""Reset the MCU so klippy can start on a different config.

A klippy that connects to an MCU configured by an earlier run fails with a CRC mismatch, and its own
automated reset does not clear it. Run this first: mcu_reset.py <harness-dir>.
"""
import sys

sys.path.insert(0, sys.argv[1])
from klippy import reactor, serialhdl  # noqa: E402

PORT = "/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0"


def main() -> None:
    r = reactor.Reactor()
    ser = serialhdl.SerialReader(r)

    def run(_eventtime: float) -> None:
        ser.connect_uart(PORT, 250000)
        ser.send("reset")
        r.pause(r.monotonic() + 0.3)
        ser.disconnect()
        r.end()

    r.register_callback(run)
    r.run()


main()
