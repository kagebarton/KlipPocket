"""The DWIN screen's pages as pictures. Each is drawn by the real module on the
virtual screen (docs/dev/pc-harness/dwin-screen/), reached with the knob, and
compared with its PNG in dwin_screens/. Needs Pillow.

After a change of looks, check the images a failure writes, then rewrite the
PNGs:
    DWIN_SCREENS_WRITE=1 python3 -m unittest discover -s app/src/test/python -p test_dwin_screens.py
"""
import os
import sys
import tempfile
import unittest

from PIL import Image, ImageChops

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "docs", "dev", "pc-harness", "dwin-screen"))
import panel  # noqa: E402
import pretend  # noqa: E402
from dwin_display import screen, screens  # noqa: E402

CARD = os.path.join(ROOT, "firmware", "dwin-set", "DWIN_SET")
PICTURES = os.path.join(HERE, "dwin_screens")
WRITE = os.environ.get("DWIN_SCREENS_WRITE") == "1"
# Per colour channel: what two JPEG decoders may differ by.
TOLERANCE = 8


class Knob:
    """A started World, and the knob and scene buttons on it, a second apart."""

    def __init__(self, **world):
        self.panel = panel.Panel(CARD)
        self.world = pretend.World(self.panel, **world)
        self.world.run(1.5)

    def turn(self, detents):
        for _ in range(abs(detents)):
            self.world.run(1)
            self.world.turn(1 if detents > 0 else -1)

    def click(self):
        self.world.run(1)
        self.world.press()
        self.release()

    def hold(self):
        self.world.run(1)
        self.world.press()
        self.world.run(1)
        self.release()

    def release(self):
        self.world.release()
        self.world.count_release()

    def pick(self, row):
        """Click the row (or button) `row` below the selected one."""
        self.turn(row)
        self.click()

    def confirm(self):
        """Confirm is the left button: one detent anticlockwise."""
        self.pick(-1)

    def wait(self):
        """Until a homing, probing or autotune has ended."""
        self.world.run(15)

    def scene(self, name):
        self.world.scene(name)
        self.world.run(1)

    def picture(self):
        self.world.paint()
        return self.panel.image()


# How to reach each page from the main one.


def prepare(knob):
    knob.pick(1)


def move(knob):
    prepare(knob)
    knob.pick(2)


def move_editing(knob):
    prepare(knob)
    knob.pick(1)            # Auto Home
    knob.wait()
    knob.pick(1)            # Move Axis
    knob.pick(1)            # Move X
    knob.turn(1)


def level(knob):
    knob.pick(3)


def tramming(knob):
    level(knob)
    knob.pick(1)


def confirm_tram(knob):
    tramming(knob)
    knob.pick(1)


def tram_probing(knob):
    confirm_tram(knob)
    knob.confirm()


def tram_result(knob):
    tram_probing(knob)
    knob.wait()


def tram_level(knob):
    knob.world.printer.screw_heights = (1.0, 1.0, 1.0, 1.0)
    tram_result(knob)


def tram_failed(knob):
    knob.scene("probe-fails")
    tram_result(knob)


def confirm_mesh(knob):
    level(knob)
    knob.pick(2)


def mesh_probing(knob):
    confirm_mesh(knob)
    knob.confirm()


def mesh_result(knob):
    mesh_probing(knob)
    knob.wait()


def mesh_result_also(knob):
    knob.world.printer.status("configfile")["save_config_pending_items"] = dict(
        pretend.PENDING["PID_CALIBRATE"], **pretend.PENDING["MPC_TUNE_HOTEND"])
    mesh_result(knob)


def mesh_failed(knob):
    knob.scene("probe-fails")
    mesh_result(knob)


def control(knob):
    knob.pick(2)


def temp(knob):
    control(knob)
    knob.pick(1)


def mpc(knob):
    temp(knob)
    knob.pick(4)


def bedpid(knob):
    temp(knob)
    knob.pick(5)


def confirm_restart(knob):
    control(knob)
    knob.pick(3)


def adv(knob):
    control(knob)
    knob.pick(2)


def info(knob):
    control(knob)
    knob.pick(4)


def confirm_mpc(knob):
    mpc(knob)
    knob.pick(1)


def confirm_bedpid(knob):
    bedpid(knob)
    knob.pick(1)


def tune_running(knob):
    confirm_mpc(knob)
    knob.confirm()


def tune_result(knob):
    tune_running(knob)
    knob.wait()


def tune_failed(knob):
    knob.scene("probe-fails")
    tune_result(knob)


def files(knob):
    knob.click()


def quick(knob):
    knob.hold()


def confirm_print(knob):
    files(knob)
    knob.pick(1)


def printing(knob):
    knob.scene("printing")


def paused(knob):
    knob.scene("paused")


def tune(knob):
    printing(knob)
    knob.click()


def confirm_stop(knob):
    printing(knob)
    knob.pick(2)


def halted(knob):
    knob.scene("halted")


# The picture's name: (how to reach it, the page it must end on).
PAGES = {
    "main": (lambda knob: None, "main"),
    "print": (printing, "print"),
    "print_paused": (paused, "print"),
    "halted": (halted, "halted"),
    "halted_old_firmware": (halted, "halted"),
    "quick": (quick, "quick"),
    "files": (files, "files"),
    "confirm_print": (confirm_print, "confirm_print"),
    "prepare": (prepare, "prepare"),
    "move": (move, "move"),
    "move_editing": (move_editing, "move"),
    "tune": (tune, "tune"),
    "confirm_stop": (confirm_stop, "confirm_stop"),
    "level": (level, "level"),
    "tramming": (tramming, "tramming"),
    "confirm_tram": (confirm_tram, "confirm_tram"),
    "tram_probing": (tram_probing, "tram_probing"),
    "tram_result": (tram_result, "tram_result"),
    "tram_level": (tram_level, "tram_result"),
    "tram_failed": (tram_failed, "tram_failed"),
    "confirm_mesh": (confirm_mesh, "confirm_mesh"),
    "mesh_probing": (mesh_probing, "mesh_probing"),
    "mesh_result": (mesh_result, "mesh_result"),
    "mesh_result_also": (mesh_result_also, "mesh_result"),
    "mesh_failed": (mesh_failed, "mesh_failed"),
    "control": (control, "control"),
    "temp": (temp, "temp"),
    "mpc": (mpc, "mpc"),
    "bedpid": (bedpid, "bedpid"),
    "adv": (adv, "adv"),
    "info": (info, "info"),
    "confirm_restart": (confirm_restart, "confirm_restart"),
    "confirm_mpc": (confirm_mpc, "confirm_mpc"),
    "confirm_bedpid": (confirm_bedpid, "confirm_bedpid"),
    "tune_running": (tune_running, "tune_running"),
    "tune_result": (tune_result, "tune_result"),
    "tune_failed": (tune_failed, "tune_failed"),
}
WORLDS = {"halted_old_firmware": dict(knob_firmware=False)}


def two_views(page, view):
    """Two views of the view's page that differ in all that can change on it: one
    with long texts, one with short or none. What a page draws only when it
    comes up (its title, a wizard's results) is the view's."""
    def rows(value, checked, editing, order):
        return tuple(
            (icon, caption, more,
             checked if isinstance(old, bool) else None if old is None else value,
             editing and isinstance(old, str))
            for icon, caption, more, old, _ in view["rows"][::order]
        )

    long = dict(
        view, hotend=188, hotend_target=285, bed=108, bed_target=110, speed=999, flow=999,
        fan=100, z_offset=-10.25, x=-100.25, y=235.0, z=250.0, paused=True,
        message="Error, see klippy.log and more", filename="w" * 40, percent=100,
        elapsed_min=6000, remaining_min=6000, rows=rows("1234567", True, True, -1),
        info_lines=tuple((caption, "w" * 30) for caption, _ in view["info_lines"]),
    )
    short = dict(
        view, hotend=7, hotend_target=0, bed=5, bed_target=0, speed=10, flow=10, fan=0,
        z_offset=0.0, x=None, y=None, z=None, paused=False, message="", filename="a",
        percent=5, elapsed_min=0, remaining_min=None, rows=rows("0", False, False, 1),
        info_lines=tuple((caption, "") for caption, _ in view["info_lines"]),
    )
    for changed, last in ((long, True), (short, False)):
        if view["button"] is not None:
            changed["button"] = 2 if last else 0
        if view["cursor"] is not None:
            changed["cursor"] = len(view["rows"]) - 1 if last else 0
        if view["popup_yes"] is not None:
            changed["popup_yes"] = last
        if view["tune_temp"] is not None:
            changed["tune_temp"], changed["tune_target"] = (188, 215) if last else (7, 0)
        # The one popup text that can change under its page: another file's.
        if page == "confirm_print":
            changed["popup_text"] = "w" * 40 + ".gcode" if last else "a.gcode"
    return long, short


def differences(got, want):
    """A mask of the pixels further apart than the tolerance, or None."""
    red, green, blue = ImageChops.difference(got, want).split()
    worst = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    mask = worst.point(lambda v: 255 if v > TOLERANCE else 0)
    return mask if mask.getbbox() else None


class ScreenPictureTests(unittest.TestCase):
    def setUp(self):
        for patcher in pretend.info_patches():
            patcher.start()
            self.addCleanup(patcher.stop)
        self.failures = None

    def test_every_page_looks_as_its_picture(self):
        for name, (reach, page) in PAGES.items():
            with self.subTest(name):
                # The module logs what goes wrong and carries on.
                with self.assertNoLogs(level="ERROR"):
                    knob = Knob(**WORLDS.get(name, {}))
                    reach(knob)
                    got = knob.picture()
                self.assertEqual(knob.world.display._page, page)
                self._compare(name, got)

    def test_drawing_only_what_changed_gives_the_whole_page(self):
        card = panel.Panel(CARD)

        def painted(page, view, after=None):
            frames = screen.Screen()
            screens.draw_page(frames, page, view)
            if after is not None:
                screens.changes(frames, page, after, view)
                frames.update()
            card.feed(frames.take())
            return card.shown.copy()

        for name, (reach, page) in PAGES.items():
            knob = Knob(**WORLDS.get(name, {}))
            reach(knob)
            view = knob.world.display._view
            long, short = two_views(page, view)
            for label, before, after in (("shorter", long, short), ("longer", short, long)):
                with self.subTest(name, to=label):
                    got, want = painted(page, before, after), painted(page, after)
                    self.assertIsNone(
                        ImageChops.difference(got, want).getbbox(),
                        "%s differs when drawn over" % name)

    def test_no_picture_is_left_over(self):
        saved = {f[:-4] for f in os.listdir(PICTURES) if f.endswith(".png")}
        self.assertEqual(saved - set(PAGES), set())

    def _compare(self, name, got):
        path = os.path.join(PICTURES, name + ".png")
        if WRITE:
            os.makedirs(PICTURES, exist_ok=True)
            got.save(path, optimize=True)
            return
        self.assertTrue(os.path.exists(path), "no picture of %s: see the docstring" % name)
        with Image.open(path) as image:
            want = image.convert("RGB")
        mask = differences(got, want)
        if mask is None:
            return
        self.failures = self.failures or tempfile.mkdtemp(prefix="dwin-screens-")
        for kind, image in (("got", got), ("wanted", want), ("difference", mask)):
            image.save(os.path.join(self.failures, "%s-%s.png" % (name, kind)))
        self.fail("%s differs within %s; images in %s" % (name, mask.getbbox(), self.failures))
