"""tune.py against test_heat.py's fake Moonraker, which here also calibrates, takes MPC_SET and restarts.

    .local/mpc/venv/bin/python -m pytest docs/dev/pc-harness/mpc/test_tune.py -q
"""

import io
import json
import os
import sys
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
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
        self.blank_until = 0.0  # Klipper reads 0.0 until a sensor has reported

    def reading(self, name: str) -> float:
        return 0.0 if time.monotonic() < self.blank_until else super().reading(name)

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
            self.blank_until = self.ready_at + 0.3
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

    def assert_warned(self, output: str) -> None:
        """After the abort and the heater-off, so that it is not lost above them."""
        self.assertIn(tune.RESTART_WARNING, output.split("ABORT:")[1].split("heaters off, confirmed")[1])

    def test_log_runs_all_its_steps_and_writes_what_rank_reads(self) -> None:
        code, output = self.log()
        self.assertEqual(code, 0, output)
        self.assert_off()
        self.assertEqual(self.printer.idle_timeout, 600.0)
        self.assertIn(tune.RESTART_WARNING, output)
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
            self.assertAlmostEqual(float(rows[0][2]), ROOM, delta=5.1, msg="starts cold, not at a blank 0.0")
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
            tune.RESTART_WARNING: lambda: setattr(self.printer, "pending", {"extruder": CALIBRATION}),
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
        self.assertNotIn(tune.RESTART_WARNING, output)  # nothing calibrated or set yet

    def test_log_lets_the_calibration_coast_but_not_past_its_ceiling(self) -> None:
        self.printer.coast_to = 244.0
        code, output = self.log()
        self.assertEqual(code, 0, output)

    def test_log_aborts_over_the_calibration_ceiling(self) -> None:
        self.printer.coast_to = 250.0
        code, output = self.log()
        self.assert_aborted(code, output, "over the 245 C ceiling")
        self.assert_warned(output)
        self.assertNotIn("RESTART", self.printer.sent)
        self.assertEqual(self.printer.idle_timeout, 600.0)

    def test_log_aborts_if_klipper_does_not_come_back(self) -> None:
        self.printer.restarts = False
        with mock.patch.object(tune, "RESTART_TIMEOUT_S", 0.3):
            code, output = self.log()
        self.assert_aborted(code, output, "did not come back from RESTART")
        self.assert_warned(output)
        self.assertNotIn("M109 S240", self.printer.sent)

    def test_log_aborts_in_the_fan_holds(self) -> None:
        self.on_line("M106 S255", self.overheat)
        code, output = self.log()
        self.assert_aborted(code, output, "over 240 + 5")
        self.assert_warned(output)
        self.assertNotIn("M190 S75", self.printer.sent)
        self.assertEqual(self.printer.idle_timeout, 600.0)

    def test_log_aborts_in_the_petg_start(self) -> None:
        self.on_line("M400", self.overheat)
        code, output = self.log()
        self.assert_aborted(code, output, "over 240 + 5")
        self.assertEqual(self.printer.idle_timeout, 600.0)


PICKS = {
    "heater_power": 53.0, "sensor_type": "Marlin beta 3950", "fan": [0.0622, 0.0887, 0.1018],
    "picks": [
        {"C": 20.5, "M": 3, "K": 0.13, "D": 5.0, "R": 0.16, "A": 0.0622},
        {"C": 21.5, "M": 3, "K": 0.1, "D": 5.0, "R": 0.16, "A": 0.0622},
        {"C": 22.5, "M": 2, "K": 0.07, "D": 4.5, "R": 0.16, "A": 0.0622},
    ],
}


class TryTest(test_heat.FakeMoonraker):
    """Each pick behaves as set in `waits` (s at the wiper) and `peaks` (C); pick 1 is the fastest. The limit on
    M104 to release is patched down to suit."""

    printer_class = TunePrinter

    def setUp(self) -> None:
        super().setUp()
        self.folder = Path(self.dir.name) / "20261229-120000"
        self.folder.mkdir()
        (self.folder / "picks.json").write_text(json.dumps(PICKS))
        self.waits = {20.5: 0.0, 21.5: 0.15, 22.5: 0.3}
        self.peaks: dict[float, float] = {}
        self.tried: list[float] = []  # the C of each PETG start
        self.pick = 0.0
        self.printer.on_command = self.behave
        patch = mock.patch.object(heat, "TOTAL_LIMIT_S", 0.6)
        patch.start()
        self.addCleanup(patch.stop)

    def behave(self, line: str) -> None:
        if line.startswith("MPC_SET"):
            self.pick = float(line.split("BLOCK_HEAT_CAPACITY=")[1].split()[0])
        if line.startswith("M104 S120"):
            self.tried.append(self.pick)
            self.printer.heat_wait_s = 0.0
        if line == "M400":
            self.printer.heat_wait_s = self.waits[self.pick]
            if self.pick in self.peaks:
                self.coast(self.peaks[self.pick])

    def coast(self, temp: float) -> None:
        def hold() -> None:
            self.printer.coasting = True
            self.printer.temp["extruder"] = temp
            time.sleep(0.15)
            self.printer.coasting = False

        threading.Timer(0.02, hold).start()

    def attempt(self, *argv: str) -> tuple[int, str]:
        output = io.StringIO()
        common = ["--host", "127.0.0.1", "--port", str(self.server.server_port), "--root", self.dir.name]
        with redirect_stdout(output):
            code = tune.main(["try", "--room", str(ROOM), *argv, *common])
        return code, output.getvalue()

    def offered(self, output: str) -> str:
        return output.split("Paste into printer.cfg:")[1]

    def test_try_repeats_the_fastest_from_cold_and_prints_its_lines(self) -> None:
        code, output = self.attempt()
        self.assertEqual(code, 0, output)
        self.assertEqual(self.tried, [20.5, 21.5, 22.5, 20.5])
        self.assertIn("pick 1. Paste", output)
        self.assertNotIn("MISSES", output)
        self.assertEqual(self.offered(output).split("\n\n")[1].splitlines(), [
            "[extruder]", "control: mpc", "block_heat_capacity: 20.5", "sensor_responsiveness: 0.16",
            "ambient_transfer: 0.0622", "dead_time: 5", "side_heat_capacity: 3", "side_transfer: 0.13",
            "cooling_fan: fan", "fan_ambient_transfer: 0.0622, 0.0887, 0.1018",
        ])
        self.assertIn(tune.RESTART_WARNING, self.offered(output))
        self.assert_off()
        self.assertEqual(self.printer.idle_timeout, 600.0)
        trials = json.loads((self.folder / "try.json").read_text())
        self.assertEqual([(t["pick"], t["repeat"]) for t in trials], [(1, False), (2, False), (3, False), (1, True)])

    def test_a_pick_over_2_k_is_passed_over(self) -> None:
        self.peaks[20.5] = 243.0
        code, output = self.attempt()
        self.assertEqual(code, 0, output)
        self.assertIn("pick 2. Paste", output)
        self.assertIn("peak +3.0 K", output)

    def test_a_pick_always_within_72_s_goes_before_a_faster_mean_that_missed_once(self) -> None:
        trials = [
            {"pick": 1, "repeat": False, "wait": 0.0, "total": 0.1, "peak": 0.0},
            {"pick": 1, "repeat": True, "wait": 0.5, "total": 0.7, "peak": 0.0},  # only the total is over
            {"pick": 2, "repeat": False, "wait": 0.4, "total": 0.5, "peak": 0.0},
        ]
        self.assertEqual(tune.winner(trials), 2)

    def test_the_fastest_within_2_k_is_offered_as_missing_72_s(self) -> None:
        self.waits = {20.5: 0.7, 21.5: 0.85, 22.5: 1.0}
        code, output = self.attempt()
        self.assertEqual(code, 0, output)
        self.assertIn("pick 1, which MISSES the 0.6 s", output)  # the patched limit

    def test_nothing_is_offered_when_no_pick_stays_within_2_k(self) -> None:
        self.peaks = {20.5: 243.0, 21.5: 243.0, 22.5: 243.0}
        code, output = self.attempt()
        self.assertEqual(code, 0, output)
        self.assertIn(tune.RESTART_WARNING, output.split("nothing to offer")[1])
        self.assertNotIn("Paste", output)
        self.assertEqual(self.tried, [20.5, 21.5, 22.5])

    def test_the_next_pick_takes_over_when_the_repeat_breaks_2_k(self) -> None:
        plain = self.behave

        def second_time_hot(line: str) -> None:
            if line == "M400" and self.tried.count(20.5) == 2:
                self.peaks[20.5] = 243.0
            plain(line)

        self.printer.on_command = second_time_hot
        code, output = self.attempt()
        self.assertEqual(code, 0, output)
        self.assertEqual(self.tried, [20.5, 21.5, 22.5, 20.5, 21.5])
        self.assertIn("pick 2. Paste", output)
        live = [line for line in self.printer.sent if line.startswith("MPC_SET")][-1]
        self.assertIn("BLOCK_HEAT_CAPACITY=21.5 ", live)

    def test_an_abort_fails_that_pick_and_only_runs_the_rest(self) -> None:
        self.peaks[20.5] = 260.0
        code, output = self.attempt()
        self.assertEqual(code, 1, output)
        self.assertIn("pick 1: failed:", output)
        self.assertIn(tune.RESTART_WARNING, output.split("--only 2 3")[1])
        self.assertNotIn("Paste", output)
        self.assertEqual(self.tried, [20.5])
        self.assert_off()
        self.printer.coasting = False

        code, output = self.attempt("--only", "2", "3")
        self.assertEqual(code, 0, output)
        self.assertEqual(self.tried, [20.5, 21.5, 22.5, 21.5])
        self.assertIn("pick 1: failed:", output)
        self.assertIn("pick 2. Paste", output)

    def test_try_refuses_picks_made_for_another_heater(self) -> None:
        (self.folder / "picks.json").write_text(json.dumps({**PICKS, "heater_power": 40.0}))
        code, output = self.attempt()
        self.assertEqual(code, 1, output)
        self.assertIn("heater_power 40", output)
        self.assertEqual(self.printer.sent, [])
        self.assertNotIn(tune.RESTART_WARNING, output)

    def test_try_waits_out_a_blank_reading_before_the_cold_repeat(self) -> None:
        plain = self.behave

        def blank_after_the_first_starts(line: str) -> None:
            if line == "BED_MESH_CLEAR" and len(self.tried) == 3:
                self.printer.blank_until = time.monotonic() + 0.3
            plain(line)

        self.printer.on_command = blank_after_the_first_starts
        code, output = self.attempt()
        self.assertEqual(code, 0, output)
        (repeat,) = self.folder.glob("try1-repeat-*.csv")
        rows = [line.split(",") for line in repeat.read_text().splitlines() if line[0].isdigit()]
        self.assertAlmostEqual(float(rows[0][2]), ROOM, delta=5.1)

    def test_try_wants_the_room_temperature(self) -> None:
        with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
            tune.main(["try", "--root", self.dir.name])

    def test_only_the_newest_run_is_taken(self) -> None:
        """The newest one got no further than its folder: the older one's files may be another hotend's."""
        (self.folder / "log.json").write_text("{}")
        newest = Path(self.dir.name) / "20261230-090000"
        newest.mkdir()
        for argv, needs in ((["try", "--room", "20"], "picks.json"), (["rank"], "log.json")):
            with self.subTest(argv[0]), redirect_stdout(io.StringIO()) as output:
                self.assertEqual(tune.main([*argv, "--root", self.dir.name]), 1)
                self.assertIn(f"no {needs} in {newest}", output.getvalue())
        self.assertEqual(self.printer.sent, [])


if __name__ == "__main__":
    unittest.main()
