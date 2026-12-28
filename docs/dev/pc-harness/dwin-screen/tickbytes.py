#!/usr/bin/env python3
"""Counts the bytes the screen module sends to the panel: per tick, per knob
detent and per whole page, on the pretend printer.

    python3 -B docs/dev/pc-harness/dwin-screen/tickbytes.py TREE

TREE is a checkout to measure, this one or an older commit's files (git archive
of app/src, docs/dev/pc-harness and firmware/dwin-set).
"""
import argparse
import logging
import os
import sys

parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
parser.add_argument("tree")
TREE = parser.parse_args().tree
sys.path.insert(0, os.path.join(TREE, "docs", "dev", "pc-harness", "dwin-screen"))
import panel  # noqa: E402
import pretend  # noqa: E402

CARD = panel.Panel(os.path.join(TREE, "firmware", "dwin-set", "DWIN_SET"))


def world(scene: str | None = None) -> pretend.World:
    w = pretend.World(CARD)
    w.run(1.5)
    if scene:
        w.scene(scene)
        w.run(30)
    return w


def sent(w: pretend.World, act) -> int:
    mark = len(w.mcu.screen_bytes)
    act()
    return len(w.mcu.screen_bytes) - mark


def tick(w: pretend.World, **changes: dict) -> int:
    """One timer tick after `changes` to the printer's status, by object name."""
    for name, values in changes.items():
        w.printer.status(name).update(values)
    return sent(w, lambda: w.display._tick(w.reactor.now))


def moved(x: float, y: float) -> dict:
    at = (x, y, 14.4, 0.0)
    return dict(toolhead={"position": at}, motion_report={"live_position": at})


def turn(w: pretend.World, detents: int) -> None:
    for _ in range(detents):
        w.run(1)
        w.turn(1)


def page(*rows: int) -> pretend.World:
    """A world on the page reached by clicking, for each n, the row n detents down."""
    w = world()
    for n in rows:
        turn(w, n)
        w.run(1)
        w.press()
        w.release()
        w.run(1)
    return w


def whole(w: pretend.World) -> int:
    w.display._page = None
    return tick(w)


def main() -> None:
    logging.disable(logging.CRITICAL)
    for patcher in pretend.info_patches():
        patcher.start()

    w = world()
    tick(w)
    print("idle, nothing changed:", tick(w))
    print("idle, hotend 1 degree:", tick(w, extruder={"temperature": 24.0}))
    print("idle, both heaters 1 degree:", tick(
        w, extruder={"temperature": 25.0}, heater_bed={"temperature": 24.0}))

    w = world("printing")
    tick(w)
    tick(w, **moved(100.0, 101.0))
    print("printing, X and Y moved:", tick(w, **moved(50.0, 51.0)))
    print("printing, percent and hotend 1 degree:", tick(
        w, display_status={"progress": 0.75}, extruder={"temperature": 214.0}))

    for label, rows in (("home", ()), ("files", (0,)), ("prepare", (1,)), ("info", (2, 4))):
        print("whole page, %s:" % label, whole(page(*rows)))

    w = page(1)
    w.run(1)
    print("cursor down one row in Prepare:", sent(w, lambda: w.turn(1)))
    w = page(0)
    turn(w, 7)
    w.run(1)
    print("file list scrolled one row:", sent(w, lambda: w.turn(1)))


if __name__ == "__main__":
    main()
