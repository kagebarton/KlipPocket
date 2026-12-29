"""tune.py against test_heat.py's fake Moonraker, which here also calibrates, takes MPC_SET and restarts.

    .local/mpc/venv/bin/python -m pytest docs/dev/pc-harness/mpc/test_tune.py -q
"""

import io
import json
import os
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_heat  # noqa: E402  (also shortens heat.py's times)
import heat  # noqa: E402
import tune  # noqa: E402

ROOM = test_heat.ROOM
CALIBRATION = {
    "control": "mpc", "block_heat_capacity": "19.5000", "sensor_responsiveness": "0.160000",
    "ambient_transfer": "0.0654000", "fan_ambient_transfer": "0.0654, 0.0887, 0.1018",
}


class TunePrinter(test_heat.Printer):
    def __init__(self) -> None:
        super().__init__()
        self.ready_at = 0.0
        self.restarts = True  # False: Klipper never comes back
        self.coast_to = 217.0  # where the hotend peaks after MPC_CALIBRATE's full-power heat-up
        self.coasting = False

    def step(self) -> None:
        if self.coasting:
            return
        if self.state == "startup" and self.restarts and time.monotonic() >= self.ready_at:
            self.state = "ready"
        super().step()

    def execute(self, line: str) -> None:
        word = line.split()[0]
        if word == "MPC_CALIBRATE":
            self.calibrate()
        elif word == "RESTART":
            self.pending = {}
            self.idle_timeout = 600.0
            self.moved = None
            self.target = dict.fromkeys(self.target, 0.0)
            self.state = "startup"
            self.ready_at = time.monotonic() + 0.2
        else:
            super().execute(line)

    def calibrate(self) -> None:
        """Flat out to 200, coast, then hold near the peak while the fan steps through."""
        self.target["extruder"] = 200.0
        self.wait_for(200.0)
        self.coasting = True
        self.temp["extruder"] = self.coast_to
        self.target["extruder"] = 217.0
        time.sleep(0.1)
        self.coasting = False
        self.target["extruder"] = 0.0
        self.pending = {"extruder": CALIBRATION}

    def wait_for(self, temp: float) -> None:
        seen = self.interrupts
        while self.temp["extruder"] < temp - 1.0:
            self.step()
            if seen != self.interrupts:
                raise RuntimeError("Command interrupted")
            time.sleep(0.01)


class TuneTest(test_heat.FakeMoonraker):
    printer_class = TunePrinter

    def run_tune(self, *argv: str, answers: str = "yes") -> tuple[int, str]:
        output = io.StringIO()
        common = ["--host", "127.0.0.1", "--port", str(self.server.server_port), "--root", self.dir.name]
        if argv[0] == "rank":
            common = common[-2:]
        with redirect_stdout(output), mock.patch("builtins.input", return_value=answers):
            code = tune.main([*argv, *common])
        return code, output.getvalue()

    def log(self) -> tuple[int, str]:
        return self.run_tune("log", "--room", str(ROOM))

    def folder(self) -> Path:
        (folder,) = Path(self.dir.name).iterdir()
        return folder

    def on_line(self, start: str, action) -> None:
        self.printer.on_command = lambda line: action() if line.startswith(start) else None

    def overheat(self) -> None:
        self.printer.step = lambda: None
        self.printer.temp["extruder"] = 260.0

    def assert_aborted(self, code: int, output: str, reason: str) -> None:
        self.assertEqual(code, 1, output)
        self.assertIn(reason, output)
        self.assertEqual(self.printer.target, {"extruder": 0.0, "heater_bed": 0.0})
        self.assertFalse((self.folder() / "log.json").exists())

    def test_log_runs_all_its_steps_and_writes_what_rank_reads(self) -> None:
        code, output = self.log()
        self.assertEqual(code, 0, output)
        self.assert_off()
        self.assertEqual(self.printer.idle_timeout, 600.0)
        steps = (
            "G28", "G1 Z1 F240", "MPC_CALIBRATE HEATER=extruder TARGET=200", "RESTART",
            "SET_IDLE_TIMEOUT TIMEOUT=60",
            "MPC_SET HEATER=extruder BLOCK_HEAT_CAPACITY=19.5 SENSOR_RESPONSIVENESS=0.096 AMBIENT_TRANSFER=0.0654"
            " FAN_AMBIENT_TRANSFER=0.0654,0.0887,0.1018 DEAD_TIME=0 SIDE_HEAT_CAPACITY=0 SIDE_TRANSFER=0",
            "M109 S240", "M106 S128", "M106 S255", "TEMPERATURE_WAIT SENSOR=extruder MINIMUM=119 MAXIMUM=121",
            "M400", "M109 S240", "M104 S0",
        )
        sent = iter(self.printer.sent)
        self.assertTrue(all(step in sent for step in steps), self.printer.sent)

        folder = self.folder()
        result = json.loads((folder / "log.json").read_text())
        self.assertEqual(result["calibrated"], {"C": 19.5, "R": 0.16, "A": 0.0654, "fan": [0.0654, 0.0887, 0.1018]})
        for measured, loss in zip(result["fan_losses"], (0.0654, 0.0837, 0.1018)):
            self.assertAlmostEqual(measured, loss, places=4)
        self.assertEqual([run["file"] for run in result["runs"]], ["g3b.csv", "g2.csv"])
        for run in result["runs"]:
            rows = [line.split(",") for line in (folder / run["file"]).read_text().splitlines() if line[0].isdigit()]
            self.assertLess(float(rows[0][2]), ROOM + 5.1, "starts cold")
            self.assertLess(float(rows[0][0]), 1.0, "its own time base")
            self.assertLess(run["schedule"][-1][0], run["t_end"])
        # The fit sees the g3b run up to the end of its fan-off hold.
        rows = [line.split(",") for line in (folder / "g3b.csv").read_text().splitlines() if line[0].isdigit()]
        fan_off_end = max(float(row[0]) for row in rows if row[1] == "fan-off")
        self.assertAlmostEqual(result["runs"][0]["t_end"], fan_off_end, delta=0.01)
        self.assertGreater(result["approach"], 0.0)
        self.assertGreater(result["soak"], 0.5)

    def test_log_wants_a_yes_to_each_question_before_it_touches_the_printer(self) -> None:
        for answer in ("no", ""):
            code, output = self.run_tune("log", "--room", str(ROOM), answers=answer)
            self.assertEqual(code, 1, output)
        self.assertEqual(self.printer.sent, [])

    def test_log_refuses_a_printer_in_the_wrong_state(self) -> None:
        cases = {
            "a print is running": lambda: setattr(self.printer, "print_state", "printing"),
            "SAVE_CONFIG is pending": lambda: setattr(self.printer, "pending", {"extruder": {}}),
            "no saved bed mesh": lambda: setattr(self.printer, "profiles", {}),
            "not a cold start": lambda: self.printer.temp.__setitem__("extruder", 40.0),
        }
        for reason, arrange in cases.items():
            with self.subTest(reason):
                self.tearDown()
                self.setUp()
                self.printer.updated = time.monotonic() + 60  # hold the temperatures still
                arrange()
                code, output = self.log()
                self.assertEqual(code, 1, output)
                self.assertIn(reason, output)
                self.assertEqual(self.printer.sent, [])

    def test_log_aborts_if_the_idle_timeout_cannot_be_set(self) -> None:
        def refuse() -> None:
            if self.printer.idle_timeout == 600.0:
                raise RuntimeError("Unknown command")

        self.on_line("SET_IDLE_TIMEOUT TIMEOUT=60", refuse)
        code, output = self.log()
        self.assert_aborted(code, output, "Unknown command")
        self.assertNotIn("M107\nG28", "\n".join(self.printer.sent))

    def test_log_lets_the_calibration_coast_but_not_past_its_ceiling(self) -> None:
        self.printer.coast_to = 244.0
        code, output = self.log()
        self.assertEqual(code, 0, output)

    def test_log_aborts_over_the_calibration_ceiling(self) -> None:
        self.printer.coast_to = 250.0
        code, output = self.log()
        self.assert_aborted(code, output, "over the 245 C ceiling")
        self.assertNotIn("RESTART", self.printer.sent)
        self.assertEqual(self.printer.idle_timeout, 600.0)

    def test_log_aborts_if_klipper_does_not_come_back(self) -> None:
        self.printer.restarts = False
        with mock.patch.object(tune, "RESTART_TIMEOUT_S", 0.3):
            code, output = self.log()
        self.assert_aborted(code, output, "did not come back from RESTART")
        self.assertNotIn("M109 S240", self.printer.sent)

    def test_log_aborts_in_the_fan_holds(self) -> None:
        self.on_line("M106 S255", self.overheat)
        code, output = self.log()
        self.assert_aborted(code, output, "over 240 + 5")
        self.assertNotIn("M190 S75", self.printer.sent)
        self.assertEqual(self.printer.idle_timeout, 600.0)

    def test_log_aborts_in_the_petg_start(self) -> None:
        self.on_line("M400", self.overheat)
        code, output = self.log()
        self.assert_aborted(code, output, "over 240 + 5")
        self.assertEqual(self.printer.idle_timeout, 600.0)


if __name__ == "__main__":
    unittest.main()
