# The Info page's lines (Control > Info): versions, the machine, the link to its
# MCU and the host's address, and in the KlipPocket app its version and web
# ports. Read only while the page is up, so the address lookup does not run on
# every tick.
import os
import re
import socket

# The app records the bundle it unpacked, addons_version included, in its files
# folder, four up from here (<files>/<engine>/klippy/extras/dwin_display). No
# other host has such a file.
BUNDLE_MARKER = os.path.join(
    os.path.dirname(__file__), *[os.pardir] * 4, ".bundle_installed_version")
# A documentation-only address (TEST-NET-1): a UDP connect to it sends nothing,
# and picks the address this host would send from.
ROUTE_PROBE = ("192.0.2.1", 9)
# The app's web ports: the KlipPocket Dashboard and Mainsail.
DASHBOARD_PORT, MAINSAIL_PORT = 4400, 4409
UNKNOWN = "---"


def _installed_addons():
    """The app's addons version, UNKNOWN if its marker names none, or None
    outside the app."""
    try:
        with open(BUNDLE_MARKER) as marker:
            found = re.search(r"_addons-([^_]+)", marker.read())
    except OSError:
        return None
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
    """The page's lines, top to bottom, as (caption, value) pairs."""
    status = mcu.get_status(eventtime)
    # Missing until the MCU's first statistics, about a second after it connects.
    link = status.get("last_stats", {})
    srtt = link.get("srtt")
    size = printer.lookup_object("toolhead").get_status(eventtime)["axis_maximum"]
    addons = _installed_addons()
    in_app = addons is not None
    rows = [
        ("Firmware", printer.get_start_args()["software_version"]),
        ("MCU", status["mcu_version"]),
    ]
    if in_app:
        rows.append(("KlipPocket", addons))
    rows += [
        ("Bed", "%.0f x %.0f x %.0f" % tuple(size[:3])),
        ("Link srtt", UNKNOWN if srtt is None else "%.0f ms" % (srtt * 1000)),
        ("Retransmit", str(link.get("bytes_retransmit", UNKNOWN))),
        ("Invalid", str(link.get("bytes_invalid", UNKNOWN))),
        ("Address", _address()),
    ]
    if in_app:
        rows += [("Dashboard", ":%d" % DASHBOARD_PORT), ("Mainsail", ":%d" % MAINSAIL_PORT)]
    return tuple(rows)
