"""The DWIN screen module against the engines the app bundles. Its own tests
are in kagebarton/klipper-dwin-display, where it comes from
(scripts/sync_dwin.sh); this catches an engine update here that takes away
something it calls.

Run from the repository root:
    python3 -m unittest discover -s app/src/test/python -v
"""
import importlib.util
import os
import re
import sys
import unittest
from unittest import mock

MAIN = os.path.join(os.path.dirname(__file__), "..", "..", "main")
PACKAGE = os.path.join(MAIN, "klipper_dwin_display", "dwin_display")
ENGINES = ("klipper", "kalico")

# By the engine file that has to define it.
CALLED = {
    "mcu.py": (
        "create_oid", "add_config_cmd", "register_config_callback", "alloc_command_queue",
        "lookup_command", "lookup_query_command", "try_lookup_command", "estimated_print_time",
    ),
    "pins.py": ("setup_pin", "parse_pin"),
    "gcode.py": ("get_mutex", "run_script_from_command"),
    "extras/buttons.py": ("register_buttons", "register_rotary_encoder"),
    "extras/heaters.py": ("lookup_heater",),
    "extras/virtual_sdcard.py": ("get_file_list", "is_active"),
}


def load_module():
    """The extra as klippy loads it: a package, whose modules import each other."""
    spec = importlib.util.spec_from_file_location(
        "dwin_display", os.path.join(PACKAGE, "__init__.py"),
        submodule_search_locations=[PACKAGE])
    module = importlib.util.module_from_spec(spec)
    sys.modules["dwin_display"] = module
    spec.loader.exec_module(module)
    return module


def methods(engine, path):
    """The names of the functions an engine's klippy file defines. Read as
    text: mcu.py needs the compiled helpers, and holds placeholders the app
    fills in at install."""
    with open(os.path.join(MAIN, engine, "klippy", *path.split("/")), encoding="utf-8") as f:
        return set(re.findall(r"^\s*def (\w+)\(", f.read(), re.MULTILINE))


class BundledEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load_module()

    def test_each_engine_has_what_the_module_calls(self):
        self.assertTrue(callable(self.module.load_config))
        for engine in ENGINES:
            for path, names in CALLED.items():
                with self.subTest(engine=engine, path=path):
                    self.assertEqual(set(names) - methods(engine, path), set())

    def test_the_link_subscribes_to_the_screen_on_each_engine(self):
        for engine in ENGINES:
            with self.subTest(engine):
                # Has only what the engine's mcu.py has.
                mcu = mock.Mock(spec=list(methods(engine, "mcu.py")))
                mcu.create_oid.return_value = 0
                self.module.link.Link(mock.Mock(), mcu, 115200)
                register = [c for c in mcu.method_calls if c[0].startswith("register_")
                            and c[0] != "register_config_callback"]
                self.assertEqual(len(register), 1, register)
