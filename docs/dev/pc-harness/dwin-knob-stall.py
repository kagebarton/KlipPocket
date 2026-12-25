#!/usr/bin/env python3
"""The knob's press, release and hold on Kalico's real reactor, with klippy
stalled while edges arrive.

    python3 docs/dev/pc-harness/dwin-knob-stall.py

Needs greenlet. Prints what the menu got in each case; the mutex and the
reactor are Kalico's, the menu and the drawing are stand-ins. A draw pauses
holding the mutex, as a flush waiting on the MCU does.
"""
import fcntl
import os
import sys
import threading
import time
import types

sys.dont_write_bytecode = True
MAIN = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../app/src/main"))
KLIPPY = os.path.join(MAIN, "kalico", "klippy")
sys.path.insert(0, os.path.join(MAIN, "klipper_dwin_display"))


def stub(name: str, **attributes: object) -> types.ModuleType:
    module = sys.modules[name] = types.ModuleType(name)
    vars(module).update(attributes)
    return module


def set_nonblock(fd: int) -> None:
    fcntl.fcntl(fd, fcntl.F_SETFL, fcntl.fcntl(fd, fcntl.F_GETFL) | os.O_NONBLOCK)


# Only what reactor.py imports: the C helper's clock and one utility.
ffi = types.SimpleNamespace(get_monotonic=time.monotonic)
chelper = stub("klippy.chelper", get_ffi=lambda: (None, ffi))
util = stub("klippy.util", set_nonblock=set_nonblock)
stub("klippy", __path__=[KLIPPY], chelper=chelper, util=util)

import dwin_display  # noqa: E402
from klippy import reactor as klippy_reactor  # noqa: E402

# How long a draw waits on the MCU (seconds).
DRAW = 0.05

CASES = (
    ("click", None, [(0, 1), (0.1, 0)]),
    ("hold, release bounce", None, [(0, 1), (0.7, 0), (0.706, 1), (0.709, 0)]),
    ("hold, release bounce, stall", (0.703, 0.745), [(0, 1), (0.7, 0), (0.706, 1), (0.709, 0)]),
    ("click, bounce, stall", (0.103, 0.145), [(0, 1), (0.1, 0), (0.106, 1), (0.109, 0)]),
    ("one click, stall", (0.05, 0.52), [(0, 1), (0.1, 0)]),
    ("two clicks, stall", (0.05, 0.48), [(0, 1), (0.1, 0), (0.45, 1), (0.52, 0)]),
    ("hold, stall past its release", (0.05, 0.75), [(0, 1), (0.7, 0)]),
    ("hold then click, stall", (0.05, 1.0), [(0, 1), (0.7, 0), (0.8, 1), (0.9, 0)]),
    ("two presses on a dark screen, stall", (-0.02, 0.5), [(0, 1), (0.1, 0), (0.3, 1), (0.4, 0)], True),
)


def run(
    name: str, stall: tuple[float, float] | None, edges: list[tuple[float, int]], dark: bool = False
) -> None:
    """Deliver `edges`, (seconds, down), from a thread as klippy's receive
    thread does, with the reactor asleep through `stall`. `dark`: the screen
    starts dark."""
    reactor = klippy_reactor.Reactor()
    ui = types.SimpleNamespace(base="home", page="home", on_info=False)
    display = object.__new__(dwin_display.DwinDisplay)
    display.reactor, display._ui, display._press = reactor, ui, None
    display._mutex, display._page, display._dark = reactor.mutex(), "home", dark
    display._awake_at, display._lit_at = None, 0.0
    log = []
    start = reactor.monotonic() + 0.05

    def note(what: str) -> None:
        log.append((round(reactor.monotonic() - start, 3), what))

    def hold() -> bool:
        note("HOLD")
        ui.page = "quick"
        return True

    def draw(eventtime: float) -> None:
        reactor.pause(reactor.monotonic() + DRAW)
        display._page = ui.page

    def on_input(act, beeps=None, from_reader=False) -> None:
        with display._mutex:
            was_dark = display._dark
            display._wake(reactor.monotonic())
            if not was_dark:
                act(None)
            draw(reactor.monotonic())

    ui.hold = hold
    ui.click = lambda snap: note("CLICK on " + ui.page)
    dwin_display.screens.page_for = lambda ui: ui.page
    display._accepts_input = lambda from_reader: True
    display._beep = lambda: None
    display._draw = draw
    display._on_input = on_input
    display._hold_timer = reactor.register_timer(display._on_hold)
    display._release_timer = reactor.register_timer(display._on_release_time)
    if stall:
        def sleep_through(eventtime: float) -> float:
            time.sleep(max(0.0, start + stall[1] - reactor.monotonic()))
            return reactor.NEVER

        reactor.register_timer(sleep_through, start + stall[0])

    def feed() -> None:
        for at, down in edges:
            time.sleep(max(0.0, start + at - reactor.monotonic()))
            reactor.register_async_callback(
                lambda eventtime, at=at, down=down: display._on_button(start + at, down))

    threading.Thread(target=feed, daemon=True).start()
    reactor.register_timer(lambda eventtime: reactor.end() or reactor.NEVER, start + 1.6)
    reactor.run()
    print(name, "=>", log)


for case in CASES:
    run(*case)
