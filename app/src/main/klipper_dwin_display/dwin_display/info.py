# The Info page's lines (Control > Info): versions, the machine, the link to its
# MCU and the phone's address. Read only while the page is up, so the address
# lookup does not run on every tick.
import os
import re
import socket

from .screens import MACHINE_NAME

# The app records the bundle it unpacked, addons_version included, in its files
# folder, four up from here (<files>/<engine>/klippy/extras/dwin_display). A PC
# has no such file.
BUNDLE_MARKER = os.path.join(
    os.path.dirname(__file__), *[os.pardir] * 4, ".bundle_installed_version")
# A documentation-only address (TEST-NET-1): a UDP connect to it sends nothing,
# and picks the address this host would send from.
ROUTE_PROBE = ("192.0.2.1", 9)
# The app's web ports: the KlipPocket Dashboard and Mainsail.
DASHBOARD_PORT, MAINSAIL_PORT = 4400, 4409
LINE_CHARS = 30
UNKNOWN = "---"


def _line(text):
    """Text cut or padded to a whole line, so a redraw covers the one before."""
    return text[:LINE_CHARS].ljust(LINE_CHARS)


def _pair(caption, value):
    """A caption at the left of a line and its value at the right."""
    return _line(caption + " " + value.rjust(LINE_CHARS - len(caption) - 1))


def _installed_addons():
    try:
        with open(BUNDLE_MARKER) as marker:
            found = re.search(r"_addons-([^_]+)", marker.read())
    except OSError:
        return UNKNOWN
    return found.group(1) if found else UNKNOWN


def _address():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(ROUTE_PROBE)
            return sock.getsockname()[0]
    except OSError:
        # No network, which the page shows.
        return UNKNOWN


def lines(printer, mcu, eventtime):
    """The page's lines, top to bottom. The versions get lines of their own:
    they are too long to share one with a caption."""
    status = mcu.get_status(eventtime)
    # Missing until the MCU's first statistics, about a second after it connects.
    link = status.get("last_stats", {})
    srtt = link.get("srtt")
    size = printer.lookup_object("toolhead").get_status(eventtime)["axis_maximum"]
    return (
        _line("Firmware"),
        _line("  " + printer.get_start_args()["software_version"]),
        _line("MCU"),
        _line("  " + status["mcu_version"]),
        _pair("KlipPocket", _installed_addons()),
        _pair("Machine", MACHINE_NAME),
        _pair("Bed", "%.0f x %.0f x %.0f" % tuple(size[:3])),
        _pair("Link srtt", UNKNOWN if srtt is None else "%.0f ms" % (srtt * 1000)),
        _pair("Bytes retransmit", str(link.get("bytes_retransmit", UNKNOWN))),
        _pair("Bytes invalid", str(link.get("bytes_invalid", UNKNOWN))),
        _pair("Address", _address()),
        _pair("Dashboard", ":%d" % DASHBOARD_PORT),
        _pair("Mainsail", ":%d" % MAINSAIL_PORT),
    )
